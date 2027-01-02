# Metrics of a run

This document says what every column of a run record measures, how it is computed, and how
to read it. The definitions follow the code: `ca/include/ca/metrics/*.hpp` and
`ca/src/metrics/*.cpp` (CPU), and `ca/include/ca/cell/metrics.hpp` for the per-cell parts
shared with the GPU. If this text and the code disagree, the code is right.

`ca_gold_pan/columns.yaml` is the registry of all columns, with a one-line description of
each; `ca_gold_pan columns --doc` prints it. Derived columns and SQL macros are defined in
`ca_gold_pan/sql/catalog.sql`.

Typical values below are the 10th, 50th and 90th percentiles over `corpus1-3n`: 324,000 runs
of random 3-state rules, 64×64 torus, 1000 steps, all nine recipes (2026-12-13). They are
there for orientation only and differ by state count and recipe.

## Conventions

- **Field.** A `width × height` torus, 64×64 in the corpus. Cells hold states `0..N-1`.
- **Frames and steps.** Frame 0 is the initial state; step `t` makes frame `t`, for
  `t = 1..steps`.
- **Time bins.** Steps `1..steps` are split into `time_bins` contiguous bins of nearly equal
  length. Step `t` falls into bin `⌊(t−1)·B/S⌋`, where B is the number of bins and S the
  number of steps. With S = 1000 and B = 16, a bin has 62 or 63 steps. Frame 0 belongs to no
  bin.
- **Series columns** (shape `time_bins`) hold one value per bin, filled in one of two ways:
  - **pooled:** counted over every step of the bin. Example: `activity`, the mean over the
    bin's steps.
  - **sampled:** measured on one frame, the last frame of the bin.

  Pooled and sampled values of the same bin don't describe the same moment: a pooled value
  covers the whole bin, a sampled one only its last frame.
- **`*_final` columns** are the value for the last bin, pooled or sampled like the series.
  There are exceptions: `activity_last` and `damage_final` cover the last step alone, and
  `state_entropy_final` covers the last frame alone.
- **Normalized entropies** are divided by `log2(N)`, so 1 means "N equally frequent states"
  for any N, and 0 means one state.
- **Background and objects.** Several metrics split cells into a *background*, the most
  common state, and *objects*, all other cells. The background is taken either from the
  frame being measured (`euler`, `shift_matching`) or from frame 0 (`growth`); each metric
  below says which.
- **Integers first.** All metrics count integers during the run and compute floating-point
  values only at the end, so the CPU and the GPU produce identical records.

## Run spec columns

These describe what was run, not what happened.

| column | meaning |
|---|---|
| `rule` | The rule as run, as a rule code `<N><n\|s>:<table>`. |
| `rule_canonical`, `rule_flipped` | The canonical one of the rule and its flipped twin (states renumbered `s → N−1−s`), and whether `rule` is the flipped one. |
| `rule_family`, `rule_index` | The family the rule came from (`sum9-enum/v1`, `sum9-uniform/v1`) and its index in it. Null for rules given by hand. |
| `rule_origin` | `inline` or a file path for rules given by hand. |
| `init_recipe`, `init_name` | Id (SHA-256 of the recipe) and name of the initial state recipe; a `~flip` suffix means the flipped recipe. |
| `seed` | Seed of the recipe and of damage spreading. |
| `width`, `height`, `steps`, `time_bins` | The protocol. |
| `code_version` | `git describe` of the code that made the record. |
| `init_hash` | Hash of frame 0, to detect a recipe whose output changed. |
| `scan`, `run_index` | The scan and the run's place in it (scan output only). |

### Derived columns (`runs` view)

| column | meaning |
|---|---|
| `state_count` | N, from the rule code. |
| `count_self` | True for `s` rules: the cell's own state counts in its neighborhood sum. False for `n` rules. |
| `nochange_share` | The share of `-` (no change) entries in the rule table. The pilot showed it drives activity strongly; see `vibes/000004_rule-sampling-and-activity.md`. |

