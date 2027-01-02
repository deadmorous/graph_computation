"""Islands as initial states: exact pre-runs of the first islands of a rule's state count
(ca::init_islands; definitions in ca_gold_pan/doc/init-islands.md)."""

from __future__ import annotations

import functools
import math
import re
import time
from dataclasses import dataclass, field

import _ca_gold_pan as core

OUTCOMES = ("vanished", "periodic", "spaceship", "spaceship_debris", "bounded_aperiodic",
            "grows_line", "grows_still_interior", "grows_active_interior", "merged")
PROFILES = ("movers", "fillers")


@dataclass
class PreRunParams:
    """Parameters of the pre-run (T, t0, G, d, the early stop) and of the profiles (an
    island is kept if any of them keeps it)."""
    steps: int = 64
    transient: int = 10
    growth: int = 8
    interior_depth: int = 4
    still_share: float = 0.05
    merge_cells: int = 1024
    profiles: tuple[str, ...] = ("movers",)
    max_speed: float = 0.75
    keep_spaceships: bool = False
    early_step: int = 24
    early_speed: float | None = None   # None: max_speed
    early_share: float = 0.25
    debris_steps: int = 256     # spaceships with debris: the extended pre-run (0: off)
    part_steps: int = 256       # the most steps the parts of a split run alone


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


def check_profiles(profiles) -> None:
    if not profiles:
        raise ValueError(f"no profile given ({', '.join(PROFILES)})")
    for p in profiles:
        if p not in PROFILES:
            raise ValueError(f"unknown profile {p!r} ({', '.join(PROFILES)})")
    if len(set(profiles)) != len(profiles):
        raise ValueError(f"profiles repeat: {', '.join(profiles)}")


def profiles_text(p: PreRunParams) -> str:
    parts = []
    for name in p.profiles:
        parts.append(f"movers (max_speed {p.max_speed})" if name == "movers"
                     else f"fillers (keep_spaceships {str(p.keep_spaceships).lower()})")
    return ", ".join(parts)


def pre_run(rule: str, budget: int, box: tuple[int, int] | None = None,
            params: PreRunParams | None = None) -> IslandReport:
    """Pre-runs the first `budget` islands (none past `box`) under `rule`."""
    params = params or PreRunParams()
    if budget <= 0:
        raise ValueError(f"the budget must be positive, not {budget}")
    state_count, _, _ = core.parse_rule_code(rule)
    start = time.perf_counter()
    codes, last = core.enumerate_islands(state_count, budget, box)
    columns = pre_run_codes(rule, codes, params)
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
    debris = (f", ships with debris: split at T, else at {p.debris_steps}, parts alone up to "
              f"{p.part_steps} steps" if p.debris_steps else ", no ships with debris")
    early = (f"early stop at {p.early_step} from speed "
             f"{p.max_speed if p.early_speed is None else p.early_speed} and interior "
             f"change above {p.early_share}"
             if p.early_step else "no early stop")
    n = len(report.codes)
    kept = report.rows(kept_only=True)
    lines = [
        f"{report.rule}",
        f"  {n} islands of {report.state_count} states (budget {report.budget}"
        + (f", box limit {_box_text(report.box)}" if report.box else "")
        + f"; boxes complete up to {_box_text(report.last_complete_box)})",
        f"  pre-run T={p.steps} t0={p.transient} G={p.growth} d={p.interior_depth} "
        f"still_share={p.still_share} merge_cells={p.merge_cells}, {early}{debris}",
        f"  profiles {profiles_text(p)}: {len(kept)} kept; {report.seconds:.3f} s",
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
                      f"{'shift':>8} {'box':>8} {'speed':>6} {'debris':>6}"]
        for r in kept:
            ships = r["outcome"] in ("spaceship", "spaceship_debris")
            shift = f"{r['dx']},{r['dy']}" if ships else ""
            period = str(r["period"]) if r["period"] else ""
            box = f"{r['width']}x{r['height']}"
            debris = str(r["debris_cells"]) if r["outcome"] == "spaceship_debris" else ""
            lines.append(f"  {r['ordinal']:7}  {r['island']:{width}}  {r['outcome']:22} "
                         f"{period:>6} {shift:>8} {box:>8} {r['growth_speed']:6.3f} "
                         f"{debris:>6}")
    ships = list(dict.fromkeys(c for codes in report.columns["ship_codes"] for c in codes))
    if ships:
        lines += ["", f"  ships ({len(ships)}, of all islands, in the phase of the smallest "
                      f"box; usable as Playground recipes):"]
        lines += [f"    {c}" for c in ships]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------
# Island stages of scans (vibe 000014, A2).

# Pre-run parameters a scan description may give (keys as in PreRunParams).
PARAM_KEYS = ("steps", "transient", "growth", "interior_depth", "still_share", "merge_cells",
              "max_speed", "keep_spaceships", "early_step", "early_speed", "early_share",
              "debris_steps", "part_steps")


@functools.lru_cache(maxsize=64)
def complete_box_codes(state_count: int, budget: int,
                       box: tuple[int, int] | None = None) -> tuple[str, ...]:
    """The codes of the islands of the complete boxes within the budget (and up to `box`):
    the slots of an island stage. Such a set holds the flip of each of its islands (the flip
    keeps the box), so flip_sym cover needs no flipped recipe."""
    _, last = core.enumerate_islands(state_count, budget, box)
    last = tuple(last)
    if last[0] == 0:
        return ()
    codes, _ = core.enumerate_islands(state_count, budget, last)
    return tuple(codes)


def pre_run_codes(rule: str, codes, params: PreRunParams) -> dict[str, list]:
    """The pre-run columns (as core.pre_run_islands) of the given islands under a rule."""
    check_profiles(params.profiles)
    return core.pre_run_islands(
        rule, list(codes), steps=params.steps, transient=params.transient,
        growth=params.growth, interior_depth=params.interior_depth,
        still_share=params.still_share, merge_cells=params.merge_cells,
        profiles=list(params.profiles), max_speed=params.max_speed,
        keep_spaceships=params.keep_spaceships, early_step=params.early_step,
        early_speed=params.early_speed, early_share=params.early_share,
        debris_steps=params.debris_steps, part_steps=params.part_steps)


ISLAND_CODE_RE = re.compile(r"^B[0-9]+:[1-9][0-9]*x[1-9][0-9]*:[0-9]+(/[0-9]+)*$")


def island_recipe_text(code: str) -> str:
    """The text of the recipe of one island: the preset `islands` with input island set
    to `code` and without `flip: self` (one island is not flip-symmetric)."""
    if not ISLAND_CODE_RE.match(code):
        raise ValueError(f"not an island code (B<background>:<w>x<h>:<rows>): {code!r}")
    from ca_gold_pan.store import PRESETS_DIR
    text = (PRESETS_DIR / "islands.gc").read_text()
    body = text[text.index("graph:"):]
    old = """      type: String
      value: ""
"""
    if old not in body:
        raise RuntimeError("the preset islands.gc has no empty island input")
    body = body.replace(old, f"""      type: String
      value: "{code}"
""")
    return (f"# Initial state recipe: the island {code} on its uniform background, its box "
            f"centred\n# (made by `ca_gold_pan recipe island` from the preset islands).\n"
            + body)
