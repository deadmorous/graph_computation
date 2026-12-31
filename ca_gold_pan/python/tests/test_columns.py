"""Tests of the column registry: the file is valid, and matches what the code produces."""

import json

import pyarrow.parquet as pq
import pytest

import _ca_gold_pan as core

from ca_gold_pan import columns
from ca_gold_pan.cli import main


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def test_registry_matches_records(data_dir, tmp_path):
    """Every column the code produces is registered (run checks each record), and every
    active registered column is produced: a new metric fails here until registered."""
    registry = columns.load()
    seen = set()
    for space in ("2n", "2s", "3n", "3s", "10n", "10s"):
        out = tmp_path / f"{space}.jsonl"
        assert main(["run", "--rules-uniform", f"{space}:0..1", "--init", "fill-uniform",
                     "--size", "20x12", "--steps", "25", "--time-bins", "5", "--metrics",
                     "all", "-o", str(out)]) == 0
        for line in out.read_text().splitlines():
            seen |= json.loads(line).keys()
    # Scan rows add their own columns.
    desc = tmp_path / "scan.yaml"
    desc.write_text("name: cols\nrules: [{uniform: '2n:0..1'}]\nflip_sym: cover\n"
                    "inits: [fill-uniform]\nsizes: [20x12]\nseeds: 1\n"
                    "protocol: {steps: 25, time_bins: 5, metrics: all}\n"
                    "drop_runs: [vanished, chaotic]\n")
    assert main(["scan", "start", str(desc)]) == 0
    for kind in ("units", "dull"):
        seen |= set(pq.read_schema(next((data_dir / "scans" / "cols" / kind).glob("*.parquet"))
                                   ).names)
    # And so do scans with an island stage and similar runs.
    desc = tmp_path / "islands.yaml"
    # A fractal filler: its islands' runs are similar, so dull/ holds some.
    desc.write_text("name: cols-islands\nrules: [{code: '2n:-------0-'}]\n"
                    "flip_sym: cover\nislands: {budget: 30, profiles: [fillers]}\n"
                    "sizes: [32]\nsimilar: {delta: 0.04}\n"
                    "protocol: {steps: 25, time_bins: 5, metrics: all}\n")
    assert main(["scan", "start", str(desc)]) == 0
    for kind in ("units", "dull"):
        seen |= set(pq.read_schema(next((data_dir / "scans" / "cols-islands" / kind
                                     ).glob("*.parquet"))).names)
    active = {c.name for c in registry.columns if c.status == "active"}
    assert active - seen == set(), "registered but not produced"
    assert seen - active == set()


def test_metric_names_match():
    registry = columns.load()
    assert {c.metric for c in registry.columns if c.metric} == set(core.metric_names())


def test_check_record():
    registry = columns.load()
    ok = {"rule": "2n:00-100000", "activity": [0.5, None, 0.25], "euler_final": [1.0, -2.0],
          "rule_index": None, "seed": 2**64 - 1, "rule_flipped": False}
    registry.check_record(ok, time_bins=3, state_count=2)
    for bad, message in [({"new_metric": 1.0}, "new_metric: not registered"),
                         ({"activity": [0.5, 0.5]}, "expected a list of 3"),
                         ({"euler_final": [1.0, 2.0, 3.0]}, "expected a list of 2"),
                         ({"seed": -1}, "seed: -1 is not u64"),
                         ({"rule_flipped": 1}, "is not bool"),
                         ({"cycle_period": 1.5}, "is not i64")]:
        with pytest.raises(ValueError, match=message):
            registry.check_record(bad, time_bins=3, state_count=2)


def test_load_errors(tmp_path):
    good = ("- {id: 1, name: a, type: f64, shape: scalar, status: active, since: 2026-12-10, "
            "doc: x}\n")
    path = tmp_path / "c.yaml"
    path.write_text(good)
    assert columns.load(path).by_name["a"].id == 1
    for text, message in [
            (good + good.replace("name: a", "name: b"), "used twice"),
            (good.replace("id: 1", "id: 65536"), "id must be"),
            (good.replace("f64", "float"), "type must be"),
            (good.replace("scalar", "time_bins"), "bins"),
            (good.replace("active", "gone"), "status must be"),
            (good.replace("doc: x", "doc: x, colour: red"), "keys must be")]:
        path.write_text(text)
        with pytest.raises(ValueError, match=message):
            columns.load(path)


def test_columns_command(capsys):
    assert main(["columns", "--doc"]) == 0
    out = capsys.readouterr().out
    assert "activity" in out and "time_bins (pooled)" in out
