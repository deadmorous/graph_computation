"""The JSON API of the web UI: a thin layer over the M4 backend (catalog, labels, scans,
replays). Every request reads the data directory afresh (a new DuckDB connection with the
catalog), so new scans, units and marks are always seen.

Errors are HTTP 400 with `{"error": message}` (the messages the CLI prints).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

import _ca_gold_pan as core

from ca_gold_pan import gc_export
from ca_gold_pan import init_islands
from ca_gold_pan import run as run_mod
from ca_gold_pan.catalog import Catalog, json_value, query
from ca_gold_pan.filters import BOOL_OPS, NULL_OPS, NUMERIC_OPS, REDUCTIONS, TEXT_OPS
from ca_gold_pan.labels import Labels, default_author, parse_target
from ca_gold_pan.presets import BUILTIN, Preset, Presets, ScanSets
from ca_gold_pan.scan import ScanDir
from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import REPO_ROOT, RecipeStore

MAX_PAGE = 10_000
JS_MAX_SAFE_INTEGER = 2**53 - 1
NO_CHANGE = 255


@dataclass
class Data:
    """The data directory the server works on."""
    root: Path

    @property
    def store(self) -> RecipeStore:
        """The store, falling back to the scratch store (recipes of trial runs)."""
        return RecipeStore.with_scratch(self.root)

    @property
    def labels(self) -> Labels:
        return Labels(self.root / "labels", store=self.store)

    def catalog(self) -> Catalog:
        return Catalog(self.root)

    def scan(self, name: str) -> ScanDir:
        return ScanDir(name, self.root / "scans")


def data(request: Request) -> Data:
    return request.app.state.data


def _connect(request: Request) -> duckdb.DuckDBPyConnection:
    return data(request).catalog().connect()


def js_safe(value):
    """JSON values for JavaScript: integers beyond 2^53 (e.g. init_hash, u64 seeds) as
    strings, since JavaScript numbers would round them."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and abs(value) > JS_MAX_SAFE_INTEGER:
        return str(value)
    if isinstance(value, list):
        return [js_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: js_safe(v) for k, v in value.items()}
    return value


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    rel = con.sql(sql, params=params)
    return [{c: js_safe(json_value(v)) for c, v in zip(rel.columns, row)}
            for row in rel.fetchall()]


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def trajectory_of(d: Data, key: str, size: str | None) -> Trajectory:
    """The trajectory of a key, with the recipe resolved to its full id (names and id
    prefixes are accepted), at another size if given."""
    t = parse_target(key)
    recipe_id = d.store.resolve(t.init_recipe).id
    width, height = run_mod.parse_size(size) if size else (t.width, t.height)
    if width * height > 8192 * 8192:
        raise ValueError(f"Field {width}x{height} is too large for the viewer")
    return Trajectory(t.rule, recipe_id, width, height, t.seed)


def initial_field(d: Data, t: Trajectory) -> np.ndarray:
    n = core.parse_rule_code(t.rule)[0]
    return core.initial_state(d.store.resolved_text(t.init_recipe), t.width, t.height, t.seed, n)


# ---- request bodies

class SortKey(BaseModel):
    field: str
    dir: str = Field(pattern="^(asc|desc)$")


class QueryRequest(BaseModel):
    sql: str
    sort: list[SortKey] = []
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=MAX_PAGE)
    filters: list[str] = []


class PresetRequest(BaseModel):
    name: str
    title: str = ""
    sql: str
    filters: list[str] = []
    sort: list[SortKey] = []
    hidden: list[str] | None = None
    overwrite: bool = False


class MarksRequest(BaseModel):
    target: str
    run: str = ""
    step: int | None = None             # the marks are observations at this step
    tags: dict[str, list[str]] = {}     # aspect -> its tags (replacing the current ones)
    remove: list[str] = []              # aspects whose mark (at `step`) is removed
    comment: str | None = None          # the author's comment; "" removes it


