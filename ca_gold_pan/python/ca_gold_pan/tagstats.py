"""Metrics against tags: which features separate the runs of a tag from the others.

Method (vibe 000003, "M7.1 in detail"; vibe 000006):

- **Who takes part**, per tag T of aspect A: positives are the runs with T; negatives the runs
  with another tag of A but not T. Untagged runs (not seen) and runs without tags in A (not
  looked at) take no part.
- **Within a start.** Tags depend strongly on the initial state, so the AUC (the chance that a
  positive ranks above a negative, ties half) is counted over pairs of the same start
  (recipe) only, and pooled over starts.
- **Coverage.** A feature counts for a tag only if it is defined for at least `min_cover` of
  the tag's pairs; features defined for few runs reach AUC 1 by chance otherwise.
- **Chance level.** The best |AUC - 0.5| over all features with T shuffled within each start;
  `p` is the share of shuffles that do at least as well as the real tags.
- **Interval.** A bootstrap over rules (runs of one rule are drawn together).
"""

from __future__ import annotations

import collections
import itertools
import warnings
from dataclasses import dataclass, field

import numpy as np

from ca_gold_pan.features import FeatureTable, percentile_ranks

PAIR_BUDGET = 8_000_000  # comparisons per chunk of features


# ---- tags of the runs

def tag_sets(con, table: FeatureTable) -> list[dict[str, set[str]] | None]:
    """Per row of the table, its current tags by aspect (None if untagged). Marks at any step
    count; marks of other sizes are other trajectories and don't match."""
    rows = con.sql("SELECT target, aspect, tag FROM tags_long").fetchall()
    by_target: dict[str, dict[str, set[str]]] = collections.defaultdict(dict)
    for target, aspect, tag in rows:
        by_target[target].setdefault(aspect, set()).add(tag)
    return [by_target.get(t) for t in table.trajectories]


@dataclass
class Comparison:
    aspect: str
    tag: str
    rows: np.ndarray    # table rows taking part
    pos: np.ndarray     # bool per row of `rows`
    strata: np.ndarray  # the start of each row of `rows`

    @property
    def n_pos(self) -> int:
        return int(self.pos.sum())

    @property
    def n_neg(self) -> int:
        return int((~self.pos).sum())


def comparisons(table: FeatureTable, tags: list[dict[str, set[str]] | None],
                min_runs: int = 2) -> list[Comparison]:
    """A comparison per tag with at least `min_runs` positives and negatives."""
    strata_all = table.ids["init_recipe"]
    out = []
    aspects = sorted({a for t in tags if t for a in t})
    for aspect in aspects:
        rows = np.array([i for i, t in enumerate(tags) if t and t.get(aspect)], dtype=int)
        names = sorted({g for i in rows for g in tags[i][aspect]})
        for tag in names:
            pos = np.array([tag in tags[i][aspect] for i in rows])
            if pos.sum() >= min_runs and (~pos).sum() >= min_runs:
                out.append(Comparison(aspect, tag, rows, pos, strata_all[rows]))
    return out


# ---- AUC within strata

def _stratum_index(strata: np.ndarray) -> list[np.ndarray]:
    return [np.where(strata == s)[0] for s in np.unique(strata)]


