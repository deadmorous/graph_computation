"""Tests of features (series reductions, ranks), tagstats (AUC within starts, chance levels)
and the `report tags` command."""

import json

import numpy as np
import pytest

from ca_gold_pan import features, tagstats
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.cli import main
from ca_gold_pan.labels import Labels

from test_catalog import data_dir, tiny_scan  # noqa: F401 (fixture)


def test_two_phase():
    step = np.array([[0.0] * 5 + [1.0] * 11])
    split, before, after, explained = features.two_phase(step)
    assert split[0] == pytest.approx(5 / 16)
    assert (before[0], after[0], explained[0]) == (0.0, 1.0, 1.0)
    const = np.full((1, 16), 0.3)
    split, before, after, explained = features.two_phase(const)
    assert np.isnan(split[0]) and explained[0] == 0.0
    assert (before[0], after[0]) == pytest.approx((0.3, 0.3))
    ramp = np.arange(16.0)[None]
    split, _, _, explained = features.two_phase(ramp)
    assert split[0] == 0.5 and 0.5 < explained[0] < 1


def test_series_features():
    y = np.array([[0.0] * 8 + [1.0] * 8, [0.5] * 16, [np.nan] + [1.0] * 15,
                  [0.0, 1.0] * 8])
    f = features.series_features(y)
    assert f["mean"][:2].tolist() == [0.5, 0.5]
    assert f["trend"][0] == 1.0 and f["trend"][1] == 0.0
    assert np.isnan(f["vn"][1]) and f["explained"][1] == 0.0  # constant
    assert all(np.isnan(v[2]) for v in f.values())  # a NaN bin: nothing
    assert f["vn"][3] > 3.5 and f["vn"][0] == 0.25  # alternating vs one step (1 / 4)


def test_percentile_ranks():
    x = np.array([3.0, 1.0, 1.0, np.nan, 10.0, 20.0])
    g = np.array(["a", "a", "a", "a", "b", "b"])
    r = features.percentile_ranks(x, g)
    assert r[:3].tolist() == pytest.approx([2.5 / 3, 1 / 3, 1 / 3])  # ties averaged
    assert np.isnan(r[3]) and r[4:].tolist() == [0.25, 0.75]
    assert np.array_equal(features.percentile_ranks(x, features.group_indices(g)), r,
                          equal_nan=True)


def test_pair_auc_within_strata():
    pos = np.array([True, True, False, False, True, False])
    strata = np.array(["A", "A", "A", "A", "B", "B"])
    x = np.array([[3.0, 4.0, 1.0, 2.0, 0.0, 5.0],        # A: 4 wins; B: 1 loss
                  [1.0, 1.0, 1.0, 1.0, 1.0, 1.0],        # ties: 0.5
                  [np.nan, np.nan, np.nan, 2.0, 0.0, 5.0]])  # covers 1 of 5 pairs
    auc, pairs = tagstats.pair_auc(x, pos, strata)
    assert pairs == 5
    assert auc[0] == pytest.approx(0.8) and auc[1] == 0.5 and np.isnan(auc[2])
    assert tagstats.pair_auc(x, pos, strata, min_cover=0.2)[0][2] == 0.0
    # Pairs across strata don't count: B's high values would beat A's otherwise.
    x2 = np.array([[1.0, 2.0, 1.0, 2.0, 10.0, 10.0]])
    pos2 = np.array([True, False, True, False, True, False])
    strata2 = np.array(["A", "A", "A", "A", "B", "B"])
    assert tagstats.pair_auc(x2, pos2, strata2)[0][0] == pytest.approx((0 + 0.5) / 5)


def test_chance_and_bootstrap():
    rng = np.random.default_rng(1)
    n = 40
    pos = np.arange(n) < 10
    strata = np.where(np.arange(n) % 2 == 0, "A", "B")
    good = pos + rng.normal(0, 0.3, n)
    x = np.vstack([good, rng.normal(size=(20, n))])
    auc, _ = tagstats.pair_auc(x, pos, strata)
    null = tagstats.chance(x, pos, strata, 200, rng)
    assert auc[0] > 0.95 and (null >= abs(auc[0] - 0.5)).mean() < 0.01
    assert 0.1 < np.quantile(null, 0.95) < 0.45  # the best of 21 noise features
    rules = np.array([f"r{i // 2}" for i in range(n)])
    lo, hi = tagstats.bootstrap(x[:1], pos, strata, rules, 100, rng)[0]
    assert lo <= auc[0] <= hi and lo > 0.8


def test_distinct_best():
    rng = np.random.default_rng(2)
    a = rng.normal(size=30)
    x = np.vstack([a, a * 2 + 0.001, rng.normal(size=30)])
    auc = np.array([0.9, 0.95, 0.7])
    assert tagstats.distinct_best(auc, x, 3) == [1, 2]


def test_report_tags(data_dir, tmp_path, capsys):  # noqa: F811
    scan = tiny_scan(tmp_path)
    labels = Labels()
    for i, run in scan.spec.runs(0, scan.spec.total_slots):
        rule = run.trajectory.rule
        tag = "dense" if rule.startswith("3") else "sparse"
        labels.set_marks(run.trajectory.key, {"texture": tag}, run=f"tiny:{i}")
    con = Catalog().connect()
    table = features.load(con, "tiny")
    assert len(table) == 8 and "activity.mean" in table.names
    assert np.nanmin(table.ranks) > 0 and np.nanmax(table.ranks) < 1
    tags = tagstats.tag_sets(con, table)
    comps = tagstats.comparisons(table, tags)
    assert [(c.aspect, c.tag, c.n_pos, c.n_neg) for c in comps] == [
        ("texture", "dense", 4, 4), ("texture", "sparse", 4, 4)]

    out = tmp_path / "r.html"
    assert main(["report", "tags", "--scan", "tiny", "-o", str(out), "--shuffles", "20",
                 "--draws", "10"]) == 0
    text = out.read_text()
    assert "Tags and metrics: scan tiny" in text and "dense" in text and "#/view?key=" in text
    capsys.readouterr()
    assert main(["report", "tags", "--scan", "tiny", "--json", "--shuffles", "20",
                 "--draws", "10"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [t["tag"] for t in data["tags"]] == ["dense", "sparse"]
    assert data["tags"][0]["best"] and data["tags"][0]["runs"] == 4
    with pytest.raises(ValueError, match="No runs in scan"):
        features.load(con, "nope")
