"""Tests of the web UI's server: security, the API over a tiny scan, and (where Chrome is
installed) the viewer in headless Chrome against ca::step."""

import base64
import json
import shutil
import socket
import subprocess
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

import _ca_gold_pan as core

from ca_gold_pan import scan as scan_mod
from ca_gold_pan.catalog import Catalog
from ca_gold_pan.labels import Labels
from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore
from ca_gold_pan.ui.server import create_app, hosts

TOKEN = "test-token"
TINY = """\
name: tiny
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
  metrics: all
"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CA_GOLD_PAN_AUTHOR", "alice")
    return tmp_path / "data"


@pytest.fixture
def scan(data_dir, tmp_path):
    path = tmp_path / "tiny.yaml"
    path.write_text(TINY)
    return scan_mod.start(path, RecipeStore(), threads=2, show_progress=False)


@pytest.fixture
def client(data_dir):
    client = TestClient(create_app(TOKEN, ["testserver"]))
    assert client.get(f"/?token={TOKEN}").status_code == 200    # sets the cookie
    return client


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


# ---- security

def test_token_and_host(data_dir):
    client = TestClient(create_app(TOKEN, ["testserver"]))
    assert client.get("/api/session").status_code == 403
    assert client.get("/api/session?token=wrong").status_code == 403
    # The page shell (code, no data) needs no cookie: links from other pages or files open
    # it; everything with data does, and the shell may not be framed.
    shell = client.get("/")
    assert shell.status_code == 200 and "frame-ancestors 'none'" in \
        shell.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    for path in ("/docs", "/openapi.json", "/selftest.html", "/api/scans"):
        assert client.get(path).status_code == 403, path
    assert client.post("/", json={}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example:8765"}).status_code == 403
    r = client.get(f"/api/session?token={TOKEN}&x=1", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/api/session?x=1"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    client.cookies.set("ca_gold_pan_token", TOKEN)
    assert ok(client.get("/api/session"))["author"] == "alice"
    assert client.get("/api/session", headers={"Host": "evil.example:8765"}).status_code == 403
    assert hosts(8765) == ["127.0.0.1:8765", "localhost:8765"]
    assert "access-control-allow-origin" not in client.get("/api/session").headers


def test_pages(client):
    assert "<title>ca_gold_pan" in client.get("/").text
    for path in ("/static/app.js", "/static/viewer.js",
                 "/static/vendor/tabulator/tabulator_esm.min.mjs",
                 "/static/vendor/uplot/uPlot.esm.js"):
        assert client.get(path).status_code == 200, path


# ---- the API

def test_scans_query_columns(client, scan):
    scans = ok(client.get("/api/scans"))
    assert [s["name"] for s in scans] == ["tiny"] and scans[0]["status"] == "finished"
    page = ok(client.post("/api/query", json={
        "sql": "SELECT run_index, seed FROM runs", "offset": 2, "limit": 3,
        "sort": [{"field": "run_index", "dir": "desc"}]}))
    assert page["rows"] == [[5, 2], [4, 1], [3, 2]] and page["total"] == 8
    # Sorting is over the whole result, not one page.
    page = ok(client.post("/api/query", json={
        "sql": "SELECT run_index, seed FROM runs", "limit": 4,
        "sort": [{"field": "seed", "dir": "desc"}, {"field": "run_index", "dir": "asc"}]}))
    assert page["rows"] == [[1, 2], [3, 2], [5, 2], [7, 2]]
    assert client.post("/api/query", json={"sql": "SELECT * FROM nowhere"}).status_code == 400
    assert client.post("/api/query", json={"sql": "SELECT 1", "limit": 0}).status_code == 422
    cols = ok(client.get("/api/columns"))
    assert {"name": "trajectory", "type": "VARCHAR"} in cols["runs"]
    assert "overall" in [c["name"] for c in cols["runs_marked"]]


def test_run_and_trajectory(client, scan):
    r = ok(client.get("/api/run/tiny/3"))
    expected = scan.spec.run_at(3)
    assert r["key"] == expected.trajectory.key and r["row"]["run_index"] == 3
    assert r["labels"] == {"marks": [], "comments": [], "related": []}
    assert client.get("/api/run/tiny/999").status_code == 400
    assert client.get("/api/run/nope/0").status_code == 400
    t = ok(client.get("/api/trajectory", params={"key": r["key"], "run": "tiny:3"}))
    assert t["init_hash_ok"] is True and t["width"] == 16 and t["key"] == r["key"]
    # init_hash (u64) reaches JavaScript as a string when it exceeds 2^53.
    init_hash = scan.find_row(3, ["init_hash"])["init_hash"]
    assert r["row"]["init_hash"] == (str(init_hash) if init_hash > 2**53 - 1 else init_hash)
    assert client.get("/api/trajectory", params={"key": r["key"], "run": "tiny:2"}).status_code == 400
    assert ok(client.get("/api/trajectory", params={"key": r["key"]}))["init_hash_ok"] is None
    n, count_self, table = core.parse_rule_code(expected.rule.code)
    assert (t["state_count"], t["count_self"], t["table"]) == (n, count_self, list(table))

    field = client.get("/api/trajectory/field", params={"key": r["key"], "size": "40x24"})
    store = RecipeStore()
    want = core.initial_state(store.resolved_text(expected.recipe_id), 40, 24, expected.seed, n)
    assert field.content == want.tobytes() and field.headers["x-width"] == "40"

    # A key typed by hand: the recipe by name, resolved to its full id.
    named = f"{expected.rule.code}|{expected.recipe_name}|20x10|{expected.seed}"
    t2 = ok(client.get("/api/trajectory", params={"key": named}))
    assert t2["init_recipe"] == expected.recipe_id and (t2["width"], t2["height"]) == (20, 10)
    assert client.get("/api/trajectory", params={"key": "nonsense"}).status_code == 400

    stepped = core.step_field(expected.rule.code, want, 7)
    check = ok(client.post("/api/trajectory/check", json={
        "key": r["key"], "size": "40x24", "steps": 7,
        "field": base64.b64encode(stepped.tobytes()).decode()}))
    assert check["equal"] is True
    stepped[0, 0] ^= 1
    check = ok(client.post("/api/trajectory/check", json={
        "key": r["key"], "size": "40x24", "steps": 7,
        "field": base64.b64encode(stepped.tobytes()).decode()}))
    assert (check["equal"], check["mismatches"], check["first"]) == (False, 1, [0, 0])


def test_marks(client, scan):
    t = scan.spec.run_at(2).trajectory
    key = t.key
    assert [a["name"] for a in ok(client.get("/api/aspects"))] == [
        "overall", "moving_structures", "texture", "dynamics", "periods"]
    got = ok(client.post("/api/marks", json={
        "target": key, "run": "tiny:2", "tags": {"overall": ["fireworks", "seen"],
                                                 "texture": ["Grainy Dots"]},
        "comment": " nice "}))
    assert sorted((m["aspect"], tuple(m["tags"])) for m in got["marks"]) == [
        ("overall", ("fireworks", "seen")), ("texture", ("grainy-dots",))]
    assert [c["text"] for c in got["comments"]] == ["nice"]
    assert ok(client.get("/api/marks", params={"target": key})) == got
    row = ok(client.get("/api/run/tiny/2"))["row"]
    assert (row["overall"], row["texture"], row["moving_structures"], row["tags"],
            row["comment"]) == (["fireworks", "seen"], ["grainy-dots"], None,
                                ["fireworks", "grainy-dots", "seen"], "alice: nice")
    # Replace, remove (by an empty list or remove), observations at a step, another size.
    ok(client.post("/api/marks", json={"target": key, "tags": {"overall": ["torch"],
                                                               "texture": []}}))
    ok(client.post("/api/marks", json={"target": key, "step": 1300,
                                       "tags": {"texture": ["chaotizes"]}}))
    other = Trajectory(t.rule, t.init_recipe, 500, 500, t.seed).key
    ok(client.post("/api/marks", json={"target": other, "tags": {"overall": ["collapses"]}}))
    got = ok(client.get("/api/run/tiny/2"))
    assert sorted(((m["aspect"], m["step"], tuple(m["tags"])) for m in got["labels"]["marks"]),
                  key=repr) == sorted([("overall", None, ("torch",)),
                                       ("texture", 1300, ("chaotizes",))], key=repr)
    assert [(m["target"], m["tags"]) for m in got["labels"]["related"]] == [
        (other, ["collapses"])]
    row = got["row"]
    assert row["overall"] == ["torch"] and row["texture"] is None and row["mark_count"] == 2
    assert row["observations"] == "texture: chaotizes (16x16, step 1300) | overall: collapses (500x500)"
    ok(client.post("/api/marks", json={"target": key, "comment": ""}))
    assert ok(client.get("/api/marks", params={"target": key}))["comments"] == []
    Labels().glossary_path.write_text("- tag: torch\n  doc: A burning tip.\n  aspect: overall\n"
                                      "- tag: unused\n  doc: \"\"\n  aspect: texture\n")
    assert {v["tag"]: v["doc"] for v in ok(client.get("/api/tags"))} == {
        "torch": "A burning tip.", "chaotizes": "", "collapses": "", "unused": ""}
    assert sorted((v["tag"], v["aspect"]) for v in ok(client.get("/api/tags"))) == [
        ("chaotizes", "texture"), ("collapses", "overall"), ("torch", "overall"),
        ("unused", "texture")]
    assert {v["tag"]: (v["owner"], v["targets"]) for v in ok(client.get("/api/tags"))} == {
        "torch": ("overall", 1), "chaotizes": ("texture", 1), "collapses": ("overall", 1),
        "unused": ("texture", 0)}
    # One aspect per tag: a tag of another aspect is refused (the run view moves it first).
    bad = client.post("/api/marks", json={"target": key, "tags": {"texture": ["torch"]}})
    assert bad.status_code == 400 and "'torch' is an overall tag" in bad.json()["error"]
    for bad in ({"target": key, "tags": {"bogus": ["x"]}},
                {"target": key, "tags": {"overall": ["a/b"]}},
                {"target": key, "remove": ["texture"]},
                {"target": key},
                {"target": key, "tags": {"overall": ["x"]}, "remove": ["overall"]},
                {"target": key, "comment": ""},
                {"target": "nonsense", "tags": {"overall": ["x"]}}):
        assert client.post("/api/marks", json=bad).status_code == 400, bad
    assert len(Labels().log()) == 6


def test_show(client, scan, tmp_path, monkeypatch):
    fake = tmp_path / "gc_visual"
    fake.write_text(f"#!/bin/sh\necho \"$@\" > {tmp_path / 'called'}\n")
    fake.chmod(0o755)
    monkeypatch.setenv("CA_GOLD_PAN_GC_VISUAL", str(fake))
    key = scan.spec.run_at(1).trajectory.key
    path = ok(client.post("/api/show", json={"key": key, "size": "32"}))["path"]
    assert path.endswith("_32x32_s2.gc")
    for _ in range(50):
        if (tmp_path / "called").exists():
            break
        time.sleep(0.05)
    assert (tmp_path / "called").read_text().strip() == path
    monkeypatch.setenv("CA_GOLD_PAN_GC_VISUAL", str(tmp_path / "missing"))
    monkeypatch.setenv("PATH", "")
    assert client.post("/api/show", json={"key": key}).status_code == 400


# ---- the viewer in a browser

def _chrome() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def _page_report(page: str, chrome_dir) -> dict:
    """Serves the UI with the self-test API, opens `page` in headless Chrome (software WebGL,
    so no GPU is needed) and returns the report the page posts."""
    import uvicorn
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(TOKEN, hosts(port), selftest=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    chrome = None
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        chrome = subprocess.Popen(
            [_chrome(), "--headless=new", f"--user-data-dir={chrome_dir}",
             "--no-first-run", "--use-gl=angle", "--use-angle=swiftshader",
             "--enable-unsafe-swiftshader",
             f"http://127.0.0.1:{port}/{page}?token={TOKEN}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(600):
            if app.state.selftest_reports:
                break
            time.sleep(0.1)
        assert app.state.selftest_reports, "no report from the page within 60 s"
        report = app.state.selftest_reports[0]
        print(json.dumps(report))
        return report
    finally:
        if chrome is not None:
            chrome.terminate()
            chrome.wait(10)
        server.should_exit = True
        thread.join(10)


@pytest.mark.skipif(_chrome() is None, reason="no Chrome or Chromium installed")
def test_viewer_in_headless_chrome(data_dir, tmp_path):
    """The page's WebGL stepping equals ca::step."""
    report = _page_report("selftest.html", tmp_path / "chrome")
    assert "error" not in report, report
    assert len(report["checks"]) == 4
    for check in report["checks"]:
        assert check["equal"], json.dumps(check)