def pair_auc(x: np.ndarray, pos: np.ndarray, strata: np.ndarray | list[np.ndarray],
             min_cover: float = 0.6) -> tuple[np.ndarray, int]:
    """AUC per feature over pairs (positive, negative) of the same stratum.

    x: (features, runs) values (NaN = not defined); pos: bool per run; strata: a label per run
    or the run indices of each stratum. Returns (auc per feature, NaN where the feature covers
    less than `min_cover` of the pairs; the number of pairs)."""
    nf = x.shape[0]
    num = np.zeros(nf)
    pairs = np.zeros(nf)
    full = 0
    index = _stratum_index(strata) if isinstance(strata, np.ndarray) else strata
    for idx in index:
        p = idx[pos[idx]]
        n = idx[~pos[idx]]
        if len(p) == 0 or len(n) == 0:
            continue
        full += len(p) * len(n)
        step = max(1, PAIR_BUDGET // (len(p) * len(n)))
        for f0 in range(0, nf, step):
            d = x[f0:f0 + step, p][:, :, None] - x[f0:f0 + step, n][:, None, :]
            valid = ~np.isnan(d)
            num[f0:f0 + step] += (np.where(valid, (d > 0) + 0.5 * (d == 0), 0)).sum((1, 2))
            pairs[f0:f0 + step] += valid.sum((1, 2))
    with np.errstate(invalid="ignore", divide="ignore"):
        auc = num / pairs
    auc[pairs < max(1, min_cover * full)] = np.nan
    return auc, full


def shuffle_within(pos: np.ndarray, index: list[np.ndarray], rng) -> np.ndarray:
    out = pos.copy()
    for idx in index:
        out[idx] = rng.permutation(pos[idx])
    return out


def best_deviation(auc: np.ndarray) -> float:
    dev = np.abs(auc - 0.5)
    return float(np.nanmax(dev)) if np.isfinite(dev).any() else 0.0


def chance(x: np.ndarray, pos: np.ndarray, strata: np.ndarray, shuffles: int, rng,
           min_cover: float = 0.6) -> np.ndarray:
    """The best |AUC - 0.5| over all features for each of `shuffles` shuffles of pos within
    strata."""
    index = _stratum_index(strata)
    return np.array([best_deviation(pair_auc(x, shuffle_within(pos, index, rng), index,
                                             min_cover)[0]) for _ in range(shuffles)])


def bootstrap(x: np.ndarray, pos: np.ndarray, strata: np.ndarray, rules: np.ndarray,
              draws: int, rng) -> np.ndarray:
    """(features, 2): the 2.5 and 97.5 percentiles of the AUC over draws of rules with
    replacement (all runs of a drawn rule come along)."""
    rule_rows = [np.where(rules == r)[0] for r in np.unique(rules)]
    out = np.full((x.shape[0], draws), np.nan)
    for b in range(draws):
        pick = rng.integers(0, len(rule_rows), len(rule_rows))
        rows = np.concatenate([rule_rows[i] for i in pick])
        if pos[rows].all() or not pos[rows].any():
            continue
        out[:, b] = pair_auc(x[:, rows], pos[rows], strata[rows], min_cover=0.0)[0]
    with np.errstate(all="ignore"):
        lo = np.nanpercentile(out, 2.5, axis=1) if np.isfinite(out).any() else out[:, 0]
        hi = np.nanpercentile(out, 97.5, axis=1) if np.isfinite(out).any() else out[:, 0]
    return np.column_stack([lo, hi])


def distinct_best(auc: np.ndarray, x: np.ndarray, count: int, max_corr: float = 0.9
                  ) -> list[int]:
    """Up to `count` features by |AUC - 0.5|, skipping one whose values correlate (|r| >
    max_corr over the runs both define) with a feature already taken."""
    order = [int(i) for i in np.argsort(-np.nan_to_num(np.abs(auc - 0.5), nan=-1))
             if np.isfinite(auc[i])]
    taken: list[int] = []
    for i in order:
        if len(taken) == count:
            break
        if all(abs(_corr(x[i], x[j])) <= max_corr for j in taken):
            taken.append(i)
    return taken


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 3 or np.std(a[m]) == 0 or np.std(b[m]) == 0:
        return 0.0
    return float(np.corrcoef(a[m], b[m])[0, 1])


# ---- the analysis

@dataclass
class Feature:
    name: str
    auc: float
    low: float
    high: float


@dataclass
class TagResult:
    aspect: str
    tag: str
    n_pos: int
    n_neg: int
    rules_pos: int
    starts: dict[str, int]          # start name -> positives
    auc: np.ndarray                 # per feature (NaN: not enough coverage)
    chance95: float                 # as an AUC: 0.5 + the 95th percentile of shuffles
    p: float
    best: list[Feature]
    rows_pos: list[int]
    rows_neg: list[int]
    diagnostic: dict[str, tuple[str, float, float, float]] = field(default_factory=dict)
    # name of the feature set -> (best feature, AUC, chance95, p)

    @property
    def separated(self) -> bool:
        return self.p < 0.05

    @property
    def few(self) -> bool:
        return self.n_pos < 5 or self.rules_pos < 3


@dataclass
class Similarity:
    cooccurrence: list[tuple[str, str, float, int]]   # tag a, tag b, Jaccard, runs together
    profiles: list[tuple[str, str, float]]            # tag a, tag b, correlation
    close_apart: list[tuple[str, str, float]]         # close profiles, never together
    together_far: list[tuple[str, str, float, float]]  # often together, distant profiles


@dataclass
class Analysis:
    scan: str
    table: FeatureTable
    results: list[TagResult]
    similarity: Similarity
    tagged: int
    settings: dict


def _label(aspect: str, tag: str) -> str:
    return f"{aspect}:{tag}"


def _diagnostic_sets(table: FeatureTable) -> dict[str, tuple[list[str], np.ndarray]]:
    """Raw time bins and means over thirds, ranked like the features."""
    raw_names, raw, third_names, thirds = [], [], [], []
    for s, y in table.bins.items():
        b = y.shape[1]
        for j in range(b):
            raw_names.append(f"{s} bin {j}")
            raw.append(percentile_ranks(y[:, j], table.group_index))
        edges = np.linspace(0, b, 4).round().astype(int)
        for j, part in enumerate(("first", "middle", "last")):
            third_names.append(f"{s} {part} third")
            with np.errstate(all="ignore"):
                m = y[:, edges[j]:max(edges[j] + 1, edges[j + 1])].mean(1)
            thirds.append(percentile_ranks(m, table.group_index))
    out = {}
    if raw:
        out["time bins"] = (raw_names, np.array(raw))
        out["thirds"] = (third_names, np.array(thirds))
    return out


def analyse(con, scan: str, table: FeatureTable, shuffles: int = 500, draws: int = 200,
            top: int = 5, min_cover: float = 0.6, min_runs: int = 2, seed: int = 0,
            diagnostic: bool = True, progress=None) -> Analysis:
    rng = np.random.default_rng(seed)
    tags = tag_sets(con, table)
    comps = comparisons(table, tags, min_runs)
    x_all = table.ranks.T
    rules = table.ids["rule"]
    names = table.ids["init_name"]
    diag_sets = _diagnostic_sets(table) if diagnostic else {}
    results = []
    for k, c in enumerate(comps):
        if progress:
            progress(k, len(comps), _label(c.aspect, c.tag))
        x = x_all[:, c.rows]
        auc, _ = pair_auc(x, c.pos, c.strata, min_cover)
        null = chance(x, c.pos, c.strata, shuffles, rng, min_cover)
        observed = best_deviation(auc)
        p = float((null >= observed - 1e-12).mean()) if shuffles else float("nan")
        chance95 = 0.5 + float(np.quantile(null, 0.95)) if shuffles else float("nan")
        best = distinct_best(auc, x, top)
        intervals = bootstrap(x[best], c.pos, c.strata, rules[c.rows], draws, rng) \
            if best and draws else np.full((len(best), 2), np.nan)
        pos_rows = c.rows[c.pos]
        r = TagResult(
            c.aspect, c.tag, c.n_pos, c.n_neg, len(set(rules[pos_rows])),
            dict(collections.Counter(names[pos_rows]).most_common()), auc, chance95, p,
            [Feature(table.names[i], float(auc[i]), float(lo), float(hi))
             for i, (lo, hi) in zip(best, intervals)],
            [int(i) for i in pos_rows], [int(i) for i in c.rows[~c.pos]])
        reduced = ("features", table.names, x, auc, null)
        for label, (dnames, dx) in [("features", (None, None))] + list(diag_sets.items()):
            if label == "features":
                dn, xx, a, nl = reduced[1:]
            else:
                dn, xx = dnames, dx[:, c.rows]
                a, _ = pair_auc(xx, c.pos, c.strata, min_cover)
                nl = chance(xx, c.pos, c.strata, max(1, shuffles // 2), rng, min_cover)
            if not np.isfinite(a).any():
                continue
            i = int(np.nanargmax(np.abs(a - 0.5)))
            dev = abs(a[i] - 0.5)
            r.diagnostic[label] = (dn[i], float(a[i]), 0.5 + float(np.quantile(nl, 0.95)),
                                   float((nl >= dev - 1e-12).mean()))
        results.append(r)
    if progress:
        progress(len(comps), len(comps), "")
    sim = similarity(table, tags, min_cover)
    return Analysis(scan, table, results, sim, sum(t is not None for t in tags),
                    dict(shuffles=shuffles, draws=draws, top=top, min_cover=min_cover,
                         min_runs=min_runs, seed=seed))


def similarity(table: FeatureTable, tags: list[dict[str, set[str]] | None],
               min_cover: float = 0.6, min_runs: int = 3, count: int = 15) -> Similarity:
    """Tags compared by the runs they share (Jaccard index) and by their metric profiles: per
    feature, the mean rank of the tag's runs minus 0.5 (ranks are within start, so profiles
    are relative to a typical run of the same start)."""
    runs: dict[str, set[int]] = collections.defaultdict(set)
    for i, t in enumerate(tags):
        for a, ts in (t or {}).items():
            for g in ts:
                runs[_label(a, g)].add(i)
    labels = sorted(l for l, r in runs.items() if len(r) >= min_runs)
    profiles = {}
    for l in labels:
        rows = sorted(runs[l])
        x = table.ranks[rows]
        defined = np.isfinite(x).mean(0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # features no run defines
            prof = np.nanmean(x, 0) - 0.5
        prof[defined < min_cover] = np.nan
        profiles[l] = prof
    jac, corr = {}, {}
    for a, b in itertools.combinations(labels, 2):
        inter = len(runs[a] & runs[b])
        jac[a, b] = (inter / len(runs[a] | runs[b]), inter)
        corr[a, b] = _corr(profiles[a], profiles[b])
    co = sorted(((a, b, j, n) for (a, b), (j, n) in jac.items() if n), key=lambda t: -t[2])
    pr = sorted(((a, b, c) for (a, b), c in corr.items()), key=lambda t: -t[2])
    apart = [(a, b, c) for a, b, c in pr if jac[a, b][1] == 0 and c >= 0.7]
    far = sorted(((a, b, jac[a, b][0], c) for (a, b), c in corr.items()
                  if jac[a, b][0] >= 0.3 and c <= 0.2), key=lambda t: t[3])
    return Similarity(co[:count], pr[:count], apart[:count], far[:count])
