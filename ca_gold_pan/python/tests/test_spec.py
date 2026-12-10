"""Tests of the strict run spec (trajectory and protocol)."""

import pytest

from ca_gold_pan.spec import Protocol, Trajectory

SPEC = {"rule": "2n:00-100000", "init_recipe": "pixel-1", "width": 64, "height": 48, "seed": 3}


def test_trajectory():
    t = Trajectory.from_json(SPEC)
    assert t.key == "2n:00-100000|pixel-1|64x48|3"
    assert Trajectory.from_json(t.to_json()) == t
    # Records have more columns; from_record ignores them.
    assert Trajectory.from_record(dict(SPEC, activity=[0.5], init_hash=7)) == t
    assert Trajectory.from_json(dict(SPEC, init_hash=7), optional={"init_hash"}) == t


@pytest.mark.parametrize("change, message", [
    ({"colour": 1}, "unknown colour; expected keys: height, init_recipe, rule, seed, width"),
    ({"seed": None}, "seed must be an integer"),
    ({"seed": -1}, "seed must be an integer in"),
    ({"seed": 2**64}, "seed must be an integer in"),
    ({"width": 0}, "width must be"),
    ({"height": True}, "height must be"),
    ({"rule": "2x:00"}, "rule|Rule|code"),
    ({"init_recipe": 5}, "init_recipe must be a string"),
])
def test_trajectory_errors(change, message):
    data = dict(SPEC, **change)
    if change.get("seed", 0) is None:
        data = dict(SPEC, seed=None)
    with pytest.raises(ValueError, match=message):
        Trajectory.from_json(data)


def test_trajectory_missing():
    data = dict(SPEC)
    del data["seed"]
    with pytest.raises(ValueError, match="missing seed"):
        Trajectory.from_json(data)
    with pytest.raises(ValueError, match="missing seed"):
        Trajectory.from_record(data)


def test_protocol():
    p = Protocol.from_json({"steps": 100, "time_bins": 4, "metrics": ["activity"]})
    assert p == Protocol(100, 4, ("activity",))
    assert Protocol.from_json(p.to_json()) == p
    with pytest.raises(ValueError, match="Unknown metrics: nope"):
        Protocol(100, 4, ("nope",))
    with pytest.raises(ValueError, match="missing metrics"):
        Protocol.from_json({"steps": 100, "time_bins": 4})
    with pytest.raises(ValueError, match="steps must be"):
        Protocol.from_json({"steps": 0, "time_bins": 4, "metrics": []})
