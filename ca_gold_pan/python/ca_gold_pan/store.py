"""The recipe store: initial-state recipes frozen by content.

Layout of the store directory (`$CA_GOLD_PAN_DATA/store`, see `data_dir`):

    recipes/<id>.gc     a recipe; <id> is the SHA-256 (hex) of the file's bytes
    files/<sha256><ext> files recipes refer to (e.g. images for image_loader)
    names.yaml          human names -> recipe ids (names may move, ids never change)

The store only grows: nothing in it is rewritten, so runs referring to a recipe id always
mean the same recipe. A recipe referring to files is stored with those references rewritten
to `store:files/<sha256><ext>`; `resolved_text()` turns them into absolute paths for running.

See vibes/000003_scanner-plan.md, M1.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml

import _ca_gold_pan as core

STORE_PREFIX = "store:"
PRESETS_DIR = Path(__file__).resolve().parents[2] / "recipes"
# The graph_computation repository; the data directory defaults to a sibling of it.
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_NAME = "ca_gold_pan_data"
OLD_DEFAULT_DATA = Path.home() / "ca_gold_pan_local"  # the default until 2026-12-25
_ID_RE = re.compile(r"^[0-9a-f]{8,64}$")


def data_dir() -> Path:
    """The data directory: $CA_GOLD_PAN_DATA, default `ca_gold_pan_data` next to the
    graph_computation repository (e.g. ~/my/ca_gold_pan_data for ~/my/graph_computation).

    Raises FileNotFoundError if the default is missing while the old default
    ~/ca_gold_pan_local exists, so data is not silently written to a new, empty place."""
    env = os.environ.get("CA_GOLD_PAN_DATA")
    if env:
        return Path(env)
    path = REPO_ROOT.parent / DEFAULT_DATA_NAME
    if not path.exists() and OLD_DEFAULT_DATA.is_dir():
        raise FileNotFoundError(
            f"the data directory is now {path} by default, but the data is still in "
            f"{OLD_DEFAULT_DATA}: move it (mv {OLD_DEFAULT_DATA} {path}) or set "
            f"CA_GOLD_PAN_DATA={OLD_DEFAULT_DATA}")
    return path


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class StoredRecipe:
    id: str
    name: str | None
    path: Path


class RecipeStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else data_dir() / "store"

    # ---- paths

    @property
    def recipes_dir(self) -> Path:
        return self.root / "recipes"

    @property
    def files_dir(self) -> Path:
        return self.root / "files"

    @property
    def names_file(self) -> Path:
        return self.root / "names.yaml"

    # ---- names

    def names(self) -> dict[str, str]:
        if not self.names_file.exists():
            return {}
        names = yaml.safe_load(self.names_file.read_text()) or {}
        if not isinstance(names, dict):
            raise ValueError(f"{self.names_file}: expected a mapping of names to recipe ids")
        return {str(k): str(v) for k, v in names.items()}

    def _set_name(self, name: str, recipe_id: str) -> None:
        names = self.names()
        if names.get(name) == recipe_id:
            return
        names[name] = recipe_id
        tmp = self.names_file.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(dict(sorted(names.items())), sort_keys=False))
        tmp.replace(self.names_file)

    def name_of(self, recipe_id: str) -> str | None:
        """A name currently pointing to the recipe, if any."""
        for name, rid in self.names().items():
            if rid == recipe_id:
                return name
        return None

    # ---- adding

    def add(self, path: Path, name: str | None = None) -> StoredRecipe:
        """Adds the recipe file at `path` (and files it refers to); names it `name`.

        Validates the recipe's contract first. Returns the stored recipe; adding the same
        content again gives the same id.
        """
        path = Path(path)
        return self.add_text(path.read_text(), name, base_dir=path.parent)

    def add_text(self, text: str, name: str | None = None,
                 base_dir: Path | None = None) -> StoredRecipe:
        """Adds a recipe given as text; relative file references are relative to
        `base_dir` (default: the current directory)."""
        text = self._freeze_files(text, base_dir or Path.cwd())
        core.check_recipe(self._resolve_file_refs(text, check=False))
        recipe_meta(text)  # validates the optional `recipe` section

        data = text.encode()
        recipe_id = sha256(data)
        self.recipes_dir.mkdir(parents=True, exist_ok=True)
        target = self.recipes_dir / f"{recipe_id}.gc"
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        if name is not None:
            self._set_name(name, recipe_id)
        return StoredRecipe(recipe_id, name, target)

    def _freeze_files(self, text: str, base_dir: Path) -> str:
        """Copies files the recipe refers to into the store; rewrites the references."""
        doc = yaml.safe_load(text)
        graph = doc.get("graph") if isinstance(doc, dict) else None
        if not isinstance(graph, dict):
            raise ValueError("Initial-state recipe: no 'graph' section")
        for item in graph.get("inputs") or []:
            destinations = item.get("destinations") or []
            if not any(str(d).split(".")[-1] == "file" for d in destinations):
                continue
            value = item.get("value")
            if not isinstance(value, str) or value.startswith(STORE_PREFIX):
                continue
            source = Path(value)
            if not source.is_absolute():
                source = base_dir / source
            data = source.read_bytes()
            stored = f"files/{sha256(data)}{source.suffix}"
            self.files_dir.mkdir(parents=True, exist_ok=True)
            target = self.root / stored
            if not target.exists():
                shutil.copyfile(source, target)
            text = _replace_value(text, value, STORE_PREFIX + stored)
        return text

    # ---- looking up

    def get(self, recipe_id: str) -> StoredRecipe:
        path = self.recipes_dir / f"{recipe_id}.gc"
        if not path.exists():
            raise KeyError(f"No recipe {recipe_id} in the store {self.root}")
        return StoredRecipe(recipe_id, self.name_of(recipe_id), path)

    def resolve(self, ref: str) -> StoredRecipe:
        """A recipe by preset name (the preset file is added, so the name follows the file),
        name, id (or a unique id prefix of at least 8 digits), or path of a recipe file (added
        to the store, named after the file)."""
        # A preset always means the current preset file (its name moves when it changes).
        preset = PRESETS_DIR / f"{ref}.gc"
        if preset.exists():
            return self.add(preset, name=ref)
        names = self.names()
        if ref in names:
            return StoredRecipe(names[ref], ref, self.recipes_dir / f"{names[ref]}.gc")
        if _ID_RE.match(ref) and self.recipes_dir.exists():
            matches = [p.stem for p in self.recipes_dir.glob(f"{ref}*.gc")]
            if len(matches) == 1:
                return self.get(matches[0])
            if len(matches) > 1:
                raise KeyError(f"Recipe id prefix {ref} is ambiguous")
        path = Path(ref)
        if path.suffix == ".gc" and path.exists():
            return self.add(path, name=path.stem)
        raise KeyError(
            f"Unknown recipe '{ref}': not a name, id, preset ({', '.join(preset_names())}) "
            f"or .gc file")

    def text(self, recipe_id: str) -> str:
        return self.get(recipe_id).path.read_text()

    def resolved_text(self, recipe_id: str) -> str:
        """The recipe's text with store references replaced by absolute paths."""
        return self._resolve_file_refs(self.text(recipe_id), check=True)

    def _resolve_file_refs(self, text: str, check: bool) -> str:
        def replace(m: re.Match) -> str:
            path = self.root / m.group(1)
            if check and not path.exists():
                raise FileNotFoundError(f"File {path} referred to by a recipe is missing")
            return str(path)
        return re.sub(re.escape(STORE_PREFIX) + r"(files/[0-9a-f]{64}[^\s\"']*)", replace, text)

    # ---- flip symmetry

    def twin(self, recipe: StoredRecipe, force: bool = False) -> StoredRecipe | None:
        """The flipped variant of a recipe (states v -> N-1-v), for suites closed under flip
        (`--flip-sym cover`): None for a recipe marked `flip: self` (unless `force`: the exact
        flip is needed to replay a twin); the original for a flipped variant; otherwise the
        variant, added to the store as `<name>~flip`."""
        meta = recipe_meta(self.text(recipe.id))
        if meta.get("flip") == "self" and not force:
            return None
        if "flipped_from" in meta:
            return self.get(meta["flipped_from"])
        name = f"{recipe.name or recipe.id[:12]}~flip"
        return self.add_text(flipped_recipe_text(self.text(recipe.id), recipe.id, name),
                             name=name)

    def list(self) -> list[StoredRecipe]:
        if not self.recipes_dir.exists():
            return []
        names = {}
        for name, rid in self.names().items():
            names.setdefault(rid, name)
        return [StoredRecipe(p.stem, names.get(p.stem), p)
                for p in sorted(self.recipes_dir.glob("*.gc"))]