## `activity`: how much changes

- **What:** the fraction of cells whose state differs from the previous frame.
- **Columns:**
  - `activity` (series, pooled): the mean fraction per step within each bin;
  - `activity_mean`: the mean over all steps;
  - `activity_last`: the fraction on the last step alone.
- **Reading:**
  - 0 means frozen;
  - noise under N states changes about `1 − 1/N` of the cells per step (0.5, 0.67, 0.75, ...);
  - a field that is all one state and flips to another every step gives 1.
  - The rhythm of a periodic run is hidden: period 2 with every cell blinking gives 1. Use
    `lag_activity` for that.
- **Typical (3n):** `activity_mean` 0.001 / 0.38 / 0.57. 18 % of the `corpus1-3n` runs are dead
  by the last quarter.

## `state_entropy`: how mixed the states are

- **What:** the Shannon entropy of the state histogram, normalized.
- **Columns:**
  - `state_entropy` (series, pooled): the entropy of the histogram summed over all frames of
    the bin. This is **not** the mean of the per-frame entropies: a field that alternates
    between all-0 and all-1 gives 1 pooled, 0 per frame.
  - `state_entropy_final`: the entropy of the last frame;
  - `dominant_state_frac_final`: the largest share of one state in the last frame;
  - `state_sumsq` (series, pooled): Σᵢ pᵢ², the sum over the states i of the squared share pᵢ
    of state i, from the same histogram as `state_entropy` (pᵢ = cells in state i summed over
    the bin's frames / (cells × frames)).
- **Reading:**
  - 0 means one state everywhere;
  - 1 means all states equally common.
  - `state_sumsq` is the chance that two cells drawn at random (independently) are in the
    same state: 1 for one state everywhere, 1/N for N equally common states. 1 − Σᵢ pᵢ² is the
    activity of noise with these shares (each cell drawing its next state independently of
    its last): activity / (1 − Σᵢ pᵢ²) is about 1 for noise at any N.
  - It says nothing about structure: noise and a neat checkerboard both give 1. Pair it with
    `ctx_entropy` or `spatial_corr`.
- **Typical (3n):** `state_entropy_final` 0.002 / 0.82 / 0.98.

## `global_cycle`: does the whole field repeat

- **What:** the first time a frame exactly repeats an earlier frame, at most 64 steps back.
  Frames are compared by a 64-bit hash.
- **Columns:**
  - `cycle_period`: 1 for a frozen field, `p` for a cycle of period p ≤ 64, and 0 if no
    repetition was found within the run;
  - `cycle_start`: the first frame of the cycle, or −1.
- **Reading:**
  - Detection stops at the first repetition, so `cycle_start` measures the transient length
    and `cycle_period` the attractor's period.
  - It is global and exact. A field with one glider travelling across it repeats only after
    the glider has gone around the torus, which usually takes more than 64 steps, so it gets
    0. A field that is still except for one blinker gets 2.
- **Typical (3n):** 0 (no cycle within the run) 68 %, 1 (frozen) 18 %, 2 6 %, then 6, 4, 12, ...

## `periods`: per-cell periods and the "best lag"

The metric keeps the last 8 frames. For every lag `p = 1..8` it counts:

- the cells that differ from their own state `p` steps earlier (the **activity at lag p**);
- per cell, how many consecutive steps the cell has equalled its state `p` steps earlier.

A cell's **period** at the end of the run is the smallest `p` whose streak is at least
`max(2p, 8)` steps, i.e. the cell has repeated its last `p` states at least twice and for at
least 8 steps. If there is no such `p`, the period is 0 (aperiodic, or with a period above 8).

- **Columns:**
  - `period_hist_final` (9 values): the fractions of cells with period 0, 1, ..., 8 at the
    end. Index 0 is aperiodic, index 1 still.
  - `dominant_period`: the most common period, from 0 to 8.
  - `lag_activity` (8 values): the activity at lags 1..8, pooled over the last time bin.
  - `best_lag`: the lag with the lowest activity in the last bin (the smallest lag on ties);
    `best_lag_activity` is that activity.
  - `filtered_activity` (series, pooled): the activity at `best_lag` in every bin.
- **Reading:**
  - If you watch every `best_lag`-th frame, the field looks as still as it can.
  - High `activity` with `best_lag_activity` near 0 means the motion is only oscillation:
    blinkers and periodic textures.
  - `filtered_activity` is what is left once those oscillations are removed. It is the better
    signal of "something is going on" than `activity`.
  - `period_hist_final[0]` is the aperiodic share. Gliders count there too, since a moving
    cell does not repeat in place.
- **Typical (3n):** `best_lag` 1 / 1 / 3; `dominant_period` 0 / 0 / 1.

## `context_entropy`: how predictable the pattern is (at three scales)

- **What:** the conditional entropy of a cell's state given its four "already seen"
  neighbours W, NW, N and NE (raster-scan order), normalized. It estimates how many bits per
  cell a context-modelling compressor would need for the frame, so it measures spatial
  disorder.
  - It is computed from a histogram of (context, state) pairs. For N ≥ 5 the contexts are
    hashed into at most 2¹⁷/N bins.
  - It is biased low when the field has few cells compared with contexts. 4096 cells against
    N⁴ contexts makes the bias noticeable for N ≥ 4, and stronger at the coarse scales.
- **Scales:** scale 1 is the field itself. Scale 2 coarse-grains it by 2×2 blocks, each
  block taking its majority state (the earliest cell wins ties), giving 32×32. Scale 4 does
  that twice, giving 16×16.
- **Columns:**
  - `ctx_entropy`, `ctx_entropy_s2`, `ctx_entropy_s4` (series, sampled);
  - their `_final` values.
- **Reading:**
  - 0 means uniform or perfectly predictable (stripes, a checkerboard);
  - about 1 means noise.
  - Structured but non-trivial patterns sit in between.
  - The scale profile helps:
    - noise stays high at all scales, but less at s4 because of the bias;
    - fine texture on a coarse uniform layout drops sharply at s2 and s4;
    - large domains with ragged edges stay similar across scales.
- **Typical (3n):** scale 1: 0.002 / 0.76 / 0.95; s2: 0 / 0.63 / 0.87; s4: 0 / 0.51 / 0.65.

## `spatial_corr`: how far order reaches

- **What:** for an offset `d`, the share of cell pairs `d` apart (horizontally and
  vertically) with equal states, `P_eq`. It is rescaled by the chance that two independent
  cells are equal given the frame's histogram, `Σp²`, as
  `(P_eq − Σp²) / (1 − Σp²)`.
- **Columns:**
  - `spatial_corr_final`: the correlation at offsets 1, 2, 4, 8 and 16 in the last frame;
  - `spatial_corr_d1`, `spatial_corr_d4` (series, sampled): offsets 1 and 4.
- **Reading:**
  - 0 means independent cells (noise), and also a uniform frame by definition;
  - near 1 means large uniform domains;
  - negative means anti-correlated, like a checkerboard at offset 1.
  - How fast it decays from offset 1 to 16 gives the size of the domains or structures.
  - Periodic textures give oscillating values across offsets.

## `euler`: counting objects cheaply

- **What:** the Euler number (8-connectivity), which is the number of connected pieces
  minus the number of holes. It is computed from counts of 2×2 quad patterns (Gray's
  formula), so it costs as little as a histogram.
- **Columns:**
  - `euler_final` (N values): the Euler number of each state's cells in the last frame;
  - `objects_final`: the Euler number of the objects (cells not in the frame's most common
    state), from the last frame;
  - `object_density` (series, sampled): the same per 1000 cells.
- **Reading:**
  - With isolated blobs on a background it equals the blob count.
  - It can be **negative** when holes outnumber pieces. That happens in mixed or noisy
    fields, where the objects form a few big sponge-like networks with many holes.
  - Strongly negative values therefore point to connected noise, small positive values to
    few separate things, and large positive values to dust.
- **Typical (3n):** `objects_final` −380 / −79 / 210.

## `temporal_mi`: how much a frame remembers

- **What:** the mutual information between a cell's state at `t − lag` and at `t`, from the
  joint histogram over all cells, normalized.
- **Columns:**
  - `temporal_mi_final` (4 values): lags 1, 2, 4 and 8 at the last frame;
  - `temporal_mi_lag1` (series, sampled).
  - The value is null if the lag is longer than the time elapsed.
- **Reading:**
  - 1 means the frame was copied exactly, if all states are equally common;
  - 0 means no relation: noise, but also a uniform field, which carries no information.
  - High values at lag 2 and low at lag 1 mean period-2 oscillation.
  - Slow decay with lag means slowly evolving structures.

## `shift_matching`: is something moving

- **What:** for a sampled frame `t`, a lag (1, 2, 4 or 8) and a shift `(dx, dy)` with
  `|dx|, |dy| ≤ 2`, it computes the share of object cells (not in the frame's most common
  state) whose state equals the cell shifted by `(dx, dy)` in frame `t − lag`. It reports the
  best non-zero shift over all lags; ties go to the smallest lag, then the first shift in row
  order.
- **Columns:**
  - `shift_match_final`, with `_lag`, `_dx` and `_dy`: the best shift in the last frame;
  - `shift_match_zero_final`: the zero-shift match at the same lag;
  - `shift_match` (series, sampled): the best non-zero match per bin.
  - Matches are 0 if there are no object cells.
- **Reading:**
  - A match near 1 at a non-zero shift, clearly above the zero-shift match, means the objects
    moved rigidly: gliders, or a travelling texture.
  - Velocity is `(dx, dy) / lag`. Only speeds up to 2 cells per step at lag 1, or 1/4 cell
    per step at lag 8, show directly; faster or bigger moves do not.
  - **Not corrected for chance.** In noise an object cell matches a random cell with a
    probability of about its state's share. So 3-state noise gives about 0.3–0.4 at every
    shift, which is the corpus median. Compare it with `shift_match_zero_final` and with the
    noise level, not with 0.
- **Typical (3n):** `shift_match_final` 0 / 0.33 / 0.49; `shift_match_zero_final`
  0.23 / 0.44 / 1.0.

## `damage`: sensitivity to a small change

- **What:** a twin run whose frame 0 differs in one cell per 256 (16 cells on 64×64), each
  changed to a different state chosen from the seed. Both are stepped with the same rule,
  and the metric tracks the Hamming distance between them as a fraction of the cells.
  This doubles the cost of a run, until the twin is in a cycle (then its frames are replayed,
  see `ca/include/ca/cycle_replay.hpp`).
- **Columns:**
  - `damage` (series, pooled): the mean distance per bin;
  - `damage_initial`: the distance in frame 0, about 0.004;
  - `damage_final`: the distance on the last step;
  - `damage_healed_at`: the first step where the twins coincide, or −1.
- **Reading:**
  - The damage dies out (heals, or stays tiny) for ordered rules.
  - It quickly reaches the level of two unrelated fields for chaotic rules: about
    `1 − Σp²`, which is 0.5 for 2-state and 0.67 for 3-state noise.
  - Slow or partial spreading hints at complex behaviour.
  - Caveat: from a localized start (`pixel-1`, `patch-5`, `disk-16`), most perturbed cells
    land in the background, far from the seed pattern. How they behave says more about the
    rule's action on the background than about the pattern.
- **Typical (3n):** `damage_final` 0.007 / 0.56 / 0.66. Healing is rare, so the median of
  `damage_healed_at` is −1.

## `growth`: how a localized start spreads

- **What:** *occupied* cells are those not in the **background state of frame 0** (its most
  common state). This differs from `euler` and `shift_matching`, which take the background
  of the current frame.
- **Columns:**
  - `occupied` (series, sampled) and `occupied_final`: the occupied fraction;
  - `extent` (series, sampled) and `extent_final`: the larger of `max|dx| / (width/2)` and
    `max|dy| / (height/2)` over occupied cells, measured from the field's centre, so 1 means
    the pattern touches the edge (the wrap-around);
  - `gyration` (series, sampled): the radius of gyration of the occupied cells around the
    centre, divided by `min(width, height)/2`.
- **Reading:**
  - Meant for `pixel-1`, `patch-5` and `disk-16`.
  - How fast `extent` reaches 1 gives the growth speed.
  - `occupied` tells filling from sparse growth.
  - `gyration` against `extent` tells a compact blob from a sparse spray.
  - From random fills, `extent` is always 1 and `occupied` is simply the share of cells not
    in frame 0's most common state.
  - If the background state itself changes (a rule where `0 → 1` with no neighbours), the
    whole field becomes "occupied" at once.
- **Typical (3n):** `extent_final` is 1 at all three percentiles, since most patterns reach
  the edge in 1000 steps; `occupied_final` 0.09 / 0.67 / 1.0.

## SQL helpers for series

Defined in `catalog.sql`; usable in `sql`, in presets, and (the reductions) in UI filters as
`reduction(column)`.

| macro | meaning |
|---|---|
| `series_tail(xs, f)`, `series_head(xs, f)` | The last (first) fraction `f` of a series, at least one bin. |
| `tail_mean(xs, f)`, `head_mean(xs, f)` | Their means. `tail_mean(activity, 0.25)` is the activity over the last 4 of 16 bins. |
| `series_trend(xs)` | The mean of the last third minus the mean of the first third. |
| `series_min/max/mean/std/first/last(xs)` | Plain reductions (UI filter names `min`, `max`, `mean`, `std`, `first`, `last`). |
| `von_neumann(xs)` | The sum of squared successive differences ÷ the sum of squared deviations from the mean (UI filter name `vn`). About 2 for an uncorrelated series, near 0 for a smooth trend, near 4 for values that alternate. Null for a constant series. 16/15 ≈ 1.07 is a series that drops once to 0 and stays there (a run that dies early). |
| `activity_band(x)` | `'0'`, `'<0.01'`, `'<0.05'`, `'<0.2'`, `'>=0.2'`, used for stratified review. |
| `is_frozen(activity)` | Nothing changes in the last quarter. |
| `memory_series(temporal_mi_lag1, state_entropy)` | Memory per bin, as the `chaotic` dull test reads it: `temporal_mi_lag1` / `state_entropy` (1 where the entropy is 0). Reduce it like any series, e.g. `series_max(series_tail(memory_series(temporal_mi_lag1, state_entropy), 1 / 3))`. |
| `is_noise(state_entropy, spatial_corr_d1)` | Last quarter: states nearly equally frequent (entropy > 0.9) and neighbours uncorrelated (abs(corr) < 0.05). This is a first guess, to be tuned against marks. |

## Dull tests

Named tests that call a finished run dull from its record (`ca::dull`, `ca/src/dull.cpp`). A
scan with `drop_runs: [vanished, chaotic]` in its description applies them in order to each run
and stores the runs they call dull apart, in `dull/` (the `runs_dull` view), with the first
test that matched in `dull_reason`; there, the columns of metrics no drop test reads are
null (with `lookahead`, the default, they aren't measured for dull runs). Their thresholds
don't depend on the state count N or the field size; they were checked on corpus1 (N = 2..5),
on example-rules (64² and 128²) and on tagged runs (data repo,
`experiments/2026-12-26_normalized-dull-tests/`).

The thresholds below are the defaults of the tests' parameters (in parentheses after each
threshold). A description gives other values per test, e.g.
`drop_runs: [vanished, {chaotic: {memory: 0.15}}]`; they are part of the spec (and its hash),
and `ca_gold_pan scan template` lists every parameter.

The tail of a series is its last third of the time bins, at least one bin (as
`series_tail(xs, 1/3)`). A null value fails the condition it is in; nulls are left out of
means.

**`vanished`**: the run reaches a cycle (`cycle_start` ≥ 0), and either
- the final field is uniform: no cell off the dominant state (`dominant_state_frac_final` = 1),
  at any period (all cells switching state together); or
- the cycle is still or blinking (`cycle_period` ≤ 2, `period`), and either it starts within
  20 steps (`steps`) with ≥ 99 % (`dominant`) of the cells in one state (a pixel that dies, a noise that collapses), or at most
  4 cells (`cells`) are off the dominant state at the end (blank, or a tiny remnant such as a 2×2
  square).

Counts of cells, not shares, where a remnant has a size of its own; the 20 steps stay steps,
since a collapse is local. Fireworks (few dots, but replicating with period 32 or 62) are kept
by the period condition.

**`chaotic`**: no cycle (`cycle_start` < 0), and over the tail:
- normalized activity > 0.55 (`activity`): mean `activity` / (1 − mean `state_sumsq`). 1 − Σᵢ pᵢ² is the
  activity of noise with the same state shares, so noise scores about 1 at any N; chaos scores
  0.65–1.
- |`spatial_corr_d1`| < 0.2 (`corr`) in every bin;
- memory < 0.1 (`memory`) in every bin: `temporal_mi_lag1` / `state_entropy`, the share of a cell's
  entropy its previous state predicts (1 if the entropy is 0). Both are normalized by log₂ N,
  so the ratio doesn't depend on N, and unlike the MI alone it isn't small just because one
  state dominates.
- steady: the sample standard deviation of `activity` over the tail < 0.03 (`steady`) · mean activity ·
  √(4096 / cells). Fluctuations from bin to bin shrink as 1/√area; on 64×64 the limit is 3 %
  of the activity.

### Dull stops

A description's `dull_stops` end runs early as dull, each forecasting the drop test of its
name (which must be in `drop_runs`); a stopped run goes to `dull/` with `dull_reason`, the
last step it made in `dull_step`, and null metric columns (`ca::dull::Stopper`, hooks of
`ca::run`).

**`vanished`** (exact, no parameters): when the frame replay finds the frames in a cycle,
`cycle_start` and `cycle_period` are final (the cycle metric finds a cycle at start + period,
no later than the replay) and so is the last frame, so the drop test `vanished` decides, with
its parameters. The replay finds a cycle within about 64 steps of its start; runs without
frame replay are not stopped.

**`chaotic`** (a forecast): at the end of time bin `at_bin` (4), over the bins
`at_bin − bins + 1 .. at_bin` (`bins` 3), the chaotic conditions with the stop's own
thresholds — `activity` (0.55), `corr` (0.15), `memory` (0.05), `steady` (0.03) — on the
judging metrics finished mid-run (completed bins are final), and no cycle found by then. The
thresholds must be no looser than the drop test's. With the defaults on corpus1 (1000 steps,
16 bins: the stop at step 313), it stops 0.10 % of the runs the full test keeps, none of them
tagged, and about two thirds of the chaotic runs (data repo,
`experiments/2026-12-26_chaotic-stop/`).

