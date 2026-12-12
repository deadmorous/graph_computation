"""Making a `gc_visual` input (a `.gc` file) from a run record.

The file is self-contained except for image files in the recipe store: the rule inline
(`Cell2dRules`), the initial-state recipe merged in (its nodes and inputs prefixed with
`init_`, its `seed`, `size`, `state_count` inputs set from the record), `cell2d` stepping on a
torus, a palette, and a layout. See vibes/000003_scanner-plan.md, M1.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

import _ca_gold_pan as core

from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore

NO_CHANGE = 255
PREFIX = "init_"
RUNNER_INPUTS = ("seed", "size", "state_count")

# ARGB colors of states 0..9; states beyond get the overflow color.
PALETTE = [
    0xff000000, 0xffffffff, 0xffe6194b, 0xff3cb44b, 0xff4363d8,
    0xffffe119, 0xff42d4f4, 0xfff032e6, 0xfff58231, 0xff808080,
]
OVERFLOW_COLOR = 0xffff00ff

class InitHashMismatch(ValueError):
    pass


@dataclass(frozen=True)
class Replay:
    rule: str
    recipe_id: str
    seed: int
    width: int
    height: int
    init_hash: int | None
    description: str


def replay_from_record(record: dict, store: RecipeStore, strict_keys: bool = False) -> Replay:
    """The replay of a run record (`strict_keys`: a spec given by hand, which has exactly the
    trajectory keys and optionally init_hash)."""
    if strict_keys:
        trajectory = Trajectory.from_json(record, optional={"init_hash"})
    else:
        trajectory = Trajectory.from_record(record)
    init_hash = record.get("init_hash")
    if init_hash is not None and (isinstance(init_hash, bool) or not isinstance(init_hash, int)):
        raise ValueError(f"init_hash must be an integer, got {init_hash!r}")
    recipe = store.resolve(trajectory.init_recipe)
    description = (
        f"rule {trajectory.rule}, initial state {recipe.name or ''} {recipe.id[:12]}, "
        f"seed {trajectory.seed}, size {trajectory.width}x{trajectory.height}")
    return Replay(
        rule=trajectory.rule, recipe_id=recipe.id, seed=trajectory.seed,
        width=trajectory.width, height=trajectory.height, init_hash=init_hash,
        description=description)


def check_init_hash(replay: Replay, store: RecipeStore) -> None:
    """Raises InitHashMismatch if the recipe no longer makes the run's initial field."""
    if replay.init_hash is None:
        return
    n = core.parse_rule_code(replay.rule)[0]
    field = core.initial_state(store.resolved_text(replay.recipe_id), replay.width,
                               replay.height, replay.seed, n)
    if core.frame_hash(field) != int(replay.init_hash):
        raise InitHashMismatch(
            "The recipe now makes a different initial field than in the run (init_hash "
            "differs): the code of its nodes has changed since. Use --ignore-hash to replay "
            "anyway.")


def twin_replay(replay: Replay, store: RecipeStore) -> Replay:
    """The run of the rule's flipped twin from the flipped initial state: the same frames with
    states flipped. For a record (R, I') of a flip-closed scan this shows "twin R' from I"."""
    recipe = store.twin(store.get(replay.recipe_id), force=True)
    assert recipe is not None
    rule = core.flip_rule(replay.rule)
    return Replay(
        rule=rule, recipe_id=recipe.id, seed=replay.seed, width=replay.width,
        height=replay.height, init_hash=None,
        description=(f"twin: rule {rule}, initial state {recipe.name or ''} {recipe.id[:12]}, "
                     f"seed {replay.seed}, size {replay.width}x{replay.height} "
                     f"(flip of {replay.description})"))


def cell2d_rules(rule_code: str) -> dict:
    """The `Cell2dRules` value (as in gc files) of a rule code, on a torus."""
    n, count_self, table = core.parse_rule_code(rule_code)

    def entries(neighbors: int) -> list[int]:
        # gc_app's maps have 9(n-1)+1 (resp. 6, 4) entries; entries beyond the rule's
        # table can't be reached on a torus.
        size = neighbors * (n - 1) + 1
        values = [int(v) for v in table[:size]] + [0] * max(0, size - len(table))
        return [-128 if v == NO_CHANGE else v for v in values]

    return {"state_count": n, "min_state": 0, "tor": True, "count_self": bool(count_self),
            "map9": entries(9), "map6": entries(6), "map4": entries(4)}


