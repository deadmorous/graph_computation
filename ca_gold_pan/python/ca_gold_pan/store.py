"""The recipe store: initial-state recipes frozen by content.

Layout of the store directory (`$CA_GOLD_PAN_DATA/store`, default `~/ca_gold_pan_local/store`):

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
_ID_RE = re.compile(r"^[0-9a-f]{8,64}$")


def data_dir() -> Path:
    """The local data directory: $CA_GOLD_PAN_DATA, default ~/ca_gold_pan_local."""
    return Path(os.environ.get("CA_GOLD_PAN_DATA", Path.home() / "ca_gold_pan_local"))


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
        text = path.read_text()
        text = self._freeze_files(text, path.parent)
        core.check_recipe(self._resolve_file_refs(text, check=False))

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

    def list(self) -> list[StoredRecipe]:
        if not self.recipes_dir.exists():
            return []
        names = {}
        for name, rid in self.names().items():
            names.setdefault(rid, name)
        return [StoredRecipe(p.stem, names.get(p.stem), p)
                for p in sorted(self.recipes_dir.glob("*.gc"))]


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
