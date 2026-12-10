"""Tests of the recipe store and the run subcommand."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

import _ca_gold_pan as core

from ca_gold_pan.cli import main
from ca_gold_pan.store import STORE_PREFIX, RecipeStore

REPO = Path(__file__).resolve().parents[3]
ACORN = REPO / "examples" / "cell_aut" / "images" / "life" / "acorn.png"

IMAGE_RECIPE = """\
# A hand-made pattern centered on a field of 0s.
graph:
  nodes:
    - name: pattern
      type: image_loader
    - name: fit
      type: fit_image
    - name: initial_state
      type: clamp_states
  edges:
    - [pattern.image, fit.input_image]
    - [fit.image, initial_state.input_image]
  inputs:
    - name: pattern_file
      type: String
      value: images/acorn.png
      destinations: [pattern.file]
    - name: background
      type: I8
      value: 0
      destinations: [fit.background]
    - name: seed
      type: U64
      value: 0
      destinations: []
    - name: size
      type: UintSize
      value: {width: 64, height: 64}
      destinations: [fit.size]
    - name: state_count
      type: U8
      value: 2
      destinations: [initial_state.state_count]
"""


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


def write_image_recipe(dir: Path) -> Path:
    (dir / "images").mkdir(parents=True)
    shutil.copyfile(ACORN, dir / "images" / "acorn.png")
    path = dir / "acorn.gc"
    path.write_text(IMAGE_RECIPE)
    return path


def test_presets_and_ids(data_dir):
    store = RecipeStore()
    a = store.resolve("pixel-1")
    assert a.name == "pixel-1" and len(a.id) == 64
    assert store.resolve("pixel-1").id == a.id
    assert store.resolve(a.id[:10]).id == a.id
    assert store.resolve(a.id).id == a.id
    assert store.names()["pixel-1"] == a.id
    with pytest.raises(KeyError):
        store.resolve("no-such-recipe")


def test_frozen_files(data_dir, tmp_path):
    src = tmp_path / "src"
    path = write_image_recipe(src)
    store = RecipeStore()
    stored = store.add(path)
    text = store.text(stored.id)
    assert STORE_PREFIX + "files/" in text
    assert "images/acorn.png" not in text
    assert "# A hand-made pattern" in text      # the rest of the text is kept

    field = core.initial_state(store.resolved_text(stored.id), 64, 64, 0, 2)
    assert field.shape == (64, 64)
    assert field.sum() > 0

    # Changing the original afterwards doesn't change the stored recipe.
    (src / "images" / "acorn.png").write_bytes(b"not an image")
    again = core.initial_state(store.resolved_text(stored.id), 64, 64, 0, 2)
    np.testing.assert_array_equal(field, again)

    # The same content gives the same id; a different image a new one.
    shutil.copyfile(REPO / "examples/cell_aut/images/life/birdpoop.png",
                    src / "images" / "acorn.png")
    assert store.add(path).id != stored.id
    assert store.add(path).id == store.add(path).id


def test_bad_recipe(data_dir, tmp_path):
    path = tmp_path / "bad.gc"
    path.write_text(IMAGE_RECIPE.replace("name: seed", "name: sead")
                    .replace("images/acorn.png", str(ACORN)))
    with pytest.raises(ValueError, match="seed"):
        RecipeStore().add(path)


def test_run_command(data_dir, tmp_path, capsys):
    out = tmp_path / "runs.jsonl"
    code = main(["run", "--rule", "2n:00-100000", "--rule", "3n:0-21--01200120012",
                 "--init", "pixel-1", "--init", "fill-sparse",
                 "--size", "32", "--size", "24x16", "--seeds", "1..2",
                 "--steps", "40", "--time-bins", "4", "--metrics", "activity,growth",
                 "--flip-sym", "canonical", "-j", "2", "-o", str(out)])
    assert code == 0
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(records) == 2 * 2 * 2 * 2

    # Product order: rules, recipes, sizes, seeds.
    keys = [(r["rule"], r["init_name"], r["width"], r["height"], r["seed"]) for r in records]
    assert keys[:3] == [("2n:00-100000", "pixel-1", 32, 32, 1),
                        ("2n:00-100000", "pixel-1", 32, 32, 2),
                        ("2n:00-100000", "pixel-1", 24, 16, 1)]
    first = records[0]
    assert list(first)[:15] == ["rule", "rule_canonical", "rule_flipped", "rule_family",
                                "rule_index", "rule_origin", "init_recipe", "init_name",
                                "seed", "width", "height", "steps", "time_bins",
                                "code_version", "init_hash"]
    assert first["rule_canonical"] == "2n:00-100000" and first["rule_flipped"] is False
    assert first["rule_family"] is None and first["rule_index"] is None
    assert first["code_version"] == core.code_version()
    assert len(first["activity"]) == 4

    # A record replays: its init_hash is the recipe's field hash.
    store = RecipeStore()
    field = core.initial_state(store.resolved_text(first["init_recipe"]),
                               first["width"], first["height"], first["seed"], 2)
    assert core.frame_hash(field) == first["init_hash"]


def test_run_errors(data_dir, tmp_path, capsys):
    out = str(tmp_path / "x.jsonl")
    assert main(["run", "--rule", "2n:00-100000", "--init", "nope", "-o", out]) == 2
    assert "Unknown recipe" in capsys.readouterr().err
    assert main(["run", "--init", "pixel-1", "-o", out]) == 2
    assert main(["run", "--rule", "2n:00-100000", "--init", "pixel-1",
                 "--size", "64y64", "-o", out]) == 2
