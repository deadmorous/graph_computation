# SPDX-FileCopyrightText: 2026 Stepan Orlov
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import math

import pytest

import _ca_gold_pan as core
from ca_gold_pan import cli, rule_features

LIFE = "2n:00-100000"


def test_life_features():
    (f,) = rule_features.features([LIFE])
    assert f["uniform_next"] == [0, 0]
    assert f["uniform_fixed"] == 1
    assert f["seed_birth_min"][0] == 3 and math.isnan(f["seed_birth_min"][1])
    assert f["still_share"] == pytest.approx([8 / 9, 2 / 9])
    assert len(f["mf_kind"]) == 3 * 2 + 5
    # From the centre, the mean field of Life settles at a live share of about 0.37.
    centre = 3 * 2
    assert rule_features.KINDS[int(f["mf_kind"][centre])] == "fixed"
    s = core.mean_field_series(LIFE, [0.5, 0.5], 100)
    assert s["shares"].shape == (101, 2)
    assert s["shares"][-1][1] == pytest.approx(0.37, abs=0.01)


def test_rules_of_several_state_counts():
    codes = [LIFE, "3n:00000001112222222", "5s:01---00404123430014-2242344011032-213"]
    rows = rule_features.features(codes, threads=2)
    assert [len(r["uniform_next"]) for r in rows] == [2, 3, 5]
    assert [len(r["mf_memory"]) for r in rows] == [11, 14, 20]
    assert rows[1]["seed_birth_min"] == [4, 2, 4]


def test_invalid_code():
    with pytest.raises(ValueError):
        rule_features.features(["2n:00"])


def test_rule_command(capsys):
    assert cli.main(["rule", LIFE]) == 0
    out = capsys.readouterr().out
    assert out.startswith(LIFE) and "centre" in out and "random 4" in out and "far 1" in out
    assert "tilings:" in out

    assert cli.main(["rule", "--json", LIFE, "3n:00000001112222222"]) == 0
    lines = capsys.readouterr().out.splitlines()
    rows = [json.loads(line) for line in lines]
    assert [r["rule"] for r in rows] == [LIFE, "3n:00000001112222222"]
    assert rows[0]["seed_birth_min"] == [3, None]


def test_zebra_tilings_and_frame():
    zebra, swap = rule_features.features(["2n:1111-0001", "2n:111110000"])
    assert zebra["tile_still_example"] == "01" and zebra["tiles_exhaustive"] == 1
    assert swap["frame_monotone"] == 1 and swap["seed_birth_min"] == [5, 4]
