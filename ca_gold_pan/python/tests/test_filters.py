"""Tests of result filters, series reductions (catalog macros), presets and `sql --preset`."""

import json

import pytest

from ca_gold_pan.catalog import Catalog, query
from ca_gold_pan.cli import main
from ca_gold_pan.filters import FilterError, apply, parse_filter
from ca_gold_pan.presets import BUILTIN, Preset, PresetError, Presets, ScanSets, substitute_scans

from test_catalog import data_dir, rows, tiny_scan  # noqa: F401  (fixtures)


def test_parse_filter():
    f = parse_filter("  mean( activity ) <= 0.25 ")
    assert (f.column, f.reduce, f.op, f.value, str(f)) == (
        "activity", "mean", "<=", "0.25", "mean(activity) <= 0.25")
    assert parse_filter("comment ~ 'two words'").value == "two words"
    assert parse_filter("rule ~ ^3n:.*0$").value == "^3n:.*0$"
    assert parse_filter("overall IS NOT NULL").op == "not null"
    assert parse_filter("overall is null").op == "is null"
    f = parse_filter("lag_activity[ 2 ] < 0.01")
    assert (f.column, f.index, f.reduce, str(f)) == ("lag_activity", 2, None, "lag_activity[2] < 0.01")
    assert parse_filter("activity[-1] > 0").index == -1
    for bad in ("", "activity", "x >", "bogus(activity) > 1", "x is null 3", "a b = 1",
                "activity[0] > 1", "mean(activity[1]) > 0"):
        with pytest.raises(FilterError):
            parse_filter(bad)


def test_macros_and_filters(data_dir, tmp_path):
    tiny_scan(tmp_path)
    con = Catalog().connect()
    one = lambda sql: rows(con, "SELECT " + sql)[0][0]  # noqa: E731
    assert one("series_first([3.0, 1, 2])") == 3 and one("series_last([3.0, 1, 2])") == 2
    assert one("series_min([3.0, 1, 2])") == 1 and one("series_max([3.0, 1, 2])") == 3
    assert one("series_mean([3.0, 1, 2])") == 2 and one("series_std([3.0, 1, 2])") == 1
    # von Neumann: alternating -> 4 (n/(n-1) scaled), linear trend -> small, constant -> NULL.
    assert one("von_neumann([1.0, 0, 1, 0, 1, 0, 1, 0])") == pytest.approx(7 / 2)
    assert one("von_neumann([1.0, 2, 3, 4, 5, 6, 7, 8])") == pytest.approx(7 / 42)
    assert one("von_neumann([2.0, 2, 2])") is None

    sql = "SELECT * FROM runs ORDER BY run_index"
    total = query(con, sql).total
    assert total == 8
    page = query(con, sql, filters=["rule ~ ^3N", "seed = 1"])
    assert page.total == 2 and {r[page.columns.index("rule")][:2] for r in page.rows} == {"3n"}
    assert query(con, sql, filters=["rule !~ ^3n"]).total == 4
    assert query(con, sql, filters=["count_self = false", "state_count >= 3"]).total == 4
    by_mean = query(con, sql, filters=["mean(activity) > 0"]).total
    assert by_mean == rows(con, "SELECT count(*) FROM runs WHERE list_avg(activity) > 0")[0][0]
    assert query(con, sql, filters=["vn(activity) is null"]).total == rows(
        con, "SELECT count(*) FROM runs WHERE von_neumann(activity) IS NULL")[0][0]
    # Elements of lists: 1-based, negative from the end; their type decides the operators.
    for f, cond in (("activity[1] > 0", "activity[1] > 0"), ("activity[-1] = 0", "activity[-1] = 0"),
                    ("lag_activity[2] <= 0.5", "lag_activity[2] <= 0.5")):
        assert query(con, sql, filters=[f]).total == rows(
            con, f"SELECT count(*) FROM runs WHERE {cond}")[0][0]
    assert query(con, "SELECT ['ab', 'cd'] AS t", filters=["t[2] ~ ^c"]).total == 1
    assert query(con, "SELECT ['ab', 'cd'] AS t", filters=["t[9] is null"]).total == 1
    # The query's own order survives the filter; ORDER BY of the page still applies.
    page = query(con, sql, filters=["seed = 2"], order_by='"run_index" DESC')
    idx = [r[page.columns.index("run_index")] for r in page.rows]
    assert idx == sorted(idx, reverse=True)
    # Values are parameters: a quote is just a character.
    assert query(con, sql, filters=["rule = x' OR 1=1 --"]).total == 0
    for bad, message in (("nosuch > 1", "no column"), ("activity > 1", "reduce it first"),
                         ("mean(rule) > 1", "reduces a series"), ("seed ~ 1", "numbers take"),
                         ("seed > abc", "not a number"), ("rule < x", "text takes"),
                         ("count_self = maybe", "booleans"), ("rule ~ (", "regular expression"),
                         ("seed[1] > 0", "element of a list"), ("activity[2] ~ x", "numbers take")):
        with pytest.raises(FilterError, match=message):
            query(con, sql, filters=[bad])
    with pytest.raises(FilterError, match="result"):
        apply(con, "CREATE TABLE t (x INT)", ["x = 1"])