@pytest.mark.skipif(_chrome() is None, reason="no Chrome or Chromium installed")
def test_editor_functions_in_headless_chrome(data_dir, tmp_path):
    """field_edit.js: PNG decoding equals image_loader, resizing equals fit_image, round
    trips, brushes, wrapping."""
    report = _page_report("static/editor_selftest.html", tmp_path / "chrome")
    assert "error" not in report, report
    failed = [c for c in report["checks"] if not c["ok"]]
    assert not failed, json.dumps(failed)
    assert len(report["checks"]) >= 40


def test_builtin_presets_run(client, scan):
    """Every built-in preset is valid SQL over the catalog (a broken ORDER BY went unnoticed)."""
    from ca_gold_pan.presets import BUILTIN
    # a marked trajectory without a scan run, so that `unscanned` has rows
    rule, recipe = "2n:00-100000", RecipeStore().resolve("pixel-1").id
    for size in ("40x40", "24x24"):
        ok(client.post("/api/marks", json={"target": f"{rule}|{recipe}|{size}|1",
                                           "tags": {"overall": ["seen"]}}))
    for preset in BUILTIN:
        page = ok(client.post("/api/query", json={"sql": preset.sql_for("tiny")}))
        if preset.name == "unscanned":
            names = [c["name"] if isinstance(c, dict) else c for c in page["columns"]]
            keys = [row[names.index("trajectory")] if isinstance(row, list)
                    else row["trajectory"] for row in page["rows"]]
            assert keys == sorted(keys) and len(keys) == 2