## Similar runs

Description key `similar` (vibe 000014, A3; `ca_gold_pan/python/ca_gold_pan/similar.py`):
among the kept runs of one rule, stage and size, runs that look alike by their metrics are
reduced to **representatives**.

- **Signature.** Feature groups from the metric columns: each of the time series
  `activity`, `state_entropy`, `occupied`, `extent`, `ctx_entropy`, `spatial_corr_d1` and
  `shift_match` (movement) is a group (one value per time bin); the final-frame values
  `period_hist_final`, `dominant_state_frac_final`, `ctx_entropy_s2_final`,
  `spatial_corr_final`, `shift_match_final` together are one group (17 values). Spatial
  correlations, in [−1, 1], are halved, so that every value lies in a range of length 1.
- **Distance** of two runs: the largest, over the groups, of the mean absolute difference
  of the group's values (a value missing in one run counts as a difference of 1, in both as
  0). So two runs are within distance δ when every group differs by at most δ on average: a
  series by δ per time bin, the final frame by δ per value. Global cycles are not compared:
  a few oscillators of different periods change the global period (or hide it, beyond the
  periods the cycle metric sees) without changing much else.
- **Kinds.** From the island columns of island stages: runs of spaceship islands (outcomes
  `spaceship` and `spaceship_debris`) are similar only to runs of spaceship islands with the
  same set of ships (`island_ships`: canonical codes, so rotated or mirrored copies of one
  ship are one kind; with or without debris), never to runs of other islands. Different
  ships of the same period and speed (e.g. two worms of period 6 of different lengths) are
  different kinds; so are copies of a ship with its states swapped under a rule's flip
  symmetry. In scans before A4, without ship codes: the same period and speed (the shift
  up to rotation and mirroring). A small ship on a large field changes the metrics little, so without this
  rule different ships, or a ship and a run that stays mostly background, could be similar.
  Runs without an island (random fills) are all of one kind.
