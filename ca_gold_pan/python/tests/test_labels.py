"""Tests of labels: the aspect vocabulary, tags, comments, observations at steps, compaction,
checks and the migration from marks of values and notes."""

import csv

import pytest

from ca_gold_pan.labels import (COMMENT_COLUMNS, DEFAULT_ASPECTS, Labels, LabelsError,
                                MARK_COLUMNS, normalize_tag, parse_aspects, parse_tags,
                                parse_target)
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


def tags_of(marks):
    return {(m.target, m.aspect, m.author, m.step): m.tags for m in marks}


def test_default_aspects():
    aspects = parse_aspects(DEFAULT_ASPECTS, "default")
    assert [a.name for a in aspects] == ["overall", "moving_structures", "texture", "dynamics", "periods"]
    assert all(a.status == "active" for a in aspects)


@pytest.mark.parametrize("text, message", [
    ("[]", "non-empty list"),
    ("- name: x\n", "missing doc"),
    ("- {name: x, doc: d, since: 2026-12-12, status: active, extra: 1}", "unknown extra"),
    ("- {name: x, doc: d, zero: z, one: o, since: 2026-12-12, status: active}", "migrate"),
    ("- {name: Big, doc: d, since: 2026-12-12, status: active}", "lower case"),
    ("- {name: activity, doc: d, since: 2026-12-12, status: active}", "taken by a run column"),
    ("- {name: tags, doc: d, since: 2026-12-12, status: active}", "taken"),
    ("- {name: x, doc: d, since: 2026-12-12, status: maybe}", "status"),
    ("- {name: x, doc: d, since: 2026-12-12, status: active}\n"
     "- {name: x, doc: d, since: 2026-12-12, status: active}", "twice"),
])
def test_aspect_errors(text, message):
    with pytest.raises(LabelsError, match=message):
        parse_aspects(text, "aspects.yaml")


def test_tags():
    assert normalize_tag("  HV Glider ") == "hv-glider"
    assert normalize_tag("snake_case") == "snake-case"
    assert normalize_tag("period=2") == "period=2"
    assert parse_tags("b, a,,a , C d") == ("a", "b", "c-d")
    assert parse_tags(["x", "x"]) == ("x",)
    for bad in ("-x", "a,b", "a/b", "ä", ""):
        with pytest.raises(LabelsError):
            normalize_tag(bad)


def test_targets():
    key = "3n:0-21--01200120012|" + "a" * 64 + "|20x16|7"
    t = parse_target(key)
    assert (t.rule, t.width, t.height, t.seed) == ("3n:0-21--01200120012", 20, 16, 7)
    assert t.key == key
    for bad in ("x", "2n:00-100000|abc|64|1", "2n:00-100000|abc|64x64|s", "bad|abc|64x64|1"):
        with pytest.raises(LabelsError):
            parse_target(bad)


def test_set_change_remove(labels):
    labels.set_marks(labels.target, {"overall": "fireworks, seen", "texture": ["maze"]},
                     run="s:1")
    labels.set_marks(labels.target, {"overall": "rich-dynamics"})
    labels.set_marks(labels.other, {"overall": "seen"}, author="bob")
    labels.set_marks(labels.target, {"texture": "chaotizes"}, step=1300)
    labels.remove_marks(labels.target, ["texture"])
    assert tags_of(labels.current()) == {
        (labels.target, "overall", "alice", None): ("rich-dynamics",),
        (labels.other, "overall", "bob", None): ("seen",),
        (labels.target, "texture", "alice", 1300): ("chaotizes",)}
    log = labels.log()
    assert len(log) == 6
    assert log[0].tags == ("fireworks", "seen") and log[0].run == "s:1"
    assert log[-1].tags == () and log[-1].step is None
    # Times strictly increase in file order, even within one call.
    times = [m.time for m in log]
    assert times == sorted(times) and len(set(times)) == len(times)
    # Removing a mark that isn't there is an error; another author's mark isn't yours;
    # a mark at a step is another mark.
    with pytest.raises(LabelsError, match="No mark"):
        labels.remove_marks(labels.target, ["texture"])
    with pytest.raises(LabelsError, match="No mark"):
        labels.remove_marks(labels.other, ["overall"])
    labels.remove_marks(labels.target, ["texture"], step=1300)
    # A removed mark can be set again.
    labels.set_marks(labels.target, {"texture": "maze"})
    assert tags_of(labels.current())[(labels.target, "texture", "alice", None)] == ("maze",)
    assert labels.check() == []
    assert [(v["tag"], v["targets"]) for v in labels.vocabulary()] == [
        ("maze", 1), ("rich-dynamics", 1), ("seen", 1)]