class CheckRequest(BaseModel):
    key: str
    size: str | None = None
    steps: int = Field(ge=0, le=1_000_000)
    field: str      # base64, row-major uint8


class ShowRequest(BaseModel):
    key: str
    size: str | None = None


router = APIRouter(prefix="/api")


@router.get("/session")
def session(request: Request) -> dict:
    d = data(request)
    return {"author": default_author(), "data_dir": str(d.root),
            "selftest": request.app.state.selftest}


@router.get("/scans")
def scans(request: Request) -> list[dict]:
    with _connect(request) as con:
        return _rows(con, "SELECT * FROM scans ORDER BY name")


class ScanSetRequest(BaseModel):
    name: str
    scans: list[str] | None = None      # None: delete the set


@router.get("/scan_sets")
def scan_sets(request: Request) -> list[dict]:
    """Named sets of scans, each with the scans it names that don't exist (`missing`)."""
    d = data(request)
    existing = {p.name for p in (d.root / "scans").iterdir() if p.is_dir()} \
        if (d.root / "scans").is_dir() else set()
    return [{"name": name, "scans": scans, "missing": [s for s in scans if s not in existing]}
            for name, scans in sorted(ScanSets(d.root).all().items())]


@router.post("/scan_sets")
def save_scan_set(body: ScanSetRequest, request: Request) -> list[dict]:
    sets = ScanSets(data(request).root)
    if body.scans is None:
        sets.delete(body.name)
    else:
        sets.save(body.name, body.scans)
    return scan_sets(request)


@router.post("/query")
def run_query(body: QueryRequest, request: Request) -> dict:
    order_by = ", ".join(f"{_quote(k.field)} {k.dir.upper()} NULLS LAST" for k in body.sort)
    with _connect(request) as con:
        page = query(con, body.sql, order_by=order_by or None, offset=body.offset,
                     limit=body.limit, filters=body.filters)
    return js_safe(page.to_json())


@router.get("/filters/help")
def filters_help() -> dict:
    return {"reductions": list(REDUCTIONS), "numeric": list(NUMERIC_OPS),
            "text": list(TEXT_OPS), "bool": list(BOOL_OPS), "null": list(NULL_OPS)}


@router.get("/presets")
def presets(request: Request) -> list[dict]:
    return [p.to_json() for p in Presets(data(request).root).all()]


@router.post("/presets")
def save_preset(body: PresetRequest, request: Request) -> dict:
    store = Presets(data(request).root)
    if any(p.name == body.name for p in BUILTIN):
        raise ValueError(f"'{body.name}' is a built-in preset; choose another name")
    preset = Preset(body.name, body.title.strip() or body.name, body.sql, body.filters,
                    [k.model_dump() for k in body.sort], body.hidden)
    try:
        path = store.save(preset, overwrite=body.overwrite)
    except FileExistsError as e:
        return JSONResponse({"error": str(e), "exists": True}, status_code=409)
    return {"path": str(path), "preset": preset.to_json()}


@router.get("/columns")
def columns(request: Request) -> dict[str, list[dict]]:
    views = ("runs", "runs_marked", "scans", "aspects", "marks", "marks_log", "marks_wide",
             "tags_long", "tag_vocabulary", "glossary", "comments", "comments_log",
             "unscanned_trajectories")
    with _connect(request) as con:
        return {v: [{"name": r[0], "type": r[1]} for r in con.sql(f"DESCRIBE {v}").fetchall()]
                for v in views}


@router.get("/run/{scan}/{index}")
def run(scan: str, index: int, request: Request) -> dict:
    d = data(request)
    spec_run = d.scan(scan).spec.run_at(index)      # raises for gaps and bad indices
    key = spec_run.trajectory.key
    with _connect(request) as con:
        found = _rows(con, "SELECT * FROM runs_marked WHERE scan = ? AND run_index = ?",
                      [scan, index])
        if not found:       # a dull run (in dull/: e.g. similar to a representative)
            found = _rows(con, "SELECT * FROM runs_all WHERE scan = ? AND run_index = ?",
                          [scan, index])
    return {"scan": scan, "index": index, "key": key, "row": found[0] if found else None,
            "labels": labels_of(d.labels, key)}


