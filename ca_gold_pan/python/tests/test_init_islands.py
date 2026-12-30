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
        core.pre_run_islands(LIFE, ["B0:1x1:1"], profile="rovers")


def test_fillers():
    # A Sierpinski-like filler: growth at the light speed, the interior settles.
    params = init_islands.PreRunParams(profile="fillers")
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