def test_scan_sets_api(client, scan):
    assert ok(client.get("/api/scan_sets")) == []
    sets = ok(client.post("/api/scan_sets", json={"name": "mine", "scans": ["tiny", "gone"]}))
    assert sets == [{"name": "mine", "scans": ["tiny", "gone"], "missing": ["gone"]}]
    assert client.post("/api/scan_sets", json={"name": "Bad", "scans": ["tiny"]}).status_code == 400
    assert client.post("/api/scan_sets", json={"name": "x", "scans": []}).status_code == 400
    assert ok(client.post("/api/scan_sets", json={"name": "mine"})) == []
    assert client.post("/api/scan_sets", json={"name": "mine"}).status_code == 400


def test_filters_and_presets(client, scan):
    sql = "SELECT * FROM runs ORDER BY run_index"
    page = ok(client.post("/api/query", json={"sql": sql, "filters": ["rule ~ ^3n", "seed = 1"],
                                               "sort": [{"field": "run_index", "dir": "desc"}]}))
    assert page["total"] == 2
    bad = client.post("/api/query", json={"sql": sql, "filters": ["activity > 1"]})
    assert bad.status_code == 400 and "reduce it first" in bad.json()["error"]
    assert "vn" in ok(client.get("/api/filters/help"))["reductions"]

    names = [p["name"] for p in ok(client.get("/api/presets"))]
    assert "all" in names and "tagged" in names and "commented" in names
    body = {"name": "mine", "title": "Mine", "sql": "SELECT * FROM runs WHERE scan = $scan",
            "filters": ["seed = 1"], "sort": [{"field": "rule", "dir": "asc"}],
            "hidden": ["init_hash"]}
    ok(client.post("/api/presets", json=body))
    again = client.post("/api/presets", json=body)
    assert again.status_code == 409 and again.json()["exists"]
    ok(client.post("/api/presets", json={**body, "title": "Mine 2", "overwrite": True}))
    mine = [p for p in ok(client.get("/api/presets")) if p["name"] == "mine"][0]
    assert (mine["title"], mine["filters"], mine["hidden"], mine["uses_scan"], mine["builtin"]) \
        == ("Mine 2", ["seed = 1"], ["init_hash"], True, False)
    for bad in ({**body, "name": "all"}, {**body, "name": "Bad name"},
                {**body, "name": "x", "filters": ["nonsense"]}):
        assert client.post("/api/presets", json=bad).status_code == 400, bad


