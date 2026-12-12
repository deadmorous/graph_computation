"""Tests of labels: the aspect vocabulary, the marks log, current marks, compaction, checks."""

import csv

import pytest

from ca_gold_pan.labels import (DEFAULT_ASPECTS, Labels, LabelsError, MARK_COLUMNS,
                                parse_aspects, parse_target)
from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore


@pytest.fixture
def labels(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CA_GOLD_PAN_AUTHOR", "alice")
    store = RecipeStore()
    recipe = store.resolve("pixel-1")
    labels = Labels(store=store)
    labels.target = Trajectory("2n:00-100000", recipe.id, 64, 64, 1).key
    labels.other = Trajectory("2n:00-100000", recipe.id, 64, 64, 2).key
    return labels


def values(marks):
    return {(m.target, m.aspect, m.author): m.value for m in marks}


def test_default_aspects():
    aspects = parse_aspects(DEFAULT_ASPECTS, "default")
    assert [a.name for a in aspects] == ["overall", "moving_structures", "texture"]
    assert all(a.status == "active" for a in aspects)


@pytest.mark.parametrize("text, message", [
    ("[]", "non-empty list"),
    ("- name: x\n", "missing doc"),
    ("- {name: x, doc: d, zero: z, one: o, since: 2026-12-12, status: active, extra: 1}",
     "unknown extra"),
    ("- {name: Big, doc: d, zero: z, one: o, since: 2026-12-12, status: active}",
     "lower case"),
    ("- {name: activity, doc: d, zero: z, one: o, since: 2026-12-12, status: active}",
     "taken by a run column"),
    ("- {name: mark_count, doc: d, zero: z, one: o, since: 2026-12-12, status: active}",
     "taken"),
    ("- {name: x, doc: d, zero: z, one: o, since: 2026-12-12, status: maybe}", "status"),
    ("- {name: x, doc: d, zero: z, one: o, since: 2026-12-12, status: active}\n"
     "- {name: x, doc: d, zero: z, one: o, since: 2026-12-12, status: active}", "twice"),
])
def test_aspect_errors(text, message):
    with pytest.raises(LabelsError, match=message):
        parse_aspects(text, "aspects.yaml")


def test_targets():
    key = "3n:0-21--01200120012|" + "a" * 64 + "|20x16|7"
    t = parse_target(key)
    assert (t.rule, t.width, t.height, t.seed) == ("3n:0-21--01200120012", 20, 16, 7)
    assert t.key == key
    for bad in ("x", "2n:00-100000|abc|64|1", "2n:00-100000|abc|64x64|s", "bad|abc|64x64|1"):
        with pytest.raises(LabelsError):
            parse_target(bad)


def test_set_change_remove(labels):
    labels.set_marks(labels.target, {"overall": 0.8, "texture": 0.3}, run="s:1", note="a, \"b\"")
    labels.set_marks(labels.target, {"overall": 0.6})
    labels.set_marks(labels.other, {"overall": 0.2}, author="bob")
    labels.remove_marks(labels.target, ["texture"])
    assert values(labels.current()) == {(labels.target, "overall", "alice"): 0.6,
                                        (labels.other, "overall", "bob"): 0.2}
    log = labels.log()
    assert len(log) == 5
    assert log[0].note == 'a, "b"' and log[0].run == "s:1"
    assert log[-1].value is None
    # Times strictly increase in file order, even within one call.
    times = [m.time for m in log]
    assert times == sorted(times) and len(set(times)) == len(times)
    # Removing a mark that isn't there is an error; another author's mark isn't yours.
    with pytest.raises(LabelsError, match="No mark"):
        labels.remove_marks(labels.target, ["texture"])
    with pytest.raises(LabelsError, match="No mark"):
        labels.remove_marks(labels.other, ["overall"])
    # A removed mark can be set again.
    labels.set_marks(labels.target, {"texture": 1})
    assert values(labels.current())[(labels.target, "texture", "alice")] == 1.0
    assert labels.check() == []


def test_files_created_on_first_mark(labels):
    assert not labels.root.exists()
    assert [a.name for a in labels.aspects()] == ["overall", "moving_structures", "texture"]
    labels.set_marks(labels.target, {"overall": 0})
    assert labels.aspects_path.read_text() == DEFAULT_ASPECTS
    with labels.marks_path.open() as f:
        rows = list(csv.reader(f))
    assert tuple(rows[0]) == MARK_COLUMNS and len(rows) == 2


def test_invalid_marks(labels):
    with pytest.raises(LabelsError, match="Unknown aspect"):
        labels.set_marks(labels.target, {"bogus": 0.5})
    with pytest.raises(LabelsError, match=r"\[0, 1\]"):
        labels.set_marks(labels.target, {"overall": 1.5})
    with pytest.raises(LabelsError, match="not in the store"):
        labels.set_marks("2n:00-100000|" + "0" * 64 + "|64x64|1", {"overall": 0.5})
    with pytest.raises(LabelsError, match="Invalid target"):
        labels.set_marks("nonsense", {"overall": 0.5})
    with pytest.raises(LabelsError, match="Invalid author"):
        labels.set_marks(labels.target, {"overall": 0.5}, author="a b")
    labels.ensure_files()
    labels.aspects_path.write_text(DEFAULT_ASPECTS.replace(
        "Worth showing to someone.\n  since: 2026-12-12\n  status: active",
        "Worth showing to someone.\n  since: 2026-12-12\n  status: retired"))
    with pytest.raises(LabelsError, match="retired"):
        labels.set_marks(labels.target, {"overall": 0.5})
    assert labels.log() == []


def test_compact(labels):
    labels.set_marks(labels.target, {"overall": 0.8, "texture": 0.3})
    labels.set_marks(labels.target, {"overall": 0.6})
    labels.remove_marks(labels.target, ["texture"])
    labels.set_marks(labels.other, {"overall": 0.1})
    current = labels.current()
    assert labels.compact() == (5, 2)
    assert labels.log() == current
    assert labels.check() == []


def test_check_reports_problems(labels):
    labels.set_marks(labels.target, {"overall": 0.8})
    good = labels.marks_path.read_text().splitlines()[1]
    target, _, rest = good.partition(",")
    with labels.marks_path.open("a") as f:
        f.write(good + "\n")                                     # time not increasing
        f.write(good.replace(",overall,", ",bogus,") + "\n")     # unknown aspect
        f.write(good.replace(",0.8,", ",2,") + "\n")             # bad value
        f.write("x,y\n")                                         # wrong field count
    problems = "\n".join(labels.check())
    for part in ("not after", "unknown aspect", "[0, 1]", "2 fields"):
        assert part in problems
    with pytest.raises(LabelsError):
        labels.log()
