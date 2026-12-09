"""Tests of the gc and show subcommands."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

import _ca_gold_pan as core

from ca_gold_pan import gc_export
from ca_gold_pan.cli import main
from ca_gold_pan.store import RecipeStore


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def records(data_dir, tmp_path):
    out = tmp_path / "runs.jsonl"
    assert main(["run", "--rule", "2n:00-100000", "--rule", "3s:0-21--0120012-00120",
                 "--init", "pixel-0-on-1", "--init", "fill-uniform", "--size", "20x16",
                 "--seeds", "3", "--steps", "10", "--time-bins", "2",
                 "--metrics", "activity", "-o", str(out)]) == 0
    return out


def test_cell2d_rules():
    rules = gc_export.cell2d_rules("2n:00-100000")
    assert rules["state_count"] == 2 and rules["count_self"] is False
    assert rules["map9"] == [0, 0, -128, 1, 0, 0, 0, 0, 0, 0]
    assert len(rules["map6"]) == 7 and len(rules["map4"]) == 5
    rules = gc_export.cell2d_rules("3s:0-21--0120012-00120")
    assert rules["count_self"] is True
    assert len(rules["map9"]) == 19


def test_gc_from_record(records, tmp_path):
    lines = records.read_text().splitlines()
    out = tmp_path / "run.gc"
    assert main(["gc", str(records), "--line", "4", "-o", str(out)]) == 0
    doc = yaml.safe_load(out.read_text())
    record = json.loads(lines[3])
    inputs = {i["name"]: i for i in doc["graph"]["inputs"]}
    assert inputs["seed"]["value"] == record["seed"] == 3
    assert inputs["size"]["value"] == {"width": 20, "height": 16}
    assert inputs["state_count"]["value"] == 3
    assert inputs["rules"]["value"] == gc_export.cell2d_rules(record["rule"])
    assert "init_spec" in inputs
    nodes = [n["name"] for n in doc["graph"]["nodes"]]
    assert nodes == ["init_initial_state", "cell2d", "image_colorizer"]
    assert ["init_initial_state.image", "cell2d.input_state"] in doc["graph"]["edges"]

    gc_cli = os.environ.get("CA_GOLD_PAN_GC_CLI")
    if gc_cli:
        subprocess.run([gc_cli, str(out)], check=True, capture_output=True)


def test_gc_from_spec_and_stdin(records, tmp_path, monkeypatch):
    out = tmp_path / "a.gc"
    spec = {"rule": "2n:00-100000", "init_recipe": "pixel-1", "seed": 1,
            "width": 8, "height": 8}
    assert main(["gc", "--spec", json.dumps(spec), "-o", str(out)]) == 0
    assert main(["gc", "--spec", json.dumps(dict(spec, colour=1)), "-o", str(out)]) == 2
    assert main(["gc", "--spec", json.dumps({"rule": "2n:00-100000"}), "-o", str(out)]) == 2

    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(records.read_text().splitlines()[0] + "\n"))
    assert main(["gc", "-", "-o", str(tmp_path / "b.gc")]) == 0


def test_bad_line_numbers(records, tmp_path, capsys):
    out = str(tmp_path / "x.gc")
    for line in ("0", "-1"):
        assert main(["gc", str(records), "--line", line, "-o", out]) == 2
        assert "numbered from 1" in capsys.readouterr().err
    assert main(["gc", str(records), "--line", "100", "-o", out]) == 2
    assert "fewer than 100 lines" in capsys.readouterr().err


def test_init_hash_mismatch(records, tmp_path):
    record = json.loads(records.read_text().splitlines()[0])
    record["init_hash"] += 1
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps(record) + "\n")
    out = str(tmp_path / "x.gc")
    assert main(["gc", str(bad), "--line", "1", "-o", out]) == 2
    assert main(["gc", str(bad), "--line", "1", "--ignore-hash", "-o", out]) == 0


def test_show(records, data_dir, tmp_path):
    fake = tmp_path / "gc_visual"
    marker = tmp_path / "shown"
    fake.write_text(f"#!/bin/sh\necho \"$1\" > {marker}\n")
    fake.chmod(0o755)
    assert main(["show", str(records), "--line", "2", "--gc-visual", str(fake)]) == 0
    for _ in range(100):
        if marker.exists():
            break
        import time
        time.sleep(0.05)
    shown = Path(marker.read_text().strip())
    assert shown.parent == data_dir / "show"
    assert shown.exists()
    assert main(["show", str(records), "--line", "2", "--gc-visual",
                 str(tmp_path / "missing")]) == 2