@router.get("/trajectory")
def trajectory(request: Request, key: str, size: str | None = None,
               run: str | None = None) -> dict:
    """The rule and size of a trajectory; with `run` (SCAN:INDEX, the run of this
    trajectory), `init_hash_ok` says whether the recipe still makes the run's initial field
    (None if the run isn't written or has no init_hash)."""
    d = data(request)
    t = trajectory_of(d, key, size)
    n, count_self, table = core.parse_rule_code(t.rule)
    result = {"key": t.key, "rule": t.rule, "init_recipe": t.init_recipe,
              "init_name": d.store.name_of(t.init_recipe), "width": t.width,
              "height": t.height, "seed": t.seed, "state_count": int(n),
              "count_self": bool(count_self), "table": [int(v) for v in table],
              "no_change": NO_CHANGE, "init_hash_ok": None,
              "scratch": d.store.is_scratch(t.init_recipe)}
    if run is not None:
        name, _, index = run.rpartition(":")
        scan = d.scan(name)
        if scan.spec.run_at(int(index)).trajectory.key != t.key:
            raise ValueError(f"Run {run} is not the trajectory {t.key}")
        row = scan.find_row(int(index), ["init_hash"])
        if row is not None and row["init_hash"] is not None:
            result["init_hash_ok"] = core.frame_hash(initial_field(d, t)) == row["init_hash"]
    return result


@router.get("/trajectory/field")
def trajectory_field(request: Request, key: str, size: str | None = None) -> Response:
    d = data(request)
    t = trajectory_of(d, key, size)
    field = initial_field(d, t)
    return Response(content=np.ascontiguousarray(field, dtype=np.uint8).tobytes(),
                    media_type="application/octet-stream",
                    headers={"X-Width": str(t.width), "X-Height": str(t.height)})


@router.post("/trajectory/check")
def trajectory_check(body: CheckRequest, request: Request) -> dict:
    """Compares a field the page computed with `ca::step` (a debugging aid)."""
    d = data(request)
    t = trajectory_of(d, body.key, body.size)
    expected = core.step_field(t.rule, initial_field(d, t), body.steps)
    got = np.frombuffer(base64.b64decode(body.field), np.uint8)
    if got.size != expected.size:
        raise ValueError(f"The field has {got.size} cells, expected {expected.size}")
    diff = np.argwhere(got.reshape(expected.shape) != expected)
    return {"key": t.key, "steps": body.steps, "equal": len(diff) == 0,
            "mismatches": int(len(diff)), "first": diff[0].tolist() if len(diff) else None}


@router.get("/recipes")
def recipes(request: Request) -> list[dict]:
    return [{"id": r.id, "name": r.name} for r in data(request).store.list()]


class ImageRecipeRequest(BaseModel):
    png: str                          # base64 of a paletted PNG
    padding: int = Field(0, ge=0, le=253)
    name: str | None = None
    scratch: bool = True


@router.post("/recipes/image")
def image_recipe(body: ImageRecipeRequest, request: Request) -> dict:
    """The recipe of an image centred on the field, padded with a state (vibes/000009):
    in the scratch store for a trial run (`scratch`), else in the store, optionally named.
    A recipe already in the store is used as it is."""
    store = data(request).store
    try:
        png = base64.b64decode(body.png, validate=True)
    except ValueError:
        raise ValueError("The image is not valid base64")
    if body.scratch:
        if body.name:
            raise ValueError("A recipe of a trial run has no name: save it to name it")
        stored = store.scratch.add_image(png, body.padding)
        if store.has(stored.id):
            stored = store.get(stored.id)
    else:
        stored = store.add_image(png, body.padding, body.name or None)
    return {"id": stored.id, "name": store.name_of(stored.id),
            "scratch": store.is_scratch(stored.id)}