# ---- island recipes (the playground's recipe field takes an island code)

def test_island_recipe(client, data_dir):
    made = ok(client.post("/api/recipes/island", json={"code": "B1:3x2:021/211"}))
    assert made["scratch"] and made["name"] is None
    # The same code gives the same recipe; a stored one is used as it is.
    assert ok(client.post("/api/recipes/island", json={"code": " B1:3x2:021/211 "}))["id"] == made["id"]
    key = f"3n:00-100-20-0000000|{made['id']}|16x16|7"
    field = client.get("/api/trajectory/field", params={"key": key})
    assert field.status_code == 200, field.text
    cells = np.frombuffer(field.content, np.uint8).reshape(16, 16)
    # Offsets 021/211 from background 1 (mod 3), the box centred: rows 1 0 2 and 0 2 2.
    assert (cells != 1).sum() == 5 and cells[7:9, 6:9].tolist() == [[1, 0, 2], [0, 2, 2]]
    bad = client.post("/api/recipes/island", json={"code": "B1:3x2"})
    assert bad.status_code == 400 and "island code" in bad.json()["error"]


def test_dull_run_row(client, tmp_path):
    """A run in dull/ has its row in the run view too (from runs_all), with its dull reason."""
    path = tmp_path / "dull.yaml"
    path.write_text(TINY.replace("name: tiny", "name: tinydull")
                    + "drop_runs: [vanished]\nkeep_dull: true\n")
    scan_mod.start(path, RecipeStore(), threads=2, show_progress=False)
    con = Catalog().connect()
    index = con.sql("SELECT min(run_index) FROM runs_dull WHERE scan = 'tinydull'").fetchall()[0][0]
    assert index is not None
    row = ok(client.get(f"/api/run/tinydull/{index}"))["row"]
    assert row["run_index"] == index and row["dull_reason"] == "vanished"