- **Representatives**, greedily in index order (for islands: simplest island first): a run
  is a representative if its distance to every earlier representative of its kind is above
  δ (`delta`); else it is **similar** to the nearest such representative (the earliest on
  ties). Similar runs are dropped with `dull_reason` `similar` and `similar_to`, the
  representative's `run_index`; representatives carry `similar_runs`, the number of runs
  similar to them. With `keep_dull`, at most `keep` (default 20) similar runs per
  representative are stored in `dull/`, the first in index order; the others are only
  counted. The per-rule table counts them in `dull_similar`. Reduction comes after the drop
  tests; the entry tests of later stages count similar runs as dropped.
- **Calibration** (data repo, `experiments/2026-12-31_similar-runs`): pairs of tagged runs of
  one rule, size and protocol, with conflicting tags, were viewed. Of the 9 pairs within 0.1
  under some variant, 8 behave alike and differ only in their start (transient, symmetry)
  or in oscillators; they are joined at δ = 0.1. The one that differs (a worm that moves for
  200 steps and dies, against a plain fill) is kept apart by the `shift_match` series
  (distance about 0.2). Averaging over time bins dilutes short events; movement is caught
  by `shift_match`, a short transient without movement is not.

## Reading the metrics together

Rough signatures. These are expectations from the definitions, not yet checked against
marks.

| behaviour | signature |
|---|---|
| dead or frozen | `activity` → 0, `cycle_period` 1 |
| simple oscillation | `activity` > 0 but `best_lag_activity` ≈ 0; `cycle_period` 2..8; `period_hist_final` concentrated at the period |
| noise or chaos | `state_entropy`, `ctx_entropy` near 1 at scale 1, `spatial_corr_d1` ≈ 0, `temporal_mi_lag1` ≈ 0, `damage_final` ≈ `1 − Σp²`, `shift_match_final` ≈ `shift_match_zero_final` |
| domains (coarsening) | `spatial_corr` high and decaying slowly with offset; `ctx_entropy` low and dropping with scale; `activity` low and falling (`series_trend(activity)` < 0) |
| gliders on a quiet background | `filtered_activity` small but not 0; `shift_match_final` high with `shift_match_zero_final` clearly lower; `objects_final` small and positive; `cycle_period` 0 |
| growth from a seed | `extent` rising over the bins; `gyration`/`extent` tells a compact blob from a sparse spray |
