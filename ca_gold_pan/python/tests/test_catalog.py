"""Tests of the catalog (views over scans and labels), paginated queries, and the commands
mark, marks, aspects, labels, sql, catalog."""

import io
import json

import duckdb
import numpy as np
import pytest

import _ca_gold_pan as core

from ca_gold_pan import scan as scan_mod
from ca_gold_pan.catalog import Catalog, query
from ca_gold_pan.cli import main
from ca_gold_pan.labels import Labels
from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore

TINY = """\
name: {name}
rules:
  - code: 2n:00-100000
  - code: 3n:0-21--01200120012
flip_sym: canonical
inits: [pixel-1, fill-uniform]
sizes: [16]
seeds: 1..2
protocol:
  steps: 12
  time_bins: 4
  metrics: {metrics}
"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CA_GOLD_PAN_AUTHOR", "alice")
    return tmp_path / "data"


def tiny_scan(tmp_path, name="tiny", metrics="all", **kwargs) -> scan_mod.ScanDir:
    path = tmp_path / f"{name}.yaml"
    path.write_text(TINY.format(name=name, metrics=metrics))
    return scan_mod.start(path, RecipeStore(), threads=2, show_progress=False, **kwargs)


def rows(con, sql, params=None):
    return con.sql(sql, params=params).fetchall()


def test_empty_data_dir(data_dir):
    con = Catalog().connect()
    for view in ("runs", "runs_marked", "scans", "marks", "marks_log", "marks_wide"):
        assert rows(con, f"SELECT count(*) FROM {view}") == [(0,)]
    assert rows(con, "SELECT name FROM aspects") == [
        ("overall",), ("moving_structures",), ("texture",), ("dynamics",), ("periods",)]
    # runs has every registered column even without scans.
    names = [r[0] for r in rows(con, "DESCRIBE runs")]
    assert names[:2] == ["scan", "run_index"] and "activity" in names and "trajectory" in names
    assert names[-3:] == ["state_count", "count_self", "nochange_share"]


def test_runs_and_scans(data_dir, tmp_path):
    a = tiny_scan(tmp_path, "a")
    b = tiny_scan(tmp_path, "b", metrics="[activity]", unit_slots=3, max_units=2)
    con = Catalog().connect()
    # Union by name: scan b has fewer columns; missing ones are NULL.
    assert rows(con, "SELECT scan, count(*), count(state_entropy) FROM runs GROUP BY scan "
                     "ORDER BY scan") == [("a", 8, 8), ("b", 6, 0)]
    # state_count and count_self come from the rule code.
    for rule, n, count_self in rows(con, "SELECT DISTINCT rule, state_count, count_self FROM runs"):
        assert (n, count_self) == tuple(core.parse_rule_code(rule)[:2])
    assert rows(con, "SELECT DISTINCT state_count FROM runs ORDER BY 1") == [(2,), (3,)]
    # nochange_share: the share of '-' entries of the table.
    for rule, share in rows(con, "SELECT DISTINCT rule, nochange_share FROM runs"):
        table = rule.split(":")[1]
        assert share == pytest.approx(table.count("-") / len(table))
    assert rows(con, "SELECT list_transform([NULL, 0, 0.005, 0.03, 0.1, 0.5], "
                     "lambda x: activity_band(x))") == [([None, "0", "<0.01", "<0.05", "<0.2",
                                                         ">=0.2"],)]
    # The trajectory column equals spec.Trajectory.key of each run.
    expected = sorted((i, r.trajectory.key) for i, r in a.spec.runs(0, a.spec.total_slots))
    assert rows(con, "SELECT run_index, trajectory FROM runs WHERE scan = 'a' "
                     "ORDER BY run_index") == expected
    scans = {r[0]: r for r in rows(con, "SELECT name, units, units_done, runs, status, "
                                        "index_slots FROM scans")}
    assert scans["a"] == ("a", a.spec.units, a.spec.units, 8, "finished", a.spec.total_slots)
    assert scans["b"][1:5] == (b.spec.units, 2, 6, "running or crashed")
    assert scans["b"][1] == scan_mod.ScanDir("b").spec.units == 3


def test_state_count_and_count_self(data_dir, tmp_path):
    """Two-digit state counts and rules counting the cell itself (`s`)."""
    table = [(i * 7) % 12 for i in range(core.required_map_size(12, True))]
    code = core.rule_code(12, True, np.array(table, dtype=np.uint8))
    path = tmp_path / "s12.yaml"
    path.write_text(TINY.format(name="s12", metrics="[activity]")
                    .replace("  - code: 2n:00-100000\n  - code: 3n:0-21--01200120012\n",
                             f"  - code: {code}\n  - code: 2n:00-100000\n"))
    scan_mod.start(path, RecipeStore(), threads=2, show_progress=False)
    con = Catalog().connect()
    assert rows(con, "SELECT state_count, count_self, count(*) FROM runs GROUP BY ALL "
                     "ORDER BY 1") == [(2, False, 4), (12, True, 4)]


def test_marks_views(data_dir, tmp_path):
    scan = tiny_scan(tmp_path)
    labels = Labels()
    t0 = scan.spec.run_at(0).trajectory.key
    t1 = scan.spec.run_at(1).trajectory.key
    labels.set_marks(t0, {"overall": "fireworks", "texture": "maze,islands"}, run="tiny:0")
    labels.set_marks(t0, {"overall": "torch"})
    labels.set_marks(t0, {"overall": "seen"}, author="bob")
    labels.set_marks(t0, {"texture": "chaotizes"}, step=1300)
    labels.set_marks(t1, {"texture": "x"})
    labels.remove_marks(t1, ["texture"])
    con = Catalog().connect()
    assert rows(con, "SELECT count(*) FROM marks_log") == [(7,)]
    key = repr
    assert sorted(rows(con, "SELECT target, aspect, author, step, tags FROM marks"), key=key) == sorted(
        ((m.target, m.aspect, m.author, m.step, list(m.tags)) for m in labels.current()), key=key)
    assert rows(con, "SELECT run, tags FROM marks_log WHERE list_contains(tags, 'torch')") == [
        ("", ["torch"])]
    wide = rows(con, "SELECT overall, texture, moving_structures, tags, mark_count, "
                     "mark_authors FROM marks_wide WHERE target = ?", [t0])
    assert wide == [(["seen", "torch"], ["islands", "maze"], None,
                     ["islands", "maze", "seen", "torch"], 4, ["alice", "bob"])]
    assert rows(con, "SELECT tag, targets FROM tag_vocabulary WHERE tag = 'maze'") == [("maze", 1)]
    assert rows(con, "SELECT count(*) FROM tags_long") == [(5,)]
    marked = rows(con, "SELECT run_index, overall, observations FROM runs_marked "
                       "WHERE mark_count IS NOT NULL")
    assert marked == [(0, ["seen", "torch"], "texture: chaotizes (16x16, step 1300)")]
    # Other sizes of the same rule, recipe and seed are related observations; comments.
    t = scan.spec.run_at(0).trajectory
    other_size = Trajectory(t.rule, t.init_recipe, 500, 500, t.seed).key
    labels.set_marks(other_size, {"overall": "collapses"})
    labels.set_comment(t0, "nice")
    labels.set_comment(t0, "meh", author="bob")
    con = Catalog().connect()
    got = rows(con, "SELECT observations, comment FROM runs_marked WHERE run_index = 0")
    assert got == [("texture: chaotizes (16x16, step 1300) | overall: collapses (500x500)",
                    "alice: nice | bob: meh")]
    assert rows(con, "SELECT count(*) FROM comments") == [(2,)]
    # A labelled trajectory without a scan run is a row of runs_marked too (scan, run_index
    # and metrics NULL; spec columns from its key); so is one with only a comment.
    commented = Trajectory(t.rule, t.init_recipe, 300, 200, t.seed).key
    labels.set_comment(commented, "only a comment")
    con = Catalog().connect()
    name = RecipeStore().name_of(t.init_recipe)
    assert sorted(rows(con, "SELECT trajectory, rule, init_name, width, height, seed, state_count "
                            "FROM unscanned_trajectories"), key=repr) == sorted(
        [(k, t.rule, name, w, h, t.seed, 2) for k, w, h in ((other_size, 500, 500),
                                                                  (commented, 300, 200))], key=repr)
    got = rows(con, "SELECT scan, run_index, width, overall, comment, observations, mark_count "
                    "FROM runs_marked WHERE scan IS NULL ORDER BY width")
    small = ("overall: torch (16x16) | overall: seen (16x16) | texture: islands,maze (16x16) | "
             "texture: chaotizes (16x16, step 1300)")
    assert got == [(None, None, 300, None, "alice: only a comment",
                    small + " | overall: collapses (500x500)", None),
                   (None, None, 500, ["collapses"], None, small, 1)]
    assert rows(con, "SELECT count(*) FROM runs_marked") == [(10,)]        # 8 runs + 2
    # The vocabulary decides the columns: a new aspect is a new column, retired ones go.
    labels.aspects_path.write_text(labels.aspects_text().replace("status: active\n- name: texture",
                                                                 "status: retired\n- name: texture")
                                   + "- {name: growth, doc: d, since: 2026-12-12, "
                                     "status: active}\n")
    cols = [r[0] for r in rows(Catalog().connect(), "DESCRIBE marks_wide")]
    assert "growth" in cols and "moving_structures" not in cols and "texture" in cols


def test_macros(data_dir):
    con = Catalog().connect()
    xs = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    (got,) = rows(con, "SELECT tail_mean($xs, 0.5), head_mean($xs, 0.5), series_trend($xs), "
                       "tail_mean($xs, 0.01), series_tail($xs, 0.33), "
                       "is_frozen([0.5, 0.1, 0, 0]), is_frozen([0.5, 0, 0, 0.1]), "
                       "is_noise([1, 1, 0.95, 0.95], [0.5, 0.3, 0.01, -0.01])",
                  {"xs": xs})
    assert got == (5.0, 2.0, 4.0, 6.0, [5.0, 6.0], True, False, True)


def test_local_sql_and_db_file(data_dir, tmp_path):
    tiny_scan(tmp_path)
    (data_dir / "local.sql").write_text(
        "CREATE VIEW mine AS SELECT run_index FROM runs WHERE seed = 1;\n")
    con = Catalog().connect()
    assert rows(con, "SELECT count(*) FROM mine") == [(4,)]
    db = tmp_path / "cat.duckdb"
    Catalog().write_db(db)
    with pytest.raises(ValueError, match="exists"):
        Catalog().write_db(db)
    Catalog().write_db(db, force=True)
    with duckdb.connect(str(db), read_only=True) as c:
        assert c.sql("SELECT count(*) FROM runs_marked").fetchall() == [(8,)]
        assert c.sql("SELECT count(*) FROM mine").fetchall() == [(4,)]
    assert list(tmp_path.glob(".cat.duckdb*")) == []
    (data_dir / "local.sql").write_text("CREATE VIEW broken AS SELECT * FROM nowhere;")
    with pytest.raises(ValueError, match="local.sql"):
        Catalog().connect()


def test_query_pages(data_dir, tmp_path):
    tiny_scan(tmp_path)
    con = Catalog().connect()
    page = query(con, "SELECT run_index FROM runs", order_by="run_index DESC", offset=2,
                 limit=3)
    assert page.rows == [(5,), (4,), (3,)]
    assert (page.total, page.first, page.last) == (8, 3, 5)
    assert query(con, "SELECT run_index FROM runs ORDER BY run_index", offset=6,
                 limit=None).rows == [(6,), (7,)]
    end = query(con, "SELECT 1 WHERE false")
    assert (end.rows, end.total, end.first) == ([], 0, 0)
    assert query(con, "SELECT $n AS x", params={"n": 3}).rows == [(3,)]
    js = query(con, "SELECT 'nan'::DOUBLE AS a, [1.5, 'inf'::DOUBLE] AS b, "
                    "TIMESTAMPTZ '2026-12-12 10:00:00+00' AS t").to_json()
    assert js["columns"][0] == {"name": "a", "type": "DOUBLE"}
    assert js["rows"][0][:2] == [None, [1.5, None]] and js["rows"][0][2].startswith("2026")
    # Ties on the sort keys are broken by (scan, run_index), or by all scalar columns.
    tied = query(con, "SELECT scan, run_index, 0 AS k FROM runs", order_by='"k" DESC', limit=None)
    assert [r[1] for r in tied.rows] == list(range(8))
    tied = query(con, "SELECT run_index % 2 AS a, -run_index AS b, [run_index] AS l FROM runs",
                 order_by='"a"', limit=None)
    assert [r[1] for r in tied.rows] == [-6, -4, -2, 0, -7, -5, -3, -1]
    # Without any order (the web UI's default query of a scan), the run key orders the rows;
    # a query's own ORDER BY is kept.
    plain = query(con, "SELECT run_index, scan FROM runs", limit=None)
    assert [r[0] for r in plain.rows] == list(range(8))
    assert [r[0] for r in query(con, "SELECT run_index, scan FROM runs ORDER BY run_index DESC",
                                limit=None).rows] == list(range(7, -1, -1))
    with pytest.raises(ValueError, match="nowhere"):
        query(con, "SELECT * FROM nowhere")
    with pytest.raises(ValueError):
        query(con, "SELECT 1", limit=0)


def test_cli_mark_and_query(data_dir, tmp_path, capsys):
    scan = tiny_scan(tmp_path)
    t2 = scan.spec.run_at(2).trajectory
    assert main(["mark", "tiny:2", "overall=fireworks", "texture=maze,Islands",
                 "--comment", "nice"]) == 0
    assert main(["mark", "tiny:2", "overall=seen"]) == 0
    assert main(["mark", "tiny:2", "--remove", "texture"]) == 0
    assert main(["mark", "tiny:2", "texture=chaotizes", "--step", "1300"]) == 0
    # By trajectory, with the recipe by name: the target has the full recipe id.
    spec = {"rule": t2.rule, "init_recipe": RecipeStore().name_of(t2.init_recipe),
            "width": t2.width, "height": t2.height, "seed": t2.seed}
    assert main(["mark", "--spec", json.dumps(spec), "moving_structures=hv-glider"]) == 0
    capsys.readouterr()

    for bad in (["mark", "tiny:2"], ["mark", "tiny:2", "bogus=x"], ["mark", "tiny:2", "overall=a/b"],
                ["mark", "tiny:2", "overall="], ["mark", "overall=x"],
                ["mark", "tiny:2", "tiny:3", "overall=x"],
                ["mark", "tiny:2", "overall=x", "--remove", "overall"],
                ["mark", "tiny:2", "--remove", "texture"], ["mark", "tiny:999", "overall=x"]):
        assert main(bad) == 2, bad
    capsys.readouterr()

    assert main(["marks", "--run", "tiny:2", "--json"]) == 0
    page = json.loads(capsys.readouterr().out)
    got = {(r[1], r[6]): r[2] for r in page["rows"]}
    assert got == {("overall", None): ["seen"], ("moving_structures", None): ["hv-glider"],
                   ("texture", 1300): ["chaotizes"]} and page["total"] == 3
    assert main(["marks", "--tag", "seen", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert main(["marks", "--log", "--csv"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "target,aspect,tags,author,time,run,step" and len(out) == 7
    assert main(["marks", "--comments", "--json"]) == 0
    assert [r[4] for r in json.loads(capsys.readouterr().out)["rows"]] == ["nice"]
    assert main(["tags", "--json"]) == 0
    assert {r[0] for r in json.loads(capsys.readouterr().out)["rows"]} == {
        "seen", "hv-glider", "chaotizes"}

    # The glossary: entries for tags in use, docs in tag_vocabulary with an example run.
    assert main(["labels", "glossary", "--add-missing"]) == 0
    assert main(["labels", "glossary", "--sort"]) == 0
    assert "already sorted" in capsys.readouterr().err
    labels = Labels()
    text = labels.glossary_path.read_text().replace(
        '- tag: hv-glider\n  doc: ""', "- tag: hv-glider\n  doc: Moves along rows or columns.")
    labels.glossary_path.write_text(text)
    capsys.readouterr()
    assert main(["tags", "--json"]) == 0
    page = json.loads(capsys.readouterr().out)
    assert [c["name"] for c in page["columns"]] == ["tag", "aspect", "targets", "doc", "run",
                                                   "target"]
    row = [r for r in page["rows"] if r[0] == "hv-glider"][0]
    assert row[3] == "Moves along rows or columns." and row[4] is None and row[5] == t2.key
    assert [r[4] for r in page["rows"] if r[0] == "seen"] == ["tiny:2"]
    assert main(["sql", "SELECT tag, doc FROM glossary ORDER BY tag", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == [
        ["chaotizes", ""], ["hv-glider", "Moves along rows or columns."], ["seen", ""]]
    assert main(["labels", "check"]) == 0
    assert "2 glossary entries have an empty doc" in capsys.readouterr().err
    # Renaming: a dry run first, then --apply (marks and the glossary).
    assert main(["labels", "rename-tag", "hv-glider", "hv-ship"]) == 0
    out = capsys.readouterr()
    assert "hv-glider -> hv-ship" in out.out and "Run with --apply" in out.err
    assert labels.vocabulary()[0]["tag"] != "hv-ship"
    assert main(["labels", "rename-tag", "hv-glider", "hv-ship", "--apply"]) == 0
    assert {v["tag"] for v in labels.vocabulary()} == {"seen", "hv-ship", "chaotizes"}
    assert {e.tag: e.renamed_from for e in labels.glossary()}["hv-ship"] == ("hv-glider",)
    assert main(["labels", "rename-tag", "chaotizes", "--aspect", "texture", "--to-aspect",
                 "dynamics", "--apply"]) == 0
    assert {(v["tag"], v["aspect"]) for v in labels.vocabulary()} >= {("chaotizes", "dynamics")}
    assert main(["labels", "rename-tag", "nope", "x"]) == 2
    capsys.readouterr()

    assert main(["sql", "SELECT run_index, overall FROM runs_marked", "--order-by",
                 "overall NULLS LAST, run_index", "--page-size", "3", "--json"]) == 0
    page = json.loads(capsys.readouterr().out)
    assert page["rows"] == [[2, ["seen"]], [0, None], [1, None]] and page["total"] == 8
    assert main(["sql", "SELECT run_index FROM runs ORDER BY run_index", "--page", "3",
                 "--page-size", "3"]) == 0
    captured = capsys.readouterr()
    assert "│         6 │" in captured.out and "rows 7-8 of 8" in captured.err
    query_file = tmp_path / "q.sql"
    query_file.write_text("SELECT count(*) AS n FROM scans")
    assert main(["sql", "-f", str(query_file), "--csv"]) == 0
    assert capsys.readouterr().out == "n\n1\n"
    assert main(["sql", "SELECT * FROM nowhere"]) == 2

    assert main(["aspects", "--json"]) == 0
    assert [a["name"] for a in json.loads(capsys.readouterr().out)] == [
        "overall", "moving_structures", "texture", "dynamics", "periods"]
    assert main(["labels", "check"]) == 0
    assert main(["labels", "compact"]) == 0
    assert "10 lines -> 4" in capsys.readouterr().err
    assert main(["labels", "check"]) == 0


def test_cli_catalog_and_prompt(data_dir, tmp_path, capsys, monkeypatch):
    tiny_scan(tmp_path)
    assert main(["catalog"]) == 0
    assert "CREATE OR REPLACE VIEW runs_marked" in capsys.readouterr().out
    assert main(["catalog", "-o", str(tmp_path / "c.sql"), "--db", str(tmp_path / "c.db")]) == 0
    assert (tmp_path / "c.sql").read_text() == Catalog().render()
    assert main(["catalog", "--db", str(tmp_path / "c.db")]) == 2

    script = ("SELECT run_index\nFROM runs ORDER BY run_index;\n.page-size 3\n.next\n"
              ".format csv\n.page 3\n.bogus\nSELECT nonsense;\n.quit\n")
    monkeypatch.setattr("sys.stdin", io.StringIO(script))
    assert main(["sql"]) == 0
    captured = capsys.readouterr()
    assert "rows 1-8 of 8" in captured.err and "rows 4-6 of 8" in captured.err
    assert "run_index\n6\n7\n" in captured.out
    assert "Unknown command .bogus" in captured.err and "nonsense" in captured.err
