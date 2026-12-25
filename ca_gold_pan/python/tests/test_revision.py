"""Tests of clean revisions for scans (revision.py, vibes/000011 milestone 1)."""

import json
import subprocess

import pytest

import _ca_gold_pan as core

from ca_gold_pan import revision
from ca_gold_pan import scan as scan_mod
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.cli import main
from ca_gold_pan.revision import check as real_check   # before conftest's patch
from ca_gold_pan.store import RecipeStore

from test_catalog import data_dir, tiny_scan, TINY  # noqa: F401  (fixtures)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.email", "t@example.org")
    git(r, "config", "user.name", "t")
    (r / ".gitignore").write_text("build/\n")
    (r / "a.txt").write_text("a\n")
    git(r, "add", ".")
    git(r, "commit", "-qm", "one")
    return r


def describe(repo):
    return git(repo, "describe", "--always", "--abbrev=12")


def test_check(repo, tmp_path):
    head = describe(repo)
    assert real_check(repo, head).clean
    (repo / "build").mkdir()
    (repo / "build" / "x").write_text("ignored\n")
    assert real_check(repo, head).clean
    # built from a modified tree, or without git
    assert "built from a modified tree" in real_check(repo, head + "-dirty").problems[0]
    assert "doesn't know its revision" in real_check(repo, "unknown").problems[0]
    # the tree: modified, untracked
    (repo / "a.txt").write_text("b\n")
    rev = real_check(repo, head)
    assert not rev.clean and "uncommitted changes: a.txt" in rev.problems[0]
    git(repo, "checkout", "-q", "a.txt")
    (repo / "new.py").write_text("x\n")
    assert "new.py" in real_check(repo, head).problems[0]
    (repo / "new.py").unlink()
    # built at another commit
    (repo / "a.txt").write_text("c\n")
    git(repo, "commit", "-qam", "two")
    rev = real_check(repo, head)
    assert rev.problems == [f"the module was built at {head}, the tree is at "
                            f"{describe(repo)}: rebuild"]
    assert rev.log_fields() == {"code_version": head, "tree": describe(repo), "clean": False}
    # no repository
    rev = real_check(tmp_path / "nowhere", head)
    assert rev.tree is None and "can't read the state" in rev.problems[0]


def unclean(monkeypatch, problems=("the tree has uncommitted changes: x",)):
    monkeypatch.setattr(revision, "check", lambda repo=None, code_version=None:
                        revision.Revision(core.code_version(), "t", list(problems)))


def test_scans_refuse_unclean_revisions(data_dir, tmp_path, monkeypatch, capsys):
    unclean(monkeypatch)
    with pytest.raises(ValueError, match="(?s)unclean revision.*uncommitted changes: x"):
        tiny_scan(tmp_path)
    assert not (data_dir / "scans" / "tiny").exists()       # nothing written
    path = tmp_path / "tiny.yaml"
    assert main(["scan", "start", str(path)]) != 0
    assert "--allow-dirty" in capsys.readouterr().err
    # --allow-dirty: runs, logged as unclean, one unit only
    assert main(["scan", "start", str(path), "--allow-dirty", "--max-units", "1",
                 "--unit-slots", "2"]) == 0
    log = [json.loads(x) for x in (data_dir / "scans" / "tiny" / "log.jsonl").open()]
    assert log[0]["event"] == "start" and log[0]["clean"] is False and log[0]["tree"] == "t"
    assert log[0]["expected_runs"] == 8 and log[0]["expected_exact"] is True
    # resume: refused while unclean; clean again it runs
    assert main(["scan", "resume", "tiny"]) != 0
    capsys.readouterr()
    monkeypatch.setattr(revision, "check", lambda repo=None, code_version=None:
                        revision.Revision(core.code_version(), "t", []))
    assert main(["scan", "resume", "tiny"]) == 0
    row = Catalog().connect().sql("SELECT expected_runs, runs, clean FROM scans").fetchall()
    assert row == [(8, 8, False)]       # one session was unclean


def test_resume_needs_the_scans_revision(data_dir, tmp_path, monkeypatch, capsys):
    tiny_scan(tmp_path, unit_slots=2, max_units=1)
    monkeypatch.setattr(revision, "check", lambda repo=None, code_version=None:
                        revision.Revision("other", "other", []))
    with pytest.raises(ValueError, match="A scan runs one revision"):
        scan_mod.resume("tiny", RecipeStore(), threads=1, show_progress=False)
    scan_mod.resume("tiny", RecipeStore(), threads=1, show_progress=False, allow_dirty=True)
    log = [json.loads(x) for x in (data_dir / "scans" / "tiny" / "log.jsonl").open()]
    resumed = [e for e in log if e["event"] == "resume"]
    assert resumed[0]["clean"] is False and resumed[0]["code_version"] == "other"
    row = Catalog().connect().sql("SELECT clean, code_versions FROM scans").fetchall()
    assert row == [(False, sorted([core.code_version(), "other"]))]
    assert "rows record theirs" in capsys.readouterr().err
