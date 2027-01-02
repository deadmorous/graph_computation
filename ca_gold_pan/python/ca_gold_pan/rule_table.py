# SPDX-FileCopyrightText: 2026 Stepan Orlov
# SPDX-License-Identifier: GPL-3.0-or-later
"""The per-rule table of a scan (vibe 000013, milestone 3b; vibe 000011, milestone 4): one
file per unit, `rules/u<unit>.parquet`, with a row per rule slot whose index slots meet the
unit. A row says what happened to the rule's runs in that unit, and optionally carries the
rule's features (`ca::analysis`, ca_gold_pan/doc/rule-features.md).

A rule's slots may span two units (unit_slots needn't be a multiple of the runs per rule), so
a rule can have a row in two files, each with the counts of its own unit; the catalog view
`rules` sums them (one row per scan and rule slot).

Columns:

- `scan`, `unit`, `rule_slot` (the rule's position in the scan: its run indices are
  rule_slot * runs per rule + 0 .. runs per rule - 1), and the rule's identity as in run rows
  (`rule`, `rule_canonical`, `rule_flipped`, `rule_family`, `rule_index`, `rule_origin`).
- `runs`: runs of the rule made in the unit (index slots whose recipe applies to the rule's
  state count); `runs_kept`: of them, runs no drop test dropped; `runs_dull`: runs dropped;
  `runs_stopped`: dropped runs a dull stop ended early (NULL when unknown, see below).
- Per drop test t of the scan: `dull_<t>`, runs t dropped; per dull stop t: `stopped_<t>`,
  runs it ended. NULL when unknown: a scan that keeps no dull runs (`keep_dull: false`) and
  whose table was filled afterwards from its files (`scan rules`).
- `skipped_by`: the stage-0 skip test (description key `skip_rules`) that skipped the rule,
  which then made no runs; NULL if it ran.
- `analysis`: which features the row carries: `full`, `cheap` (no tilings, no stability:
  their columns are empty), or NULL (none); `code_version` of the code that wrote the row.
- The features, under their own names (`rule_nochange`, `mf_memory_max`, ...); NaN is stored
  as NULL, as in run rows.
"""

from __future__ import annotations

import math
from collections import Counter

import pyarrow as pa

import _ca_gold_pan as core

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import init_islands as islands_mod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ca_gold_pan.scan_spec import ScanSpec

ANALYSIS_MODES = ("full", "cheap", "none")

# Stage-0 skip tests over a rule's features (description key `skip_rules`): name ->
# (parameter defaults, definition, predicate of the feature columns and parameters). A rule
# is skipped by the first test in order that holds.
SKIP_TESTS = {
    "chaotic": (
        {"memory": 0.1, "activity": 0.7},
        "the mean field is noise from every non-vertex start: mf_memory_max < memory and "
        "mf_activity_min > activity (raw activity, capped by 1 - 1/N, so the test hardly "
        "acts below four states; calibrated on corpus1: vibe 000013, milestone 2)",
        lambda f, q: f["mf_memory_max"] < q["memory"] and f["mf_activity_min"] > q["activity"]),
}


def check_skip_test(name: str, params: dict) -> None:
    """Raises ValueError unless the test is known and its parameters are its own."""
    if name not in SKIP_TESTS:
        raise ValueError(f"unknown skip test {name}; known: {', '.join(SKIP_TESTS)}")
    unknown = sorted(set(params) - set(SKIP_TESTS[name][0]))
    if unknown:
        raise ValueError(f"skip test {name} has no parameters {', '.join(unknown)}; its "
                         f"parameters: {', '.join(SKIP_TESTS[name][0])}")


def skip_reasons(codes: list[str], tests: list, threads: int = 0) -> list[str | None]:
    """Per rule code, the first skip test that holds, or None. `tests`: names or (name,
    {parameter: value}). Uses the cheap features (the mean field only)."""
    if not codes or not tests:
        return [None] * len(codes)
    columns = core.rule_features(list(codes), threads=threads, tile_budget=0,
                                 stability=False)
    named = [(t, {}) if isinstance(t, str) else t for t in tests]
    result = []
    for i in range(len(codes)):
        f = {k: columns[k][i] for k in ("mf_memory_max", "mf_activity_min")}
        result.append(next((name for name, given in named
                            if SKIP_TESTS[name][2](f, {**SKIP_TESTS[name][0], **given})),
                           None))
    return result
# Rule identity columns, as in run rows.
RULE_COLUMNS = ("rule", "rule_canonical", "rule_flipped", "rule_family", "rule_index",
                "rule_origin")


def _null_nan(values: list) -> list:
    """NaN as None, also inside lists."""
    def fix(x):
        if isinstance(x, float) and math.isnan(x):
            return None
        if isinstance(x, list):
            return [fix(y) for y in x]
        return x
    return [fix(v) for v in values]


def features(codes: list[str], mode: str, threads: int = 0) -> dict[str, pa.Array]:
    """The feature columns of rules (mode full or cheap), as Arrow arrays."""
    kwargs = {} if mode == "full" else {"tile_budget": 0, "stability": False}
    columns = core.rule_features(list(codes), threads=threads, **kwargs)
    result = {}
    for name, values in columns.items():
        values = _null_nan(values)
        sample = next((v for v in values if v is not None), None)
        if isinstance(sample, list):
            typ = pa.list_(pa.float64())
        elif isinstance(sample, str):
            typ = pa.string()
        elif isinstance(sample, int) and not isinstance(sample, bool):
            typ = pa.int64()
        else:
            typ = pa.float64()
        result[name] = pa.array(values, type=typ)
    return result