class IslandRecipeRequest(BaseModel):
    code: str                         # an island code, B<background>:<w>x<h>:<rows>


@router.post("/recipes/island")
def island_recipe(body: IslandRecipeRequest, request: Request) -> dict:
    """The recipe of one island (as `ca_gold_pan recipe island`): the one already in the
    store if there is one, else a new one in the scratch store (a trial run; marking or
    saving it moves it into the store)."""
    store = data(request).store
    text = init_islands.island_recipe_text(body.code.strip())
    stored = store.scratch.add_text(text)
    if store.has(stored.id):
        stored = store.get(stored.id)
    return {"id": stored.id, "name": store.name_of(stored.id),
            "scratch": store.is_scratch(stored.id)}


@router.get("/aspects")
def aspects(request: Request) -> list[dict]:
    return [a.to_json() for a in data(request).labels.aspects()]


def labels_of(labels: Labels, target: str) -> dict:
    """A target's current marks (all steps), comments, and related observations (marks of
    the same rule, recipe and seed at other sizes)."""
    return {"marks": [m.to_json() for m in labels.marks_of(target)],
            "comments": [c.to_json() for c in labels.comments_of(target)],
            "related": [m.to_json() for m in labels.related_marks(target)
                        if m.target != target]}


@router.get("/marks")
def marks(request: Request, target: str = Query(...)) -> dict:
    return labels_of(data(request).labels, target)


@router.get("/tags")
def tags(request: Request) -> list[dict]:
    """The tags in use (tag, aspect, number of targets, the glossary's doc and see_also,
    `owner`: the aspect the tag belongs to), most used first, then glossary tags not in use
    (targets 0)."""
    labels = data(request).labels
    owners = labels.tag_owners()
    result = labels.vocabulary(docs=True)
    used = {v["tag"] for v in result}
    for v in result:
        v["owner"] = owners.get(v["tag"], v["aspect"])
    for e in labels.glossary():
        if e.tag not in used:
            result.append({"tag": e.tag, "aspect": e.aspect, "targets": 0, "doc": e.doc,
                           "see_also": list(e.see_also), "owner": e.aspect})
    return result


@router.post("/marks")
def set_marks(body: MarksRequest, request: Request) -> dict:
    """Sets the tags of aspects (an empty list or `remove` removes a mark) and the comment;
    returns the target's labels as GET /marks does."""
    d = data(request)
    labels = d.labels
    t = parse_target(body.target)
    if set(body.tags) & set(body.remove):
        raise ValueError("An aspect can't be set and removed at once")
    if not body.tags and not body.remove and body.comment is None:
        raise ValueError("Nothing to save")
    changes = {**body.tags, **{a: [] for a in body.remove}}
    # a mark means the recipe is in use: a recipe of a trial run moves into the store
    if d.store.is_scratch(t.init_recipe):
        d.store.promote(t.init_recipe)
    if changes:
        labels.set_marks(body.target, changes, run=body.run, step=body.step)
    if body.comment is not None:
        labels.set_comment(body.target, body.comment, run=body.run)
    return labels_of(labels, body.target)


@router.post("/show")
def show(body: ShowRequest, request: Request) -> dict:
    from ca_gold_pan.cli import start_gc_visual
    d = data(request)
    t = trajectory_of(d, body.key, body.size)
    replay = gc_export.replay_from_record(t.to_json(), d.store)
    path = start_gc_visual(replay, d.store)
    return {"path": str(path)}


# ---- the viewer's self-test (only with --selftest; used by tests in headless Chrome)

SELFTEST_CASES = [
    # [rule code, recipe, size, seed, steps]
    ["2n:00-100000", "fill-uniform", "64x48", 1, 200],
    ["3n:0-21--01200120012", "pixel-1", "65x33", 2, 150],
    ["5s:" + ("01234-" * 7)[:37], "fill-uniform", "128", 3, 120],
]


