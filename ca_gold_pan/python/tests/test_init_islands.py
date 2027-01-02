# SPDX-FileCopyrightText: 2026 Stepan Orlov
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import math

import pytest

import _ca_gold_pan as core
from ca_gold_pan import cli, init_islands

LIFE = "2n:00-100000"


def test_enumeration():
    codes, last = core.enumerate_islands(3, 1000, (2, 2))
    assert len(codes) == 6 + 9 + 27 + 45 and last == (2, 2)
    assert codes[:3] == ["B0:1x1:1", "B1:1x1:1", "B2:1x1:1"]
    assert len(set(codes)) == len(codes)
    some, last = core.enumerate_islands(3, 10)
    assert some == codes[:10] and last == (1, 1)


def test_life():
    report = init_islands.pre_run(LIFE, 1000, (3, 3))
    assert len(report.codes) == 400 and report.last_complete_box == (3, 3)
    assert sum(report.counts.values()) == 400
    kept = report.rows(kept_only=True)
    ships = [r for r in kept if r["outcome"] == "spaceship"]
    assert len(ships) == 1 and ships[0]["period"] == 4
    assert abs(ships[0]["dx"]) == 1 and abs(ships[0]["dy"]) == 1
    # Methuselahs: slow growth with an active interior.
    assert all(r["growth_speed"] < 0.75 for r in kept if r["outcome"] == "grows_active_interior")
    merged = [r for r in report.rows() if r["outcome"] == "merged"]
    assert merged and all(0 <= r["merged_root"] <= r["merged_into"] < r["ordinal"]
                          for r in merged)


def test_explicit_islands():
    c = core.pre_run_islands(LIFE, ["B0:2x2:11/10", "B0:2x2:11/11", "B0:3x1:111"])
    assert c["outcome"] == ["periodic", "merged", "periodic"]
    assert c["period"] == [1, 0, 2] and c["merged_into"] == [-1, 0, -1]
    assert all(math.isnan(x) for x in c["interior_change"])
    with pytest.raises(ValueError):
        core.pre_run_islands(LIFE, ["B0:2x2:10/00"])
    with pytest.raises(ValueError):
        core.pre_run_islands(LIFE, ["B0:1x1:1"], profiles=["rovers"])


def test_spaceship_debris():
    """Ships leaving still debris (islands-examples runs 39823, 39915 of A3): outcome
    spaceship_debris with the fastest ship's period and shift, the ship codes (each a clean
    spaceship of its own) and the debris cells; debris_steps 0 turns the analysis off."""
    rule = "4n:000000001033300300310----"
    c = core.pre_run_islands(rule, ["B3:2x2:11/22", "B3:4x1:1022", "B3:4x1:2132"])
    assert c["outcome"] == ["spaceship_debris"] * 3 and c["kept"] == [True] * 3
    assert c["period"] == [6, 21, 21] and c["ships"] == [1, 1, 1]
    assert c["debris_cells"] == [2, 4, 2]
    assert c["ship_codes"][1] == c["ship_codes"][2] and len(c["ship_codes"][1]) == 1
    ship = core.pre_run_islands(rule, c["ship_codes"][1])
    assert ship["outcome"] == ["spaceship"] and ship["period"] == [21]
    assert ship["ship_codes"] == [c["ship_codes"][1]]
    off = core.pre_run_islands(rule, ["B3:4x1:1022"], debris_steps=0)
    assert off["outcome"] == ["grows_line"] and off["ship_codes"] == [[]]
    glider = core.pre_run_islands(LIFE, ["B0:3x3:010/001/111"])
    assert glider["ships"] == [1] and glider["ship_codes"] == [["B0:3x3:001/101/011"]]


def test_fillers():
    # A Sierpinski-like filler: growth at the light speed, the interior settles.
    params = init_islands.PreRunParams(profiles=("fillers",))
    report = init_islands.pre_run("2n:-----1-0-", 100, params=params)
    kept = report.rows(kept_only=True)
    assert kept and all(r["outcome"] == "grows_still_interior" for r in kept)
    assert all(r["interior_change"] <= 0.05 for r in kept)


def test_parse_box():
    assert init_islands.parse_box("3x2") == (3, 2)
    with pytest.raises(ValueError):
        init_islands.parse_box("3")
    with pytest.raises(ValueError):
        init_islands.pre_run(LIFE, 0)


def test_islands_command(capsys):
    assert cli.main(["islands", LIFE, "--budget", "400", "--box", "3x3"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(LIFE) and "spaceship" in out and "B0:3x3:" in out
    assert cli.main(["islands", LIFE, "--budget", "50", "--json", "--all"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 50 and rows[0]["island"] == "B0:1x1:1"
    assert rows[0]["outcome"] == "vanished" and rows[0]["interior_change"] is None
    with pytest.raises(SystemExit):
        cli.main(["islands", LIFE])   # the budget is mandatory


def test_island_recipe(tmp_path, monkeypatch, capsys):
    """`recipe island CODE` stores a recipe giving the field of the preset islands at that
    island's ordinal (the seed), whatever its own seed."""
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    codes, _ = core.enumerate_islands(3, 40)
    ordinal = 37
    assert cli.main(["recipe", "island", codes[ordinal], "--name", "one"]) == 0
    capsys.readouterr()
    hashes = {}
    for init, seed in (("one", 5), ("islands", ordinal)):
        out = tmp_path / f"{init}.jsonl"
        assert cli.main(["run", "--rule", "3n:00-100-20-0000000", "--init", init,
                         "--size", "24", "--seeds", str(seed), "--steps", "5", "--time-bins", "5",
                         "--metrics", "activity", "--flip-sym", "off", "-o", str(out)]) == 0
        hashes[init] = json.loads(out.read_text().splitlines()[0])["init_hash"]
    assert hashes["one"] == hashes["islands"]
    with pytest.raises(ValueError, match="not an island code"):
        init_islands.island_recipe_text("B0:2x2:1,0/2,1")