def unit_table(spec: ScanSpec, unit: int, outcomes: dict[int, tuple[str | None, bool]],
               per_test_known: bool = True, analysis: str = "none",
               threads: int = 0, reached: dict[int, int] | None = None,
               islands=None, missing: tuple = ("", False)) -> pa.Table:
    """The per-rule rows of a unit. `outcomes`: run index -> (the drop test that dropped the
    run or None if kept, whether a dull stop ended it), for the unit's runs; runs of the unit
    missing from it count as dull with the test unknown (then per_test_known must be false).
    With run stages, `reached`: rule slot -> the last run stage the rule entered (absent:
    skipped by stage 0); only runs of stages a rule entered count. With island stages,
    `islands` (scan.IslandOutcomes): runs of dropped islands are not made, and the islands
    per pre-run outcome go into columns stage<k>_island_<outcome> and stage<k>_island_kept
    (null for rules that did not enter stage k). `missing`: the outcome of a made run in
    neither file (default: dull, the test unknown; similar runs beyond the cap of dull/ are
    such runs).
    """
    start, stop = spec.unit_range(unit)
    runs = spec.runs(start, stop)
    r0, r1 = start // spec.per_rule, (stop - 1) // spec.per_rule + 1
    rules = spec.rules(r0, r1)
    stage_count = len(spec.stage_slots)
    if spec.stages and reached is None:
        raise ValueError("A scan with run stages needs the stages each rule reached")
    made, kept, dull, stopped = Counter(), Counter(), Counter(), Counter()
    stage_made = [Counter() for _ in range(stage_count + 1)]
    stage_kept = [Counter() for _ in range(stage_count + 1)]
    by_test = {t: Counter() for t in spec.dull_reasons}
    stops = {t: Counter() for t in spec.dull_stops}
    not_made = islands.not_made if islands is not None else set()
    if spec.island_stages() and islands is None:
        raise ValueError("A scan with island stages needs the pre-runs of the islands")
    for index, _ in runs:
        if index in not_made:
            continue        # an island the pre-run dropped
        slot = index // spec.per_rule
        stage = spec.locate(index).stage if spec.stages else 1
        if spec.stages and stage > reached.get(slot, 0):
            continue        # a stage the rule did not enter
        made[slot] += 1
        stage_made[stage][slot] += 1
        reason, was_stopped = outcomes.get(index, missing)
        if reason is None:
            kept[slot] += 1
            stage_kept[stage][slot] += 1
            continue
        dull[slot] += 1
        if reason:
            by_test[reason][slot] += 1
        if was_stopped:
            stopped[slot] += 1
            if reason in stops:
                stops[reason][slot] += 1
    registry = columns_mod.load()

    def typ(name: str) -> pa.DataType:
        from ca_gold_pan.scan import ARROW_TYPES
        return ARROW_TYPES[registry.by_name[name].type]

    slots = [s for s, _ in rules]
    values = {
        "scan": pa.array([spec.name] * len(rules), pa.string()),
        "unit": pa.array([unit] * len(rules), pa.int64()),
        "rule_slot": pa.array(slots, pa.int64()),
        "rule": pa.array([r.code for _, r in rules], typ("rule")),
        "rule_canonical": pa.array([r.canonical for _, r in rules], typ("rule_canonical")),
        "rule_flipped": pa.array([r.flipped for _, r in rules], typ("rule_flipped")),
        "rule_family": pa.array([r.family for _, r in rules], typ("rule_family")),
        "rule_index": pa.array([r.index for _, r in rules], typ("rule_index")),
        "rule_origin": pa.array([r.origin for _, r in rules], typ("rule_origin")),
        "runs": pa.array([made[s] for s in slots], pa.int64()),
        "runs_kept": pa.array([kept[s] for s in slots], pa.int64()),
        "runs_dull": pa.array([dull[s] for s in slots], pa.int64()),
        "runs_stopped": pa.array([stopped[s] if per_test_known else None for s in slots],
                                 pa.int64()),
    }
    for t, counts in by_test.items():
        values[f"dull_{t}"] = pa.array([counts[s] if per_test_known else None for s in slots],
                                       pa.int64())
    for t, counts in stops.items():
        values[f"stopped_{t}"] = pa.array([counts[s] if per_test_known else None
                                           for s in slots], pa.int64())
    if spec.stages:
        values["stage_reached"] = pa.array([reached.get(s, 0) for s in slots], pa.int64())
        for k in range(1, stage_count + 1):
            values[f"stage{k}_runs"] = pa.array([stage_made[k][s] for s in slots], pa.int64())
            values[f"stage{k}_kept"] = pa.array([stage_kept[k][s] for s in slots], pa.int64())
    for k in spec.island_stages():
        for name in (*islands_mod.OUTCOMES, "kept"):
            values[f"stage{k}_island_{name}"] = pa.array(
                [islands.counts[(s, k)][name] if (s, k) in islands.counts else None
                 for s in slots], pa.int64())
        values[f"stage{k}_island_ships"] = pa.array(
            [islands.ships.get((s, k)) for s in slots], pa.list_(pa.string()))
    values["skipped_by"] = pa.array(
        spec.skip_reasons([r.code for _, r in rules]) if spec.skip_rules else [None] * len(rules),
        pa.string())
    values["analysis"] = pa.array([None if analysis == "none" else analysis] * len(rules),
                                  pa.string())
    values["code_version"] = pa.array([core.code_version()] * len(rules), pa.string())
    if analysis != "none" and rules:
        values.update(features([r.code for _, r in rules], analysis, threads))
    return pa.table(values)
