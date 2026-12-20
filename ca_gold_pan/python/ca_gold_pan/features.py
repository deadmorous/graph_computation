"""Features of runs: one row per run of a scan, numbers comparable across runs.

From every metric column of the registry: scalars as they are, fixed-length columns element by
element, and per time series (vibe 000003, "M7.1 in detail"; vibe 000006):

- `X.mean`, `X.trend` (mean of the last third minus the first), `X.vn` (von Neumann ratio);
- a two-phase fit, the split that best divides the series into two flat parts: `X.split`
  (the split time as a fraction of the run), `X.before`, `X.after` (the levels) and
  `X.explained` (the share of the variance the split explains; 0 for a constant series).

Every feature is also ranked (percentiles in (0, 1)) within groups of comparable runs: the same
start (recipe), state count and size, over all runs of the scan, since raw scales differ a lot
between state counts and starts. Computed on demand, not stored.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pyarrow as pa

from ca_gold_pan import columns as columns_mod

SERIES_FEATURES = ("mean", "trend", "vn", "split", "before", "after", "explained")
ID_COLUMNS = ("run_index", "trajectory", "rule", "init_recipe", "init_name", "state_count",
              "width", "height")
EPS = 1e-12


@dataclass
class FeatureTable:
    """Features of the runs of one scan (one row per trajectory)."""
    names: list[str]
    values: np.ndarray          # (runs, features), NaN where not defined
    ranks: np.ndarray           # the same, as percentile ranks within `groups`
    ids: dict[str, np.ndarray]  # ID_COLUMNS
    groups: np.ndarray          # the rank group of each run
    group_index: list[np.ndarray]  # the rows of each group
    bins: dict[str, np.ndarray] = field(default_factory=dict)  # series name -> (runs, bins)

    def __len__(self) -> int:
        return len(self.values)

    @property
    def trajectories(self) -> np.ndarray:
        return self.ids["trajectory"]

    def column(self, name: str, ranked: bool = True) -> np.ndarray:
        return (self.ranks if ranked else self.values)[:, self.names.index(name)]


def two_phase(y: np.ndarray) -> tuple[np.ndarray, ...]:
    """The best split of each row of y (runs, bins) into two flat parts (least squares, each
    part at least one bin). Returns (split time as a fraction, level before, level after,
    share explained). A constant row: split NaN, both levels its value, explained 0."""
    n, b = y.shape
    if b < 2:
        nan = np.full(n, np.nan)
        return nan, y[:, 0].copy(), y[:, 0].copy(), nan
    cs = np.cumsum(y, 1)
    cs2 = np.cumsum(y * y, 1)
    total = cs2[:, -1] - cs[:, -1] ** 2 / b
    best = np.full(n, np.inf)
    best_k = np.ones(n, dtype=int)
    for k in range(1, b):
        left = cs2[:, k - 1] - cs[:, k - 1] ** 2 / k
        right_sum = cs[:, -1] - cs[:, k - 1]
        right = cs2[:, -1] - cs2[:, k - 1] - right_sum ** 2 / (b - k)
        err = left + right
        better = err < best - EPS
        best[better] = err[better]
        best_k[better] = k
    rows = np.arange(n)
    before = cs[rows, best_k - 1] / best_k
    after = (cs[:, -1] - cs[rows, best_k - 1]) / (b - best_k)
    varies = total > EPS
    safe = np.where(varies, total, 1.0)
    explained = np.where(varies, np.clip(1 - best / safe, 0, 1), 0.0)
    split = np.where(varies, best_k / b, np.nan)
    mean = cs[:, -1] / b
    before = np.where(varies, before, mean)
    after = np.where(varies, after, mean)
    return split, before, after, explained


def series_features(y: np.ndarray) -> dict[str, np.ndarray]:
    """Features of series y (runs, bins); rows with any NaN give NaN."""
    ok = ~np.isnan(y).any(1)
    yy = np.where(ok[:, None], y, 0.0)
    b = y.shape[1]
    third = max(1, int(np.ceil(b / 3)))
    mean = yy.mean(1)
    dev = ((yy - mean[:, None]) ** 2).sum(1)
    diff = (np.diff(yy, axis=1) ** 2).sum(1)
    varies = dev > EPS
    split, before, after, explained = two_phase(yy)
    out = {
        "mean": mean,
        "trend": yy[:, -third:].mean(1) - yy[:, :third].mean(1),
        "vn": np.where(varies, diff / np.where(varies, dev, 1.0), np.nan),
        "split": split, "before": before, "after": after, "explained": explained,
    }
    return {k: np.where(ok, v, np.nan) for k, v in out.items()}


def group_indices(groups: np.ndarray) -> list[np.ndarray]:
    """The row indices of each distinct group."""
    _, inverse = np.unique(groups, return_inverse=True)
    order = np.argsort(inverse, kind="stable")
    bounds = np.flatnonzero(np.diff(inverse[order])) + 1
    return np.split(order, bounds)


def percentile_ranks(x: np.ndarray, groups: np.ndarray | list[np.ndarray]) -> np.ndarray:
    """Ranks of x within each group as (rank + 0.5) / count, ties averaged; NaN stays NaN.
    `groups`: a label per row, or the row indices of each group (`group_indices`)."""
    out = np.full(len(x), np.nan)
    if isinstance(groups, np.ndarray):
        groups = group_indices(groups)
    for idx in groups:
        idx = idx[~np.isnan(x[idx])]
        if len(idx) == 0:
            continue
        v = x[idx]
        order = np.argsort(v, kind="mergesort")
        sorted_v = v[order]
        # average ranks of ties: first and last position of each distinct value
        starts = np.searchsorted(sorted_v, sorted_v, side="left")
        ends = np.searchsorted(sorted_v, sorted_v, side="right") - 1
        ranks = np.empty(len(v))
        ranks[order] = (starts + ends) / 2
        out[idx] = (ranks + 0.5) / len(v)
    return out


def _list_matrix(col: pa.ChunkedArray, length: int | None = None) -> np.ndarray:
    """A list column as a (rows, length) float matrix; null lists and elements as NaN, shorter
    lists padded with NaN."""
    arr = col.combine_chunks()
    n = len(arr)
    lengths = arr.value_lengths().fill_null(0).to_numpy(zero_copy_only=False)
    width = length if length is not None else (int(lengths.max()) if n else 0)
    out = np.full((n, width), np.nan)
    if n == 0 or width == 0:
        return out
    # The child values with absolute offsets (flatten() would drop the offsets' base);
    # null elements arrive as NaN.
    flat = arr.values.cast(pa.float64()).to_numpy(zero_copy_only=False)
    offsets = arr.offsets.to_numpy()[:-1]
    for j in range(width):
        has = lengths > j
        out[has, j] = flat[offsets[has] + j]
    return out


def _scalar(col: pa.ChunkedArray) -> np.ndarray:
    arr = col.combine_chunks()
    if pa.types.is_boolean(arr.type):
        arr = arr.cast(pa.int8())
    return arr.cast(pa.float64()).to_numpy(zero_copy_only=False)


def load(con, scan: str, registry: columns_mod.Registry | None = None) -> FeatureTable:
    """The feature table of a scan from a catalog connection. One row per trajectory (the
    first run by run_index); features that are null or constant for all runs are left out."""
    registry = registry or columns_mod.load()
    metric_columns = [c for c in registry.columns if c.status == "active" and c.metric]
    present = {r[0] for r in con.execute("DESCRIBE runs").fetchall()}
    metric_columns = [c for c in metric_columns if c.name in present]
    select = ", ".join(f'"{n}"' for n in list(ID_COLUMNS) + [c.name for c in metric_columns])
    table = con.sql(
        f"SELECT {select} FROM (SELECT *, row_number() OVER (PARTITION BY trajectory "
        f"ORDER BY run_index) AS nth FROM runs WHERE scan = ?) WHERE nth = 1 "
        f"ORDER BY run_index", params=[scan]).to_arrow_table()
    if table.num_rows == 0:
        raise ValueError(f"No runs in scan {scan!r}")
    ids = {}
    for name in ID_COLUMNS:
        arr = table.column(name).combine_chunks()
        ids[name] = np.array(arr.to_pylist(), dtype=object if pa.types.is_string(arr.type)
                             else None)
    names: list[str] = []
    cols: list[np.ndarray] = []
    bins: dict[str, np.ndarray] = {}
    for c in metric_columns:
        col = table.column(c.name)
        if c.shape == "scalar":
            names.append(c.name)
            cols.append(_scalar(col))
        elif c.shape == "time_bins":
            y = _list_matrix(col)
            if y.shape[1] == 0:
                continue
            bins[c.name] = y
            for k, v in series_features(y).items():
                names.append(f"{c.name}.{k}")
                cols.append(v)
        else:
            y = _list_matrix(col)
            for j in range(y.shape[1]):
                names.append(f"{c.name}[{j}]")
                cols.append(y[:, j])
    values = np.column_stack(cols) if cols else np.zeros((table.num_rows, 0))
    keep = [j for j in range(values.shape[1])
            if np.isfinite(values[:, j]).any() and np.nanstd(values[:, j]) > 0]
    names = [names[j] for j in keep]
    values = values[:, keep]
    groups = np.array([f"{r}|{n}|{w}x{h}" for r, n, w, h in
                       zip(ids["init_recipe"], ids["state_count"], ids["width"], ids["height"])],
                      dtype=object)
    index = group_indices(groups)
    ranks = np.column_stack([percentile_ranks(values[:, j], index)
                             for j in range(values.shape[1])]) if keep else values.copy()
    return FeatureTable(names, values, ranks, ids, groups, index, bins)
