"""Tests of the extension module _ca_gold_pan."""

from pathlib import Path

import numpy as np
import pytest

import _ca_gold_pan as core

REPO = Path(__file__).resolve().parents[3]
RECIPES = REPO / "ca_gold_pan" / "recipes"
EXAMPLE_RULES = REPO / "examples" / "cell_aut" / "rules"


def recipe(name: str) -> str:
    return (RECIPES / f"{name}.gc").read_text()


def life() -> np.ndarray:
    n, count_self, table = core.parse_rule_code("2n:00-100000")
    assert (n, count_self) == (2, False)
    return table


def batch(rules, recipe_index, seeds, **kwargs):
    args = dict(
        state_count=2, count_self=False, width=32, height=24, steps=50, time_bins=5,
        metrics=core.metric_names(), recipes=[recipe("fill-uniform"), recipe("pixel-1")],
        rules=np.ascontiguousarray(rules, dtype=np.uint8),
        recipe_index=np.asarray(recipe_index, dtype=np.uint32),
        seeds=np.asarray(seeds, dtype=np.uint64))
    args.update(kwargs)
    return core.run_batch(**args)


def test_rule_codes():
    table = life()
    assert table.dtype == np.uint8
    assert list(table) == [0, 0, 255, 1, 0, 0, 0, 0, 0]
    assert core.rule_code(2, False, table) == "2n:00-100000"
    assert core.required_map_size(2, False) == 9
    assert core.required_map_size(3, True) == 19
    assert core.read_rule_file(str(EXAMPLE_RULES / "2-state" / "life.rul")) == "2n:00-100000"
    with pytest.raises(ValueError):
        core.parse_rule_code("2n:00-1000")


def test_run_batch_columns():
    rules = np.stack([life()] * 4)
    result = batch(rules, [0, 0, 1, 1], [1, 2, 1, 2])
    names = list(result)
    assert names[0] == "init_hash"
    assert result["init_hash"].dtype == np.uint64
    assert result["init_hash"].shape == (4,)
    assert result["activity"].shape == (4, 5)
    assert result["activity_mean"].shape == (4,)

    # init_hash is the frame hash of the recipe's field.
    for i, (r, seed) in enumerate([(0, 1), (0, 2), (1, 1), (1, 2)]):
        name = ["fill-uniform", "pixel-1"][r]
        field = core.initial_state(recipe(name), 32, 24, seed, 2)
        assert field.shape == (24, 32)
        assert int(result["init_hash"][i]) == core.frame_hash(field)

    # pixel-1 ignores the seed; fill-uniform doesn't.
    assert result["init_hash"][2] == result["init_hash"][3]
    assert result["init_hash"][0] != result["init_hash"][1]


def test_run_batch_deterministic_and_progress():
    rules = np.stack([life()] * 3)
    calls = []
    a = batch(rules, [0, 1, 0], [5, 5, 6], threads=1,
              progress=lambda done, total: calls.append((done, total)))
    b = batch(rules, [0, 1, 0], [5, 5, 6], threads=4)
    assert calls[-1] == (3, 3)
    for name in a:
        np.testing.assert_array_equal(a[name], b[name])


def test_run_batch_errors():
    rules = np.stack([life()] * 2)
    with pytest.raises(ValueError, match="columns"):
        batch(rules[:, :8], [0, 0], [1, 2])
    with pytest.raises(ValueError):
        batch(rules, [0, 2], [1, 2])
    with pytest.raises(ValueError):
        batch(rules, [0, 0], [1, 2], metrics=["no_such_metric"])
    with pytest.raises(TypeError):
        batch(rules, [0, 0], [1, 2], unknown_argument=1)


def test_empty_batch():
    assert batch(np.zeros((0, 9)), [], []) == {}


def test_step_field():
    """step_field equals a numpy model of a sum rule on a torus (NoChange keeps the state)."""
    rng = np.random.default_rng(7)
    for n, count_self in ((2, False), (5, True), (254, False)):
        table = rng.integers(0, n, core.required_map_size(n, count_self)).astype(np.uint8)
        table[::7] = 255
        code = core.rule_code(n, count_self, table)
        field = rng.integers(0, n, (13, 17)).astype(np.uint8)
        expected = field.copy()
        for _ in range(5):
            f = expected.astype(np.int64)
            s = sum(np.roll(np.roll(f, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
            s = s if count_self else s - f
            new = table[s]
            expected = np.where(new == 255, expected, new).astype(np.uint8)
        assert np.array_equal(core.step_field(code, field, 5), expected)
    glider = np.zeros((8, 8), np.uint8)
    glider[[1, 2, 3, 3, 3], [2, 3, 1, 2, 3]] = 1
    assert np.array_equal(core.step_field("2n:00-100000", glider, 4), np.roll(glider, (1, 1), (0, 1)))
