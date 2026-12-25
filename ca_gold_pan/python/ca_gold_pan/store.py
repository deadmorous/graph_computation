"""The recipe store: initial-state recipes frozen by content.

Layout of the store directory (`$CA_GOLD_PAN_DATA/store`, see `data_dir`):

    recipes/<id>.gc     a recipe; <id> is the SHA-256 (hex) of the file's bytes
    files/<sha256><ext> files recipes refer to (e.g. images for image_loader)
    names.yaml          human names -> recipe ids (names may move, ids never change)

Nothing in the store is rewritten, so runs referring to a recipe id always mean the same
recipe; only recipes nothing refers to may be removed (`prune`). A recipe referring to files
is stored with those references rewritten to `store:files/<sha256><ext>`; `resolved_text()`
turns them into absolute paths for running.

A scratch store (`$CA_GOLD_PAN_DATA/tmp/store`, same layout, not under version control)
holds recipes of trial runs, e.g. an image from the web UI's editor that may never be kept.
A store given a scratch store falls back to it for recipes it doesn't hold (the web UI's
does); `promote()` moves a recipe into the store, keeping its id (vibes/000009).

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


# A recipe of a paletted PNG image (palette index = state) centred on the field, padded with
# a state (vibes/000009). fit_image is the recipe's initial_state: no clamping, so a field
# with a state not below the rule's state count is refused when run.
IMAGE_RECIPE = """\
# Initial-state recipe: a {width}x{height} paletted image (palette index = state) centred on
# the field, padded with state {padding}. Made by the ca_gold_pan editor.
graph:
  nodes:
    - name: image
      type: image_loader
    - name: initial_state
      type: fit_image
  edges:
    - [image.image, initial_state.input_image]
  inputs:
    - name: image_file
      type: String
      value: "{file}"
      destinations: [image.file]
    - name: padding
      type: I8
      value: {padding_i8}
      destinations: [initial_state.background]
    - name: seed
      type: U64
      value: 0
      destinations: []
    - name: size
      type: UintSize
      value: {{width: {width}, height: {height}}}
      destinations: [initial_state.size]
    - name: state_count
      type: U8
      value: 2
      destinations: []
