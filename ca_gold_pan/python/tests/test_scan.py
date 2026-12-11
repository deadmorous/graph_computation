"""Tests of scans: descriptions, the template, run indices, units, resume, replay by run id."""

import json
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

import _ca_gold_pan as core

from ca_gold_pan import gc_export
from ca_gold_pan import run as run_mod
from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan.cli import main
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


@pytest.mark.parametrize("name", ["TEMPLATE", "example-rules", "2n-exhaustive", "3n-uniform"])
def test_descriptions_resolve(data_dir, name):
    desc = scan_spec.read_description(SCANS / f"{name}.yaml")
    spec = scan_spec.resolve(desc, RecipeStore())
    runs, exact = spec.expected_runs()
    assert runs > 0 and exact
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
    real_run_all = run_mod.run_all

    def interrupted(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        return real_run_all(*args, **kwargs)

    monkeypatch.setattr(run_mod, "run_all", interrupted)
    with pytest.raises(KeyboardInterrupt):
        scan_mod.resume("small", store, threads=3, show_progress=False, root=tmp_path / "b")
    assert len(parts.done_units()) == 3
    assert scan_mod.status(parts)[0] == "interrupted"
    assert not list(parts.units_dir.glob("*.tmp"))
    monkeypatch.setattr(run_mod, "run_all", real_run_all)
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
