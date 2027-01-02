"""Island stages in scans (vibe 000014, A2): the description key `islands`, the slots, the
pre-runs in the scan, the per-rule counts, replay, and stages before and after."""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

import _ca_gold_pan as core

from ca_gold_pan import init_islands
from ca_gold_pan import run as run_mod
from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.scan_spec import DescriptionError, Gap
from ca_gold_pan.store import RecipeStore

GLIDERS = "3n:00-100-20-0000000"     # a glider rule (frog, glider)
LIFE = "2n:00-100000"

ISLANDS = f"""\
name: isl
rules:
  - code: {GLIDERS}
  - code: {LIFE}
flip_sym: cover
islands: {{budget: 60, profiles: [movers, fillers]}}
sizes: [32]
protocol:
  steps: 30
  time_bins: 3
  metrics: all
"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def write(tmp_path: Path, text: str, name: str = "isl.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def unit_rows(scan) -> list[dict]:
    return [r for u in range(scan.spec.units)
            for r in pq.read_table(scan.unit_path(u)).to_pylist()]


@pytest.mark.parametrize("change, message", [
    ("islands: {budget: 60, profiles: [movers, fillers]}", None),
    ("islands: {profiles: [movers]}", "missing budget"),
    ("islands: {budget: 60, profiles: [rovers]}", "unknown profile"),
    ("islands: {budget: 60, box: '3'}", "WIDTHxHEIGHT"),
    ("islands: {budget: 60}\ninits: [fill-uniform]", "exactly one of inits and islands"),
    ("islands: {budget: 60}\nseeds: 1..2", "not with islands"),
    ("islands: {budget: 60, early_share: 2}", "expected a number"),
])
def test_island_description(tmp_path, change, message):
    text = ISLANDS.replace("islands: {budget: 60, profiles: [movers, fillers]}", change)
    if message is None:
        scan_spec.read_description(write(tmp_path, text))
        return
    with pytest.raises(DescriptionError, match=message):
        scan_spec.read_description(write(tmp_path, text))


def test_island_description_needs_inits_or_islands(tmp_path):
    text = ISLANDS.replace("islands: {budget: 60, profiles: [movers, fillers]}\n", "")
    with pytest.raises(DescriptionError, match="exactly one of inits and islands"):
        scan_spec.read_description(write(tmp_path, text))
    text = ISLANDS.replace("islands: {budget: 60, profiles: [movers, fillers]}",
                           "inits: [fill-uniform]")
    with pytest.raises(DescriptionError, match="needed with inits"):
        scan_spec.read_description(write(tmp_path, text))


def test_island_budget_without_a_complete_box(data_dir, tmp_path):
    # At 3 states the first box, 1x1, has 6 islands (3 backgrounds, 2 offsets); at 2, 2.
    desc = scan_spec.read_description(write(tmp_path, ISLANDS.replace("budget: 60", "budget: 4")))
    with pytest.raises(DescriptionError, match="no complete box of islands at 3 states"):
        scan_spec.resolve(desc, RecipeStore())


def test_island_slots(data_dir, tmp_path):
    """The slots are the islands of the complete boxes within the budget, per state count;
    ordinals beyond a state count's islands are gaps; cover adds no flipped recipe; the spec
    survives JSON."""
    spec = scan_spec.resolve(scan_spec.read_description(write(tmp_path, ISLANDS)),
                             RecipeStore())
    counts = {n: len(init_islands.complete_box_codes(n, 60)) for n in (2, 3)}
    assert dict(spec.islands.counts) == counts
    assert counts[2] != counts[3] and max(counts.values()) <= 60
    assert [r.name for r in spec.recipes] == ["islands"]
    assert spec.seeds == list(range(max(counts.values())))
    assert spec.whole_rules and spec.unit_slots % spec.per_rule == 0
    # Complete boxes: the next island of the enumeration has a larger box.
    for n in (2, 3):
        codes, _ = core.enumerate_islands(n, counts[n] + 1)
        box = lambda c: c.split(":")[1]
        assert box(codes[-1]) != box(codes[-2])
    runs = spec.runs(0, spec.total_slots)
    life_slot = 1
    for slot, n in ((0, 3), (1, 2)):
        mine = [r for i, r in runs if i // spec.per_rule == slot]
        assert [r.seed for r in mine] == list(range(counts[n]))
    short = min(counts, key=counts.get)
    with pytest.raises(Gap, match="island ordinal"):
        spec.run_at((1 if short == 2 else 0) * spec.per_rule + counts[short])
    assert spec.expected_runs() == (counts[2] + counts[3], False)
    again = scan_spec.ScanSpec.from_json(spec.to_json())
    assert again.hash() == spec.hash() and again.islands == spec.islands
    # Specs of scans before A4 (vibe 000014) have no debris keys: read as no analysis, with
    # the same hash as before.
    assert spec.islands.params.debris_steps == 256
    old = spec.to_json()
    for key in ("debris_steps", "part_steps"):
        del old["islands"]["params"][key]
    before = scan_spec.ScanSpec.from_json(old)
    assert before.islands.params.debris_steps == 0 and before.to_json() == old


def test_island_scan(data_dir, tmp_path):
    """The runs of a scan with an island stage are those of the kept islands, with the
    pre-run's columns; the per-rule table counts the islands per outcome; runs replay;
    `scan rules` rewrites the same table."""
    store = RecipeStore()
    text = ISLANDS.replace("budget: 60", "budget: 1000")    # the glider is past ordinal 400
    scan = scan_mod.start(write(tmp_path, text), store, threads=2, show_progress=False)
    spec = scan.spec
    rows = unit_rows(scan)
    params = spec.islands.params
    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'isl' ORDER BY rule_slot").to_arrow_table().to_pylist()
    assert len(rules) == 2
    for rule in rules:
        code, slot = rule["rule"], rule["rule_slot"]
        n = core.parse_rule_code(code)[0]
        codes = init_islands.complete_box_codes(n, 1000)
        cols = init_islands.pre_run_codes(code, codes, params)
        kept = [o for o, k in enumerate(cols["kept"]) if k]
        mine = sorted((r for r in rows if r["run_index"] // spec.per_rule == slot),
                      key=lambda r: r["seed"])
        assert [r["seed"] for r in mine] == kept
        for r in mine:
            o = r["seed"]
            assert r["island"] == codes[o] and r["init_name"] == "islands"
            assert r["island_outcome"] == cols["outcome"][o]
            if r["island_outcome"] in ("spaceship", "spaceship_debris"):
                assert (r["island_period"], r["island_dx"], r["island_dy"]) == (
                    cols["period"][o], cols["dx"][o], cols["dy"][o])
                assert r["island_ships"] == cols["ship_codes"][o] != []
            else:
                assert r["island_speed"] == pytest.approx(cols["growth_speed"][o])
                assert r["island_ships"] is None
            assert r["island_debris"] == (cols["debris_cells"][o]
                                          if r["island_outcome"] == "spaceship_debris" else None)
        # The rule's ships: of every island, kept or not, distinct, in ordinal order.
        assert rule["stage1_island_ships"] == list(dict.fromkeys(
            c for ships in cols["ship_codes"] for c in ships))
        assert sum(rule[f"stage1_island_{o}"] for o in init_islands.OUTCOMES) == len(codes)
        for o in init_islands.OUTCOMES:
            assert rule[f"stage1_island_{o}"] == cols["outcome"].count(o)
        assert rule["stage1_island_kept"] == len(kept) == rule["runs"] == rule["runs_kept"]
    # The glider rule has a kept spaceship, listed among the rule's ships.
    assert any(r["island_outcome"] == "spaceship" for r in rows if r["rule"] == GLIDERS)
    assert any(rule["stage1_island_ships"] for rule in rules if rule["rule"] == GLIDERS)
    # The preset ships: one row per rule and ship, the first run with it (a kept one).
    from ca_gold_pan.presets import BUILTIN
    ships = next(p for p in BUILTIN if p.name == "ships")
    got = Catalog().connect().sql(ships.sql_for("isl")).to_arrow_table().to_pylist()
    assert sorted((r["rule"], r["ship"]) for r in got) == sorted(
        (rule["rule"], s) for rule in rules for s in rule["stage1_island_ships"] or [])
    for r in got:
        run = next(x for x in rows if x["run_index"] == r["run_index"])
        assert r["ship"] in run["island_ships"] and r["kept"] >= 1
    units = [e for e in scan.events() if e["event"] == "unit"]
    assert sum(e["islands_kept"]["1"] for e in units) == len(rows)

    # Replay: the run of an index has the same initial state and metrics.
    sample = rows[:3]
    replay = [spec.run_at(r["run_index"]) for r in sample]
    batch = next(iter(run_mod.run_batches(replay[:1], spec.protocol, store, 1)))
    assert int(batch.columns["init_hash"][0]) == sample[0]["init_hash"]
    assert float(batch.columns["activity_mean"][0]) == pytest.approx(sample[0]["activity_mean"])

    before = [pq.read_table(scan.rules_path(u)).drop(["code_version"])
              for u in range(spec.units)]
    scan_mod.fill_rules(scan, analysis="none", allow_dirty=True, show_progress=False)
    after = [pq.read_table(scan.rules_path(u)).drop(["code_version"])
             for u in range(spec.units)]
    assert after == before


STAGED = f"""\
name: isl-staged
rules:
  - code: {GLIDERS}
  - code: {LIFE}
  - code: 3n:111110-012-211111