def _prefixed_end(end: str) -> str:
    node, dot, port = end.partition(".")
    return PREFIX + node + dot + port


def make_gc(replay: Replay, store: RecipeStore) -> str:
    recipe = yaml.safe_load(store.resolved_text(replay.recipe_id))["graph"]
    n = core.parse_rule_code(replay.rule)[0]

    nodes = [dict(node, name=PREFIX + node["name"]) for node in recipe.get("nodes") or []]
    edges = [[_prefixed_end(a), _prefixed_end(b)] for a, b in recipe.get("edges") or []]
    inputs = []
    runner_values = {
        "seed": ("U64", replay.seed),
        "size": ("UintSize", {"width": replay.width, "height": replay.height}),
        "state_count": ("U8", n),
    }
    for item in recipe.get("inputs") or []:
        item = dict(item, destinations=[_prefixed_end(d) for d in item.get("destinations") or []])
        if item["name"] in RUNNER_INPUTS:
            item["type"], item["value"] = runner_values[item["name"]]
        else:
            item["name"] = PREFIX + item["name"]
        inputs.append(item)

    nodes += [{"name": "cell2d", "type": "cell2d"},
              {"name": "image_colorizer", "type": "image_colorizer"}]
    edges += [[f"{PREFIX}initial_state.image", "cell2d.input_state"],
              ["cell2d.output_state", "image_colorizer.input_image"]]
    inputs += [
        {"name": "rules", "type": "Cell2dRules", "value": cell2d_rules(replay.rule),
         "destinations": ["cell2d.rules"]},
        {"name": "palette", "type": "IndexedPalette",
         "value": {"color_map": PALETTE, "overflow_color": OVERFLOW_COLOR},
         "destinations": ["image_colorizer.palette"]},
    ]

    doc = {
        "graph": {"nodes": nodes, "edges": edges, "inputs": inputs},
        "evolution": {"feedback": [
            {"source": "cell2d.output_state", "sink": ["cell2d.input_state"]}]},
        "layout": {"type": "horizontal_layout", "items": [
            {"type": "vertical_layout", "items": [
                {"type": "cell2d_rules", "bind": "rules"},
                {"type": "spin", "range": [0, 2_000_000_000], "bind": "seed"},
                {"type": "spin", "range": [1, 4096], "bind": "size/width"},
                {"type": "spin", "range": [1, 4096], "bind": "size/height"},
                {"type": "stretch"}]},
            {"type": "vertical_layout", "items": [
                {"type": "horizontal_layout", "items": [
                    {"type": "invalidate", "bind": "seed", "label": "&reset"},
                    {"type": "evolution"}]},
                {"type": "image", "bind": "image_colorizer"},
                {"type": "stretch"}]}]},
    }
    header = (f"# Replay of a ca_gold_pan run: {replay.description}\n"
              f"# Generated by `ca_gold_pan gc`; recipe {replay.recipe_id}\n")
    return header + yaml.safe_dump(doc, sort_keys=False, default_flow_style=None, width=100)


def read_record(source: str, line: int | None) -> dict:
    """One JSON record from a JSON-lines file (line number, 1-based), or `-` for stdin."""
    import sys
    if source == "-":
        text = sys.stdin.readline()
    else:
        if line is None:
            raise ValueError("Give --line K to pick a record from the file")
        if line < 1:
            raise ValueError(f"Invalid line number {line}: lines are numbered from 1")
        with open(source) as f:
            for k, text in enumerate(f, start=1):
                if k == line:
                    break
            else:
                raise ValueError(f"{source} has fewer than {line} lines")
    if not text.strip():
        raise ValueError("Empty run record")
    return json.loads(text)


def write_show_file(replay: Replay, store: RecipeStore, show_dir: Path) -> Path:
    """Writes the replay's .gc file into show_dir (named after the trajectory)."""
    show_dir.mkdir(parents=True, exist_ok=True)
    safe_rule = replay.rule.replace(":", "_").replace(",", "-")
    if len(safe_rule) > 80:     # many states: long codes
        safe_rule = safe_rule[:40] + "_" + hashlib.sha256(replay.rule.encode()).hexdigest()[:12]
    path = show_dir / (f"{safe_rule}_{replay.recipe_id[:12]}_{replay.width}x{replay.height}"
                       f"_s{replay.seed}.gc")
    path.write_text(make_gc(replay, store))
    return path