def test_comments_and_related(labels):
    big = labels.target.replace("|64x64|", "|500x500|")
    labels.set_marks(big, {"overall": "chaotizes"}, step=1300)
    labels.set_marks(labels.target, {"overall": "torch"}, step=2000)
    labels.set_marks(labels.target, {"overall": "torch"})
    labels.set_marks(labels.other, {"overall": "seen"})             # another seed
    related = labels.related_marks(labels.target)
    assert {(m.target, m.step) for m in related} == {(big, 1300), (labels.target, 2000)}
    labels.set_comment(labels.target, " grows slowly ")
    labels.set_comment(labels.target, "dies at 64", author="bob")
    labels.set_comment(labels.target, "grows slowly, then dies")
    assert {(c.author, c.text) for c in labels.comments_of(labels.target)} == {
        ("alice", "grows slowly, then dies"), ("bob", "dies at 64")}
    labels.set_comment(labels.target, "", author="bob")
    assert [c.author for c in labels.comments_of(labels.target)] == ["alice"]
    with pytest.raises(LabelsError, match="No comment"):
        labels.set_comment(labels.target, "", author="bob")
    with labels.comments_path.open() as f:
        assert tuple(next(csv.reader(f))) == COMMENT_COLUMNS
    assert labels.check() == []


def test_files_created_on_first_mark(labels):
    assert not labels.root.exists()
    assert [a.name for a in labels.aspects()] == ["overall", "moving_structures", "texture", "dynamics", "periods"]
    labels.set_marks(labels.target, {"overall": "seen"})
    assert labels.aspects_path.read_text() == DEFAULT_ASPECTS
    with labels.marks_path.open() as f:
        rows = list(csv.reader(f))
    assert tuple(rows[0]) == MARK_COLUMNS and len(rows) == 2


def test_invalid_marks(labels):
    with pytest.raises(LabelsError, match="Unknown aspect"):
        labels.set_marks(labels.target, {"bogus": "x"})
    with pytest.raises(LabelsError, match="Invalid tag"):
        labels.set_marks(labels.target, {"overall": "a/b"})
    with pytest.raises(LabelsError, match="not in the store"):
        labels.set_marks("2n:00-100000|" + "0" * 64 + "|64x64|1", {"overall": "x"})
    with pytest.raises(LabelsError, match="Invalid target"):
        labels.set_marks("nonsense", {"overall": "x"})
    with pytest.raises(LabelsError, match="Invalid author"):
        labels.set_marks(labels.target, {"overall": "x"}, author="a b")
    with pytest.raises(LabelsError, match="step"):
        labels.set_marks(labels.target, {"overall": "x"}, step=-1)
    labels.ensure_files()
    labels.aspects_path.write_text(DEFAULT_ASPECTS.replace(
        "partition).\n  since: 2026-12-12\n  status: active",
        "partition).\n  since: 2026-12-12\n  status: retired"))
    with pytest.raises(LabelsError, match="retired"):
        labels.set_marks(labels.target, {"overall": "x"})
    assert labels.log() == []


