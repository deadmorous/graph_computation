"""Named run tests: the entry conditions of run stages (vibe 000011, milestone 4).

A run stage after the first lists entries in its description's `when`; an entry is a run test
with parameters and `runs: k`, and enters the rule when at least k runs of the rule's earlier
stages pass the test. A test reads a batch's columns (numpy arrays, one value per run) and
gives one boolean per run; it is implemented once, here, and documented in TEMPLATE.yaml.

Columns of dropped runs: with `lookahead`, a dropped run carries only the drop tests' metrics,
and a run ended by a dull stop carries none (only `dull_step`). Each test says how it treats
them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

ENTRY_KEY = "runs"          # the entry's own parameter: how many runs must pass


@dataclass(frozen=True)
class RunTest:
    params: dict[str, float]        # parameter -> default
    doc: str
    metrics: tuple[str, ...]        # the metrics whose columns it reads
    columns: tuple[str, ...]        # the record columns it reads
    # (columns, parameters) -> bool per run. `columns` holds the record columns it reads
    # (scalars as float arrays, NaN where missing) and `dull_reason` (None if kept),
    # `dull_step` (-1 if no dull stop ended the run).
    passes: Callable[[dict, dict], np.ndarray]


def _kept(c, q):
    return np.array([r is None for r in c["dull_reason"]], dtype=bool)


def _moving_quiet(c, q):
    kept = _kept(c, q)
    with np.errstate(invalid="ignore"):
        return (kept & (c["cycle_period"] == 0)
                & (c["dominant_state_frac_final"] >= q["background"])
                & (c["shift_match_final"] - c["shift_match_zero_final"] >= q["margin"]))


def _late_settle(c, q):
    start = c["cycle_start"]
    # A run ended by the vanished stop is in a cycle by its dull step (its cycle_start is not
    # stored); use that step as an upper bound of the cycle's start.
    stopped = np.array([r == "vanished" for r in c["dull_reason"]]) & (c["dull_step"] >= 0)
    start = np.where(np.isnan(start) & stopped, c["dull_step"], start)
    with np.errstate(invalid="ignore"):
        return start >= q["from_step"]


RUN_TESTS: dict[str, RunTest] = {
    "kept": RunTest(
        {}, "the run was kept (no drop test dropped it)", (), (), _kept),
    "moving_quiet": RunTest(
        {"background": 0.85, "margin": 0.3},
        "something moves rigidly over a quiet background (metrics.md, \"Reading the metrics "
        "together\"): a kept run with no global cycle (cycle_period 0), the most common state "
        "on at least `background` of the last frame (dominant_state_frac_final), and the best "
        "shifted match at least `margin` above the unshifted one (shift_match_final - "
        "shift_match_zero_final); reads the last frame only",
        ("global_cycle", "state_entropy", "shift_matching"),
        ("cycle_period", "dominant_state_frac_final", "shift_match_final",
         "shift_match_zero_final"), _moving_quiet),
    "late_settle": RunTest(
        {"from_step": 500.0},
        "a long transient: the field first repeats at step `from_step` or later "
        "(cycle_start); dropped runs count too (a run ended by the vanished stop at its "
        "dull_step)",
        ("global_cycle",), ("cycle_start",), _late_settle),
}


def check_entry(name: str, params: dict) -> None:
    """Raises ValueError unless the test is known, its parameters are its own (and `runs`),
    and `runs` is a whole number >= 1."""
    if name not in RUN_TESTS:
        raise ValueError(f"unknown run test {name}; known: {', '.join(RUN_TESTS)}")
    own = RUN_TESTS[name].params
    unknown = sorted(set(params) - set(own) - {ENTRY_KEY})
    if unknown:
        raise ValueError(f"run test {name} has no parameters {', '.join(unknown)}; its "
                         f"parameters: {', '.join([*own, ENTRY_KEY])}")
    runs = params.get(ENTRY_KEY, 1)
    if runs != int(runs) or runs < 1:
        raise ValueError(f"{ENTRY_KEY} must be a whole number >= 1, got {runs:g}")


def entry_doc() -> str:
    """The run tests with their parameters' defaults, for the template."""
    def one(name, t):
        params = ", ".join(f"{k} {v:g}" for k, v in t.params.items())
        return f"{name}{f' ({params})' if params else ''}: {t.doc}"
    return "; ".join(one(n, t) for n, t in RUN_TESTS.items())


def entering(when, slots: np.ndarray, columns: dict, candidates: set[int]) -> set[int]:
    """The rule slots among `candidates` that pass a stage's entry: for any one entry, at
    least `runs` of the rule's runs pass the run test. `slots`: the rule slot of each run (of
    the earlier stages); `columns`: as for RunTest.passes, over the same runs."""
    result: set[int] = set()
    for name, params in when:
        test = RUN_TESTS[name]
        q = {**test.params, **params}
        need = int(q.pop(ENTRY_KEY, 1))
        passed = slots[test.passes(columns, q)]
        found, counts = np.unique(passed, return_counts=True)
        result |= {int(s) for s, n in zip(found, counts) if n >= need and int(s) in candidates}
    return result