@router.get("/selftest/cases")
def selftest_cases(request: Request) -> list[dict]:
    if not request.app.state.selftest:
        raise ValueError("Self-test is not enabled")
    d = data(request)
    cases = []
    for rule, recipe, size, seed, steps in SELFTEST_CASES:
        w, h = run_mod.parse_size(size)
        recipe_id = d.store.resolve(recipe).id
        cases.append({"key": Trajectory(rule, recipe_id, w, h, seed).key, "steps": steps})
    rng = np.random.default_rng(1)
    table = rng.integers(0, 254, core.required_map_size(254, False)).astype(np.uint8)
    table[::9] = NO_CHANGE
    recipe_id = d.store.resolve("fill-uniform").id
    cases.append({"key": Trajectory(core.rule_code(254, False, table), recipe_id, 96, 80,
                                    4).key, "steps": 100})
    return cases


@router.post("/selftest/report")
def selftest_report(report: dict, request: Request) -> dict:
    if not request.app.state.selftest:
        raise ValueError("Self-test is not enabled")
    request.app.state.selftest_reports.append(report)
    return {"ok": True}


# Example images for the editor's self-test: the page decodes each PNG and compares the
# states with the field image_loader (C++) makes of it through a recipe.
SELFTEST_IMAGES = ["life/acorn.png", "simple/special/frog.png", "life/explode.png",
                   "life/birdpoop.png", "drawings/skull_face_128.png"]

SELFTEST_IMAGE_RECIPE = """\
graph:
  nodes:
    - {name: pattern, type: image_loader}
    - {name: fit, type: fit_image}
    - {name: initial_state, type: clamp_states}
  edges:
    - [pattern.image, fit.input_image]
    - [fit.image, initial_state.input_image]
  inputs:
    - {name: pattern_file, type: String, value: "PATH", destinations: [pattern.file]}
    - {name: background, type: I8, value: 0, destinations: [fit.background]}
    - {name: seed, type: U64, value: 0, destinations: []}
    - {name: size, type: UintSize, value: {width: 1, height: 1}, destinations: [fit.size]}
    - {name: state_count, type: U8, value: 2, destinations: [initial_state.state_count]}
"""


@router.get("/selftest/images")
def selftest_images(request: Request) -> list[dict]:
    if not request.app.state.selftest:
        raise ValueError("Self-test is not enabled")
    images = REPO_ROOT / "examples" / "cell_aut" / "images"
    out = []
    for name in SELFTEST_IMAGES:
        path = images / name
        png = path.read_bytes()
        width, height = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        text = SELFTEST_IMAGE_RECIPE.replace("PATH", str(path))
        field = core.initial_state(text, width, height, 0, 254)
        b64 = lambda f: base64.b64encode(np.ascontiguousarray(f, np.uint8).tobytes()).decode()
        # fit_image centred on a smaller (cropped) and a larger (padded) field
        fits = [{"width": w, "height": h, "field": b64(core.initial_state(text, w, h, 0, 254))}
                for w, h in ((width // 2 + 1, height // 3 + 2), (width + 31, height + 10))]
        out.append({"name": name, "width": width, "height": height,
                    "png": base64.b64encode(png).decode(), "field": b64(field), "fits": fits})
    return out


class SelftestPng(BaseModel):
    png: str        # base64


@router.post("/selftest/decode")
def selftest_decode(body: SelftestPng, request: Request) -> dict:
    """The states image_loader (C++) reads from a PNG the page wrote."""
    if not request.app.state.selftest:
        raise ValueError("Self-test is not enabled")
    import tempfile
    png = base64.b64decode(body.png)
    width, height = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.png"
        path.write_bytes(png)
        field = core.initial_state(SELFTEST_IMAGE_RECIPE.replace("PATH", str(path)),
                                   width, height, 0, 254)
    return {"width": width, "height": height,
            "field": base64.b64encode(np.ascontiguousarray(field, np.uint8).tobytes()).decode()}