"""

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_FILE_REF_RE = re.compile(re.escape(STORE_PREFIX) + r"(files/[0-9a-f]{64}[^\s\"']*)")
MAX_IMAGE_SIDE = 8192


def png_info(png: bytes) -> tuple[int, int]:
    """(width, height) of a paletted PNG; ValueError for anything else."""
    if png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        raise ValueError("Not a PNG file")
    width, height = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    depth, color_type, interlace = png[24], png[25], png[28]
    if color_type != 3:
        raise ValueError("Only paletted PNG images can make a recipe (palette index = state)")
    if depth not in (1, 2, 4, 8) or interlace != 0:
        raise ValueError(f"Unsupported PNG: bit depth {depth}, interlace {interlace}")
    if not (1 <= width <= MAX_IMAGE_SIDE and 1 <= height <= MAX_IMAGE_SIDE):
        raise ValueError(f"Image sides: 1 to {MAX_IMAGE_SIDE}, not {width}x{height}")
    return width, height


class RecipeStore:
    def __init__(self, root: Path | None = None, scratch: RecipeStore | None = None):
        self.root = Path(root) if root is not None else data_dir() / "store"
        self.scratch = scratch

    @classmethod
    def with_scratch(cls, data: Path | None = None) -> RecipeStore:
        """The store of a data directory falling back to its scratch store."""
        data = Path(data) if data is not None else data_dir()
        return cls(data / "store", scratch=cls(data / "tmp" / "store"))

    def has(self, recipe_id: str) -> bool:
        """Whether this store itself (not its scratch store) holds the recipe."""
        return _ID_RE.match(recipe_id) is not None and \
            (self.recipes_dir / f"{recipe_id}.gc").exists()

    def is_scratch(self, recipe_id: str) -> bool:
        """Whether the recipe is only in the scratch store."""
        return self.scratch is not None and not self.has(recipe_id) and \
            self.scratch.has(recipe_id)

    def _owner(self, recipe_id: str) -> RecipeStore:
        return self.scratch if self.is_scratch(recipe_id) else self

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
        if self.is_scratch(recipe_id):
            return self.scratch.get(recipe_id)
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
        if _ID_RE.match(ref):
            matches = ([p.stem for p in self.recipes_dir.glob(f"{ref}*.gc")]
                       if self.recipes_dir.exists() else [])
            if not matches and self.scratch is not None and self.scratch.recipes_dir.exists():
                matches = [p.stem for p in self.scratch.recipes_dir.glob(f"{ref}*.gc")]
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
        owner = self._owner(recipe_id)
        return owner._resolve_file_refs(owner.text(recipe_id), check=True)

    def _resolve_file_refs(self, text: str, check: bool) -> str:
        def replace(m: re.Match) -> str:
            path = self.root / m.group(1)
            if check and not path.exists():
                raise FileNotFoundError(f"File {path} referred to by a recipe is missing")
            return str(path)
        return _FILE_REF_RE.sub(replace, text)

    # ---- images, the scratch store, pruning (vibes/000009)

    def check_new_name(self, name: str, recipe_id: str | None = None) -> None:
        """Refuses a name for a new recipe: not a valid name, a preset's, or the name of
        another recipe."""
        if not NAME_RE.match(name):
            raise ValueError(f"Invalid recipe name '{name}': letters, digits, '.', '_', '-'")
        if (PRESETS_DIR / f"{name}.gc").exists():
            raise ValueError(f"'{name}' is the name of a preset recipe")
        current = self.names().get(name)
        if current is not None and current != recipe_id:
            raise ValueError(f"The name '{name}' is taken by recipe {current}")

    def add_image(self, png: bytes, padding: int, name: str | None = None) -> StoredRecipe:
        """Adds the recipe of a paletted PNG image centred on the field and padded with
        state `padding` (`IMAGE_RECIPE`); the image goes into the store's files."""
        width, height = png_info(png)
        if not (isinstance(padding, int) and 0 <= padding <= 253):
            raise ValueError(f"Padding state: 0 to 253, not {padding}")
        stored = f"files/{sha256(png)}.png"
        target = self.root / stored
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(png)
            tmp.replace(target)
        text = IMAGE_RECIPE.format(width=width, height=height, padding=padding,
                                   padding_i8=padding - 256 if padding > 127 else padding,
                                   file=STORE_PREFIX + stored)
        recipe_id = sha256(text.encode())
        if name is not None:
            self.check_new_name(name, recipe_id)
        return self.add_text(text, name)

    def promote(self, recipe_id: str) -> StoredRecipe:
        """Moves a recipe of the scratch store, and the files it refers to, into this store
        (the id stays); a recipe already here is returned as it is."""
        if self.has(recipe_id):
            return self.get(recipe_id)
        if not self.is_scratch(recipe_id):
            raise KeyError(f"No recipe {recipe_id} in the store or its scratch store")
        text = self.scratch.text(recipe_id)
        for ref in _FILE_REF_RE.findall(text):
            source, target = self.scratch.root / ref, self.root / ref
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target.with_suffix(".tmp"))
                target.with_suffix(".tmp").replace(target)
        self.recipes_dir.mkdir(parents=True, exist_ok=True)
        target = self.recipes_dir / f"{recipe_id}.gc"
        shutil.copyfile(self.scratch.recipes_dir / f"{recipe_id}.gc", target.with_suffix(".tmp"))
        target.with_suffix(".tmp").replace(target)
        return self.get(recipe_id)

    def prune(self, keep: set[str], apply: bool = False, named: bool = False
              ) -> tuple[list[tuple[str, list[str]]], list[str]]:
        """Recipes not in `keep` (ids referred to elsewhere: scans, labels) and not the source
        of a remaining flipped variant, without a name unless `named` (presets and their
        `~flip` twins are always kept); then files no remaining recipe refers to.
        Returns ([(recipe id, its names)], [file paths relative to the store]); with `apply`
        they are removed, and so are the names of removed recipes."""
        recipes = self.list()
        names_of: dict[str, list[str]] = {}
        for name, rid in self.names().items():
            names_of.setdefault(rid, []).append(name)
        presets = set(preset_names())

        def removable(r: StoredRecipe) -> bool:
            names = names_of.get(r.id, [])
            if any(n in presets or n.removesuffix("~flip") in presets for n in names):
                return False
            return r.id not in keep and (named or not names)

        gone_ids = {r.id for r in recipes if removable(r)}
        while True:     # a source stays as long as one of its flipped variants does
            sources = {recipe_meta(r.path.read_text()).get("flipped_from")
                       for r in recipes if r.id not in gone_ids}
            if not gone_ids & sources:
                break
            gone_ids -= sources
        gone = [r for r in recipes if r.id in gone_ids]
        referred = {ref for r in recipes if r.id not in gone_ids
                    for ref in _FILE_REF_RE.findall(r.path.read_text())}
        files = sorted(f"files/{p.name}" for p in self.files_dir.glob("*")
                       if p.is_file() and f"files/{p.name}" not in referred) \
            if self.files_dir.exists() else []
        if apply:
            for r in gone:
                r.path.unlink()
            for f in files:
                (self.root / f).unlink()
            names = self.names()
            if any(rid in gone_ids for rid in names.values()):
                left = {n: rid for n, rid in names.items() if rid not in gone_ids}
                tmp = self.names_file.with_suffix(".tmp")
                tmp.write_text(yaml.safe_dump(dict(sorted(left.items())), sort_keys=False))
                tmp.replace(self.names_file)
        return [(r.id, sorted(names_of.get(r.id, []))) for r in gone], files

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
