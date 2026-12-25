"""Tests of image recipes, the scratch store and pruning (vibes/000009, milestone 2)."""

import base64
import json
import struct
import zlib

import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

import _ca_gold_pan as core

from ca_gold_pan.cli import main
from ca_gold_pan.labels import Labels, LabelsError
from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore
from ca_gold_pan.ui.server import create_app

TOKEN = "test-token"


def paletted_png(rows: list[list[int]], colors: int) -> bytes:
    """A paletted PNG (bit depth 8) of palette indices."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body)))
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    palette = bytes(v for i in range(colors) for v in (i * 40 % 256, 255 - i, i))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", palette) + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


IMAGE = [[1, 2, 0],
         [0, 3, 1]]          # 3x2, states up to 3


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CA_GOLD_PAN_AUTHOR", "alice")
    return tmp_path / "data"


@pytest.fixture
def client(data_dir):
    client = TestClient(create_app(TOKEN, ["testserver"]))
    assert client.get(f"/?token={TOKEN}").status_code == 200
    return client


def field_of(store: RecipeStore, recipe_id: str, w: int, h: int, n: int) -> np.ndarray:
    return np.asarray(core.initial_state(store.resolved_text(recipe_id), w, h, 1, n)).reshape(h, w)


# ---- the image recipe

def test_image_recipe_pads_and_crops(data_dir):
    store = RecipeStore()
    r = store.add_image(paletted_png(IMAGE, 4), padding=0)
    assert field_of(store, r.id, 3, 2, 4).tolist() == IMAGE
    # centred as fit_image: column x goes to x + (7 - 3) // 2, row y to y + (4 - 2) // 2
    big = field_of(store, r.id, 7, 4, 4)
    assert big[1:3, 2:5].tolist() == IMAGE
    assert big.sum() == sum(map(sum, IMAGE))
    # a smaller field crops about the centre: offset (2 - 3) // 2 = -1
    assert field_of(store, r.id, 2, 2, 4).tolist() == [[2, 0], [3, 1]]


def test_padding_state_above_127(data_dir):
    store = RecipeStore()
    r = store.add_image(paletted_png(IMAGE, 4), padding=200)
    f = field_of(store, r.id, 5, 4, 254)
    assert f[0, 0] == 200 and f[3, 4] == 200
    assert f[1:3, 1:4].tolist() == IMAGE
    assert store.add_image(paletted_png(IMAGE, 4), padding=0).id != r.id   # another recipe


def test_state_above_the_rule_refused(data_dir):
    store = RecipeStore()
    r = store.add_image(paletted_png(IMAGE, 4), padding=0)
    with pytest.raises(Exception, match="state 3"):
        field_of(store, r.id, 3, 2, 3)


def test_only_paletted_png(data_dir):
    png = bytearray(paletted_png(IMAGE, 4))
    png[25] = 2                                         # colour type: RGB
    with pytest.raises(ValueError, match="paletted"):
        RecipeStore().add_image(bytes(png), padding=0)
    with pytest.raises(ValueError, match="Not a PNG"):
        RecipeStore().add_image(b"GIF89a" + bytes(30), padding=0)


def test_names(data_dir):
    store = RecipeStore()
    a = store.add_image(paletted_png(IMAGE, 4), 0, name="my-seed")
    assert store.resolve("my-seed").id == a.id
    assert store.add_image(paletted_png(IMAGE, 4), 0, name="my-seed").id == a.id   # same one
    with pytest.raises(ValueError, match="taken"):
        store.add_image(paletted_png(IMAGE, 4), 1, name="my-seed")
    with pytest.raises(ValueError, match="preset"):
        store.add_image(paletted_png(IMAGE, 4), 0, name="pixel-1")
    with pytest.raises(ValueError, match="Invalid"):
        store.add_image(paletted_png(IMAGE, 4), 0, name="a b")


# ---- the scratch store

def test_scratch_fallback_and_promotion(data_dir):
    store = RecipeStore.with_scratch()
    r = store.scratch.add_image(paletted_png(IMAGE, 4), padding=0)
    assert store.is_scratch(r.id) and not store.has(r.id)
    assert store.resolve(r.id).id == r.id and store.resolve(r.id[:12]).id == r.id
    assert field_of(store, r.id, 3, 2, 4).tolist() == IMAGE
    assert RecipeStore().list() == []                   # the store itself doesn't have it
    target = Trajectory("4n:" + "0" * 25, r.id, 3, 2, 1).key
    with pytest.raises(LabelsError, match="not in the store"):
        Labels().set_marks(target, {"overall": ["seen"]})
    assert store.promote(r.id).id == r.id
    assert store.has(r.id) and not store.is_scratch(r.id)
    assert field_of(RecipeStore(), r.id, 3, 2, 4).tolist() == IMAGE    # the image came along


def test_api_trial_run_then_mark(client, data_dir):
    png = base64.b64encode(paletted_png(IMAGE, 4)).decode()
    r = client.post("/api/recipes/image", json={"png": png, "padding": 0})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["scratch"] is True
    rule = "4n:" + "0" * 25
    key = f"{rule}|{rid}|9x5|1"
    meta = client.get("/api/trajectory", params={"key": key}).json()
    assert meta["scratch"] is True and meta["width"] == 9
    field = np.frombuffer(client.get("/api/trajectory/field", params={"key": key}).content,
                          np.uint8).reshape(5, 9)
    assert field[1:3, 3:6].tolist() == IMAGE
    # marking keeps the recipe: it moves into the store, the key stays valid
    r = client.post("/api/marks", json={"target": key, "tags": {"overall": ["seen"]}})
    assert r.status_code == 200, r.text
    assert RecipeStore().has(rid)
    assert client.get("/api/trajectory", params={"key": key}).json()["scratch"] is False
    # a trial run of a recipe in the store uses it as it is
    r = client.post("/api/recipes/image", json={"png": png, "padding": 0}).json()
    assert r == {"id": rid, "name": None, "scratch": False}


def test_api_save_named(client, data_dir):
    png = base64.b64encode(paletted_png(IMAGE, 4)).decode()
    r = client.post("/api/recipes/image",
                    json={"png": png, "padding": 2, "name": "seed-a", "scratch": False})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "seed-a" and r.json()["scratch"] is False
    r = client.post("/api/recipes/image", json={"png": png, "padding": 2, "name": "x"})
    assert r.status_code == 400                         # a trial run has no name
    r = client.post("/api/recipes/image", json={"png": png, "padding": 254, "scratch": False})
    assert r.status_code == 422


# ---- pruning

def test_prune(data_dir, capsys):
    store = RecipeStore.with_scratch()
    png = paletted_png(IMAGE, 4)
    unused = store.add_image(png, 0)                    # nothing refers to it
    named = store.add_image(png, 1, name="kept")
    marked = store.add_image(png, 2)
    in_scan = store.add_image(png, 3)
    other = store.add_image(paletted_png([[1, 1]], 2), 0)   # its own image file
    twin = store.twin(store.get(store.add_image(png, 5).id))  # a flipped variant, named
    store.scratch.add_image(png, 9)
    Labels().set_marks(Trajectory("4n:" + "0" * 25, marked.id, 3, 2, 1).key, {"overall": ["seen"]})
    spec = data_dir / "scans" / "s" / "spec.json"
    spec.parent.mkdir(parents=True)
    spec.write_text(json.dumps({"recipes": [{"id": in_scan.id, "name": None}]}))

    assert main(["recipe", "prune"]) == 0
    out = capsys.readouterr().out
    assert f"would remove recipe {unused.id}" in out and f"would remove recipe {other.id}" in out
    assert out.count("would remove recipe") == 2
    assert out.count("would remove files/") == 1        # other's image; the shared one stays
    assert store.has(unused.id)                         # a dry run

    assert main(["recipe", "prune", "--apply", "--scratch"]) == 0
    assert not store.has(unused.id) and not store.has(other.id)
    for kept in (named, marked, in_scan, twin):
        assert store.has(kept.id)
    source = yaml.safe_load(twin.path.read_text())["recipe"]["flipped_from"]
    assert store.has(source)                            # unnamed, kept for its variant
    assert not store.scratch.root.exists()
    assert field_of(store, named.id, 3, 2, 4)[0, 0] == 1    # files of kept recipes stay
    assert not Labels().check()


def test_prune_named(data_dir, capsys):
    store = RecipeStore()
    png = paletted_png(IMAGE, 4)
    named = store.add_image(png, 1, name="throwaway")
    used = store.add_image(png, 2, name="used")
    preset = store.resolve("pixel-1")                    # named, used by nothing
    twin = store.twin(preset)                           # pixel-1~flip
    Labels().set_marks(Trajectory("4n:" + "0" * 25, used.id, 3, 2, 1).key, {"overall": ["seen"]})

    assert main(["recipe", "prune"]) == 0
    assert "would remove recipe" not in capsys.readouterr().out     # names keep recipes
    assert main(["recipe", "prune", "--named"]) == 0
    out = capsys.readouterr().out
    assert f"would remove recipe {named.id} (named throwaway)" in out
    assert out.count("would remove recipe") == 1        # not used, the preset, its twin
    assert "would remove files/" not in out             # the image is shared with `used`

    assert main(["recipe", "prune", "--named", "--apply"]) == 0
    assert not store.has(named.id) and "throwaway" not in store.names()
    for kept in (used, preset, twin):
        assert store.has(kept.id)
    assert store.names()["used"] == used.id and store.names()["pixel-1"] == preset.id