flip_sym: cover
inits: [fill-uniform]
sizes: [24]
seeds: 1..2
protocol:
  steps: 30
  time_bins: 3
  metrics: all
stages:
  - when: [kept]
    islands: {{budget: 200}}
    sizes: [32]
  - when: [{{kept: {{runs: 3}}}}]
    inits: [pixel-1]
"""


def test_island_stage_between_fill_stages(data_dir, tmp_path):
    """An island stage after a fill stage (entered by kept, so by every rule: no drop tests),
    and a fill stage whose entry needs 3 kept runs: the 2 of stage 1 and at least one kept
    island."""
    scan = scan_mod.start(write(tmp_path, STAGED), RecipeStore(), threads=2,
                          show_progress=False)
    spec = scan.spec
    assert spec.islands is None and spec.stages[0].islands is not None
    assert spec.island_stages() == [2]
    rows = unit_rows(scan)
    stage = {r["run_index"]: spec.locate(r["run_index"]).stage for r in rows}
    assert all((r["island"] is None) == (stage[r["run_index"]] != 2) for r in rows)
    rules = Catalog().connect().sql(
        "SELECT * FROM rules WHERE scan = 'isl-staged' ORDER BY rule_slot"
    ).to_arrow_table().to_pylist()
    reached = set()
    for rule in rules:
        islands_kept = rule["stage2_island_kept"]
        assert rule["stage1_runs"] == 2 and rule["stage2_runs"] == islands_kept
        assert rule["stage_reached"] == (3 if islands_kept >= 1 else 2)
        assert "stage1_island_kept" not in rule     # stage 1 is not an island stage
        reached.add(rule["stage_reached"])
    # The chaotic rule keeps no island, the glider rule keeps some.
    assert reached == {2, 3}


def test_island_run_in_the_ui(data_dir, tmp_path, monkeypatch):
    """An island run opens in the web UI like any run: its row has the island columns and
    the recipe makes its initial field (init_hash)."""
    from fastapi.testclient import TestClient
    from ca_gold_pan.ui.server import create_app
    monkeypatch.setenv("CA_GOLD_PAN_AUTHOR", "alice")
    scan = scan_mod.start(write(tmp_path, ISLANDS.replace("budget: 60", "budget: 1000")),
                          RecipeStore(), threads=2, show_progress=False)
    row = unit_rows(scan)[0]
    client = TestClient(create_app("t", ["testserver"]))
    assert client.get("/?token=t").status_code == 200
    got = client.get(f"/api/run/isl/{row['run_index']}").json()
    assert got["row"]["island"] == row["island"]
    t = client.get("/api/trajectory", params={"key": got["key"],
                                              "run": f"isl:{row['run_index']}"}).json()
    assert t["init_name"] == "islands" and t["seed"] == row["seed"]
    assert t["init_hash_ok"] is True
