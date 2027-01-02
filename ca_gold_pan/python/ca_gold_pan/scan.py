"""Scans: running a frozen spec in units, one Parquet file per unit, with resume.

A scan directory (`$CA_GOLD_PAN_DATA/scans/<name>/`) holds:

    description.yaml          the description as given
    spec.json                 the frozen spec (scan_spec.ScanSpec)
    log.jsonl                 events: start, resume, unit, interrupted, finished
    units/u00000000.parquet   unit u: the runs of indices [u * U, (u + 1) * U), U = unit_slots
    dull/u00000000.parquet    with drop_runs (and keep_dull): unit u's runs a drop test
                              dropped, plus dull_reason and dull_step; written before the
                              unit's file; columns of metrics no drop test reads are null
                              (lookahead doesn't measure them), and all metric columns of
                              runs a dull stop ended (dull_step: their last step)
    rules/u00000000.parquet   unit u's per-rule table: a row per rule slot meeting the unit,
                              with the counts of its runs (made, kept, dropped per test,
                              stopped) and optionally its features; written before the
                              unit's file (rule_table.py); `scan rules` fills it for units
                              written before it existed

A unit file is written whole (a temporary file, then renamed), so a crash or Ctrl+C loses at
most the unit in progress; `resume` runs the missing units. A row is a `run` record plus the
columns `scan` and `run_index`. See vibes/000003_scanner-plan.md, "M3 in detail".
"""

from __future__ import annotations

import contextlib
import dataclasses
import concurrent.futures
import datetime
import fcntl
import json
import os
import socket
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import _ca_gold_pan as core

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import init_islands as islands_mod
from ca_gold_pan import revision as revision_mod
from ca_gold_pan import rule_table as rule_table_mod
from ca_gold_pan import run as run_mod
from ca_gold_pan import run_tests as run_tests_mod
from ca_gold_pan import similar as similar_mod
from ca_gold_pan.labels import Labels
from ca_gold_pan.scan_spec import ScanSpec, read_description, resolve
from ca_gold_pan.spec import Protocol
from ca_gold_pan.store import RecipeStore, data_dir

COMPRESSION = "zstd"
COMPRESSION_LEVEL = 3
ARROW_TYPES = {"str": pa.string(), "bool": pa.bool_(), "i64": pa.int64(),
               "u64": pa.uint64(), "f64": pa.float64()}
# Columns of a scan row before the run record's own columns.
SCAN_COLUMNS = ("scan", "run_index")
# The run-spec columns of a record, in order (run.make_record), then init_hash.
RECORD_SPEC_COLUMNS = ("rule", "rule_canonical", "rule_flipped", "rule_family", "rule_index",
                       "rule_origin", "init_recipe", "init_name", "seed", "width", "height",
                       "steps", "time_bins", "code_version", "init_hash")
# Columns of the runs of island stages (null in other runs), after the run-spec columns, in
# scans with an island stage: the island and its pre-run.
ISLAND_COLUMNS = ("island", "island_outcome", "island_period", "island_dx", "island_dy",
                  "island_speed", "island_ships", "island_debris")
# Columns of the reduction of similar runs, in scans with `similar`.
SIMILAR_COLUMNS = ("similar_to", "similar_runs")


def scans_dir() -> Path:
    return data_dir() / "scans"


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def arrow_schema(spec: ScanSpec, registry: columns_mod.Registry) -> pa.Schema:
    """The columns of every unit file of a scan, in order."""
    metrics = set(spec.protocol.metrics)
    names = list(SCAN_COLUMNS) + list(RECORD_SPEC_COLUMNS) + (
        list(ISLAND_COLUMNS) if spec.island_stages() else []) + (
        list(SIMILAR_COLUMNS) if spec.similar else []) + [
        c.name for c in registry.columns if c.status == "active" and c.metric in metrics]
    fields = []
    for name in names:
        column = registry.by_name[name]
        t = ARROW_TYPES[column.type]
        fields.append(pa.field(name, t if column.shape == "scalar" else pa.list_(t)))
    return pa.schema(fields)


