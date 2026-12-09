"""Running a product of rules × initial-state recipes × sizes × seeds; records as JSON lines.

Each record holds the full run spec (rule code, recipe id, seed, size, steps, time bins, code
version), so it is enough, together with the recipe store, to replay the run
(`ca_gold_pan gc` / `show`). See vibes/000003_scanner-plan.md, M1.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, TextIO

import numpy as np

import _ca_gold_pan as core

from ca_gold_pan.store import RecipeStore

# Runs per call of the C++ batch runner: bounds memory, gives progress granularity.
BATCH_LIMIT = 4096


@dataclass(frozen=True)
class Rule:
    code: str
    origin: str          # "inline" or the path of the .rul file


@dataclass(frozen=True)
class Protocol:
    steps: int
    time_bins: int
    metrics: tuple[str, ...]


@dataclass(frozen=True)
class RunSpec:
    rule: Rule
    recipe_id: str
    recipe_name: str | None
    width: int
    height: int
    seed: int


def rules_from(codes: Iterable[str], files: Iterable[str], dirs: Iterable[str]) -> list[Rule]:
    rules = [Rule(core.rule_code(*core.parse_rule_code(c)), "inline") for c in codes]
    rules += [Rule(core.read_rule_file(f), f) for f in files]
    for d in dirs:
        paths = sorted(Path(d).rglob("*.rul"))
        if not paths:
            raise ValueError(f"No .rul files in {d}")
        rules += [Rule(core.read_rule_file(str(p)), str(p)) for p in paths]
    return rules


def parse_size(text: str) -> tuple[int, int]:
    """`64` or `64x48` (width x height)."""
    parts = text.lower().split("x")
    try:
        if len(parts) == 1:
            return int(parts[0]), int(parts[0])
        if len(parts) == 2:
            return int(parts[0]), int(parts[1])
    except ValueError:
        pass
    raise ValueError(f"Invalid size '{text}': expected N or WxH, e.g. 64 or 64x48")


def parse_seeds(text: str) -> list[int]:
    """`1..3`, `5`, or a comma-separated list of those: `1..3,10`."""
    seeds = []
    for part in text.split(","):
        a, sep, b = part.partition("..")
        try:
            if sep:
                first, last = int(a), int(b)
                if last < first:
                    raise ValueError
                seeds.extend(range(first, last + 1))
            else:
                seeds.append(int(a))
        except ValueError:
            raise ValueError(f"Invalid seeds '{text}': expected e.g. 1..3, 5 or 1..3,10") from None
    if any(s < 0 or s >= 2**64 for s in seeds):
        raise ValueError(f"Seeds must be in [0, 2^64): {text}")
    return seeds


def expand(rules: list[Rule], recipes: list[str], sizes: list[tuple[int, int]],
           seeds: list[int], store: RecipeStore,
           warn: Callable[[str], None]) -> list[RunSpec]:
    """All runs in product order: rules, then recipes, then sizes, then seeds. A recipe that
    doesn't apply to a rule's state count (its field breaks the contract) is skipped."""
    stored = [store.resolve(r) for r in recipes]
    applicable: dict[tuple[str, int], bool] = {}
    runs = []
    for rule in rules:
        n = core.parse_rule_code(rule.code)[0]
        for recipe in stored:
            key = (recipe.id, n)
            if key not in applicable:
                try:
                    core.initial_state(store.resolved_text(recipe.id), 16, 16, 0, n)
                    applicable[key] = True
                except ValueError as e:
                    applicable[key] = False
                    warn(f"Skipping recipe {recipe.name or recipe.id[:12]} for {n} states: {e}")
            if not applicable[key]:
                continue
            for width, height in sizes:
                for seed in seeds:
                    runs.append(RunSpec(rule, recipe.id, recipe.name, width, height, seed))
    return runs


def run_all(runs: list[RunSpec], protocol: Protocol, store: RecipeStore, threads: int,
            progress: Callable[[int, int], None] | None = None) -> list[dict]:
    """Records of all runs, in the order of `runs`."""
    groups: dict[tuple, list[int]] = defaultdict(list)
    for i, run in enumerate(runs):
        n, count_self, _ = core.parse_rule_code(run.rule.code)
        groups[(n, count_self, run.width, run.height)].append(i)

    version = core.code_version()
    texts: dict[str, str] = {}
    records: list[dict | None] = [None] * len(runs)
    done = 0
    for (n, count_self, width, height), indices in groups.items():
        for start in range(0, len(indices), BATCH_LIMIT):
            chunk = indices[start:start + BATCH_LIMIT]
            recipe_ids = sorted({runs[i].recipe_id for i in chunk})
            for rid in recipe_ids:
                if rid not in texts:
                    texts[rid] = store.resolved_text(rid)
            recipe_pos = {rid: k for k, rid in enumerate(recipe_ids)}

            def chunk_progress(d: int, total: int, base: int = done) -> None:
                if progress:
                    progress(base + d, len(runs))

            columns = core.run_batch(
                state_count=n, count_self=count_self, width=width, height=height,
                steps=protocol.steps, time_bins=protocol.time_bins,
                metrics=list(protocol.metrics), recipes=[texts[r] for r in recipe_ids],
                rules=np.stack([core.parse_rule_code(runs[i].rule.code)[2] for i in chunk]),
                recipe_index=np.array([recipe_pos[runs[i].recipe_id] for i in chunk],
                                      dtype=np.uint32),
                seeds=np.array([runs[i].seed for i in chunk], dtype=np.uint64),
                threads=threads, progress=chunk_progress)
            for k, i in enumerate(chunk):
                records[i] = make_record(runs[i], protocol, version,
                                         {name: col[k] for name, col in columns.items()})
            done += len(chunk)
    return records  # type: ignore[return-value]


def make_record(run: RunSpec, protocol: Protocol, version: str, values: dict) -> dict:
    record = {
        "rule": run.rule.code,
        "rule_origin": run.rule.origin,
        "init_recipe": run.recipe_id,
        "init_name": run.recipe_name,
        "seed": run.seed,
        "width": run.width,
        "height": run.height,
        "steps": protocol.steps,
        "time_bins": protocol.time_bins,
        "code_version": version,
    }
    for name, value in values.items():
        record[name] = _json_value(value)
    return record


def _json_value(value):
    if isinstance(value, np.ndarray):
        return [_json_value(v) for v in value]
    if isinstance(value, (np.floating, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def write_jsonl(records: Iterable[dict], out: TextIO) -> None:
    for record in records:
        out.write(json.dumps(record, allow_nan=False))
        out.write("\n")


def stderr_progress(done: int, total: int) -> None:
    print(f"\r{done}/{total} runs", end="" if done < total else "\n", file=sys.stderr,
          flush=True)