def recipe_meta(text: str) -> dict:
    """The optional top-level `recipe` section of a recipe file:
    `flip: self` (flip-symmetric in distribution, e.g. a uniform random fill: no flipped variant
    is added) or `flipped_from: <id>` (a generated flipped variant). Nothing else is allowed."""
    doc = yaml.safe_load(text)
    meta = doc.get("recipe") if isinstance(doc, dict) else None
    if meta is None:
        return {}
    if not isinstance(meta, dict) or not set(meta) <= {"flip", "flipped_from"}:
        raise ValueError("Initial-state recipe: the 'recipe' section may only have the keys "
                         "flip (value: self) and flipped_from (a recipe id)")
    if "flip" in meta and meta["flip"] != "self":
        raise ValueError("Initial-state recipe: recipe.flip must be 'self'")
    return meta


def flipped_recipe_text(text: str, recipe_id: str, name: str) -> str:
    """The recipe with a `flip_states` node after its `initial_state` node."""
    doc = yaml.safe_load(text)
    graph = doc["graph"]
    nodes = graph.get("nodes") or []
    taken = {n["name"] for n in nodes}
    inner = "initial_state_unflipped"
    while inner in taken:
        inner += "_"

    def rename(endpoint: str) -> str:
        node, dot, port = endpoint.partition(".")
        return f"{inner}{dot}{port}" if node == "initial_state" else endpoint

    for node in nodes:
        if node["name"] == "initial_state":
            node["name"] = inner
    graph["edges"] = [[rename(a), rename(b)] for a, b in graph.get("edges") or []]
    for item in graph.get("inputs") or []:
        item["destinations"] = [rename(d) for d in item.get("destinations") or []]
        if item["name"] == "state_count":
            item["destinations"].append("initial_state.state_count")
    nodes.append({"name": "initial_state", "type": "flip_states"})
    graph["edges"].append([f"{inner}.image", "initial_state.input_image"])
    out = {"recipe": {"flipped_from": recipe_id}, "graph": graph}
    header = (f"# Initial state recipe \"{name}\": recipe {recipe_id} with states flipped\n"
              f"# (v -> state_count-1-v). Generated by ca_gold_pan for --flip-sym cover.\n")
    return header + yaml.safe_dump(out, sort_keys=False, default_flow_style=None, width=100)


def preset_names() -> list[str]:
    return sorted(p.stem for p in PRESETS_DIR.glob("*.gc"))


def _replace_value(text: str, old: str, new: str) -> str:
    """Replaces the scalar `old` where it is a value in the YAML text (plain or quoted)."""
    pattern = re.compile(
        r"(?P<pre>[\[:,]\s*)(?P<q>[\"']?)" + re.escape(old) + r"(?P=q)(?=\s*[,\]\}\n]|\s*$)",
        re.MULTILINE)
    result, count = pattern.subn(lambda m: f'{m.group("pre")}"{new}"', text)
    if count == 0:
        raise ValueError(f"Can't rewrite the file reference '{old}' in the recipe text")
    return result
