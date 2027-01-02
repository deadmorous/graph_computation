"""Similar runs of one rule (vibe 000014, A3; definitions in ca_gold_pan/doc/metrics.md,
"Similar runs").

A run's **signature** is a set of feature groups taken from its metric columns: each time
series is a group (one value per time bin), and the final-frame values together are one
group (17 values); values are scaled to [0, 1] (spatial correlations, in [-1, 1], are
halved). The **distance** of two runs is the largest, over the groups, of the mean absolute
difference within a group (a value missing in one run counts as 1, in both as 0). Global
cycles are not compared: a few oscillators of different periods change the global period
without changing much else. A run's **kind** must match: runs of spaceship islands are
similar only to runs of spaceship islands with the same ships (their canonical codes, so
rotated and mirrored copies match; with or without debris; in scans before A4, without ship
codes: the same period and speed), never to runs of other islands; runs without an island
all have one kind. Within a set of runs (a rule's kept runs of one stage and size),
**representatives** are chosen greedily in the given order: a run is a representative if
its distance to every earlier representative of its kind is above delta, else it is
similar to the nearest one (the earliest on ties).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# The feature groups (tuples of column names): each time series, and the final-frame values.
SERIES = ("activity", "state_entropy", "occupied", "extent", "ctx_entropy", "spatial_corr_d1",
          "shift_match")
FINALS = ("period_hist_final", "dominant_state_frac_final", "ctx_entropy_s2_final",
          "spatial_corr_final", "shift_match_final")
GROUPS = tuple((n,) for n in SERIES) + (FINALS,)
# Columns read: the groups'.
COLUMNS = SERIES + FINALS
# Island columns deciding the kind, read if the runs have them (scans with island stages).
KIND_COLUMNS = ("island_outcome", "island_period", "island_dx", "island_dy")
# Read too if present (scans since A4): the ships' codes decide the kind of spaceships.
SHIPS_COLUMN = "island_ships"
# Groups whose values lie in [-1, 1]: halved.
HALVED = {"spatial_corr_d1", "spatial_corr_final"}
DEFAULT_KEEP = 20


@dataclass(frozen=True)
class Groups:
    """The signatures of n runs: per group an (n, k) array, and the kinds (integers: equal
    for runs that may be similar)."""
    values: tuple[np.ndarray, ...]
    kind: np.ndarray

    def __len__(self) -> int:
        return len(self.kind)


def _matrix(column, name: str) -> np.ndarray:
    """A column (list of scalars or of lists, None for missing) as an (n, k) float array."""
    rows = [[np.nan] if v is None else (v if isinstance(v, (list, tuple, np.ndarray)) else [v])
            for v in column]
    width = max((len(r) for r in rows), default=1)
    out = np.full((len(rows), width), np.nan)
    for i, r in enumerate(rows):
        out[i, :len(r)] = [np.nan if x is None else x for x in r]
    return out / 2.0 if name in HALVED else out


def kind_key(outcome, period, dx, dy, ships=None) -> tuple:
    """A run's kind from its island columns: a spaceship island (with or without debris) by
    the set of its ships' codes (canonical, so rotated and mirrored copies are one kind), or
    without codes (scans before A4) by its period and speed (the shift up to rotation and
    mirroring); any other island; or no island (outcome None)."""
    if outcome is None:
        return ()
    if outcome in ("spaceship", "spaceship_debris") and ships:
        return ("spaceship", *sorted(set(ships)))
    if outcome in ("spaceship", "spaceship_debris"):
        return ("spaceship", int(period), *sorted((abs(int(dx)), abs(int(dy)))))
    return ("island",)


def groups(columns: dict) -> Groups:
    """The signatures of runs from their columns (dict of name -> list per run; the island
    columns KIND_COLUMNS are optional)."""
    n = len(columns[COLUMNS[0]])
    if all(c in columns for c in KIND_COLUMNS):
        ships = columns.get(SHIPS_COLUMN, [None] * n)
        keys = [kind_key(*v, s) for *v, s in zip(*(columns[c] for c in KIND_COLUMNS), ships)]
    else:
        keys = [()] * n
    codes: dict[tuple, int] = {}
    kind = np.array([codes.setdefault(k, len(codes)) for k in keys], np.int64)
    return Groups(tuple(np.hstack([_matrix(columns[c], c) for c in group])
                        for group in GROUPS), kind)


def distances(g: Groups, i: int, others: np.ndarray) -> np.ndarray:
    """The distances of run i to the runs `others` (indices): inf where the kinds differ."""
    worst = np.zeros(len(others))
    for v in g.values:
        a, b = v[i][None, :], v[others]
        d = np.abs(a - b)
        na, nb = np.isnan(a), np.isnan(b)
        d = np.where(na & nb, 0.0, np.where(na | nb, 1.0, d))
        worst = np.maximum(worst, d.mean(axis=1))
    worst[g.kind[others] != g.kind[i]] = np.inf
    return worst


def representatives(g: Groups, delta: float, order=None) -> np.ndarray:
    """For each run, the run it is similar to (its representative), or itself: greedily in
    `order` (default: as given)."""
    n = len(g)
    order = np.arange(n) if order is None else np.asarray(order)
    rep_of = np.full(n, -1, np.int64)
    reps: list[int] = []
    for i in order:
        if reps:
            d = distances(g, int(i), np.array(reps))
            k = int(np.argmin(d))
            if d[k] <= delta:
                rep_of[i] = reps[k]
                continue
        rep_of[i] = i
        reps.append(int(i))
    return rep_of
