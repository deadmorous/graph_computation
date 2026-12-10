"""Tests of rule families, flip symmetry and flip-closed suites (M2)."""

import json

import numpy as np
import pytest

import _ca_gold_pan as core

from ca_gold_pan import gc_export
from ca_gold_pan.cli import main
from ca_gold_pan.store import RecipeStore


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def run(tmp_path, *args):
    out = tmp_path / "runs.jsonl"
    assert main(["run", *args, "--size", "24x20", "--steps", "30", "--time-bins", "3",
                 "--metrics", "activity", "-o", str(out)]) == 0
    return [json.loads(line) for line in out.read_text().splitlines()]


def test_canonical_and_flip():
    assert core.flip_rule("2n:00-100000") == "2n:111110-11"
    assert core.canonical_rule("2n:111110-11") == ("2n:00-100000", True)
    assert core.canonical_rule("2n:00-100000") == ("2n:00-100000", False)


def test_family_rules():
    got = core.family_rules("sum9-uniform/v1", 3, False, 0, 2, True)
    assert list(got["index"]) == [0, 1, 2]
    assert got["code"][0] == "3n:111-012102111-10-" and got["flipped"][0] == 1
    assert core.enum_space_size(2, False) == 3**9
    assert core.enum_space_size(4, True) is None
    assert core.enum_index("2n:00-100000") == 45
    with pytest.raises(ValueError, match="Unknown rule family"):
        core.family_rules("sum9-uniform", 3, False, 0, 2, True)


def test_flip_sym_modes(data_dir, tmp_path):
    common = ["--rules-uniform", "3n:0..9", "--init", "pixel-1", "--init", "fill-uniform"]

    cover = run(tmp_path, *common)
    names = [r["init_name"] for r in cover[:3]]
    assert names == ["pixel-1", "pixel-1~flip", "fill-uniform"]   # fill-uniform: flip: self
    assert len(cover) == 10 * 3
    assert all(r["rule"] == r["rule_canonical"] for r in cover)
    assert all(r["rule_family"] == "sum9-uniform/v1" for r in cover)
    assert [r["rule_index"] for r in cover[::3]] == list(range(10))
    assert any(r["rule_flipped"] for r in cover)
    assert all(r["rule_origin"] is None for r in cover)

    canonical = run(tmp_path, *common, "--flip-sym", "canonical")
    assert len(canonical) == 10 * 2
    assert {r["rule"] for r in canonical} == {r["rule"] for r in cover}

    off = run(tmp_path, *common, "--flip-sym", "off")
    assert len(off) == 10 * 2
    assert off[0]["rule"] == "3n:-21-111021012-111"           # as drawn
    assert off[0]["rule_canonical"] == "3n:111-012102111-10-"
    assert off[0]["rule_flipped"] is True


def test_rules_enum(data_dir, tmp_path):
    records = run(tmp_path, "--rules-enum", "2n:40..50", "--init", "fill-uniform")
    indices = [r["rule_index"] for r in records]
    assert indices[0] == 40 and indices[-1] <= 50
    assert 45 in indices                                       # Life is canonical
    assert all(r["rule_family"] == "sum9-enum/v1" and not r["rule_flipped"] for r in records)
    assert all(core.enum_index(r["rule"]) == r["rule_index"] for r in records)

    out = str(tmp_path / "x.jsonl")
    assert main(["run", "--rules-enum", "4s", "--init", "fill-uniform", "-o", out]) == 2
    assert main(["run", "--rules-uniform", "3n", "--init", "fill-uniform", "-o", out]) == 2
    assert main(["run", "--rules-enum", "3n", "--init", "fill-uniform", "-o", out]) == 2
    assert main(["run", "--rules-uniform", "3x:0..1", "--init", "fill-uniform",
                 "-o", out]) == 2


def test_flipped_recipe(data_dir):
    store = RecipeStore()
    pixel = store.resolve("pixel-1")
    twin = store.twin(pixel)
    assert twin.name == "pixel-1~flip"
    assert store.twin(twin).id == pixel.id                     # flipping back
    assert store.twin(store.resolve("fill-uniform")) is None
    forced = store.twin(store.resolve("fill-uniform"), force=True)
    for n in (2, 3, 5):
        for recipe in (pixel, store.resolve("patch-5"), store.resolve("fill-uniform")):
            a = core.initial_state(store.resolved_text(recipe.id), 9, 7, 3, n)
            t = store.twin(recipe, force=True)
            b = core.initial_state(store.resolved_text(t.id), 9, 7, 3, n)
            assert np.array_equal(b, n - 1 - a)
    assert forced.name == "fill-uniform~flip"

    # For 2 states, the flip of pixel-1 is pixel-0-on-1.
    a = core.initial_state(store.resolved_text(twin.id), 9, 7, 0, 2)
    b = core.initial_state(store.resolved_text(store.resolve("pixel-0-on-1").id), 9, 7, 0, 2)
    assert np.array_equal(a, b)


def test_twin_replay_is_flipped_run(data_dir, tmp_path):
    records = run(tmp_path, "--rules-uniform", "3n:0..3", "--init", "patch-5",
                  "--metrics", "activity")
    store = RecipeStore()
    for record in records:
        replay = gc_export.replay_from_record(record, store)
        twin = gc_export.twin_replay(replay, store)
        assert twin.rule == core.flip_rule(record["rule"])
        columns = []
        for r in (replay, twin):
            n, cs, table = core.parse_rule_code(r.rule)
            columns.append(core.run_batch(
                state_count=n, count_self=cs, width=r.width, height=r.height, steps=30,
                time_bins=3, metrics=["activity"], recipes=[store.resolved_text(r.recipe_id)],
                rules=table[None, :], recipe_index=np.zeros(1, np.uint32),
                seeds=np.array([r.seed], np.uint64)))
        # Activity is flip-invariant: the twin run is the same run, states flipped.
        assert np.array_equal(columns[0]["activity"], columns[1]["activity"])

    out = tmp_path / "twin.gc"
    assert main(["gc", str(tmp_path / "runs.jsonl"), "--line", "2", "--twin",
                 "-o", str(out)]) == 0
    assert "twin: rule" in out.read_text()
