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
from typing import Callable, Iterable, Iterator, Sequence, TextIO

import numpy as np

import _ca_gold_pan as core

from ca_gold_pan import columns as columns_mod
from ca_gold_pan.spec import Protocol, Trajectory
from ca_gold_pan.store import RecipeStore

# Runs per call of the C++ batch runner: bounds memory, gives progress granularity.
BATCH_LIMIT = 4096


# Most rules one --rules-enum / --rules-uniform spec may give (a guard against e.g. all 4^17
# rules of 3n).
MAX_FAMILY_RULES = 1_000_000

FLIP_SYM_MODES = ("cover", "canonical", "off")


@dataclass(frozen=True)
class Rule:
    code: str                 # the rule as run
    origin: str | None        # "inline" or the path of the .rul file; None for family rules
    canonical: str            # the canonical one of the rule's source table and its twin
    flipped: bool             # whether `canonical` is the twin of the source table
    family: str | None = None     # e.g. "sum9-uniform/v1"
    index: int | None = None      # the rule's index in the family


def given_rule(code: str, origin: str) -> Rule:
    """A rule given by hand or from a file: run as given."""
    canonical, flipped = core.canonical_rule(code)
    return Rule(code, origin, canonical, flipped)


@dataclass(frozen=True)
class RunSpec:
    rule: Rule
    recipe_id: str
    recipe_name: str | None
    width: int
    height: int
    seed: int

    @property
    def trajectory(self) -> Trajectory:
        return Trajectory(self.rule.code, self.recipe_id, self.width, self.height, self.seed)


def rules_from(codes: Iterable[str], files: Iterable[str], dirs: Iterable[str]) -> list[Rule]:
    rules = [given_rule(core.rule_code(*core.parse_rule_code(c)), "inline") for c in codes]
    rules += [given_rule(core.read_rule_file(f), f) for f in files]
    for d in dirs:
        paths = sorted(Path(d).rglob("*.rul"))
        if not paths:
            raise ValueError(f"No .rul files in {d}")
        rules += [given_rule(core.read_rule_file(str(p)), str(p)) for p in paths]
    return rules


def parse_space(text: str) -> tuple[int, bool]:
    """`3n` or `2s`: state count and count_self."""
    try:
        if text[-1] in "ns":
            n = int(text[:-1])
            if 1 <= n <= 254:
                return n, text[-1] == "s"
    except (ValueError, IndexError):
        pass
    raise ValueError(f"Invalid rule space '{text}': expected e.g. 3n or 2s (state count, then n "
                     f"or s for count_self)")


def parse_range(text: str) -> tuple[int, int]:
    """`A..B` or `A`."""
    a, sep, b = text.partition("..")
    try:
        first = int(a)
        last = int(b) if sep else first
        if 0 <= first <= last < 2**64:
            return first, last
    except ValueError:
        pass
    raise ValueError(f"Invalid index range '{text}': expected A..B or A, 0 <= A <= B < 2^64")


def family_rules_from(family: str, spec: str, canonical: bool) -> list[Rule]:
    """Rules of a family from a spec: `3n:A..B`, or for sum9-enum also `2n` (all)."""
    space, sep, rng = spec.partition(":")
    n, count_self = parse_space(space)
    if sep:
        first, last = parse_range(rng)
    elif family.startswith("sum9-enum/"):
        size = core.enum_space_size(n, count_self)
        if size is None:
            raise ValueError(f"{family}: {space} has 2^64 rules or more")
        first, last = 0, size - 1
    else:
        raise ValueError(f"{family}: give an index range, e.g. {space}:0..999")
    if last - first + 1 > MAX_FAMILY_RULES:
        raise ValueError(f"{family} {spec}: {last - first + 1} rules; at most "
                         f"{MAX_FAMILY_RULES} per spec (give a smaller range)")
    return family_block_rules(family, n, count_self, first, last, canonical)