def test_presets(data_dir, tmp_path):
    store = Presets()
    assert store.own() == [] and store.get("all").builtin
    p = Preset("gliders", "Gliders", "SELECT * FROM runs WHERE scan = $scan\n",
               ["mean(activity) > 0", "rule ~ ^3n"], [{"field": "seed", "dir": "desc"}],
               ["init_hash"])
    path = store.save(p)
    assert path == data_dir / "queries" / "gliders.yaml"
    with pytest.raises(FileExistsError):
        store.save(p)
    store.save(p, overwrite=True)
    back = store.get("gliders")
    assert (back.title, back.sql, back.filters, back.sort, back.hidden, back.builtin) == (
        p.title, p.sql, p.filters, p.sort, p.hidden, False)
    assert back.sql_for("it's") == "SELECT * FROM runs WHERE scan = 'it''s'\n"
    with pytest.raises(PresetError, match="needs exactly one scan"):
        back.sql_for(None)
    assert [x.name for x in store.all()] == [b.name for b in BUILTIN] + ["gliders"]
    for bad in (Preset("Bad Name", "t", "SELECT 1"),
                Preset("x", "t", "SELECT 1", filters=["nonsense"]),
                Preset("x", "t", "SELECT 1", sort=[{"field": "a", "dir": "up"}])):
        with pytest.raises(PresetError):
            store.save(bad)
    (data_dir / "queries" / "broken.yaml").write_text("title: t\nsql: SELECT 1\nextra: 1\n")
    with pytest.raises(PresetError, match="unknown keys extra"):
        store.get("broken")


def test_sql_preset_command(data_dir, tmp_path, capsys):
    tiny_scan(tmp_path)
    Presets().save(Preset("threes", "Threes", "SELECT run_index, rule, seed FROM runs "
                          "WHERE scan = $scan", ["rule ~ ^3n"],
                          [{"field": "run_index", "dir": "desc"}]))
    assert main(["sql", "--preset", "threes", "--scan", "tiny", "--json",
                 "--filter", "seed = 2"]) == 0
    out = json.loads(capsys.readouterr().out)
    idx = [r[0] for r in out["rows"]]
    assert out["total"] == 2 and idx == sorted(idx, reverse=True)
    assert main(["sql", "SELECT count(*) FROM runs WHERE scan = $scan", "--scan", "tiny",
                 "--csv"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "8"
    assert main(["sql", "--preset", "threes"]) != 0
    assert "needs exactly one scan" in capsys.readouterr().err
    # The stratified review preset: every stratum's first run before any second one.
    assert main(["sql", "--preset", "review", "--scan", "tiny", "--json", "--page-size", "0"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["total"] == 8
    assert main(["presets"]) == 0
    assert "threes" in capsys.readouterr().out


def test_scan_set_substitution():
    """`$scans`: the scan set as an SQL list; `$scan`: the one scan of a set of one."""
    many = "SELECT * FROM runs WHERE scan IN $scans"
    assert substitute_scans(many, ["a", "it's", "a"]) == \
        "SELECT * FROM runs WHERE scan IN ('a', 'it''s')"
    assert substitute_scans(many, "a") == "SELECT * FROM runs WHERE scan IN ('a')"
    with pytest.raises(PresetError, match="needs scans"):
        substitute_scans(many, [])
    one = "SELECT * FROM runs WHERE scan = $scan"
    assert substitute_scans(one, ["a"]) == "SELECT * FROM runs WHERE scan = 'a'"
    with pytest.raises(PresetError, match="exactly one scan.*not 2"):
        substitute_scans(one, ["a", "b"])
    assert substitute_scans("SELECT 1", []) == "SELECT 1"
    assert substitute_scans("SELECT '$scansx'", []) == "SELECT '$scansx'"
    p = Preset("x", "t", many)
    assert p.uses_scan and not p.uses_one_scan and p.to_json()["uses_one_scan"] is False


def test_scan_sets(data_dir):
    sets = ScanSets()
    assert sets.all() == {}
    sets.save("pair", ["b", "a", "b", " "])
    sets.save("one", ["c"])
    assert sets.all() == {"one": ["c"], "pair": ["b", "a"]}
    assert (data_dir / "scan_sets.yaml").read_text().startswith("# Named sets")
    for name, scans in (("Bad Name", ["a"]), ("ok", []), ("ok", [" "])):
        with pytest.raises(PresetError):
            sets.save(name, scans)
    sets.delete("one")
    assert list(sets.all()) == ["pair"]
    with pytest.raises(PresetError, match="No scan set"):
        sets.delete("one")
    # not a preset: queries/ stays the presets' own
    assert Presets().own() == []


def test_sql_over_several_scans(data_dir, tmp_path, capsys):
    tiny_scan(tmp_path)
    tiny_scan(tmp_path, name="tiny2")
    assert main(["sql", "SELECT count(*) FROM runs WHERE scan IN $scans", "--scan", "tiny",
                 "--scan", "tiny2", "--csv"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "16"
    assert main(["sql", "--preset", "tagged", "--scan", "tiny", "--scan", "tiny2", "--csv"]) == 0
    capsys.readouterr()
    assert main(["sql", "SELECT * FROM runs WHERE scan = $scan", "--scan", "tiny",
                 "--scan", "tiny2"]) != 0
    assert "exactly one scan" in capsys.readouterr().err
    # every built-in preset over both scans
    con = Catalog().connect()
    for preset in BUILTIN:
        if not preset.uses_one_scan:
            query(con, preset.sql_for(["tiny", "tiny2"]), limit=None)
    page = query(con, Presets().get("all").sql_for(["tiny", "tiny2"]), limit=None)
    assert page.total == 16
