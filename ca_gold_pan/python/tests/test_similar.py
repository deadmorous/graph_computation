"""Similar runs (vibe 000014, A3): the distance, the greedy choice of representatives, and the
reduction in scans (description key `similar`)."""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan import similar
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.scan_spec import DescriptionError
from ca_gold_pan.store import RecipeStore


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def columns(n: int, **changes) -> dict:
    """Columns of n identical runs (4 time bins), with per-run changes {name: [values]}."""
    base = {name: [[0.5] * 4] * n for name in similar.SERIES}
    base.update({"period_hist_final": [[0.1] * 9] * n, "dominant_state_frac_final": [0.5] * n,
                 "ctx_entropy_s2_final": [0.5] * n, "spatial_corr_final": [[0.2] * 5] * n,
                 "shift_match_final": [0.5] * n})
    base.update(changes)
    return base


def test_distance():
    g = similar.groups(columns(2))
    assert similar.distances(g, 0, np.array([1]))[0] == 0
    # A series 0.1 apart in every bin: 0.1; in one of 4 bins: 0.025.
    g = similar.groups(columns(2, activity=[[0.5] * 4, [0.6] * 4]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.1)
    g = similar.groups(columns(2, activity=[[0.5] * 4, [0.6, 0.5, 0.5, 0.5]]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.025)
    # The final-frame values are one group of 17: one of them 0.17 apart gives 0.01.
    g = similar.groups(columns(2, dominant_state_frac_final=[0.5, 0.67]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.01)
    # Spatial correlations (in [-1, 1]) are halved.
    g = similar.groups(columns(2, spatial_corr_d1=[[0.5] * 4, [0.3] * 4]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.1)
    # Missing in one run: 1 per value; in both: 0.
    g = similar.groups(columns(2, extent=[[0.5, 0.5, 0.5, None], [0.5] * 4]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.25)
    g = similar.groups(columns(2, extent=[[0.5, 0.5, 0.5, None], [0.5, 0.5, 0.5, None]]))
    assert similar.distances(g, 0, np.array([1]))[0] == 0
    # The shift-match series (movement) is a group too.
    g = similar.groups(columns(2, shift_match=[[0.9, 0.9, 0.1, 0.1], [0.1] * 4]))
    assert similar.distances(g, 0, np.array([1]))[0] == pytest.approx(0.4)
    # Global cycles are not compared: they are not even read.
    assert "cycle_period" not in similar.COLUMNS


def test_kinds():
    """Runs of spaceship islands are similar only to spaceships of the same period and speed
    (rotated or mirrored ones included), never to runs of other islands; runs without an
    island are all of one kind."""
    islands = [("spaceship", 4, 1, 1), ("spaceship", 4, -1, 1), ("spaceship", 4, 0, 2),
               ("spaceship", 2, 1, 1), ("spaceship", 6, 0, -6), ("spaceship", 6, 6, 0),
               ("grows_line", None, None, None), ("bounded_aperiodic", None, None, None)]
    cols = columns(len(islands))
    for k, name in enumerate(similar.KIND_COLUMNS):
        cols[name] = [v[k] for v in islands]
    g = similar.groups(cols)
    d = similar.distances(g, 0, np.arange(1, len(islands)))
    assert d.tolist() == [0, np.inf, np.inf, np.inf, np.inf, np.inf, np.inf]
    assert similar.distances(g, 4, np.array([5]))[0] == 0          # (0, 6) and (6, 0)
    assert similar.distances(g, 6, np.array([7]))[0] == 0          # two non-spaceships
    assert similar.representatives(g, 0.1).tolist() == [0, 0, 2, 3, 4, 4, 6, 6]
    # Without ship codes (scans before A4), a ship with debris is of the kind of its fastest
    # ship's period and speed.
    assert similar.kind_key("spaceship_debris", 6, 0, -6) == similar.kind_key("spaceship", 6, 6, 0)
    assert similar.kind_key("spaceship_debris", 6, 0, 6) != similar.kind_key("grows_line", *[None] * 3)
    # With ship codes, the ships decide: two worms of the same period and speed differ (runs
    # 39763 and 39823 of islands-examples, A4), the same ship with or without debris does not.
    assert similar.kind_key("spaceship", 6, 0, 6, ["B3:37x10:w"]) != \
        similar.kind_key("spaceship_debris", 6, 0, -6, ["B3:28x10:w"])
    assert similar.kind_key("spaceship", 21, 21, 0, ["B3:23x9:s"]) == \
        similar.kind_key("spaceship_debris", 21, 0, 21, ["B3:23x9:s"])
    cols = columns(3)
    for name, v in zip(similar.KIND_COLUMNS, zip(*[("spaceship", 6, 0, 6)] * 3)):
        cols[name] = list(v)
    cols[similar.SHIPS_COLUMN] = [["a"], ["b"], ["a"]]
    assert similar.representatives(similar.groups(cols), 0.1).tolist() == [0, 1, 0]
    # Without island columns (random fills) all runs may be similar.
    assert similar.representatives(similar.groups(columns(3)), 0.1).tolist() == [0, 0, 0]


def test_representatives_greedy():
    # Activities 0, 0.03, 0.06, 0.09, 0.5 with delta 0.04: run 1 joins 0, run 2 is farther
    # than 0.04 from 0 (so a representative), run 3 joins 2, run 4 is alone.
    acts = [0.0, 0.03, 0.06, 0.09, 0.5]
    g = similar.groups(columns(5, activity=[[a] * 4 for a in acts]))
    assert similar.representatives(g, 0.04).tolist() == [0, 0, 2, 2, 4]
    # Another order, other representatives; the nearest one when several are close.
    assert similar.representatives(g, 0.04, order=[1, 0, 2, 3, 4]).tolist() == [1, 1, 1, 3, 4]
    assert similar.representatives(g, 0.001).tolist() == [0, 1, 2, 3, 4]


FILLERS = """\
name: sim
rules:
  - code: 2n:-------0-
  - code: 3n:00-100-20-0000000
flip_sym: cover
islands: {budget: 200, profiles: [movers, fillers]}
sizes: [32]
protocol:
  steps: 40
  time_bins: 4
  metrics: all
drop_runs: [vanished]
similar: {delta: 0.04, keep: 2}
"""


def write(tmp_path: Path, text: str, name: str = "sim.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def rows_of(scan, kind: str) -> list[dict]:
    path = scan.dull_path if kind == "dull" else scan.unit_path
    return [r for u in range(scan.spec.units) if path(u).exists()
            for r in pq.read_table(path(u)).to_pylist()]


@pytest.mark.parametrize("change, message", [
    ("similar: {keep: 2}", "missing delta"),
    ("similar: {delta: 0}", "expected a number"),
    ("similar: {delta: 0.04, keep: -1}", "expected an integer"),
])
def test_similar_description(tmp_path, change, message):
    text = FILLERS.replace("similar: {delta: 0.04, keep: 2}", change)
    with pytest.raises(DescriptionError, match=message):
        scan_spec.read_description(write(tmp_path, text))


def test_similar_description_needs(tmp_path):
    text = FILLERS.replace("drop_runs: [vanished]\nsimilar: {delta: 0.04, keep: 2}\n",
                           "keep_dull: true\n")
    with pytest.raises(DescriptionError, match="keep_dull: needs drop_runs or similar"):
        scan_spec.read_description(write(tmp_path, text))
    text = FILLERS.replace("metrics: all", "metrics: [activity, global_cycle]").replace(
        "drop_runs: [vanished]\n", "")
    with pytest.raises(DescriptionError, match="similar: needs metrics"):
        scan_spec.read_description(write(tmp_path, text))


def test_similar_scan(data_dir, tmp_path):
    """Kept runs are representatives, pairwise farther than delta; each similar run is within
    delta of its representative, an earlier kept run of its rule and size; at most `keep` per
    representative are stored; counts add up; `scan rules` gives the same table."""
    scan = scan_mod.start(write(tmp_path, FILLERS), RecipeStore(), threads=2,
                          show_progress=False)
    spec = scan.spec
    assert spec.dull_reasons == ("vanished", "similar")
    kept, dull = rows_of(scan, "units"), rows_of(scan, "dull")
    by_index = {r["run_index"]: r for r in kept}
    sim = [r for r in dull if r["dull_reason"] == "similar"]
    assert sim, "the fractal filler's islands give similar runs"
    assert all(r["similar_to"] is None for r in kept)
    assert all(r["similar_runs"] is None and r["similar_to"] is None
               for r in dull if r["dull_reason"] != "similar")
    delta = spec.similar["delta"]

    def g(rows):
        return similar.groups({c: [r[c] for r in rows]
                               for c in similar.COLUMNS + similar.KIND_COLUMNS})

    for r in sim:
        head = by_index[r["similar_to"]]
        assert head["run_index"] < r["run_index"] and head["rule"] == r["rule"]
        assert similar.distances(g([r, head]), 0, np.array([1]))[0] <= delta
    stored = {}
    for r in sim:
        stored[r["similar_to"]] = stored.get(r["similar_to"], 0) + 1
    assert max(stored.values()) <= spec.similar["keep"]
    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'sim' ORDER BY rule_slot").to_arrow_table().to_pylist()
    for rule in rules:
        mine = [r for r in kept if r["rule"] == rule["rule"]]
        if len(mine) > 1:
            gm = g(mine)
            for i in range(len(mine)):
                others = np.array([j for j in range(len(mine)) if j != i])
                assert similar.distances(gm, i, others).min() > delta
        total = sum(r["similar_runs"] for r in mine)
        assert rule["dull_similar"] == total
        assert rule["runs_kept"] == len(mine)
        assert rule["runs"] == rule["runs_kept"] + rule["runs_dull"]
        assert rule["runs"] == rule["stage1_island_kept"]
    # The cap is reached: some similar runs are only counted.
    assert sum(r["similar_runs"] for r in kept) > len(sim)
    units = [e for e in scan.events() if e["event"] == "unit"]
    assert sum(e["dull_tests"]["similar"] for e in units) == sum(r["dull_similar"]
                                                                  for r in rules)

    before = [pq.read_table(scan.rules_path(u)).drop(["code_version"])
              for u in range(spec.units)]
    scan_mod.fill_rules(scan, analysis="none", allow_dirty=True, show_progress=False)
    after = [pq.read_table(scan.rules_path(u)).drop(["code_version"])
             for u in range(spec.units)]
    assert after == before


STAGED = """\
name: sim-staged
rules:
  - code: 2n:-------0-
  - code: 2n:00-100000
flip_sym: cover
inits: [fill-uniform]
sizes: [24]
seeds: 1..6
protocol:
  steps: 40
  time_bins: 4
  metrics: all
similar: {delta: 0.04}
keep_dull: false
stages:
  - when: [{kept: {runs: 2}}]
    inits: [pixel-1]
"""


def test_similar_with_random_fills_and_entry(data_dir, tmp_path):
    """Similar runs among random fills (seeds), not stored with keep_dull false; a later stage
    counts only representatives as kept."""
    scan = scan_mod.start(write(tmp_path, STAGED), RecipeStore(), threads=2,
                          show_progress=False)
    spec = scan.spec
    assert not any(scan.dull_path(u).exists() for u in range(spec.units))
    kept = rows_of(scan, "units")
    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'sim-staged' ORDER BY rule_slot"
    ).to_arrow_table().to_pylist()
    for rule in rules:
        reps1 = [r for r in kept if r["rule"] == rule["rule"]
                 and spec.locate(r["run_index"]).stage == 1]
        assert rule["stage1_kept"] == len(reps1)
        assert rule["stage1_runs"] == 6
        assert 6 - len(reps1) == sum(r["similar_runs"] for r in reps1)
        mine = [r for r in kept if r["rule"] == rule["rule"]]
        assert rule["dull_similar"] == sum(r["similar_runs"] for r in mine)
        assert rule["stage_reached"] == (2 if len(reps1) >= 2 else 1)