def family_block_rules(family: str, n: int, count_self: bool, first: int, last: int,
                       canonical: bool) -> list[Rule]:
    """Rules first..last (inclusive) of a family. With `canonical`, sum9-enum/v1 gives only the
    indices whose table is canonical, sum9-uniform/v1 the canonical form of each draw."""
    got = core.family_rules(family, n, count_self, first, last, canonical)
    rules = []
    for code, index, flipped in zip(got["code"], got["index"], got["flipped"]):
        if canonical:
            rules.append(Rule(code, None, code, bool(flipped), family, int(index)))
        else:
            c, f = core.canonical_rule(code)
            rules.append(Rule(code, None, c, f, family, int(index)))
    return rules


def close_under_flip(recipes: list[str], store: RecipeStore,
                     warn: Callable[[str], None]) -> list[str]:
    """The suite with each recipe's flipped variant after it (unless the recipe is marked
    flip-symmetric, or its variant is already in the suite); as recipe ids."""
    stored = [store.resolve(r) for r in recipes]
    ids = [r.id for r in stored]
    result: list[str] = []
    for recipe in stored:
        if recipe.id not in result:
            result.append(recipe.id)
        twin = store.twin(recipe)
        if twin is not None and twin.id not in result and twin.id not in ids:
            result.append(twin.id)
    return result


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
                problem = recipe_problem(store, recipe.id, n)
                applicable[key] = problem is None
                if problem is not None:
                    warn(f"Skipping recipe {recipe.name or recipe.id[:12]} for {n} states: "
                         f"{problem}")
            if not applicable[key]:
                continue
            for width, height in sizes:
                for seed in seeds:
                    runs.append(RunSpec(rule, recipe.id, recipe.name, width, height, seed))
    return runs


def recipe_problem(store: RecipeStore, recipe_id: str, n: int) -> str | None:
    """Why a recipe doesn't apply to rules with n states (its field breaks the contract), or
    None if it does."""
    try:
        core.initial_state(store.resolved_text(recipe_id), 16, 16, 0, n)
        return None
    except ValueError as e:
        return str(e)


@dataclass
class BatchResult:
    """The columns of one batch: runs[positions[k]] has row k of every column."""
    positions: list[int]
    state_count: int
    columns: dict[str, np.ndarray]


def run_batches(runs: list[RunSpec], protocol: Protocol, store: RecipeStore, threads: int,
                progress: Callable[[int, int], None] | None = None,
                drop_tests: Sequence = (), lookahead: bool = False,
                dull_stops: Sequence = ()) -> Iterator[BatchResult]:
    """The runs in batches of one state count, count_self and size, as columns of
    `core.run_batch` (with `dull_test` if there are drop tests, `dull_step` if there are
    dull stops; with `lookahead`, judged first; tests and stops as names or (name,
    {parameter: value}), see `core.run_batch`)."""
    groups: dict[tuple, list[int]] = defaultdict(list)
    for i, run in enumerate(runs):
        n, count_self, _ = core.parse_rule_code(run.rule.code)
        groups[(n, count_self, run.width, run.height)].append(i)

    texts: dict[str, str] = {}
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
                threads=threads, progress=chunk_progress, drop_tests=list(drop_tests),
                lookahead=lookahead, dull_stops=list(dull_stops))
            yield BatchResult(chunk, n, columns)
            done += len(chunk)


def run_all(runs: list[RunSpec], protocol: Protocol, store: RecipeStore, threads: int,
            progress: Callable[[int, int], None] | None = None) -> list[dict]:
    """Records of all runs, in the order of `runs`."""
    version = core.code_version()
    registry = columns_mod.load()
    records: list[dict | None] = [None] * len(runs)
    for batch in run_batches(runs, protocol, store, threads, progress):
        for k, i in enumerate(batch.positions):
            record = make_record(runs[i], protocol, version,
                                 {name: col[k] for name, col in batch.columns.items()})
            registry.check_record(record, protocol.time_bins, batch.state_count)
            records[i] = record
    return records  # type: ignore[return-value]


def make_record(run: RunSpec, protocol: Protocol, version: str, values: dict) -> dict:
    record = {
        "rule": run.rule.code,
        "rule_canonical": run.rule.canonical,
        "rule_flipped": run.rule.flipped,
        "rule_family": run.rule.family,
        "rule_index": run.rule.index,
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