class ScanDir:
    def __init__(self, name: str, root: Path | None = None):
        self.name = name
        self.path = (root or scans_dir()) / name
        self._spec: ScanSpec | None = None

    @property
    def spec_path(self) -> Path:
        return self.path / "spec.json"

    @property
    def log_path(self) -> Path:
        return self.path / "log.jsonl"

    @property
    def units_dir(self) -> Path:
        return self.path / "units"

    def exists(self) -> bool:
        return self.spec_path.exists()

    @property
    def spec(self) -> ScanSpec:
        if self._spec is None:
            if not self.exists():
                raise KeyError(f"No scan {self.name} in {self.path.parent}")
            self._spec = ScanSpec.from_json(json.loads(self.spec_path.read_text()))
        return self._spec

    def unit_path(self, unit: int) -> Path:
        return self.units_dir / f"u{unit:08d}.parquet"

    @property
    def dull_dir(self) -> Path:
        return self.path / "dull"

    def dull_path(self, unit: int) -> Path:
        return self.dull_dir / f"u{unit:08d}.parquet"

    @property
    def rules_dir(self) -> Path:
        return self.path / "rules"

    def rules_path(self, unit: int) -> Path:
        return self.rules_dir / f"u{unit:08d}.parquet"

    def done_units(self) -> set[int]:
        if not self.units_dir.exists():
            return set()
        return {int(p.stem[1:]) for p in self.units_dir.glob("u*.parquet")}

    def missing_units(self) -> list[int]:
        done = self.done_units()
        return [u for u in range(self.spec.units) if u not in done]

    def log(self, event: str, **fields) -> None:
        line = {"time": _now(), "event": event, **fields}
        with self.log_path.open("a") as f:
            f.write(json.dumps(line) + "\n")

    def events(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text().splitlines() if line]

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        with (self.path / "lock").open("w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError(f"Scan {self.name} is being run by another process") from None
            yield

    def find_row(self, index: int, columns: list[str]) -> dict | None:
        """The given columns of the row of a run index, or None if its unit isn't written."""
        path = self.unit_path(index // self.spec.unit_slots)
        if not path.exists():
            return None
        table = pq.read_table(path, columns=["run_index"] + columns,
                              filters=[("run_index", "==", index)])
        return table.to_pylist()[0] if table.num_rows else None


@dataclass
class Progress:
    """Progress on stderr: units, runs, runs/s, ETA (from the slot rate of this session)."""
    spec: ScanSpec
    units_total: int
    units_done: int = 0
    runs: int = 0
    slots_left: int = 0
    session_slots: int = 0
    started: float = 0.0
    enabled: bool = True

    def show(self, extra_runs: int = 0, extra_slots: int = 0) -> None:
        if not self.enabled:
            return
        elapsed = time.monotonic() - self.started
        slots = self.session_slots + extra_slots
        rate = (self.runs + extra_runs) / elapsed if elapsed > 0 else 0.0
        eta = ""
        if slots and elapsed > 1:
            seconds = (self.slots_left - extra_slots) * elapsed / slots
            eta = f", ETA {datetime.timedelta(seconds=round(seconds))}"
        print(f"\r{self.spec.name}: unit {self.units_done}/{self.units_total}, "
              f"{self.runs + extra_runs} runs, {rate:.0f} runs/s{eta}   ", end="",
              file=sys.stderr, flush=True)

    def finish(self) -> None:
        if self.enabled:
            print(file=sys.stderr)


@dataclass
class UnitResult:
    runs: int                                   # runs made
    dull: dict[str, int] = field(default_factory=dict)       # per drop test: runs dropped
    stopped: dict[str, int] = field(default_factory=dict)    # per stop: runs it ended
    dropped_tagged: list[list] = field(default_factory=list)  # [run index, test] of tagged ones
    skipped: dict[str, int] = field(default_factory=dict)    # per skip test: rules it skipped
    entered: dict[str, int] = field(default_factory=dict)    # per later stage: rules entering
    islands_kept: dict[str, int] = field(default_factory=dict)  # per island stage: islands kept


@dataclass
class IslandOutcomes:
    """The pre-runs of a unit's island stages."""
    # Run index -> the ISLAND_COLUMNS of the runs made (island code, outcome, period, dx, dy,
    # growth speed, ship codes, debris cells).
    info: dict[int, tuple] = field(default_factory=dict)
    # (rule slot, stage) -> islands per pre-run outcome, and "kept".
    counts: dict[tuple[int, int], dict[str, int]] = field(default_factory=dict)
    # Indices of island runs not made (their island dropped by the pre-run).
    not_made: set[int] = field(default_factory=set)
    # (rule slot, stage) -> the distinct ship codes of the rule's islands, kept or dropped,
    # in the order of the first island giving each.
    ships: dict[tuple[int, int], list[str]] = field(default_factory=dict)


def island_pre_runs(spec: ScanSpec, stage: int, runs: list[tuple[int, run_mod.RunSpec]],
                    threads: int, out: IslandOutcomes) -> list[tuple[int, run_mod.RunSpec]]:
    """Pre-runs the islands of an island stage for the rules of `runs` (the stage's runs of
    the rules that entered it; the seed is the island's ordinal), records the outcomes in
    `out`, and returns the runs whose island a profile keeps."""
    islands = spec.stage_islands(stage)
    by_slot: dict[int, list] = {}
    for i, r in runs:
        by_slot.setdefault(i // spec.per_rule, []).append((i, r))

    def pre_run(slot: int):
        code = by_slot[slot][0][1].rule.code
        n = core.parse_rule_code(code)[0]
        return islands.codes(n), islands_mod.pre_run_codes(code, islands.codes(n),
                                                           islands.params)

    workers = max(1, min(threads or os.cpu_count() or 1, len(by_slot)))
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:    # the GIL is released
        results = dict(zip(by_slot, pool.map(pre_run, by_slot)))
    made = []
    growth = {"bounded_aperiodic", "grows_line", "grows_still_interior",
              "grows_active_interior"}
    for slot, (codes, cols) in results.items():
        counts = {o: 0 for o in islands_mod.OUTCOMES}
        for o in cols["outcome"]:
            counts[o] += 1
        counts["kept"] = sum(cols["kept"])
        out.counts[(slot, stage)] = counts
        out.ships[(slot, stage)] = list(dict.fromkeys(
            c for ship_codes in cols["ship_codes"] for c in ship_codes))
        for i, r in by_slot[slot]:
            o = r.seed
            if not cols["kept"][o]:
                out.not_made.add(i)
                continue
            outcome = cols["outcome"][o]
            moves = outcome in ("periodic", "spaceship", "spaceship_debris")
            debris = outcome == "spaceship_debris"
            out.info[i] = (codes[o], outcome, cols["period"][o] if moves else None,
                           cols["dx"][o] if moves else None, cols["dy"][o] if moves else None,
                           cols["growth_speed"][o] if outcome in growth else None,
                           cols["ship_codes"][o] or None,
                           cols["debris_cells"][o] if debris else None)
            made.append((i, r))
    return made


def _arrow(values: np.ndarray, typ: pa.DataType,
           null_rows: np.ndarray | None = None) -> pa.Array:
    """A batch column as an Arrow array; non-finite floats become null (as in records), and
    so do the rows where `null_rows` is true."""
    if values.ndim == 1:
        mask = ~np.isfinite(values) if values.dtype.kind == "f" else None
        if null_rows is not None:
            mask = null_rows if mask is None else mask | null_rows
        return pa.array(values, type=typ, mask=mask)
    flat = values.reshape(-1)
    mask = ~np.isfinite(flat) if flat.dtype.kind == "f" else None
    offsets = np.arange(0, flat.size + 1, values.shape[1], dtype=np.int32)
    return pa.ListArray.from_arrays(pa.array(offsets),
                                    pa.array(flat, type=typ.value_type, mask=mask),
                                    mask=pa.array(null_rows) if null_rows is not None else None)


def judged_metrics(drop_runs) -> set[str]:
    """The metrics the drop tests read (names): in dull/, the other metrics' columns are
    null."""
    return {m for test in drop_runs for m in core.dull_test_metrics(test)}


def unit_table(spec: ScanSpec, runs: list[tuple[int, run_mod.RunSpec]],
               batches: list[run_mod.BatchResult], schema: pa.Schema,
               registry: columns_mod.Registry, protocol: Protocol | None = None,
               islands: IslandOutcomes | None = None
               ) -> tuple[pa.Table, np.ndarray, np.ndarray]:
    """The rows of a unit's runs in index order; per row the index into spec.drop_runs of
    the test that dropped it, or -1; and the step at which a stop ended it, or -1. Built
    from the batches' columns directly. `protocol`: the one the runs were made with (a
    stage's steps), default the spec's. `islands`: the pre-runs of island runs (the island
    columns of other runs are null)."""
    protocol = protocol or spec.protocol
    version = core.code_version()
    spec_names = set(SCAN_COLUMNS) | set(RECORD_SPEC_COLUMNS) - {"init_hash"}
    if spec.island_stages():
        spec_names |= set(ISLAND_COLUMNS)
    if spec.similar:
        spec_names |= set(SIMILAR_COLUMNS)
    info = islands.info if islands else {}
    judged = judged_metrics(spec.drop_runs)
    tables, dull, stopped = [], [], []
    for batch in batches:
        columns = dict(batch.columns)
        codes = columns.pop("dull_test", None)
        steps = columns.pop("dull_step", None)
        if steps is None:
            steps = np.full(len(batch.positions), -1, np.int64)
        registry.check_columns(columns, spec.protocol.time_bins, batch.state_count)
        names = set(columns) | spec_names
        if names != set(schema.names):
            raise ValueError(f"Columns of a batch differ from the scan's schema: "
                             f"{sorted(names ^ set(schema.names))}")
        chosen = [runs[i] for i in batch.positions]
        values = {
            "scan": [spec.name] * len(chosen),
            "run_index": [index for index, _ in chosen],
            "rule": [r.rule.code for _, r in chosen],
            "rule_canonical": [r.rule.canonical for _, r in chosen],
            "rule_flipped": [r.rule.flipped for _, r in chosen],
            "rule_family": [r.rule.family for _, r in chosen],
            "rule_index": [r.rule.index for _, r in chosen],
            "rule_origin": [r.rule.origin for _, r in chosen],
            "init_recipe": [r.recipe_id for _, r in chosen],
            "init_name": [r.recipe_name for _, r in chosen],
            "seed": [r.seed for _, r in chosen],
            "width": [r.width for _, r in chosen],
            "height": [r.height for _, r in chosen],
            "steps": [protocol.steps] * len(chosen),
            "time_bins": [protocol.time_bins] * len(chosen),
            "code_version": [version] * len(chosen),
        }
        if spec.island_stages():
            none = (None,) * len(ISLAND_COLUMNS)
            rows = [info.get(index, none) for index, _ in chosen]
            for k, name in enumerate(ISLAND_COLUMNS):
                values[name] = [row[k] for row in rows]
        if spec.similar:        # filled by reduce_similar
            for name in SIMILAR_COLUMNS:
                values[name] = [None] * len(chosen)
        # Rows of dull runs: null in the columns of metrics no drop test reads (whether or
        # not they were measured, so that lookahead changes nothing in the files); rows of
        # stopped runs: null in every metric column.
        dull_rows = codes >= 0 if codes is not None and (codes >= 0).any() else None
        stop_rows = steps >= 0 if (steps >= 0).any() else None

        def null_rows(name: str):
            metric = registry.by_name[name].metric
            if metric is None:
                return None
            rows = dull_rows if dull_rows is not None and metric not in judged else None
            if stop_rows is not None:
                rows = stop_rows if rows is None else rows | stop_rows
            return rows

        arrays = [pa.array(values[f.name], type=f.type) if f.name in values
                  else _arrow(columns[f.name], f.type, null_rows(f.name)) for f in schema]
        tables.append(pa.Table.from_arrays(arrays, schema=schema))
        dull.append(codes if codes is not None else np.full(len(chosen), -1, np.int64))
        stopped.append(steps)
    if not tables:
        return schema.empty_table(), np.zeros(0, np.int64), np.zeros(0, np.int64)
    table = pa.concat_tables(tables)
    codes = np.concatenate(dull)
    steps = np.concatenate(stopped)
    order = np.argsort(table.column("run_index").to_numpy(), kind="stable")
    return table.take(order), codes[order], steps[order]


def reduce_similar(spec: ScanSpec, table: pa.Table, codes: np.ndarray
                   ) -> tuple[pa.Table, np.ndarray, np.ndarray]:
    """Reduces similar runs (description key `similar`; ca_gold_pan.similar) among the kept
    runs (code -1) of each rule and size in `table` (one stage's rows in index order): similar
    runs get the code of `similar` and similar_to, representatives similar_runs. Returns the
    table, the codes, and per row whether it is a similar run beyond the cap `keep` of its
    representative (not stored in dull/)."""
    code = spec.dull_reasons.index("similar")
    delta, keep = spec.similar["delta"], spec.similar["keep"]
    n = table.num_rows
    codes = codes.copy()
    hidden = np.zeros(n, bool)
    similar_to = [None] * n
    similar_runs = [None] * n
    index = table.column("run_index").to_numpy()
    width = table.column("width").to_numpy()
    height = table.column("height").to_numpy()
    sets: dict[tuple, list[int]] = {}
    for row in np.flatnonzero(codes < 0):
        sets.setdefault((int(index[row]) // spec.per_rule, int(width[row]), int(height[row])),
                        []).append(int(row))
    for rows in sets.values():
        taken = table.take(pa.array(rows))
        columns = {c: taken.column(c).to_pylist()
                   for c in (*similar_mod.COLUMNS, *similar_mod.KIND_COLUMNS,
                             similar_mod.SHIPS_COLUMN)
                   if c in taken.column_names}
        rep_of = similar_mod.representatives(similar_mod.groups(columns), delta)
        members: dict[int, int] = {}
        for k, row in enumerate(rows):
            r = int(rep_of[k])
            if r == k:
                similar_runs[row] = 0
                continue
            head = rows[r]
            codes[row] = code
            similar_to[row] = int(index[head])
            similar_runs[head] += 1
            members[head] = members.get(head, 0) + 1
            hidden[row] = members[head] > keep
    for name, values in (("similar_to", similar_to), ("similar_runs", similar_runs)):
        i = table.schema.get_field_index(name)
        table = table.set_column(i, table.schema.field(i), pa.array(values, pa.int64()))
    return table, codes, hidden


def tagged_trajectories(root: Path) -> dict[str, str]:
    """Trajectory key -> its current tags ("aspect:tag ..."), from the labels."""
    labels = Labels(root / "labels")
    if not labels.marks_path.exists():
        return {}
    result: dict[str, list[str]] = {}
    for m in labels.current():
        result.setdefault(m.target, []).extend(f"{m.aspect}:{t}" for t in m.tags)
    return {k: " ".join(sorted(set(v))) for k, v in result.items()}


def run_unit(scan: ScanDir, unit: int, store: RecipeStore, schema: pa.Schema, threads: int,
             progress: Callable[[int], None] | None = None,
             tagged: dict[str, str] | None = None) -> UnitResult:
    """Runs one unit and writes its file (and its dull/ file, if runs are dropped and kept);
    returns what happened."""
    spec = scan.spec
    table, codes, steps, reached, islands, hidden = run_stages(spec, unit, store, schema,
                                                               threads, progress)
    result = UnitResult(runs=table.num_rows)
    indices = table.column("run_index").to_pylist()
    reasons_of = spec.dull_reasons
    outcomes = {i: (reasons_of[c] if c >= 0 else None, bool(st >= 0))
                for i, c, st in zip(indices, codes.tolist(), steps.tolist())}
    rules = rule_table_mod.unit_table(spec, unit, outcomes, analysis=spec.analysis or "none",
                                      threads=threads, reached=reached, islands=islands)
    for k in spec.island_stages():
        result.islands_kept[str(k)] = sum(c["kept"] for (_, st), c in islands.counts.items()
                                          if st == k)
    if spec.stages:
        result.entered = {str(k): sum(1 for r in reached.values() if r >= k)
                          for k in range(2, len(spec.stage_slots) + 1)}
    _write(rules, scan.rules_path(unit))
    if spec.skip_rules:
        start = spec.unit_range(unit)[0]
        # Rules whose first slot is in this unit (a rule straddling two units counts once).
        reasons = [reason for slot, reason in zip(rules.column("rule_slot").to_pylist(),
                                                  rules.column("skipped_by").to_pylist())
                   if slot * spec.per_rule >= start]
        result.skipped = {t: reasons.count(t) for t in spec.skip_rules}
    if reasons_of:
        dropped = codes >= 0
        result.dull = {t: int(np.count_nonzero(codes == k))
                       for k, t in enumerate(reasons_of)}
        if spec.dull_stops:
            result.stopped = {t: int(np.count_nonzero((codes == spec.drop_runs.index(t))
                                                      & (steps >= 0)))
                              for t in spec.dull_stops}
        if tagged:
            rows = np.flatnonzero(dropped)
            cols = {c: table.column(c).take(pa.array(rows)).to_pylist()
                    for c in ("run_index", "rule", "init_recipe", "width", "height", "seed")}
            for k, row in enumerate(rows):
                key = (f"{cols['rule'][k]}|{cols['init_recipe'][k]}|"
                       f"{cols['width'][k]}x{cols['height'][k]}|{cols['seed'][k]}")
                if key in tagged:
                    result.dropped_tagged.append([cols["run_index"][k],
                                                  reasons_of[codes[row]]])
        if spec.keep_dull:
            stored = dropped & ~hidden      # similar runs beyond the cap: only counted
            reasons = pa.array([reasons_of[c] for c in codes[stored]], type=pa.string())
            dull_steps = steps[stored]
            dull_table = table.filter(pa.array(stored)).append_column(
                pa.field("dull_reason", pa.string()), reasons).append_column(
                pa.field("dull_step", pa.int64()),
                pa.array(dull_steps, type=pa.int64(), mask=dull_steps < 0))
            _write(dull_table, scan.dull_path(unit))
        table = table.filter(pa.array(~dropped))
    _write(table, scan.unit_path(unit))
    return result


def run_stages(spec: ScanSpec, unit: int, store: RecipeStore, schema: pa.Schema,
               threads: int, progress: Callable[[int], None] | None = None
               ) -> tuple[pa.Table, np.ndarray, np.ndarray, dict[int, int], IslandOutcomes,
                          np.ndarray]:
    """Runs a unit's run stages in order, each as batches over the rules that entered it,
    judging the entry of the next stage over the runs made so far (vibe 000011, milestone
    4). Returns the rows, drop codes and stop steps as unit_table does, over all stages, and
    per rule slot the last stage it entered (rules skipped by stage 0 are absent), and the
    pre-runs of island stages (vibe 000014, A2): only the runs of kept islands are made.
    With `similar`, each stage's kept runs are reduced (vibe 000014, A3); the last array
    says which rows are similar runs beyond the cap of dull/."""
    registry = columns_mod.load()
    start, stop = spec.unit_range(unit)
    rules = spec.rules(start // spec.per_rule, (stop - 1) // spec.per_rule + 1)
    if spec.skip_rules:
        reasons = spec.skip_reasons([rule.code for _, rule in rules])
        rules = [x for x, reason in zip(rules, reasons) if reason is None]
    entered = {slot for slot, _ in rules}
    reached = {slot: 1 for slot in entered}
    tables, codes, steps, hidden = [], [], [], []
    islands = IslandOutcomes()
    done = 0
    for k in range(1, len(spec.stage_slots) + 1):
        if k > 1:
            table = pa.concat_tables(tables)
            columns = {c: table.column(c).cast(pa.float64()).fill_null(np.nan).to_numpy()
                       for t in spec.stages[k - 2].when
                       for c in run_tests_mod.RUN_TESTS[t[0]].columns}
            all_codes = np.concatenate(codes)
            columns["dull_reason"] = [spec.dull_reasons[c] if c >= 0 else None
                                      for c in all_codes.tolist()]
            columns["dull_step"] = np.concatenate(steps)
            slots = table.column("run_index").to_numpy() // spec.per_rule
            entered = run_tests_mod.entering(spec.stages[k - 2].when, slots, columns,
                                             entered)
            for slot in entered:
                reached[slot] = k
        runs = [(i, r) for i, r in spec.runs(start, stop, stage=k)
                if i // spec.per_rule in entered]
        if spec.stage_islands(k):
            runs = island_pre_runs(spec, k, runs, threads, islands)
        protocol = dataclasses.replace(spec.protocol, steps=spec.stage_steps(k))

        def stage_progress(d: int, t: int, base: int = done) -> None:
            progress(base + d)

        batches = list(run_mod.run_batches(
            [r for _, r in runs], protocol, store, threads,
            progress=stage_progress if progress else None,
            drop_tests=spec.drop_tests(), lookahead=spec.lookahead, dull_stops=spec.stops()))
        t, c, st = unit_table(spec, runs, batches, schema, registry, protocol, islands)
        h = np.zeros(t.num_rows, bool)
        if spec.similar:
            t, c, h = reduce_similar(spec, t, c)
        hidden.append(h)
        tables.append(t)
        codes.append(c)
        steps.append(st)
        done += len(runs)
    table = pa.concat_tables(tables)
    all_codes, all_steps = np.concatenate(codes), np.concatenate(steps)
    order = np.argsort(table.column("run_index").to_numpy(), kind="stable")
    return (table.take(order), all_codes[order], all_steps[order], reached, islands,
            np.concatenate(hidden)[order])


def fill_rules(scan: ScanDir, analysis: str = "full", threads: int = 0,
               allow_dirty: bool = False, show_progress: bool = True) -> int:
    """Writes the per-rule table of every written unit from the unit's files (no runs),
    replacing what is there; with features unless analysis is "none". Returns the number of
    units written. Counts per drop test need the dull runs: without dull/ files
    (keep_dull: false) they are NULL."""
    spec = scan.spec
    with scan.lock():
        rev = revision_mod.require_clean(f"scan rules {spec.name}", allow_dirty)
        units = sorted(scan.done_units())
        known = spec.keep_dull or not spec.dull_reasons
        t0 = time.monotonic()
        for k, unit in enumerate(units):
            kept = pq.read_table(scan.unit_path(unit), columns=["run_index"])
            outcomes = {i: (None, False) for i in kept.column("run_index").to_pylist()}
            dull_path = scan.dull_path(unit)
            if dull_path.exists():
                dull = pq.read_table(dull_path, columns=["run_index", "dull_reason",
                                                         "dull_step"]).to_pydict()
                for i, reason, step in zip(dull["run_index"], dull["dull_reason"],
                                           dull["dull_step"]):
                    outcomes[i] = (reason, step is not None)
            reached = None
            if spec.stages:     # the stages entered, as the scan recorded them
                old = pq.read_table(scan.rules_path(unit),
                                    columns=["rule_slot", "stage_reached"]).to_pydict()
                reached = {s: r for s, r in zip(old["rule_slot"], old["stage_reached"]) if r}
            islands = None
            if spec.island_stages():    # the pre-runs again (exact, so the same outcomes)
                islands = IslandOutcomes()
                start, stop = spec.unit_range(unit)
                for st in spec.island_stages():
                    runs = [(i, r) for i, r in spec.runs(start, stop, stage=st)
                            if reached is None or reached.get(i // spec.per_rule, 0) >= st]
                    island_pre_runs(spec, st, runs, threads, islands)
            # Made runs in neither file: with keep_dull, only similar runs beyond the cap.
            missing = ("similar", False) if spec.similar and spec.keep_dull else ("", False)
            table = rule_table_mod.unit_table(spec, unit, outcomes, per_test_known=known,
                                              reached=reached, islands=islands,
                                              missing=missing,
                                              analysis=analysis, threads=threads)
            _write(table, scan.rules_path(unit))
            if show_progress:
                print(f"\r{spec.name}: rules of {k + 1}/{len(units)} units, "
                      f"{time.monotonic() - t0:.0f} s", end="", file=sys.stderr, flush=True)
        if show_progress and units:
            print(file=sys.stderr)
        # Not code_version: the catalog's scans view lists those of the runs.
        scan.log("rules", **{f"features_{k}": v for k, v in rev.log_fields().items()},
                 analysis=analysis, units=len(units))
        return len(units)


def _write(table: pa.Table, path: Path) -> None:
    """Writes a Parquet file whole: a temporary file, then renamed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression=COMPRESSION, compression_level=COMPRESSION_LEVEL)
    os.replace(tmp, path)


def execute(scan: ScanDir, store: RecipeStore, threads: int, event: str,
            max_units: int | None = None, show_progress: bool = True,
            allow_dirty: bool = False) -> bool:
    """Runs the missing units (at most max_units); returns True if the scan is complete.
    Refuses an unclean revision, or one other than the scan's first session's, unless
    allow_dirty (see revision.py)."""
    spec = scan.spec
    with scan.lock():
        events = scan.events()
        starts = [e for e in events if e["event"] == "start"]
        if starts and starts[0].get("spec_hash") != spec.hash():
            raise ValueError(f"{scan.spec_path} was changed after the scan started (its hash "
                             f"differs from the one logged at the start)")
        rev = revision_mod.require_clean(f"scan {spec.name}", allow_dirty)
        version = rev.code_version
        if starts and starts[0].get("code_version") != version:
            message = (f"scan {spec.name} started at {starts[0].get('code_version')}, the code "
                       f"is at {version}")
            if not allow_dirty:
                raise ValueError(f"Not resuming: {message}. A scan runs one revision: check out "
                                 f"and build that one, or pass --allow-dirty")
            print(f"warning: {message}; rows record theirs in code_version", file=sys.stderr)
            rev.problems.append(message)
        missing = scan.missing_units()
        extra = {}
        if event == "start":
            extra["expected_runs"], extra["expected_exact"] = spec.expected_runs()
        scan.log(event, **rev.log_fields(), host=socket.gethostname(),
                 spec_hash=spec.hash(), units_missing=len(missing), **extra)
        registry = columns_mod.load()
        schema = arrow_schema(spec, registry)
        todo = missing if max_units is None else missing[:max_units]
        progress = Progress(spec, spec.units, units_done=spec.units - len(missing),
                            slots_left=sum(len(range(*spec.unit_range(u))) for u in missing),
                            started=time.monotonic(), enabled=show_progress)
        # The data directory's labels: tagged trajectories a drop test drops are reported.
        tagged = tagged_trajectories(scan.path.parent.parent) if spec.dull_reasons else {}
        try:
            for unit in todo:
                t0 = time.monotonic()
                slots = len(range(*spec.unit_range(unit)))

                result = run_unit(scan, unit, store, schema, threads,
                                  lambda done: progress.show(extra_runs=done), tagged)
                n = result.runs
                fields = {}
                if spec.dull_reasons:
                    fields["dull"] = sum(result.dull.values())
                    fields["dull_tests"] = result.dull
                if spec.dull_stops:
                    fields["dull_stopped"] = result.stopped
                if result.dropped_tagged:
                    fields["dropped_tagged"] = result.dropped_tagged
                if spec.skip_rules:
                    fields["rules_skipped"] = result.skipped
                if spec.stages:
                    fields["rules_entered"] = result.entered
                if result.islands_kept:
                    fields["islands_kept"] = result.islands_kept
                scan.log("unit", unit=unit, runs=n, **fields,
                         seconds=round(time.monotonic() - t0, 3))
                progress.units_done += 1
                progress.runs += n
                progress.session_slots += slots
                progress.slots_left -= slots
                progress.show()
        except KeyboardInterrupt:
            progress.finish()
            scan.log("interrupted")
            print(f"Scan {spec.name} interrupted; continue it with: ca_gold_pan scan resume "
                  f"{spec.name}", file=sys.stderr)
            raise
        progress.finish()
        complete = not scan.missing_units()
        if complete:
            scan.log("finished")
        if spec.dull_reasons:
            print_dropped(scan, tagged, sys.stderr)
        return complete


def print_dropped(scan: ScanDir, tagged: dict[str, str], out) -> None:
    """Runs dropped per test so far, and the tagged trajectories among them."""
    spec = scan.spec
    units = [e for e in scan.events() if e["event"] == "unit"]
    runs = sum(e["runs"] for e in units)
    dull = {t: sum(e.get("dull_tests", {}).get(t, 0) for e in units)
            for t in spec.dull_reasons}
    stopped = {t: sum(e.get("dull_stopped", {}).get(t, 0) for e in units)
               for t in spec.dull_stops}

    def share(t, k):
        text = f"{t} {k} ({k / runs:.1%})" if runs else f"{t} {k}"
        return text + (f", {stopped[t]} stopped early" if t in stopped else "")
    shares = ", ".join(share(t, k) for t, k in dull.items())
    where = "dull/" if spec.keep_dull else "not stored"
    print(f"Scan {spec.name}: {runs} runs, dropped {shares}; {where}", file=out)
    dropped = [d for e in units for d in e.get("dropped_tagged", [])]
    if dropped:
        print(f"Dropped tagged trajectories ({len(dropped)}):", file=out)
        for index, test in dropped:
            r = spec.run_at(index)
            key = f"{r.rule.code}|{r.recipe_id}|{r.width}x{r.height}|{r.seed}"
            print(f"  {spec.name}:{index} ({test}): {tagged.get(key, '')}", file=out)


def start(description: Path, store: RecipeStore, threads: int, dry_run: bool = False,
          unit_slots: int | None = None, max_units: int | None = None,
          show_progress: bool = True, warn: Callable[[str], None] = lambda m: None,
          root: Path | None = None, allow_dirty: bool = False) -> ScanDir:
    desc = read_description(description)
    scan = ScanDir(desc.name, root)
    if scan.exists() and not dry_run:
        raise ValueError(f"Scan {desc.name} exists ({scan.path}); continue it with "
                         f"`ca_gold_pan scan resume {desc.name}`, or rename the scan")
    kwargs = {"unit_slots": unit_slots} if unit_slots else {}
    spec = resolve(desc, store, warn=warn, **kwargs)
    if not dry_run:     # before writing the scan's directory
        revision_mod.require_clean(f"scan {desc.name}", allow_dirty)
    if dry_run:
        print_summary(spec, sys.stdout)
        estimate_time(spec, store, threads, sys.stdout)
        return scan
    scan.units_dir.mkdir(parents=True, exist_ok=True)
    (scan.path / "description.yaml").write_text(desc.source)
    scan.spec_path.write_text(json.dumps(spec.to_json(), indent=1) + "\n")
    scan._spec = spec
    execute(scan, store, threads, "start", max_units, show_progress, allow_dirty)
    return scan


def resume(name: str, store: RecipeStore, threads: int, max_units: int | None = None,
           show_progress: bool = True, root: Path | None = None,
           allow_dirty: bool = False) -> ScanDir:
    scan = ScanDir(name, root)
    if not scan.exists():
        raise KeyError(f"No scan {name} in {scan.path.parent}")
    if not scan.missing_units():
        print(f"Scan {name} is complete", file=sys.stderr)
        return scan
    execute(scan, store, threads, "resume", max_units, show_progress, allow_dirty)
    return scan


# ---- reports

def print_summary(spec: ScanSpec, out) -> None:
    runs, exact = spec.expected_runs()
    print(f"scan {spec.name}: {spec.description}".rstrip(": "), file=out)
    for b in spec.blocks:
        if b.kind == "list":
            shown = list(dict.fromkeys(b.origins))
            more = f", ... ({len(shown)} sources)" if len(shown) > 3 else ""
            print(f"  rules: {b.slots} given ({', '.join(shown[:3])}{more})", file=out)
        else:
            print(f"  rules: {b.family} {b.space}:{b.first}..{b.last} ({b.slots} slots)",
                  file=out)
    print(f"  flip_sym: {spec.flip_sym}", file=out)
    for r in spec.recipes:
        print(f"  recipe {r.name or ''} {r.id[:12]}, for state counts "
              f"{', '.join(map(str, r.state_counts)) or 'none'}", file=out)
    seeds = (island_text(spec.islands) if spec.islands else f"seeds: {len(spec.seeds)}")
    print(f"  sizes: {', '.join(f'{w}x{h}' for w, h in spec.sizes)}; {seeds}; steps "
          f"{spec.protocol.steps}, time bins {spec.protocol.time_bins}, "
          f"{len(spec.protocol.metrics)} metrics", file=out)
    for k, st in enumerate(spec.stages, start=2):
        when = ", ".join(n + (" (" + ", ".join(f"{p} {v:g}" for p, v in q.items()) + ")"
                              if q else "") for n, q in st.when)
        names = ", ".join(r.name or r.id[:12] for r in st.recipes)
        print(f"  stage {k}, entered by any of: {when}; recipes {names}; sizes "
              f"{', '.join(f'{w}x{h}' for w, h in st.sizes)}; "
              f"{island_text(st.islands) if st.islands else f'seeds {len(st.seeds)}'}; steps "
              f"{spec.stage_steps(k)}", file=out)
    print(f"  index slots: {spec.total_slots}"
          f"{f' ({spec.per_rule} per rule)' if spec.whole_rules else ''}; units: "
          f"{spec.units} of {spec.unit_slots} slots", file=out)
    upper = [w for w, on in ((" every rule entered every stage", spec.stages),
                             (" every island were kept", spec.island_stages())) if on]
    print(f"  runs: {'' if exact or upper else '~'}{runs}"
          f"{' at most: if' + ' and'.join(upper) if upper else ''}", file=out)
    if spec.drop_runs:
        def named(names, params):
            return ", ".join(n + (" (" + ", ".join(f"{k} {v:g}" for k, v in params[n].items())
                                  + ")" if params.get(n) else "") for n in names)
        print(f"  drop_runs: {named(spec.drop_runs, spec.drop_params)}; dropped runs "
              f"{'in dull/' if spec.keep_dull else 'counted, not stored'}"
              f"{'; judged first (lookahead)' if spec.lookahead else ''}", file=out)
        if spec.dull_stops:
            print(f"  dull_stops: {named(spec.dull_stops, spec.stop_params)}", file=out)
    if spec.similar:
        print(f"  similar: delta {spec.similar['delta']:g}; per rule, stage and size; at most "
              f"{spec.similar['keep']} similar runs per representative in dull/"
              f"{'' if spec.keep_dull else ' (keep_dull false: only counted)'}", file=out)


def island_text(islands) -> str:
    p = islands.params
    box = f", box {islands.box[0]}x{islands.box[1]}" if islands.box else ""
    counts = ", ".join(f"{c} at {n} states" for n, c in islands.counts)
    return (f"islands: budget {islands.budget}{box}, slots {counts}; pre-run T={p.steps} "
            f"t0={p.transient}, early stop at {p.early_step or 'never'}, ships with debris "
            f"{f'split at T, else at {p.debris_steps}' if p.debris_steps else 'not analysed'}; "
            f"profiles "
            f"{islands_mod.profiles_text(p)}")


def estimate_time(spec: ScanSpec, store: RecipeStore, threads: int, out) -> None:
    """Times a short batch from the start of the scan; prints the rate and an estimate."""
    want = 2 * (threads or os.cpu_count() or 1)
    runs, start = [], 0
    while len(runs) < want and start < spec.total_slots:
        stop = min(spec.total_slots, start + spec.unit_slots)
        runs += [r for _, r in spec.runs(start, stop, stage=1)]
        start = stop
    runs = runs[:want]
    if not runs:
        print("  no runs", file=out)
        return
    if spec.islands:
        estimate_islands(spec, store, threads, out)
        return
    t0 = time.monotonic()
    for _ in run_mod.run_batches(runs, spec.protocol, store, threads,
                                 drop_tests=spec.drop_tests(), lookahead=spec.lookahead,
                                 dull_stops=spec.stops()):
        pass
    rate = len(runs) / (time.monotonic() - t0)
    if spec.stages:     # later stages' runs depend on the outcomes: stage 1 only
        total = sum(1 for u in range(spec.units) for _ in spec.runs(*spec.unit_range(u),
                                                                    stage=1))
        exact, what = not spec.skip_rules, " of stage 1"
    else:
        (total, exact), what = spec.expected_runs(), ""
    seconds = round(total / rate)
    print(f"  timing batch: {len(runs)} runs, {rate:.0f} runs/s; estimated time{what} "
          f"{'' if exact else '~'}{datetime.timedelta(seconds=seconds)}", file=out)


def estimate_islands(spec: ScanSpec, store: RecipeStore, threads: int, out) -> None:
    """The estimate for an island stage 1: pre-runs of the first rules, then their kept
    islands' runs timed."""
    want = 2 * (threads or os.cpu_count() or 1)
    runs, start = [], 0
    while start < spec.total_slots:
        stop = min(spec.total_slots, start + spec.unit_slots)
        runs += [(i, r) for i, r in spec.runs(start, stop, stage=1)]
        start = stop
        if len({i // spec.per_rule for i, _ in runs}) >= want:
            break
    slots = sorted({i // spec.per_rule for i, _ in runs})[:want]
    runs = [(i, r) for i, r in runs if i // spec.per_rule in set(slots)]
    t0 = time.monotonic()
    kept = island_pre_runs(spec, 1, runs, threads, IslandOutcomes())
    pre = (time.monotonic() - t0) / len(slots)
    t0 = time.monotonic()
    if kept:
        for _ in run_mod.run_batches([r for _, r in kept], spec.protocol, store, threads,
                                     drop_tests=spec.drop_tests(), lookahead=spec.lookahead,
                                     dull_stops=spec.stops()):
            pass
    per_rule = pre + (time.monotonic() - t0) / len(slots)
    rules = spec.rule_slots
    print(f"  timing batch: pre-runs of {len(slots)} rules, {pre:.3f} s per rule, "
          f"{len(kept) / len(slots):.1f} kept runs per rule; estimated time of stage 1 "
          f"~{datetime.timedelta(seconds=round(per_rule * rules))}", file=out)


def status(scan: ScanDir) -> tuple[str, int, int]:
    """(status, units done, runs written)."""
    events = scan.events()
    done = len(scan.done_units() & set(range(scan.spec.units)))
    runs = sum(e["runs"] for e in events if e["event"] == "unit")
    if done == scan.spec.units:
        state = "finished"
    elif events and events[-1]["event"] == "interrupted":
        state = "interrupted"
    elif events and events[-1]["event"] in ("start", "resume", "unit"):
        state = "running or crashed"
    else:
        state = "incomplete"
    return state, done, runs


def list_scans(root: Path | None = None) -> list[ScanDir]:
    base = root or scans_dir()
    if not base.exists():
        return []
    return [ScanDir(p.name, base) for p in sorted(base.iterdir()) if (p / "spec.json").exists()]


def print_info(scan: ScanDir, out) -> None:
    print_summary(scan.spec, out)
    state, done, runs = status(scan)
    print(f"  status: {state}; units done {done}/{scan.spec.units}; runs written {runs}",
          file=out)
    print(f"  directory: {scan.path}", file=out)
    if scan.spec.dull_reasons:
        print_dropped(scan, tagged_trajectories(scan.path.parent.parent), out)
    missing = scan.missing_units()
    if missing and len(missing) < scan.spec.units:
        shown = ", ".join(map(str, missing[:20])) + (" ..." if len(missing) > 20 else "")
        print(f"  missing units: {shown}", file=out)
    print("  log:", file=out)
    for e in scan.events():
        if e["event"] == "unit":
            continue
        extra = {k: v for k, v in e.items() if k not in ("time", "event")}
        print(f"    {e['time']} {e['event']} {json.dumps(extra) if extra else ''}".rstrip(),
              file=out)
