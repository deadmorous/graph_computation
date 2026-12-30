"""Islands as initial states: exact pre-runs of the first islands of a rule's state count
(ca::init_islands; definitions in ca_gold_pan/doc/init-islands.md)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import _ca_gold_pan as core

OUTCOMES = ("vanished", "periodic", "spaceship", "bounded_aperiodic", "grows_line",
            "grows_still_interior", "grows_active_interior", "merged")
PROFILES = ("movers", "fillers")


@dataclass
class PreRunParams:
    """Parameters of the pre-run (T, t0, G, d) and of the profile."""
    steps: int = 64
    transient: int = 10
    growth: int = 8
    interior_depth: int = 4
    still_share: float = 0.05
    merge_cells: int = 1024
    profile: str = "movers"
    max_speed: float = 0.75
    keep_spaceships: bool = False


@dataclass
class IslandReport:
    rule: str
    state_count: int
    params: PreRunParams
    codes: list[str]
    columns: dict[str, list]
    last_complete_box: tuple[int, int]
    seconds: float
    budget: int
    box: tuple[int, int] | None = None
    counts: dict[str, int] = field(default_factory=dict)

    def rows(self, kept_only: bool = False) -> list[dict]:
        """One dict per island: ordinal, code and the columns."""
        names = list(self.columns)
        return [{"ordinal": i, "island": code, **{n: self.columns[n][i] for n in names}}
                for i, code in enumerate(self.codes)
                if not kept_only or self.columns["kept"][i]]


def json_safe(row: dict) -> dict:
    """NaN (interior_change where there is none) as None."""
    return {k: None if isinstance(v, float) and math.isnan(v) else v for k, v in row.items()}


def parse_box(text: str) -> tuple[int, int]:
    """'3x2' -> (3, 2)."""
    w, sep, h = text.lower().partition("x")
    try:
        if sep and int(w) > 0 and int(h) > 0:
            return int(w), int(h)
    except ValueError:
        pass
    raise ValueError(f"a box is WIDTHxHEIGHT, e.g. 3x3, not {text!r}")


def pre_run(rule: str, budget: int, box: tuple[int, int] | None = None,
            params: PreRunParams | None = None) -> IslandReport:
    """Pre-runs the first `budget` islands (none past `box`) under `rule`."""
    params = params or PreRunParams()
    if budget <= 0:
        raise ValueError(f"the budget must be positive, not {budget}")
    if params.profile not in PROFILES:
        raise ValueError(f"unknown profile {params.profile!r} ({', '.join(PROFILES)})")
    state_count, _, _ = core.parse_rule_code(rule)
    start = time.perf_counter()
    codes, last = core.enumerate_islands(state_count, budget, box)
    columns = core.pre_run_islands(
        rule, codes, steps=params.steps, transient=params.transient, growth=params.growth,
        interior_depth=params.interior_depth, still_share=params.still_share,
        merge_cells=params.merge_cells, profile=params.profile,
        max_speed=params.max_speed, keep_spaceships=params.keep_spaceships)
    seconds = time.perf_counter() - start
    counts = {o: 0 for o in OUTCOMES}
    for o in columns["outcome"]:
        counts[o] += 1
    return IslandReport(rule=rule, state_count=state_count, params=params, codes=codes,
                        columns=columns, last_complete_box=tuple(last), seconds=seconds,
                        budget=budget, box=box, counts=counts)


def _box_text(box: tuple[int, int]) -> str:
    return f"{box[0]}x{box[1]}" if box[0] else "none"


def format_report(report: IslandReport) -> str:
    p = report.params
    profile = (f"{p.profile} (max_speed {p.max_speed})" if p.profile == "movers"
               else f"{p.profile} (keep_spaceships {str(p.keep_spaceships).lower()})")
    n = len(report.codes)
    kept = report.rows(kept_only=True)
    lines = [
        f"{report.rule}",
        f"  {n} islands of {report.state_count} states (budget {report.budget}"
        + (f", box limit {_box_text(report.box)}" if report.box else "")
        + f"; boxes complete up to {_box_text(report.last_complete_box)})",
        f"  pre-run T={p.steps} t0={p.transient} G={p.growth} d={p.interior_depth} "
        f"still_share={p.still_share} merge_cells={p.merge_cells}, "
        f"profile {profile}: {len(kept)} kept; {report.seconds:.3f} s",
        "",
        f"  {'outcome':24} {'islands':>8} {'kept':>6}",
    ]
    kept_by = {o: 0 for o in OUTCOMES}
    for r in kept:
        kept_by[r["outcome"]] += 1
    for o in OUTCOMES:
        lines.append(f"  {o:24} {report.counts[o]:8} {kept_by[o]:6}")
    if kept:
        width = max(12, max(len(r["island"]) for r in kept))
        lines += ["", f"  {'ordinal':>7}  {'island':{width}}  {'outcome':22} {'period':>6} "
                      f"{'shift':>8} {'box':>8} {'speed':>6}"]
        for r in kept:
            shift = f"{r['dx']},{r['dy']}" if r["outcome"] == "spaceship" else ""
            period = str(r["period"]) if r["period"] else ""
            box = f"{r['width']}x{r['height']}"
            lines.append(f"  {r['ordinal']:7}  {r['island']:{width}}  {r['outcome']:22} "
                         f"{period:>6} {shift:>8} {box:>8} {r['growth_speed']:6.3f}")
    return "\n".join(lines)