def test_compact(labels):
    labels.set_marks(labels.target, {"overall": "a", "texture": "b"})
    labels.set_marks(labels.target, {"overall": "c"})
    labels.remove_marks(labels.target, ["texture"])
    labels.set_marks(labels.other, {"overall": "d"})
    labels.set_comment(labels.target, "one")
    labels.set_comment(labels.target, "two")
    current = labels.current()
    assert labels.compact() == (7, 3)
    assert labels.log() == current
    assert [c.text for c in labels.comments_log()] == ["two"]
    assert labels.check() == []


def test_check_reports_problems(labels):
    labels.set_marks(labels.target, {"overall": "seen"})
    good = labels.marks_path.read_text().splitlines()[1]
    with labels.marks_path.open("a") as f:
        f.write(good + "\n")                                     # time not increasing
        f.write(good.replace(",overall,", ",bogus,") + "\n")     # unknown aspect
        f.write(good.replace(",seen,", ",Bad/Tag,") + "\n")      # bad tag
        f.write(good.replace(",seen,", ',"b,a",') + "\n")        # not the stored form
        f.write("x,y\n")                                         # wrong field count
    problems = "\n".join(labels.check())
    for part in ("not after", "unknown aspect", "Invalid tag", "stored form", "2 fields"):
        assert part in problems
    with pytest.raises(LabelsError):
        labels.log()


OLD_ASPECTS = """\
# The aspect vocabulary of marks (see ca_gold_pan/python/ca_gold_pan/labels.py).
# Each aspect: name (lower case, digits, _; it becomes a column), doc, zero and one (what
# the ends of the scale [0, 1] mean), since (date), status (active or retired; retired
- name: overall
  doc: How interesting the run is, all things considered.
  zero: Nothing to see (frozen, empty, uniform noise, a trivial cycle).
  one: Worth showing to someone.
  since: 2026-12-12
  status: active
- name: texture
  doc: Own words.
  zero: Uniform, empty or plain noise.
  one: Rich, structured texture.
  since: 2026-12-12
  status: active
"""


def test_migrate(labels):
    labels.root.mkdir(parents=True)
    labels.aspects_path.write_text(OLD_ASPECTS)
    t, o = labels.target, labels.other
    labels.legacy_marks_path.write_text(
        "target,aspect,value,author,time,run,note\n"
        f"{t},overall,0.8,alice,2026-12-13T10:00:00.000001+00:00,s:1,fractal-filler 1\n"
        f'{t},texture,0.6,alice,2026-12-13T10:00:00.000002+00:00,s:1,"maze, Islands"\n'
        f"{o},overall,0.3,alice,2026-12-13T10:00:00.000003+00:00,,\n"
        f"{o},texture,0.5,bob,2026-12-13T10:00:00.000004+00:00,,x\n"
        f"{o},texture,,bob,2026-12-13T10:00:00.000005+00:00,,\n"
        f"{t},overall,0.9,alice,2026-12-13T10:00:00.000006+00:00,s:1,pulsar\n")
    with pytest.raises(LabelsError, match="migrate"):
        labels.log()
    assert "migrate" in labels.check()[0]
    marks, report = labels.migration()
    assert len(report) == 3 and labels.legacy_marks_path.exists()        # a dry run
    labels.migrate()
    assert tags_of(labels.current()) == {
        (t, "overall", "alice", None): ("pulsar",),
        (t, "texture", "alice", None): ("islands", "maze"),
        (o, "overall", "alice", None): ("seen",)}
    assert [m.time for m in labels.log()] == sorted(m.time for m in labels.log())
    assert labels.log()[0].run == "s:1"
    assert not labels.legacy_marks_path.exists() and labels.archived_marks_path.exists()
    text = labels.aspects_path.read_text()
    assert "zero" not in text and "one:" not in text and "doc: Own words." in text
    assert "doc: The run as a whole" in text
    assert [a.name for a in labels.aspects()] == ["overall", "texture"]
    assert labels.check() == []
    with pytest.raises(LabelsError, match="Nothing to migrate"):
        labels.migrate()
