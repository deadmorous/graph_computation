"""Tests of scans: descriptions, the template, run indices, units, resume, replay by run id."""

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.parquet as pq
import pytest

import _ca_gold_pan as core

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import gc_export
from ca_gold_pan import run as run_mod
from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.cli import main
from ca_gold_pan.labels import Labels
from ca_gold_pan.scan_spec import DescriptionError, Gap
from ca_gold_pan.store import PRESETS_DIR, RecipeStore

REPO = Path(__file__).resolve().parents[3]
SCANS = REPO / "ca_gold_pan" / "scans"

SMALL = """\
name: small
rules:
  - code: 2n:00-100000
  - enum: 2n:40..47
  - uniform: 3n:0..2
  - code: 3n:0-21--01200120012
flip_sym: {flip_sym}
inits: [pixel-1, fill-uniform, {outer2}]
sizes: [24, 20x16]
seeds: 1..2
protocol:
  steps: 30
  time_bins: 3
  metrics: all
"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def outer2_recipe(tmp_path: Path) -> Path:
    """A recipe with background state 2: applies to N >= 3 only."""
    path = tmp_path / "outer2.gc"
    path.write_text((PRESETS_DIR / "pixel-0-on-1.gc").read_text()
                    .replace("outer_state: 1", "outer_state: 2"))
    return path


def small_description(tmp_path: Path, flip_sym: str = "canonical", name: str = "small") -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(SMALL.format(flip_sym=flip_sym, outer2=outer2_recipe(tmp_path).name)
                    .replace("name: small", f"name: {name}"))
    return path


def unit_rows(scan: scan_mod.ScanDir) -> list[dict]:
    rows = []
    for unit in range(scan.spec.units):
        rows += pq.read_table(scan.unit_path(unit)).to_pylist()
    return rows


def without(rows: list[dict], *keys: str) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in keys} for r in rows]


# ---- the description and its documentation

def test_template_is_generated():
    assert (SCANS / "TEMPLATE.yaml").read_text() == scan_spec.template(), (
        "ca_gold_pan/scans/TEMPLATE.yaml is stale: regenerate it with "
        "`ca_gold_pan scan template > ca_gold_pan/scans/TEMPLATE.yaml`")


@pytest.mark.parametrize("name", ["TEMPLATE", "example-rules", "2n-exhaustive", "3n-uniform",
                                  "example-stage0"])
def test_descriptions_resolve(data_dir, name):
    desc = scan_spec.read_description(SCANS / f"{name}.yaml")
    spec = scan_spec.resolve(desc, RecipeStore())
    runs, exact = spec.expected_runs()
    assert runs > 0 and (exact or spec.skip_rules)     # with skips: an upper bound
    assert spec.total_slots < scan_spec.MAX_SLOTS


def test_template_documents_every_key():
    text = scan_spec.template()
    keys = [f.key for f in scan_spec.DESCRIPTION] + [f.key for f in scan_spec.PROTOCOL] + [
        f.key for f in scan_spec.RULE_SOURCES]
    for key in keys:
        assert f"# {key}: " in text, key


@pytest.mark.parametrize("edit, message", [
    (lambda t: t.replace("name: small\n", ""), r"missing name; expected keys: name \(string\)"),
    (lambda t: t + "extra: 1\n", "unknown extra"),
    (lambda t: t.replace("name: small", "name: Small"), "is not a scan name"),
    (lambda t: t.replace("flip_sym: canonical", "flip_sym: both"),
     "flip_sym: expected one of cover, canonical, off"),
    (lambda t: t.replace("- code: 2n:00-100000", "- rule: 2n:00-100000"),
     r"rules\[0\]: unknown rule source 'rule'; expected one of code, file, dir, enum, uniform"),
    (lambda t: t.replace("- code: 2n:00-100000", "- {code: 2n:00-100000, enum: 2n}"),
     "exactly one key"),
    (lambda t: t.replace("uniform: 3n:0..2", "uniform: 3n"), "give an index range"),
    (lambda t: t.replace("enum: 2n:40..47", "enum: 2n:0..20000"), "has 19683 rules"),
    (lambda t: t.replace("steps: 30", "steps: 0"), r"protocol.steps: expected an integer"),
    (lambda t: t.replace("  metrics: all\n", ""), "protocol: missing metrics"),
    (lambda t: t.replace("metrics: all", "metrics: [activity, nope]"), "unknown metrics nope"),
    (lambda t: t.replace("seeds: 1..2", "seeds: 1,1"), "seeds repeat"),
    (lambda t: t.replace("sizes: [24, 20x16]", "sizes: [24, 20y16]"), r"sizes\[1\]"),
    (lambda t: t.replace("name: small", "name: [small"), "Not valid YAML"),
    (lambda t: t + "drop_runs: [boring]\n", r"drop_runs\[0\]: unknown test boring; known: vanished"),
    (lambda t: t + "drop_runs: [{chaotic: {memry: 0.2}}]\n", "unknown parameter 'memry'"),
    (lambda t: t + "drop_runs: [{chaotic: {memory: high}}]\n", "parameters to numbers"),
    (lambda t: t + "drop_runs: [{vanished: {period: 1.5}}]\n", "whole number"),
    (lambda t: t + "drop_runs: [{vanished: {}, chaotic: {}}]\n", "expected a name or"),
    (lambda t: t + "dull_stops: [vanished]\n", "dull_stops: needs drop_runs"),
    (lambda t: t + "drop_runs: [vanished]\ndull_stops: [chaotic]\n",
     "needs the drop test 'chaotic'"),
    (lambda t: t + "drop_runs: [vanished, chaotic]\ndull_stops: [boring]\n", "unknown stop boring"),
    (lambda t: t + "drop_runs: [vanished, chaotic]\ndull_stops: [chaotic]\n",
     "at_bin 4 is not a time bin"),
    (lambda t: t + "drop_runs: [vanished, chaotic]\n"
     "dull_stops: [{chaotic: {at_bin: 2, bins: 2, corr: 0.3}}]\n", "looser than the drop test"),
    (lambda t: t + "drop_runs: [chaotic, chaotic]\n", "tests repeat"),
    (lambda t: t.replace("metrics: all", "metrics: [activity, global_cycle]")
     + "drop_runs: [vanished]\n", "test vanished needs metrics state_entropy"),
    (lambda t: t + "keep_dull: false\n", "keep_dull: needs drop_runs"),
    (lambda t: t + "lookahead: false\n", "lookahead: needs drop_runs"),
    (lambda t: t + "drop_runs: [vanished]\nlookahead: on\n",
     "lookahead: expected true or false"),
    (lambda t: t + "drop_runs: [vanished]\nkeep_dull: 0\n", "keep_dull: expected true or false"),
])
def test_description_errors(tmp_path, edit, message):
    text = edit(small_description(tmp_path).read_text())
    with pytest.raises(DescriptionError, match=message):
        scan_spec.parse_description(text, tmp_path)


def test_rule_file_paths_are_relative_to_the_description(tmp_path):
    text = small_description(tmp_path).read_text().replace(
        "- code: 2n:00-100000",
        f"- dir: {Path('..') / 'rules'}\n  - file: ../rules/a.rul")
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "a.rul").write_text((REPO / "examples/cell_aut/rules/2-state/"
                                               "life.rul").read_text())
    sub = tmp_path / "sub"
    sub.mkdir()
    desc = scan_spec.parse_description(text, sub)
    assert desc.rules[0][2] == ["../rules/a.rul"] and desc.rules[1][2] == ["../rules/a.rul"]


def test_slot_limit(data_dir, tmp_path):
    text = small_description(tmp_path).read_text().replace(
        "uniform: 3n:0..2", f"uniform: 3n:0..{2**62}")
    desc = scan_spec.parse_description(text, tmp_path)
    with pytest.raises(ValueError, match="at most 2"):
        scan_spec.resolve(desc, RecipeStore())


# ---- run indices

@pytest.mark.parametrize("flip_sym", ["cover", "canonical", "off"])
def test_index_order_equals_run_expansion(data_dir, tmp_path, flip_sym):
    """The runs of a spec, in index order, are the runs `run` would make, in its order."""
    store = RecipeStore()
    spec = scan_spec.resolve(
        scan_spec.read_description(small_description(tmp_path, flip_sym)), store)
    got = [(i, r) for i, r in spec.runs(0, spec.total_slots)]
    assert [i for i, _ in got] == sorted(i for i, _ in got)

    canonical = flip_sym != "off"
    rules = run_mod.rules_from(["2n:00-100000"], [], [])
    rules += run_mod.family_rules_from("sum9-enum/v1", "2n:40..47", canonical)
    rules += run_mod.family_rules_from("sum9-uniform/v1", "3n:0..2", canonical)
    rules += run_mod.rules_from(["3n:0-21--01200120012"], [], [])
    recipes = ["pixel-1", "fill-uniform", str(tmp_path / "outer2.gc")]
    if flip_sym == "cover":
        recipes = run_mod.close_under_flip(recipes, store, lambda m: None)
    expected = run_mod.expand(rules, recipes, [(24, 24), (20, 16)], [1, 2], store,
                              lambda m: None)
    assert [r for _, r in got] == expected

    # Every index: run_at gives the run, or a gap with the reason.
    runs = dict(got)
    for index in range(spec.total_slots):
        if index in runs:
            assert spec.run_at(index) == runs[index]
        else:
            with pytest.raises(Gap, match="non-canonical|doesn't apply"):
                spec.run_at(index)
    with pytest.raises(Gap, match="out of range"):
        spec.run_at(spec.total_slots)


def test_spec_json_round_trip(data_dir, tmp_path):
    spec = scan_spec.resolve(
        scan_spec.read_description(small_description(tmp_path, "cover")), RecipeStore())
    again = scan_spec.ScanSpec.from_json(json.loads(json.dumps(spec.to_json())))
    assert again.to_json() == spec.to_json() and again.hash() == spec.hash()
    assert again.runs(0, again.total_slots) == spec.runs(0, spec.total_slots)


# ---- running

def test_scan_rows_are_run_records(data_dir, tmp_path):
    store = RecipeStore()
    scan = scan_mod.start(small_description(tmp_path), store, threads=2, unit_slots=40,
                          show_progress=False)
    rows = unit_rows(scan)
    runs = scan.spec.runs(0, scan.spec.total_slots)
    assert [r["run_index"] for r in rows] == [i for i, _ in runs]
    assert all(r["scan"] == "small" for r in rows)
    records = run_mod.run_all([r for _, r in runs], scan.spec.protocol, store, threads=1)
    assert without(rows, "scan", "run_index") == records
    # Units are written whole, with zero-row files for units without runs.
    assert scan.missing_units() == []
    events = [e["event"] for e in scan.events()]
    assert events[0] == "start" and events[-1] == "finished"
    # DuckDB reads the scan.
    (count,), = duckdb.sql(f"select count(*) from read_parquet('{scan.units_dir}/*.parquet')"
                           ).fetchall()
    assert count == len(rows)


def dropping_description(tmp_path: Path, keep_dull: bool = True,
                         lookahead: bool = True) -> Path:
    path = small_description(tmp_path, name="dropping")
    path.write_text(path.read_text() + "drop_runs: [vanished, chaotic]\n"
                    + ("" if keep_dull else "keep_dull: false\n")
                    + ("" if lookahead else "lookahead: false\n"))
    return path


def nulled_unread(row: dict, drop_runs) -> dict:
    """The row as in dull/: null in the columns of metrics no drop test reads."""
    judged = scan_mod.judged_metrics(drop_runs)
    registry = columns_mod.load()
    def unread(name):
        column = registry.by_name.get(name)
        return column is not None and column.metric is not None and column.metric not in judged
    return {k: None if unread(k) else v for k, v in row.items()}


def dull_rows(scan: scan_mod.ScanDir) -> list[dict]:
    rows = []
    for unit in range(scan.spec.units):
        rows += pq.read_table(scan.dull_path(unit)).to_pylist()
    return rows


def test_spec_without_drop_runs_keeps_its_hash(data_dir, tmp_path):
    store = RecipeStore()
    plain = scan_spec.resolve(scan_spec.read_description(small_description(tmp_path)), store)
    assert "drop_runs" not in plain.to_json() and "keep_dull" not in plain.to_json()
    dropping = scan_spec.resolve(scan_spec.read_description(dropping_description(tmp_path)),
                                 store)
    data = dropping.to_json()
    assert data["drop_runs"] == ["vanished", "chaotic"] and data["keep_dull"] is True
    assert "lookahead" not in data and dropping.lookahead
    again = scan_spec.ScanSpec.from_json(json.loads(json.dumps(data)))
    assert again.drop_runs == ("vanished", "chaotic") and again.hash() == dropping.hash()
    eager = scan_spec.resolve(scan_spec.read_description(
        dropping_description(tmp_path, lookahead=False)), store)
    assert eager.to_json()["lookahead"] is False
    assert not scan_spec.ScanSpec.from_json(eager.to_json()).lookahead


def test_drop_runs_split_rows(data_dir, tmp_path, capsys):
    """Kept and dull rows together are the rows of the same scan without drop tests; the
    dull ones carry the test that dropped them, the first in order that calls them dull."""
    store = RecipeStore()
    plain = scan_mod.start(small_description(tmp_path), store, threads=2, unit_slots=40,
                           show_progress=False, root=tmp_path / "a")
    # A mark on a run that will be dropped (the first run vanished: a cycle, blank).
    rows = unit_rows(plain)
    vanished = next(r for r in rows if r["cycle_start"] >= 0 and r["cycle_period"] <= 2
                    and r["dominant_state_frac_final"] == 1)
    target = plain.spec.run_at(vanished["run_index"]).trajectory.key
    Labels(data_dir / "labels").set_marks(target, {"overall": "seen"})
    root = data_dir / "scans"
    scan = scan_mod.start(dropping_description(tmp_path), store, threads=2, unit_slots=40,
                          show_progress=False, root=root)
    kept, dull = unit_rows(scan), dull_rows(scan)
    assert kept and dull
    assert {r["dull_reason"] for r in dull} <= {"vanished", "chaotic"}
    # Dull rows lack the metrics no drop test reads.
    dull_indices = {r["run_index"] for r in dull}
    expected = [nulled_unread(r, scan.spec.drop_runs) if r["run_index"] in dull_indices else r
                for r in rows]
    assert any(e != r for e, r in zip(expected, rows))
    assert all(r["dull_step"] is None for r in dull)
    both = sorted(kept + without(dull, "dull_reason", "dull_step"), key=lambda r: r["run_index"])
    assert without(both, "scan") == without(expected, "scan")

    for r in dull:
        first = next(t for t in scan.spec.drop_runs if core_dull(t, r))
        assert r["dull_reason"] == first
    for r in kept:
        assert not any(core_dull(t, r) for t in scan.spec.drop_runs)

    units = [e for e in scan.events() if e["event"] == "unit"]
    assert sum(e["dull"] for e in units) == len(dull)
    assert sum(e["dull_tests"]["vanished"] for e in units) == sum(
        r["dull_reason"] == "vanished" for r in dull)
    # Every run of the marked trajectory (a rule may come twice in the description).
    same = [r["run_index"] for r in rows
            if plain.spec.run_at(r["run_index"]).trajectory.key == target]
    assert [d for e in units for d in e.get("dropped_tagged", [])] == [
        [i, "vanished"] for i in same]
    err = capsys.readouterr().err
    assert f"dropping:{vanished['run_index']} (vanished): overall:seen" in err

    # The views.
    con = Catalog().connect()
    (n_runs,), = con.sql("SELECT count(*) FROM runs WHERE scan = 'dropping'").fetchall()
    (n_dull,), = con.sql("SELECT count(*) FROM runs_dull").fetchall()
    (n_all,), = con.sql("SELECT count(*) FROM runs_all").fetchall()
    assert (n_runs, n_dull, n_all) == (len(kept), len(dull), len(rows))
    (runs, runs_dull), = con.sql("SELECT runs, runs_dull FROM scans WHERE name = 'dropping'"
                                 ).fetchall()
    assert (runs, runs_dull) == (len(rows), len(dull))


def test_lookahead_changes_no_file(data_dir, tmp_path):
    store = RecipeStore()
    judged = scan_mod.start(dropping_description(tmp_path), store, threads=2, unit_slots=40,
                            show_progress=False, root=tmp_path / "a")
    other = tmp_path / "b"
    other.mkdir()
    eager = scan_mod.start(dropping_description(other, lookahead=False), store, threads=2,
                           unit_slots=40, show_progress=False, root=tmp_path / "c")
    assert judged.spec.lookahead and not eager.spec.lookahead
    assert unit_rows(judged) == unit_rows(eager)
    assert dull_rows(judged) == dull_rows(eager)


def test_test_parameters_and_stops_in_the_spec(data_dir, tmp_path):
    store = RecipeStore()
    path = small_description(tmp_path, name="params")
    path.write_text(path.read_text() + "drop_runs: [vanished, {chaotic: {memory: 0.2}}]\n"
                    "dull_stops: [vanished, {chaotic: {at_bin: 2, bins: 2}}]\n")
    spec = scan_spec.resolve(scan_spec.read_description(path), store)
    data = spec.to_json()
    assert data["drop_runs"] == ["vanished", {"chaotic": {"memory": 0.2}}]
    assert data["dull_stops"] == ["vanished", {"chaotic": {"at_bin": 2, "bins": 2}}]
    assert spec.drop_tests() == ["vanished", ("chaotic", {"memory": 0.2})]
    assert spec.stops() == ["vanished", ("chaotic", {"at_bin": 2, "bins": 2})]
    again = scan_spec.ScanSpec.from_json(json.loads(json.dumps(data)))
    assert again.hash() == spec.hash() and again.stops() == spec.stops()
    assert again.drop_params == {"chaotic": {"memory": 0.2}}


def stopping_description(tmp_path: Path, lookahead: bool = True) -> Path:
    """200 steps in 8 bins: long enough for the frame replay to find cycles."""
    path = small_description(tmp_path, name="stopping")
    path.write_text(path.read_text().replace("steps: 30", "steps: 200")
                    .replace("time_bins: 3", "time_bins: 8")
                    + "drop_runs: [vanished, chaotic]\n"
                    "dull_stops: [vanished, {chaotic: {at_bin: 3, bins: 3, corr: 0.2, "
                    "memory: 0.1}}]\n" + ("" if lookahead else "lookahead: false\n"))
    return path


def test_dull_stops(data_dir, tmp_path):
    store = RecipeStore()
    scan = scan_mod.start(stopping_description(tmp_path), store, threads=2, unit_slots=60,
                          show_progress=False)
    dull = dull_rows(scan)
    stopped = [r for r in dull if r["dull_step"] is not None]
    assert {r["dull_reason"] for r in stopped} == {"vanished", "chaotic"}
    registry = columns_mod.load()
    metric_columns = [c.name for c in registry.columns
                      if c.metric is not None and c.name in dull[0]]
    for r in stopped:
        assert all(r[c] is None for c in metric_columns), r["run_index"]
        assert r["init_hash"] is not None
    # The chaotic stop at the end of bin 3 of 8 (step 100).
    assert {r["dull_step"] for r in stopped if r["dull_reason"] == "chaotic"} == {100}
    assert all(r["dull_step"] < 200 for r in stopped)
    units = [e for e in scan.events() if e["event"] == "unit"]
    stops = {t: sum(e["dull_stopped"][t] for e in units) for t in ("vanished", "chaotic")}
    assert stops == {t: sum(r["dull_reason"] == t for r in stopped) for t in stops}

    # The same files without lookahead.
    other = tmp_path / "b"
    other.mkdir()
    eager = scan_mod.start(stopping_description(other, lookahead=False), store, threads=2,
                           unit_slots=60, show_progress=False, root=tmp_path / "c")
    assert unit_rows(eager) == unit_rows(scan)
    assert dull_rows(eager) == dull

    # The views read dull_step.
    con = Catalog().connect()
    (n,), = con.sql("SELECT count(*) FROM runs_dull WHERE dull_step IS NOT NULL").fetchall()
    assert n == len(stopped)


def test_drop_runs_without_keeping_them(data_dir, tmp_path):
    store = RecipeStore()
    scan = scan_mod.start(dropping_description(tmp_path, keep_dull=False), store, threads=2,
                          unit_slots=40, show_progress=False)
    assert not scan.dull_dir.exists()
    units = [e for e in scan.events() if e["event"] == "unit"]
    assert len(unit_rows(scan)) + sum(e["dull"] for e in units) == sum(e["runs"] for e in units)
    assert sum(e["dull"] for e in units) > 0
    # Catalog views work without dull files.
    (n,), = Catalog().connect().sql("SELECT count(*) FROM runs_dull").fetchall()
    assert n == 0


def test_rule_table(data_dir, tmp_path):
    """The per-rule table counts each rule's runs; a rule spanning two units is summed in
    the view; `scan rules` rewrites the same counts from the files and adds features."""
    store = RecipeStore()
    path = dropping_description(tmp_path)
    path.write_text(path.read_text() + "dull_stops: [vanished]\n")
    scan = scan_mod.start(path, store, threads=2, unit_slots=40, show_progress=False)
    spec = scan.spec
    assert spec.unit_slots % spec.per_rule != 0     # some rules span two units
    kept, dull = unit_rows(scan), dull_rows(scan)
    con = Catalog().connect()

    def view():
        return {r["rule_slot"]: r for r in con.sql(
            "SELECT * FROM rules WHERE scan = 'dropping'").to_arrow_table().to_pylist()}

    rules = view()
    assert sorted(rules) == [slot for slot, _ in spec.rules(0, spec.rule_slots)]
    for slot, r in rules.items():
        mine_kept = [x for x in kept if x["run_index"] // spec.per_rule == slot]
        mine_dull = [x for x in dull if x["run_index"] // spec.per_rule == slot]
        assert r["rule"] == (mine_kept or mine_dull)[0]["rule"]
        assert r["runs"] == len(mine_kept) + len(mine_dull)
        assert (r["runs_kept"], r["runs_dull"]) == (len(mine_kept), len(mine_dull))
        for t in spec.drop_runs:
            assert r[f"dull_{t}"] == sum(x["dull_reason"] == t for x in mine_dull)
        assert r["runs_stopped"] == r["stopped_vanished"] == sum(
            x["dull_step"] is not None for x in mine_dull)
        assert r["analysis"] is None and "mf_memory_max" not in r
        assert r["state_count"] == int(r["rule"][0])
    assert sum(r["runs_stopped"] for r in rules.values()) > 0
    (files,), = con.sql("SELECT count(DISTINCT unit) FROM read_parquet("
                        f"'{scan.rules_dir}/*.parquet')").fetchall()
    assert files == spec.units

    assert scan_mod.fill_rules(scan, analysis="cheap", allow_dirty=True,
                               show_progress=False) == spec.units
    con = Catalog().connect()
    filled = view()
    counts = [c for c in rules[next(iter(rules))] if c.startswith(("runs", "dull_", "stopped_"))]
    for slot, r in filled.items():
        assert {c: r[c] for c in counts} == {c: rules[slot][c] for c in counts}
        assert r["analysis"] == "cheap"
        f = core.rule_features([r["rule"]], tile_budget=0, stability=False)
        assert r["mf_memory_max"] == pytest.approx(f["mf_memory_max"][0])
        assert r["tiles_still_share"] is None and r["tiles"] == 0
    assert scan.events()[-1]["event"] == "rules"
    assert "code_version" not in scan.events()[-1]


def test_rule_table_without_dull_runs(data_dir, tmp_path):
    store = RecipeStore()
    scan = scan_mod.start(dropping_description(tmp_path, keep_dull=False), store, threads=2,
                          unit_slots=40, show_progress=False)
    con = Catalog().connect()
    (made, kept, dull, known), = con.sql(
        "SELECT sum(runs), sum(runs_kept), sum(runs_dull), count(dull_vanished) FROM rules"
        ).fetchall()
    assert (made, kept) == (sum(e["runs"] for e in scan.events() if e["event"] == "unit"),
                            len(unit_rows(scan)))
    assert dull == made - kept and known > 0
    # Filled from the files: the dropped runs are not there, so per test unknown.
    scan_mod.fill_rules(scan, analysis="none", allow_dirty=True, show_progress=False)
    (made2, dull2, known2), = Catalog().connect().sql(
        "SELECT sum(runs), sum(runs_dull), count(dull_vanished) FROM rules").fetchall()
    assert (made2, dull2, known2) == (made, dull, 0)


def test_stage0_skip_rules(data_dir, tmp_path):
    """Stage 0: features in the per-rule table; skipped rules make no runs, their slots are
    gaps naming the test; the other rules' runs equal those of the scan without stage 0."""
    store = RecipeStore()
    plain = scan_mod.start(small_description(tmp_path), store, threads=2, unit_slots=40,
                           show_progress=False, root=tmp_path / "a")
    path = small_description(tmp_path, name="staged")
    path.write_text(path.read_text() + "analysis: cheap\n"
                    "skip_rules: [{chaotic: {memory: 0.1, activity: 0.46}}]\n")
    scan = scan_mod.start(path, store, threads=2, unit_slots=40, show_progress=False)
    spec = scan.spec
    assert spec.analysis == "cheap" and spec.skip_rules == ("chaotic",)
    assert spec.to_json()["skip_rules"] == [{"chaotic": {"memory": 0.1, "activity": 0.46}}]
    assert scan_spec.ScanSpec.from_json(spec.to_json()).hash() == spec.hash()

    rules = {r["rule_slot"]: r for r in Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'staged'").to_arrow_table().to_pylist()}
    skipped = {slot for slot, r in rules.items() if r["skipped_by"] is not None}
    # Two 3n rules are skipped (the mean field: memory < 0.1 and activity > 0.46 at every
    # non-vertex start): 3n:0-21--01200120012 (activity 0.47) and one family rule (0.54).
    assert len(skipped) == 2 and {rules[s]["skipped_by"] for s in skipped} == {"chaotic"}
    for slot, r in rules.items():
        assert r["analysis"] == "cheap" and r["mf_memory_max"] is not None
        assert (r["runs"] == 0) == (slot in skipped)
        assert (r["skipped_by"] is not None) == (
            r["mf_memory_max"] < 0.1 and r["mf_activity_min"] > 0.46)
    rows = unit_rows(scan)
    assert {r["run_index"] // spec.per_rule for r in rows}.isdisjoint(skipped)
    expected = [r for r in unit_rows(plain) if r["run_index"] // spec.per_rule not in skipped]
    assert without(rows, "scan") == without(expected, "scan")
    index = min(skipped) * spec.per_rule
    with pytest.raises(Gap, match="skipped by the stage-0 test chaotic"):
        spec.run_at(index)
    units = [e for e in scan.events() if e["event"] == "unit"]
    assert sum(e["rules_skipped"]["chaotic"] for e in units) == 2
    assert spec.expected_runs()[1] is False


def test_stage0_description_errors(tmp_path):
    path = small_description(tmp_path)
    path.write_text(path.read_text() + "skip_rules: [chaotic]\n")
    with pytest.raises(DescriptionError, match="skip_rules: needs analysis"):
        scan_spec.read_description(path)
    path.write_text(small_description(tmp_path).read_text()
                    + "analysis: cheap\nskip_rules: [{chaotic: {noise: 1}}]\n")
    with pytest.raises(DescriptionError, match="no parameters noise"):
        scan_spec.read_description(path)
    path.write_text(small_description(tmp_path).read_text() + "analysis: most\n")
    with pytest.raises(DescriptionError, match="one of full, cheap"):
        scan_spec.read_description(path)


STAGES = """\
stages:
  - when: [{moving_quiet: {runs: 1}}, {late_settle: {from_step: 20}}]
    inits: [fill-uniform, {outer2}]
    sizes: [32]
    seeds: 1..3
    steps: 60
  - when: [kept]
    inits: [pixel-1]
"""


def staged_description(tmp_path: Path, flip_sym: str = "canonical") -> Path:
    path = small_description(tmp_path, flip_sym, name="staged")
    path.write_text(path.read_text() + STAGES.replace("{outer2}", outer2_recipe(tmp_path).name))
    return path


@pytest.mark.parametrize("flip_sym", ["cover", "canonical", "off"])
def test_stages_index_layout(data_dir, tmp_path, flip_sym):
    """Run stages: a rule's slots are those of every stage in stage order; stage 1's are
    those of the description without stages; every index gives its run or a gap."""
    store = RecipeStore()
    plain = scan_spec.resolve(scan_spec.read_description(small_description(tmp_path,
                                                                            flip_sym)), store)
    spec = scan_spec.resolve(scan_spec.read_description(staged_description(tmp_path,
                                                                           flip_sym)), store)
    s1 = plain.per_rule
    assert spec.stage_slots == [s1, len(spec.stages[0].recipes) * 1 * 3,
                                len(spec.stages[1].recipes) * 2 * 2]
    assert spec.per_rule == sum(spec.stage_slots)
    assert spec.stage_steps(1) == 30 and spec.stage_steps(2) == 60 and spec.stage_steps(3) == 30
    assert spec.stages[0].seeds == (1, 2, 3) and spec.stages[1].sizes == ((24, 24), (20, 16))
    assert spec.unit_slots % spec.per_rule == 0
    assert spec.expected_runs()[1] is False

    # Stage 1 of each rule equals the scan without stages, moved to the rule's new base.
    def moved(index):
        r, s = divmod(index, s1)
        return r * spec.per_rule + s
    assert spec.runs(0, spec.total_slots, stage=1) == [
        (moved(i), run) for i, run in plain.runs(0, plain.total_slots)]
    # All stages together, in index order; each index's place and run.
    every = spec.runs(0, spec.total_slots)
    assert [i for i, _ in every] == sorted(i for i, _ in every)
    assert sorted(every) == sorted(sum((spec.runs(0, spec.total_slots, stage=k)
                                        for k in (1, 2, 3)), []))
    runs = dict(every)
    for index in range(spec.total_slots):
        place = spec.locate(index)
        recipes, sizes, seeds = spec.stage_layout(place.stage)
        if index in runs:
            run = spec.run_at(index)
            assert run == runs[index]
            assert run.recipe_id == recipes[place.recipe].id
            assert (run.width, run.height) == sizes[place.size] and run.seed == seeds[place.seed]
        else:
            with pytest.raises(Gap, match="non-canonical|doesn't apply"):
                spec.run_at(index)

    assert scan_spec.ScanSpec.from_json(spec.to_json()) == spec
    assert scan_spec.ScanSpec.from_json(spec.to_json()).hash() == spec.hash()
    assert spec.to_json()["stages"][0]["when"] == [{"moving_quiet": {"runs": 1.0}},
                                                   {"late_settle": {"from_step": 20.0}}]
    assert "stages" not in plain.to_json()


def test_staged_scan(data_dir, tmp_path):
    """A scan with run stages: stage 1 as without stages; a rule enters stage 2 when one of
    its stage-1 runs passes moving_quiet or late_settle, stage 3 when one of its runs so far is
    kept (no drop tests: every run is kept); runs carry their stage's steps; the per-rule
    table counts per stage; scan rules rewrites the same table."""
    store = RecipeStore()
    plain = scan_mod.start(small_description(tmp_path), store, threads=2, unit_slots=40,
                           show_progress=False, root=tmp_path / "a")
    scan = scan_mod.start(staged_description(tmp_path), store, threads=2,
                          show_progress=False)
    spec = scan.spec
    s1 = plain.spec.per_rule
    rows = unit_rows(scan)
    by_stage = {k: [r for r in rows if spec.locate(r["run_index"]).stage == k]
                for k in (1, 2, 3)}

    # Stage 1 equals the scan without stages (indices moved to the new layout).
    def moved(row):
        r, s = divmod(row["run_index"], s1)
        return {**row, "run_index": r * spec.per_rule + s}
    assert without(by_stage[1], "scan") == without([moved(r) for r in unit_rows(plain)],
                                                    "scan")

    # Entry of stage 2 recomputed from the stage-1 rows.
    def late(r):
        return r["cycle_start"] is not None and r["cycle_start"] >= 20

    def moving(r):
        return (r["cycle_period"] == 0 and r["dominant_state_frac_final"] >= 0.85
                and r["shift_match_final"] - r["shift_match_zero_final"] >= 0.3)
    slot = {id(r): r["run_index"] // spec.per_rule for r in rows}
    entered2 = {slot[id(r)] for r in by_stage[1] if late(r) or moving(r)}
    assert entered2 and entered2 != {slot[id(r)] for r in by_stage[1]}
    assert {slot[id(r)] for r in by_stage[2]} <= entered2
    expected2 = [(i, run) for i, run in spec.runs(0, spec.total_slots, stage=2)
                 if i // spec.per_rule in entered2]
    assert [r["run_index"] for r in by_stage[2]] == [i for i, _ in expected2]
    for r, (_, run) in zip(by_stage[2], expected2):
        assert (r["rule"], r["init_recipe"], r["width"], r["height"], r["seed"]) == (
            run.rule.code, run.recipe_id, run.width, run.height, run.seed)
        assert r["steps"] == 60
    assert {r["steps"] for r in by_stage[1] + by_stage[3]} == {30}
    # Stage 3: rules that entered stage 2 and have a kept run (all of them, no drop tests).
    assert {slot[id(r)] for r in by_stage[3]} == {
        i // spec.per_rule for i, _ in spec.runs(0, spec.total_slots, stage=3)} & entered2

    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'staged' ORDER BY rule_slot"
    ).to_arrow_table().to_pylist()
    for r in rules:
        s = r["rule_slot"]
        assert r["stage_reached"] == (3 if s in entered2 else 1)
        for k in (1, 2, 3):
            assert r[f"stage{k}_runs"] == sum(1 for x in by_stage[k] if slot[id(x)] == s)
            assert r[f"stage{k}_kept"] == r[f"stage{k}_runs"]
        assert r["runs"] == r["stage1_runs"] + r["stage2_runs"] + r["stage3_runs"]
    units = [e for e in scan.events() if e["event"] == "unit"]
    assert sum(e["rules_entered"]["2"] for e in units) == len(entered2)
    assert sum(e["runs"] for e in units) == len(rows)

    before = [pq.read_table(scan.rules_path(u)).drop(["code_version"]) for u in
              range(spec.units)]
    scan_mod.fill_rules(scan, analysis="none", allow_dirty=True, show_progress=False)
    after = [pq.read_table(scan.rules_path(u)).drop(["code_version"]) for u in
             range(spec.units)]
    assert after == before


def test_staged_scan_with_drop_tests(data_dir, tmp_path):
    """Entry over dropped runs: with drop tests, `kept` counts only kept runs (at least 7 of
    stages 1 and 2 to enter stage 3)."""
    path = staged_description(tmp_path)
    path.write_text(path.read_text().replace(
        "  - when: [kept]", "  - when: [{kept: {runs: 7}}]")
        + "drop_runs: [vanished, chaotic]\n")
    scan = scan_mod.start(path, RecipeStore(), threads=2, show_progress=False)
    spec = scan.spec
    rows = unit_rows(scan) + dull_rows(scan)
    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'staged'").to_arrow_table().to_pylist()
    for r in rules:
        s = r["rule_slot"]
        mine = [x for x in rows if x["run_index"] // spec.per_rule == s]
        kept_12 = sum(1 for x in mine if spec.locate(x["run_index"]).stage <= 2
                      and x.get("dull_reason") is None)
        if r["stage_reached"] >= 2:
            assert (r["stage_reached"] == 3) == (kept_12 >= 7)
        assert r["runs"] == len(mine)
        assert r["runs_kept"] == sum(1 for x in mine if x.get("dull_reason") is None)
    # Some rules stay in stage 1, one stops after stage 2, one goes on to stage 3.
    assert {r["stage_reached"] for r in rules} == {1, 2, 3}


def test_template_stages_parse(tmp_path):
    """The template's commented-out stages, uncommented, are a valid description."""
    text = (SCANS / "TEMPLATE.yaml").read_text()
    head, _, tail = text.partition("# stages:\n")
    block = "stages:\n" + "".join(line[2:] + "\n" for line in tail.splitlines())
    desc = scan_spec.parse_description(head + block, SCANS)
    assert len(desc.stages) == 1 and desc.stages[0].steps == 4000
    assert [n for n, _ in desc.stages[0].when] == ["moving_quiet", "late_settle"]


@pytest.mark.parametrize("edit, message", [
    ("  - when: [kept]\n    inits: [pixel-1]\n    seeds: 1..2\n    size: [8]\n",
     "unknown size"),
    ("  - when: [fast]\n    inits: [pixel-1]\n", "unknown run test fast"),
    ("  - when: [{kept: {runs: 0}}]\n    inits: [pixel-1]\n", "whole number >= 1"),
    ("  - when: [{kept: {runs: 1.5}}]\n    inits: [pixel-1]\n", "whole number >= 1"),
    ("  - when: [{late_settle: {cells: 3}}]\n    inits: [pixel-1]\n", "no parameters cells"),
    ("  - when: []\n    inits: [pixel-1]\n", "non-empty list"),
    ("  - inits: [pixel-1]\n", "missing when"),
])
def test_stages_description_errors(tmp_path, edit, message):
    path = small_description(tmp_path)
    path.write_text(path.read_text() + "stages:\n" + edit)
    with pytest.raises(DescriptionError, match=message):
        scan_spec.read_description(path)


def test_stage_run_test_needs_its_metrics(tmp_path):
    path = small_description(tmp_path)
    path.write_text(path.read_text().replace("metrics: all", "metrics: [global_cycle]")
                    + "stages:\n  - when: [moving_quiet]\n    inits: [pixel-1]\n")
    with pytest.raises(DescriptionError, match="needs metrics state_entropy, shift_matching"):
        scan_spec.read_description(path)


def test_gap_messages_say_what_to_open(data_dir, tmp_path):
    """A non-canonical slot names its code, its twin and the twin's index; a slot of a rule
    skipped by stage 0 names the trajectory of its run."""
    store = RecipeStore()
    spec = scan_spec.resolve(scan_spec.read_description(small_description(tmp_path)), store)
    gaps = []
    for index in range(spec.total_slots):
        try:
            spec.run_at(index)
        except Gap as e:
            if "non-canonical" in str(e):
                gaps.append((index, str(e)))
    assert gaps
    for index, message in gaps:
        code = re.search(r"\((2n:[^)]*)\), a non-canonical", message).group(1)
        twin = re.search(r"its twin (\S+) runs instead", message).group(1)
        assert core.canonical_rule(code)[0] == twin and twin != code
        found = re.search(r"at index (\d+)", message)
        if found:
            assert spec.run_at(int(found.group(1))).rule.code == twin
        else:
            assert "(not in this scan)" in message
    assert any("at index" in m for _, m in gaps) or all("not in" in m for _, m in gaps)

    path = small_description(tmp_path, name="skipping")
    path.write_text(path.read_text() + "analysis: cheap\n"
                    "skip_rules: [{chaotic: {memory: 0.1, activity: 0.46}}]\n")
    spec = scan_spec.resolve(scan_spec.read_description(path), store)
    skipped = [i for i in range(spec.total_slots) if not spec.runs(i, i + 1)
               and spec.locate(i).rule_slot in {
                   s for s, rule in spec.rules(0, spec.rule_slots)
                   if spec.skip_reasons([rule.code])[0]}]
    assert skipped
    with pytest.raises(Gap, match=r"skipped by the stage-0 test chaotic; its run, not made: "
                                  r"trajectory 3n:\S+\|[0-9a-f]+\|\d+x\d+\|\d"):
        spec.run_at(skipped[0])


def core_dull(test: str, row: dict) -> bool:
    return core.dull_test(test, row, row["width"], row["height"])


def test_interrupted_and_resumed_equals_uninterrupted(data_dir, tmp_path, monkeypatch):
    store = RecipeStore()
    desc = small_description(tmp_path, "cover")
    whole = scan_mod.start(desc, store, threads=4, unit_slots=25, show_progress=False,
                           root=tmp_path / "a")
    assert whole.spec.units > 3

    parts = scan_mod.start(desc, store, threads=1, unit_slots=25, max_units=2,
                           show_progress=False, root=tmp_path / "b")
    assert len(parts.missing_units()) == parts.spec.units - 2
    # Ctrl+C in the middle of the next unit.
    calls = {"n": 0}
    real_run_batches = run_mod.run_batches

    def interrupted(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        return real_run_batches(*args, **kwargs)

    monkeypatch.setattr(run_mod, "run_batches", interrupted)
    with pytest.raises(KeyboardInterrupt):
        scan_mod.resume("small", store, threads=3, show_progress=False, root=tmp_path / "b")
    assert len(parts.done_units()) == 3
    assert scan_mod.status(parts)[0] == "interrupted"
    assert not list(parts.units_dir.glob("*.tmp"))
    monkeypatch.setattr(run_mod, "run_batches", real_run_batches)
    scan_mod.resume("small", store, threads=2, show_progress=False, root=tmp_path / "b")
    assert scan_mod.status(parts)[0] == "finished"
    assert unit_rows(parts) == unit_rows(whole)


def test_start_refuses_existing_and_detects_edited_spec(data_dir, tmp_path):
    store = RecipeStore()
    desc = small_description(tmp_path)
    scan = scan_mod.start(desc, store, threads=2, unit_slots=40, max_units=1,
                          show_progress=False)
    with pytest.raises(ValueError, match="exists.*scan resume small"):
        scan_mod.start(desc, store, threads=2, show_progress=False)
    data = json.loads(scan.spec_path.read_text())
    data["seeds"] = [1, 3]
    scan.spec_path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="was changed after the scan started"):
        scan_mod.resume("small", store, threads=2, show_progress=False)


# ---- the command line

def test_cli_scan_and_replay_by_run_id(data_dir, tmp_path, capsys):
    desc = small_description(tmp_path)
    assert main(["scan", "start", str(desc), "--dry-run", "-j", "2"]) == 0
    out = capsys.readouterr().out
    assert "index slots: 156" in out and "timing batch" in out
    assert not (data_dir / "scans" / "small").exists()

    assert main(["scan", "start", str(desc), "-j", "2", "--max-units", "0"]) == 0
    assert main(["gc", "--run", "small:5", "-o", str(tmp_path / "unwritten.gc")]) == 0
    assert "not written yet" in capsys.readouterr().err
    assert main(["scan", "resume", "small", "-j", "2"]) == 0
    assert main(["scan", "list"]) == 0
    assert "finished" in capsys.readouterr().out
    assert main(["scan", "info", "small"]) == 0
    assert "status: finished" in capsys.readouterr().out

    # gc --run gives the same file as gc from the run's row.
    scan = scan_mod.ScanDir("small")
    row = scan.find_row(5, ["rule", "init_recipe", "width", "height", "seed", "init_hash"])
    assert row["init_hash"] is not None
    a, b = tmp_path / "a.gc", tmp_path / "b.gc"
    assert main(["gc", "--run", "small:5", "-o", str(a)]) == 0
    record = {k: v for k, v in row.items() if k != "run_index"}
    assert main(["gc", "--spec", json.dumps(record), "-o", str(b)]) == 0
    assert a.read_text() == b.read_text()
    assert main(["gc", "--run", "small:5", "--twin", "-o", str(b)]) == 0

    # Gaps and bad ids are errors that say why.
    gap = next(i for i in range(scan.spec.total_slots)
               if i not in dict(scan.spec.runs(0, scan.spec.total_slots)))
    assert main(["gc", "--run", f"small:{gap}", "-o", str(b)]) == 2
    assert "is a gap" in capsys.readouterr().err
    assert main(["gc", "--run", "small", "-o", str(b)]) == 2
    assert "expected SCAN:INDEX" in capsys.readouterr().err
    assert main(["gc", "--run", "nope:1", "-o", str(b)]) == 2
    assert "No scan nope" in capsys.readouterr().err
    assert main(["gc", "x.jsonl", "--run", "small:5", "-o", str(b)]) == 2


def test_cli_template(capsys):
    assert main(["scan", "template"]) == 0
    assert capsys.readouterr().out == scan_spec.template()


def test_run_tests_on_columns():
    """The run tests over hand-made columns, and entry counting per rule."""
    from ca_gold_pan import run_tests
    nan = np.nan
    c = {"cycle_period": np.array([0, 0, 2, 0, nan]),
         "cycle_start": np.array([-1, 600, 40, nan, nan]),
         "dominant_state_frac_final": np.array([0.9, 0.9, 0.9, 0.5, nan]),
         "shift_match_final": np.array([1.0, 0.5, 1.0, 1.0, nan]),
         "shift_match_zero_final": np.array([0.2, 0.4, 0.2, 0.2, nan]),
         "dull_reason": [None, None, None, "chaotic", "vanished"],
         "dull_step": np.array([-1, -1, -1, -1, 700])}
    q = {"background": 0.85, "margin": 0.3}
    assert run_tests.RUN_TESTS["moving_quiet"].passes(c, q).tolist() == [
        True, False, False, False, False]
    # A run ended by the vanished stop at step 700 is in a cycle by then.
    assert run_tests.RUN_TESTS["late_settle"].passes(c, {"from_step": 500}).tolist() == [
        False, True, False, False, True]
    assert run_tests.RUN_TESTS["kept"].passes(c, {}).tolist() == [
        True, True, True, False, False]
    slots = np.array([7, 7, 8, 8, 9])
    assert run_tests.entering([("kept", {"runs": 2})], slots, c, {7, 8, 9}) == {7}
    assert run_tests.entering([("kept", {"runs": 1})], slots, c, {8, 9}) == {8}
    assert run_tests.entering([("moving_quiet", {}), ("late_settle", {"from_step": 500})],
                              slots, c, {7, 8, 9}) == {7, 9}
