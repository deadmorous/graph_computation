# Rule pre-analysis: what a rule table tells before any run

Created 2026-12-27. **Closed 2026-12-28**: milestones 1–3 done, milestone 4 covered by the
run view's steps per update (see the end). Started as a design proposal (milestones only). From a discussion after the threshold
review of vibe 000011 (staged scans), where this analysis becomes stage 0 of a scan's
protocol (milestone 4 there). Experiment `2026-12-27_rule-table-spatial` in the data
repository (the spatial features below, on tagged runs).

## Wanted (user, 2026-12-27)

- **Analyze the rule itself first**, to understand what kind of behaviour it can generate,
  then adapt the runs to it or skip the rule early. Formally a stage of a multi-stage
  pipeline, and more than two stages should be supported (vibe 000011, milestone 4).
- **Not the recipe's background alone**: a blinking background (below) may be an unstable
  artifact of the rule (a proliferator often kills the outer state anyway), so the rule's
  behaviour comes first, the recipe's view of it second.
- **Table statistics and the mean-field map** p′ = M(p), followed as a series p₀, p₁, … of
  limited length from a few starting points.
- **No tiny tori**: whole-pattern dynamics on 3×3 or 4×4 tori miss structures that need
  room. Counter-example: `balloon`, a large structure growing from a single pixel, then
  freezing.
- **Spatial structure matters as much as temporal dynamics** (fractal fillers: a nice still
  or k-periodic pattern grown from a pixel); see "What the table says about space".
- **Directed rule search** (instead of random sampling) may come later. It is orthogonal:
  a search would use this analysis (as a cheap filter or part of an objective), not the
  other way round. So the analysis is a pure function of the rule, with no scan context.

## Facts (2026-12-27)

Share of corpus1 rules whose runs are all dull, after the rescan with looser tests
(`vanished` period ≤ 64, cells ≤ 64; `chaotic` memory < 0.3):

| scan | rules | all dull | all chaotic | all vanished | some kept, some chaotic |
|---|---|---|---|---|---|
| 2n / 2s | 9 882 / 29 646 | 26 / 30 % | 5 / 6 % | 4 % | 7 / 9 % |
| 3n / 3s | 36 000 | 58 / 59 % | 21 / 22 % | 2 / 1 % | 9 / 10 % |
| 4n / 4s | 33 000 | 83 / 84 % | 41 / 42 % | 1 % | 5 % |
| 5n / 5s | 30 000 | 94 / 95 % | 56 % | 0.3 % | 2 % |

The last column, rules where the recipe decides, is what a rule-level skip must not lose.

The kept share follows the table's NoChange share: `sum9-uniform/v1` draws each entry from N
states and NoChange, so 1/(N+1) of the entries are NoChange on average. Within a scan the
kept share rises with the rule's own NoChange share (2n: 20 % kept below 0.1, 67 % at
0.5–0.6; 4n: 2 % → 50 %); at an equal NoChange share, more states still keep less (at
0.3–0.4: 51 / 45 / 33 / 20 % for 2n…5n). Without NoChange (and without `count_self`) a
cell's next state is a fresh function of its neighbours: noise without memory.

## The analysis: rule → features

A pure function of the rule code, microseconds per rule. Its features go into the per-rule
table of a scan (vibe 000011) and can be computed for any list of rules.

### Table statistics

- NoChange share; a Langton-style λ; monotonicity (does f grow with the sum, apart from
  NoChange: majority-like rules coarsen; random tables are almost never monotone).
- **The uniform-field map** g(v) = f(8v), or f(9v) with `count_self` (NoChange: g(v) = v). A
  uniform field stays uniform, so the whole functional graph of g over the N states is exact:
  fixed states, cycles and transients. The background period k of a state is the length of
  the cycle it falls into (one k for every background: the lcm of the cycle lengths). g is
  in general not a permutation: the first steps can be anything.

### The mean-field series

Cells independent with state shares p = (p₀ … p_{N−1}), p_v the fraction of cells in state
v; P₈(s) the probability that 8 neighbours sum to s (the 8-fold convolution of p, a
polynomial of degree 8).

Terms used throughout this note: share vectors p are points of the **simplex** (nonnegative
coordinates summing to 1: a segment for two states, a triangle for three). Its **vertices**
are the N corners, where one state v has share 1 and the others 0, i.e. the uniform field of
state v; a **non-vertex start** is any series start other than a corner (near-vertex,
far-from-vertex, centre, random); the **centre** is 1/N each.

- `n` rules: p′_w = Σ_s P₈(s) [f(s) = w] + p_w Σ_s P₈(s) [f(s) = NoChange]
- `s` rules (the own state is in the sum): p′_w = Σ_v Σ_s p_v P₈(s − v) ([f(s) = w] +
  [f(s) = NoChange, v = w])

The same distribution gives the mean-field **activity** P(next ≠ current) and **memory**
(the mutual information of a cell's state and its next state under independence over the
entropy), the quantities the `chaotic` test reads.

Series of about 50 steps from:

- the vertices (uniform fields): exact, they reproduce g;
- near each vertex (1 % of the other states): does a sparse defect density grow; the
  linearization at the vertex, i.e. the first step of a pixel on that background;
- the centre (1/N each), the recipes' fill weights, a few random points.

Features: the attractor of each series (fixed point, cycle and its period, irregular: a
degree-8 map can itself be chaotic; for two states it is a one-dimensional map like the
logistic map), entropy, activity and memory at the limit, growth rates near the vertices.

**Structure as departure from the mean field.** The mean field is the dynamics without
spatial structure. Where a run's measured activity and memory equal the prediction, the run
is noise; where they depart, correlations are doing something. A rule-level counterpart of
`chaotic` calibrated by construction, without a guessed threshold. The next step if needed
is Gutowitz's local structure theory (probabilities of pairs or 2×2 blocks instead of single
cells), which captures neighbour correlations at a cost growing quickly with N.

### What the table says about space

Checked on tagged runs (experiment `2026-12-27_rule-table-spatial`; per tagged run, on its
recipe's background, against all corpus1 rules of the same space):

- **Growth from a pixel on a stable background** (the uniform field is fixed, a single
  defect gives birth next to it): true for every tagged fractal, and for 33 % of stable 2n
  backgrounds, 99 % at five states. A gate, not a discriminator.
- **Front signatures do not discriminate.** "Born next to one defect, not next to two" (the
  mod-2 front of Sierpinski-like growth) holds for 9 of 13 tagged 2n fractals and for about
  two thirds of random rules that grow; agreement with an affine map mod N over 2 or more
  defects for 8 of 13 (random 2n: 67 %). The idea that an additive front predicts fractals
  fails as a table test: self-similar growth from a pixel looks generic.
- **The still share** (per state u, the share of sums at which a cell stays; mean over u)
  separates fills that freeze from patterns that don't: 2n `fractal-fill`/`still` at
  percentiles 91–100, `fireworks`/`blow-up`/`dot-grid` at 0–52; 3 of 4 tagged 5s
  `fractal-fill` rules at 87–100 over the upper half of the sums. Mostly the NoChange share
  in disguise.
- **Blind spot**: the fast crystallizers from noise among example rules (monotone tables
  without NoChange, e.g. `3n:00000001112222222`) sit at percentile 0 of the still share. A
  cell is still only near sum 8u, a small share of all sums, but in a coarsened field every
  cell sits at such sums. A still share should be weighted by the sums that occur, e.g. by
  the mean-field sum distribution at the series' limit.

So the table gives gates (is a background stable; does a pixel grow on it) and tendencies
(freezing through NoChange, coarsening through monotonicity), not geometry: whether a
pattern grown from a pixel freezes into something nice is decided by running it. The
analysis can choose and parametrize that run (background, size from the growth rate), not
replace it. The sample is small and biased (most 2n and 3n tags come from hand-picked
example rules).

### Blinking backgrounds

When g moves a background state (probability (N−1)/(N+1) per state for random tables;
about 2/3 at five states), a recipe's blank background changes on step 1; when it falls
into a cycle of length k ≥ 2 it blinks. Every k-th step of the rule is a CA (radius k, no
longer sum-based) with that background as a fixed point: structures on a blinking
background are ordinary structures of that CA. (Golly runs B0 rules the same way, by
complementing every other generation; our flip symmetry is the two-state, sum-preserving
case.)

How today's tests likely treat such runs:

- structures still in every k-th step: a near-blank cycle of period k, dropped by the new
  `vanished` like the same structures on a fixed background (consistent);
- moving or growing structures: no cycle, and `memory` is probably distorted: the mutual
  information is sampled at one step, when almost every cell goes from b to g(b) (both
  marginals nearly certain: MI near 0), while the entropy is pooled over the bin (high with
  blinking). Normalized activity is far above 0.55 and steadiness passes, so only the
  correlation can keep them;
- the `periods` metric (activity at lags 1..8) already shows a lag-k activity near 0.

Whether this matters depends on whether the blinking survives, which is the rule's question
first (is the background stable against invasion, mean-field growth near the vertex), the
recipe's second.

## Uses

- **Skip** a rule, conservatively: every mean-field series ends in noise, and (once
  calibrated) the measured runs match the prediction. Never on spatial features alone.
- **Adapt**: pad with a stable background that resists invasion; pass the background period
  k to the viewer and to lag-k metrics; run a pixel only where a pixel grows, on a field
  sized by the growth rate.
- **Report**: features as columns of the per-rule table, for queries and tag reports.
- **Search** (later, orthogonal): the features as a cheap filter or objective.

## Milestones

1. **The analysis**: `ca` functions rule → features (table statistics, g, mean-field series,
   spatial gates); bindings; tests on hand-checked rules (Life, the example rules).
2. **Calibration on corpus1**: features of every corpus1 rule against its runs' outcomes:
   predicted against measured activity and memory (fill-uniform runs); candidate skips
   scored by rules skipped against tagged runs and recipe-dependent rules lost; blinking
   backgrounds counted, the memory distortion checked. First, the feature additions listed in
   "Milestone 2: additions to the analysis" below.
3. **Stage 0 of the protocol** (vibe 000011, milestone 4): features in the per-rule table,
   named skip tests with parameters, adaptations as parameters of later stages.
4. ~~**Background-relative view** in the web UI viewer for rules whose background cycles (each
   frame against the known background, or every k-th frame), if milestone 2 finds them
   common.~~ Closed 2026-12-28: covered by the run view's "Steps per update"; see
   "Milestone 4: closed" below.

## Open questions

- Which starting points and series length are enough; how to classify a short series
  (fixed point, cycle, irregular) robustly.
- Weights for the still share: the mean-field sums at the limit, or the sums of a uniform
  field and its single-defect neighbourhood.
- Whether `memory` (and the `chaotic` test) should be made relative to a cycling background,
  or the test skipped when k ≥ 2.
- Where pair approximation (local structure theory) starts paying off.

## Milestone 1 in detail: the analysis (2026-12-27)

Vibe 000013 is the first part of milestone 4 of vibe 000011 (stage 0), so it starts here.

**Where.** `ca/include/ca/rule_analysis.hpp`, `ca/src/rule_analysis.cpp`, namespace
`ca::analysis`; torus only (`map9`), like rule codes. No dependency beyond `ca`.

**Output.** A `ca::Record` per rule (named scalars and lists), so the features later flow into
the per-rule table through the same column code as run records. Lists per state have N
entries; lists per mean-field start have one entry per start (below).

**Features** (names not final):

- Table: `rule_nochange` (share of NoChange entries); `rule_monotone` in [−1, 1] (pairs of
  entries other than NoChange ordered like their sums, minus pairs ordered against them, over
  all such pairs).
- Uniform fields: `uniform_next` (g), `uniform_transient`, `uniform_period` per state;
  `uniform_fixed` (count of fixed states); `uniform_period_lcm`.
- Spatial gates per fixed background state v (NaN for v not fixed), from one step of the table
  for seeds of any size, without enumerating seeds (user, 2026-12-27: a single pixel may stay
  still while two pixels make chaos). A background cell next to j defect cells sees the sum
  8v + Σ (wᵢ − v), so the sums reachable with j defects (j = 1..8, any defect states) form a
  small set computed by a short recursion:
  - `seed_birth_min`: the smallest j at which some reachable sum gives birth (the cell leaves
    v); 0 if none: no seed of any size grows on v in its first step.
  - `seed_birth_share`: the share of reachable (j, sum) pairs that give birth.
  - `defect_stays`: whether an isolated defect keeps its state (for `n` rules only through
    NoChange at sum 8v, since f(8v) = v on a fixed background).
  Whether a seed really grows, and into what, needs runs: sampled small seeds are vibe 000011,
  milestone 5 (symmetric islands, rule-informed choice); `seed_birth_min` tells it the
  smallest seed worth trying and on which backgrounds.
- `still_share` per state (the share of sums at which a cell in state v stays) and
  `still_share_mf` (weighted by the mean-field distribution of the sum at the end of the
  series from the centre).
- Mean field, from 2N + 5 starts: the N vertices, N near-vertex points (1 % spread evenly over
  the other states), the centre, 4 seeded random points (uniform on the simplex, counter-based
  RNG). Per start: `mf_kind` (fixed point, cycle, irregular), `mf_period`, and at the end
  (mean over the last period for a cycle) `mf_entropy`, `mf_activity`, `mf_memory`. Per state:
  `mf_growth`, the defect share after one step over the share before, from the near-vertex
  start (the linearization: > 1 means a sparse defect density grows).
- Series: 100 steps by default; a fixed point when the last step moves p by less than 1e-9
  (max norm); a cycle when p returns within 1e-9 after q ≤ 16 steps; otherwise irregular.
  P₈ by repeated squaring (p∗p, then ∗ itself twice): three convolutions per step.

Also `mean_field_series(rule, p₀, steps)`: the whole series (p, activity, memory per step), for
exploration.

**Tests** (`ca/test/test_rule_analysis.cpp`):

- Life (`2n:00-100000`): g(0) = 0, g(1) = 0 (transient 1); the mean-field step at p = 0.5
  equals the polynomial written out by hand.
- The parity rule (`2n:010101010`): from any p other than 0 and 1 the series tends to 1/2;
  memory 0 (an `n` rule without NoChange forgets the own state).
- One step against `ca::step`: for random `n` and `s` rules of 2–5 states, a 512² field of
  independent cells with shares p: measured shares, activity and mutual information match the
  mean-field prediction within statistical tolerance (checks both formulas).
- Flip: the features of the flipped twin are those of the rule with states reversed.

**Python.** A binding `rule_features(codes)` returning columns like `run_batch` (threads over
rules), and `mean_field_series`. A command `ca_gold_pan rule CODE...` printing the features
readably (a table per state, a line per mean-field start), to look at rules by hand.

**Docs.** `ca_gold_pan/doc/rule-features.md`: the definitions with formulas (the LaTeX notes
of backlog 000013 may absorb it later).

**Check.** Time for all 237 528 corpus1 rules (target: under a minute with threads); the
features of the tagged rules of experiment `2026-12-27_rule-table-spatial` reproduce its
`still`, and `seed_birth_min` = 1 exactly where it found `grow1`.

**Not in milestone 1.** Registering the columns (`columns.yaml`) waits for the per-rule table
(vibe 000011, milestone 4); calibration is milestone 2.

### Milestone 1 as implemented (2026-12-27)

- `ca::analysis` (`rule_analysis.hpp`): `uniform_map`, `mean_field_step`, `mean_field_series`,
  `neighbor_sum_distribution`, `rule_features` (a `ca::Record`); RNG stream `RuleAnalysis`.
  Tests: Life, parity, majority, a blinking background, the linearization against a finite
  step, one step against `ca::step` on 512² fields (random `n` and `s` rules, 2–5 states),
  flip symmetry.
- Python: `_ca_gold_pan.rule_features(codes, steps, threads)` (columns of lists),
  `mean_field_series`; `ca_gold_pan.rule_features` and the command `ca_gold_pan rule CODE...
  [--json]`. Definitions: `ca_gold_pan/doc/rule-features.md`.
- The mean-field step is normalized: P₈ sums to (Σp)⁸, so a rounding error in the sum of the
  shares grew about eightfold per step and series diverged within 20 steps.
- Check: all 237 528 corpus1 rules in 6.8 s (all threads; 137 µs per rule on one thread);
  `still_share` equals the experiment's `still` for every rule, and `seed_birth_min` = 1
  exactly where it found `grow1` (366 182 fixed backgrounds).

Findings for milestone 2:

- `still_share_mf` does not fix the blind spot of monotone tables: the mean field of the
  majority rule `3n:00000001112222222` collapses from the centre to one vertex, so the weights
  sit on one uniform sum. `seed_birth_min` = (4, 2, 4) shows its robustness instead.
- The tagged 5s fractal fill `5s:01---00404123430014-2242344011032-213` has a mean field that
  goes to noise (memory 0.012) from every start but the vertices, while its background 0 is
  fixed and grows from a single pixel. A skip on the mean field alone would lose it: skips
  must also look at stable backgrounds and seed gates (or apply per recipe).

## Milestone 2: additions to the analysis (2026-12-27)

The user probed `ca_gold_pan rule` with six rules of known behaviour:

| rule | observed (user) | what the milestone 1 features say |
|---|---|---|
| `5s:01---00404123430014-2242344011032-213` | grows from a pixel into a fractal fill | 0 is the only stable uniform field; births from one pixel (`mf_growth` 3); mean field is noise |
| `2n:00-100000` (Life) | – | birth needs 3 defects, one dies; mean field either dies out or settles at about 37 % alive (the classic overestimate) |
| `2n:111110000`, `2n:1111-0000` | converge to a still partition of solid phases | the uniform fields blink with period 2; monotone −1; every mean-field start collapses onto that cycle (the centre of `1111-0000` sticks at the unstable symmetric 50/50 point) |
| `2n:110110000` | population dance, 0 eventually wins, rare worms or gliders | blinking background; mean field bistable: starts near a uniform field collapse, the centre goes irregular (memory 0) |
| `2n:1111-0001` | still zebra areas with oscillating boundaries | 1 is stable and a single hole flips all 8 neighbours; every mixed start is irregular (memory about 0.02) |

The features catch the stability of uniform fields, blinking, birth thresholds and growth;
they say nothing about spatial order. Additions, before the calibration:

1. **Seed gates on cycling backgrounds.** Today the gates exist only for fixed states
   (three of the four 2n probes show none). On a background v → g(v), a defect is a cell
   that differs from the background's state at that step; a neighbour of j defects gives birth
   if next(v, 8v + offset) ≠ g(v). The reachable offset sets are the same as for a fixed
   background.
2. **Monotonicity in the background's frame.** Measure monotonicity of the rule seen in the
   frame that follows the background's cycle (states relabelled by g at every step). For two
   states and a swapping background, `111110000` (monotone −1) becomes a majority vote in that
   frame, alternating between the thresholds ≥ 5 and ≥ 4: domains that coarsen and freeze,
   which is the observed partition. The mean field cannot see this (it collapses to a vertex
   for any majority rule).
3. **Still and periodic tilings.** Check a dictionary of small periodic patterns (stripes,
   checkerboards, 2×2 and 3×3 tiles, ...) for being still or k-periodic: a few table lookups
   per tiling. Under `1111-0001` horizontal stripes are still (a 1 sees two 1s, sum 2 → 1; a 0
   sees six 1s, sum 6 → 0), and so is the checkerboard (every cell sees sum 4, NoChange). This
   is a tiny torus, but for another question than the one tori were rejected for (vibe text
   above, `balloon`): it proves that an ordered pattern is a state of the rule, not that
   anything reaches it from a seed or a fill. It does not catch fractals.
4. **More mean-field starts.**
   - N **far-from-vertex** starts (user): 90 % of v, 10 % spread evenly over the other states.
     With the 1 % starts they tell local stability of a uniform field from the size of its
     basin: a field that survives 1 % but not 10 % of sprinkle is fragile.
   - Edge midpoints (two-state mixtures, N(N−1)/2 starts), if the calibration shows attractors
     on mixtures of a few states.
   - Stability of interior fixed points reported instead of trusting the exact centre (the
     stuck 50/50 of `1111-0000`).

## Milestone 2 in detail: additions, then calibration (2026-12-27)

Two parts: the additions above go into `ca::analysis` first (2a), so that the calibration
(2b) scores the features we would actually use. No skip is decided here: 2b proposes skip
tests with numbers, and milestone 3 makes the chosen ones named tests of stage 0.

### 2a. Additions to `ca::analysis`

- **Seed gates on cycling backgrounds.** `seed_birth_min`, `seed_birth_share`,
  `defect_stays` and `mf_growth` are computed for every state on a cycle of g (period k ≥ 1),
  comparing with g(v) instead of v: a neighbour of j defects gives birth if
  next(v, 8v + offset) ≠ g(v); a defect w stays a defect if next(w, ·) ≠ g(v). One step only:
  the gates of the next step are those of g(v). Transient states stay NaN. For fixed states
  nothing changes.
- **`frame_monotone`.** Monotonicity of the rule seen in the background's frame. A frame rule
  is again sum-based only if the relabelling is affine in the state: the identity or the
  reversal v → N − 1 − v. So: −`rule_monotone` when g is the reversal (for two states: 0 and 1
  swap), `rule_monotone` otherwise. In the reversed frame NoChange entries become flips
  (`1111-0000` is a majority vote that flips on a tie), and the flip share is reported with
  it (`frame_flip`: the NoChange share when g is the reversal, else 0).
- **Tilings.** Patterns periodic with an a × b tile, a, b ≤ 3, minus uniform tiles, a class per
  pattern up to translation, rotation and reflection. One step of a periodic pattern is one
  step on the tile's torus (offsets mod a, mod b), so a tile stays a tile; iterate up to 4
  steps and compare up to translation. Which tiles, by a **budget** (option, default 20 000
  tiles per rule) rather than by shape, so that it scales to many states (up to 255 later):
  the shapes in order of size (1 × 2, 2 × 2, 1 × 3, …, 3 × 3), each enumerated completely
  while it fits the budget left; a shape that does not fit gets its share of the budget as
  seeded random tiles, drawn over at most two or three distinct states (ordered patterns
  mostly use few states; a uniformly random 3 × 3 tile over many states is almost never
  still). Features: `tiles` (classes tested), `tiles_exhaustive` (every shape complete),
  `tiles_still`, `tiles_periodic` (period 2–4, moving ones included), their shares of
  `tiles`, and `tile_still_example` (the smallest still tile, as text such as `01/10`, for
  `rule`). Cost: at most the budget × 4 steps × 9 cells per rule, a few ms; minutes over
  corpus1 with threads.
- **Starts.** 3N + 5: the N vertices, N near-vertex (1 %), N far-from-vertex (10 %, user), the
  centre, 4 random. The centre is jittered by 1e-6 (seeded), so an exact symmetric unstable
  fixed point (the stuck 50/50 of `1111-0000`) is not reported as an attractor.
- **Stability of fixed ends.** `mf_stable` per start: a fixed end perturbed by 1e-4 in N
  seeded tangent directions returns within 100 steps (1 stable, 0 unstable, NaN for cycles
  and irregular ends).
- Edge midpoints are not added now: 2b looks at them through `mean_field_series` from Python
  and adds them only if they find attractors the other starts miss.
- `rule` prints the new columns; `rule-features.md`, tests (the six probe rules: zebra and
  checkerboard still under `1111-0001`, `frame_monotone` = 1 for `111110000`, gates on the
  blinking background of the 2n probes, the jittered centre of `1111-0000` leaves 50/50).

### 2b. Calibration on corpus1

An experiment in the data repository (`experiments/<date>_rule-calibration`): the features of
all 237 528 corpus1 rules (`rules.parquet`, not in git), joined with `runs_all` (kept and
dull runs) and the tags.

1. **Predicted against measured.** Runs of `fill-uniform` start at the centre and those of
   `fill-sparse` at (0.9, 0.1, 0, …); their mean-field series from exactly that start (from
   Python) against the run's measured activity and memory, both normalized like the `chaotic`
   test, over the tail (the last available bins: runs ended by a dull stop have fewer).
   Correlations per scan; the departure (measured − predicted) by verdict (kept, chaotic,
   vanished) and for tagged runs. Hypothesis: chaotic runs sit at the prediction, kept runs
   depart from it.
2. **Rule-level skip candidates**, scored per scan: rules skipped, runs and run time saved,
   rules with kept runs lost, tagged runs lost, and "the recipe decides" rules lost (the
   last column of the Facts table). Candidates, as a grid over thresholds:
   named after the dull tests whose verdicts they predict (not "noise", a texture tag, nor
   "death"):
   - `chaotic`: every non-vertex start ends irregular or at a fixed point with memory < m,
     and no background (fixed or cycling) where a seed gives birth with a stable mean field;
   - `vanished`: every start ends at a vertex, and no seed gives birth on any stable
     background;
   - combinations with the departure of item 1, if that separates.
3. **Blinking backgrounds.** Rules with `uniform_period_lcm` ≥ 2 per scan and their runs'
   verdicts; the memory distortion: runs on a blinking background dropped as chaotic while
   their lag-k activity (`periods`) is low, with a query preset in `queries/` to look at
   them.
4. **The additions.** Distributions over corpus1 of `tiles_still`, `frame_monotone` and the
   cycle gates; whether they separate tagged runs (the blind spot of monotone tables, the
   frozen fills); the edge-midpoint question above.

Output: `results.txt`, README, presets; findings and proposed skip tests appended here as
"Milestone 2 as done".

### 2a as implemented (2026-12-27)

- As planned, with these decisions:
  - `defect_stays` now means "still a defect": next(w, 8v) ≠ g(v), any state but the
    background's next one. The old "keeps its state w" was wrong on a blinking background: on
    the swapping background of `111110000` a defect 1 keeps 1, which is exactly where the
    background goes, so it vanishes into it. On fixed backgrounds the two differ only when a
    defect turns into a third state.
  - `mf_stable` has three values: 1 stable (every perturbation shrinks to at most half), −1
    unstable (one grows at least twofold), 0 neutral (e.g. a line of fixed points, as with
    many NoChange entries).
  - `tile_budget` defaults to 32 768 (not 20 000), so that three states test 3 × 3 tiles
    completely (20 529 tiles in all shapes). The tile classes depend only on N and the budget,
    so they are computed once per N and cached. Classes tested: 36 (2 states), 532 (3), 2 045
    (4, 3 × 3 sampled), 4 823 (5, 3 × 3 sampled).
- Time over all 237 528 corpus1 rules: 63 s with threads (6.8 s before); one thread 0.4, 1.4,
  3.9, 8.2 ms per rule at 2…5 states, mostly the tiles and the stability perturbations.
- First look: at three states and more, nearly every corpus1 rule has some still tiling
  (2 states: 99 %), so `tiles_still > 0` says nothing; the shares are for the calibration.
- The probe rules: `1111-0001` keeps stripes `01` and the checkerboard still (14 of 36
  classes); `111110000` gets `frame_monotone` 1 and gates 5 and 4 on its swapping
  background; the jittered centre of `1111-0000` falls into the blinking cycle.

## Milestone 2 as done (2026-12-27)

2a as above. 2b: experiment `2026-12-27_rule-calibration` in the data repository (README and
`results.txt` there). The rescan keeps no metrics for runs ended by a dull stop, so a sample
(2000 rules per scan, all recipes, seed 1, and all tagged runs: 144 239 runs) was rerun with
full metrics.

Findings:

- **The mean field is the noise baseline.** Chaotic fill runs sit at the prediction (median
  departure about 0; 90 % within 0.03–0.11 in normalized activity, 0.02–0.04 in memory), kept
  runs depart. But from the rule alone it is weak: half the tagged kept fill runs freeze where
  the mean field stays noise. A run-level test "measured against the mean field at the run's
  own shares" would need no guessed threshold and work for any recipe (the one-step
  prediction from the shares measured in each bin); a candidate for the dull tests (vibe
  000011), not for stage 0.
- **Only one rule-level skip is near-safe**: every non-vertex start ends with memory < 0.1
  and raw activity > 0.7. At five states it skips 15–16 % of rules and 11–12 % of the work
  (work: the steps the skipped rules' runs ran in the scan, a dull stop's step or 1000, over
  the steps of all runs) and loses 0.5–0.6 % of the kept runs (runs the scan's drop tests did
  not drop as dull: of all kept runs, the share belonging to skipped rules) and no tagged
  run; at four states 3–4 % of rules; at two and
  three almost none. Looser thresholds trade quickly (activity > 0.6: 40 % of the work at five
  states, 2 % of kept runs, 7 tagged runs). Skips for `vanished` do not work.
- **Blinking backgrounds**: common (11–38 % of rules with a cycling uniform field), no memory
  distortion, and kept runs rarely still blink at the end (about 6 %): milestone 4 (the
  background-relative viewer) is low priority. Preset `blinking-background-kept` to look.
- **Tilings, frame monotonicity, seed gates** add little for skipping: still tilings exist for
  almost every rule and their share tracks NoChange; frame monotonicity matters only at two
  and three states; seed gates do not separate (some seed always gives birth). They remain
  descriptive columns (and inputs for milestone 5 of vibe 000011, seeds). Edge midpoints: not
  needed (under 1 % of skipped rules change).

Review of the losses (user, 2026-12-27). Of the 49 tagged 5s runs lost by "memory < 0.1"
(preset `calibration-tagged-lost` in the data repository), only one is not dull:
corpus1-5s:57003, glider diversity (nontrivial dynamics after proliferation). Fine to
sacrifice but worth naming: 55343 (slow crystallization into coarse islands), 242499
(balloon), and the trajectory `5s:1100----003-21-143120-144-33441042012` fill-uniform seed 1
(slow crystallization and drain from chaos; its mean field is noise from every non-vertex
start, memory 0.045–0.084). The aim of a scan is to find something interesting, not to miss
nothing, so scans may filter aggressively; but a skip is a choice per experiment.

Real time saved (corpus1 protocol with lookahead, stops and all metrics, 1500 rules × 9
recipes × 3 seeds): 5s 8.4 % at activity > 0.7 (12 % of the steps), 32.8 % at > 0.6; 4n
1.2 % and 9.6 %. Steps overstate it because kept runs cost more than stopped ones. The full
analysis of those 1500 rules took 0.8 s against 6.0 s of runs (13 %), mostly tiles and
stability perturbations; the mean field alone takes about 0.14 ms per rule. The analysis
cost is fixed per rule, the runs grow with the field.

Proposed for milestone 3 (stage 0), after the review:

- The features as columns of the per-rule table, for queries, tag reports and a later search:
  that is the main use. Rule analysis predicts possibilities (backgrounds, blinking, still
  and periodic tilings, seed gates) and the noise baseline, not outcomes, which depend on
  spatial correlations the table cannot see.
- **Ranking rather than skipping**: the features order rules (AUC 0.74–0.82 within the rules
  whose mean field is noise), useful when a scan's budget is limited.
- **Skips optional**, per experiment: a named skip test `chaotic` over the features with
  parameters `memory` (0.1) and `activity` (0.7 near-safe, 0.6 aggressive). Worth trying
  normalized activity (activity / (1 − Σp²) at the end), since raw activity is capped by
  1 − Σp², which depends on N.
- Cost: the expensive parts (tiles, stability) only when wanted; a skip needs only the mean
  field.

## Milestone 3 in detail: stage 0 (2026-12-27, approved)

Stage 0 with today's single run stage; several run stages (the stage list, indices over
stages) stay in vibe 000011, milestone 4, since nothing here needs them.

- **3a. Analysis options and columns** (C++): switches for the expensive parts (tilings by
  `tile_budget` 0, `stability`), normalized activity per start (`mf_activity_norm`), and per
  rule over the non-vertex starts `mf_memory_max`, `mf_activity_min`,
  `mf_activity_norm_min`. Ranking is ordering by `mf_memory_max`; no fitted score.
- **3b. The per-rule table**: `rules/u*.parquet` per unit, catalog view `rules`; columns: the
  rule's identity, its features, runs made, dropped per test, stopped, kept. A command
  `ca_gold_pan scan rules <name>` fills it for existing scans from their files, without
  runs, so corpus1's rules get their features in SQL now.
- **3c. Stage 0 in descriptions**: an optional `analysis:` key (options such as `tiles`,
  `stability`) and optional `skip_rules:` named tests, first `chaotic: {memory: 0.1,
  activity: 0.7}`. A skipped rule's slots are gaps with the test as reason (`run_at` and
  replay recompute it). Without these keys a description keeps its hash and its files
  (verbatim test).
- **3d. Check on corpus1**: skip scoring with normalized activity; a small scan with
  `skip_rules`: gaps, counts, time.

Not now: ordering a scan by rank under a budget; adapting recipes to the features.

### 3a as implemented (2026-12-27)

- `FeatureOptions::stability` (default true); `tile_budget` 0 gives no tiles and NaN shares.
  Both are kwargs of the binding (`tile_budget`, `stability`) and of
  `rule_features.features` (`tiles`, `stability`).
- Time for 1500 five-state rules, all threads: 0.77 s in full, 0.09 s without tilings and
  stability (1.5 % of their 6.0 s of runs); one thread 0.75 ms per rule.
- `mf_activity_norm` (per start): the mean-field activity divided by 1 − Σ_v p_v², the
  activity that noise with the same shares p would have (each cell redrawn independently);
  both averaged over the end of the series (the last step of a fixed point, the last period
  of a cycle, the last 16 steps otherwise). The run-level `chaotic` dull test normalizes a
  run's activity the same way. NaN at the vertices, where 1 − Σ_v p_v² is 0.
- **Raw or normalized activity in the skip?** Both candidates skip a rule when the mean
  field is noise from every non-vertex start: `mf_memory_max < 0.1` and the activity at
  every such start above a threshold, raw (`mf_activity_min > 0.7`) or normalized
  (`mf_activity_norm_min > 0.95`). Thresholds chosen so both skip about the same share of
  the run time. Data: all corpus1-5s runs (270 000; 9 recipes × 1 seed per rule).

  **What "kept" means here.** A run is *kept* if corpus1's run-level drop tests (`vanished`,
  `chaotic`, see `ca_gold_pan/doc/metrics.md`) did not drop it as dull. Kept is not
  "interesting": it only says the later, run-level judgement disagrees with calling the run
  dull. So the question below is how well the rule-level skip agrees with the run-level
  tests, which is the only reference covering every run; tagged runs are too few and too
  unevenly chosen to score with (user, 2026-12-28).

  | skip test | rules skipped (of 30 000) | run time saved | runs of the skipped rules | of them kept |
  |---|---|---|---|---|
  | raw | 4 871 | 11.9 % | 43 839 | 55 (0.13 %) |
  | normalized | 4 039 | 10.4 % | 36 351 | 435 (1.2 %) |
  | normalized, not raw | 1 036 | — | 9 324 | 389 (4.2 %) |
  | raw, not normalized | 1 868 | — | 16 812 | 9 (0.05 %) |

  "Run time saved": the sum of the steps the skipped rules' runs ran in the scan (the step a
  dull stop ended a run, else 1000) over the sum for all runs; real time saved is somewhat
  lower, since kept runs cost more per step (measured in milestone 2). "Of them kept": kept
  runs among the skipped rules' runs, and their share. For comparison, 3.3 % of all 5s runs
  are kept.

  Reading: rules skipped by raw activity have kept runs 25 times less often than an average
  rule (0.13 % against 3.3 %), so the prediction "noise" carries information. The 1 036
  rules that only normalized activity skips have kept runs *more* often than average (4.2 %):
  for them the prediction carries none. Their kept runs are spread over all recipes and
  mostly end without a cycle and with no state above 90 % (359 of 389), i.e. runs still
  moving at the end that the `chaotic` test did not call noise. Whether they are
  interesting is not known; it would take a look (a preset once the per-rule table of 3b
  exists).

  Why the difference, a guess: normalized activity near 1 says only that cells change as
  often as noise *with these shares* would, which includes low-activity points where one
  state dominates; raw activity above 0.7 says most cells change every step, which a
  structured run rarely sustains. Raw activity is capped by 1 − Σp² ≤ 1 − 1/N, so its skip
  cannot act at two states (cap 0.5) and hardly at three, where the mean field is least
  reliable. Decision: the skip test reads raw activity; `mf_activity_norm(_min)` stay as
  descriptive columns.

### 3b as implemented (2026-12-28)

- **Files.** Each unit writes `rules/u<unit>.parquet` before its unit file (module
  `ca_gold_pan/python/ca_gold_pan/rule_table.py`, whose docstring lists the columns). One row
  per rule slot whose index slots meet the unit. Unit boundaries are in run indices (65 536
  per unit) and a rule has 9 or 27 runs in corpus1, so a rule can straddle two units and
  then has a row in each, with the counts of that unit's runs.
- **Columns.** The rule as in run rows; `runs` (runs made), `runs_kept` (not dropped by a drop
  test), `runs_dull` (dropped), `runs_stopped` (dropped runs a dull stop ended early);
  `dull_<test>` per drop test and `stopped_<test>` per dull stop of the scan; `analysis`
  (`full`, `cheap` or NULL: which features the row has); `code_version` of the code that
  wrote the row; then the features under their names in `rule-features.md`.
- **View `rules`**: one row per scan and rule slot; counts summed over a straddling rule's
  rows, other columns from its first unit's row; plus `state_count`, `count_self`,
  `nochange_share` as in `runs`.
- **`ca_gold_pan scan rules <name> [--analysis full|cheap|none]`** rewrites the table of every
  written unit from the scan's own files (kept runs from `units/`, dropped ones with their
  test and stop from `dull/`), without running anything, and adds features. Without `dull/`
  (`keep_dull: false`) the per-test counts and `runs_stopped` are NULL. It logs an event
  `rules` with `features_code_version` (not `code_version`, which the `scans` view lists as
  the runs' code versions) and is ignored by the `scans` view's status.
- **corpus1-5s** (on a copy): 30 000 rules, 17 s with full features, 9 MB; counts agree with
  `runs_all` (270 000 runs, 8 837 kept). The data repository ignores `scans/*/rules/` like
  `units/` and `dull/`.
- **Found while checking**: `mf_memory_max` is 1 for a rule if any non-vertex start collapses
  onto a vertex (a uniform field keeps every cell, so memory 1). Then it predicts a vanishing
  field, not structure; the calibration's AUC was measured within rules whose mean field is
  noise, where this does not happen. Noted in `rule-features.md`. A column that separates the
  two (e.g. the number of non-vertex starts ending at a vertex) would make the ranking usable
  on all rules; not added yet.
- **In the web UI** (user asked how to see the table): the built-in preset `rules` now reads
  the view (run counts, the tags of the rule's runs, a few features; `SELECT * FROM rules` for
  all columns); the older preset of that name, a summary from stored runs, is now
  `rules-from-runs`. A row with a `rule` column and no run opens, in a new tab, all the rule's
  runs from `runs_all` (dropped ones too, with `dull_reason` and `dull_step`) with their
  marks; the run view replays a dropped run (it has no stored metrics row).

### 3c as implemented (2026-12-28)

- **`mf_vertex_ends`** (C++, per rule): how many non-vertex starts end on a vertex, i.e. on a
  uniform field (one share above 1 − 10⁻⁶ at the last step; a cycle between uniform fields
  counts). Those series end with memory 1, so `mf_memory_max` is 1 whenever this is
  positive; rank by `mf_memory_max` only where it is 0 (see 3b, "Found while checking").
- **Description keys** (optional; `TEMPLATE.yaml` documents them):
  - `analysis: full | cheap`: the features go to the per-rule table with each unit (cheap:
    no tilings, no stability, their columns empty). Without it the table has only counts.
  - `skip_rules: [names or {name: {parameter: value}}]`, needs `analysis`: tests over each
    rule's features, in order; a rule one of them holds for makes no runs. First and only
    test `chaotic` (`memory` 0.1, `activity` 0.7): `mf_memory_max < memory` and
    `mf_activity_min > activity` (raw activity, see 3a). Tests live in `rule_table.py`
    (`SKIP_TESTS`), in Python: they are thresholds over feature columns that come from C++.
- **Gaps.** A skipped rule's index slots give no run; `run_at` raises a gap whose message
  names the test (`rule slot r (code) is skipped by the stage-0 test chaotic`). The decision
  is a pure function of the rule code, computed from the cheap features (identical in their
  mean-field columns to the full ones), cached per code in the spec. Indices of the other
  rules are unchanged, so their runs equal those of the same scan without stage 0 (tested).
- **Records.** `skipped_by` in the per-rule table (NULL if the rule ran; a skipped rule has
  `runs` 0); unit events count `rules_skipped` per test (a rule straddling two units counts
  in the unit of its first slot); `expected_runs` at the start is then an upper bound
  (`expected_exact` false).
- **Hashes.** Both keys go into `spec.json` only when given, so specs without them keep their
  hashes and files (the verbatim test stands).
- **Example**: `ca_gold_pan/scans/examples/example-stage0.yaml` (moved there later), the first 1000 rules of corpus1-5s
  with corpus1's drop tests and stops, `analysis: cheap`, `skip_rules: [chaotic]`.
- Not done: several run stages and entry conditions over earlier run stages (vibe 000011,
  milestone 4); a per-rule summary of kept runs' metrics (proposed 2026-12-28, for ranking
  by what the runs did).

### 3d: check on a small scan (2026-12-28)

`example-stage0` against the same description without `analysis` and `skip_rules`, both run
in a scratch data directory (1000 rules of corpus1-5s × 9 recipes, 32 threads):

| | rules skipped | runs made | runs kept | run time (unit, s) |
|---|---|---|---|---|
| without stage 0 | 0 | 9 000 | 359 | 4.65 |
| with stage 0 | 160 | 7 560 | 359 | 4.60 |

"Runs kept": runs the drop tests did not drop. "Run time": the unit's seconds from the scan
log. Repeating only the batches of runs three times gave 4.53–4.78 s without and 4.47–4.56 s
with stage 0, so the difference is within the noise.

- **Nothing kept was lost**: none of the 160 skipped rules had a kept run in the scan
  without stage 0; the other rules' runs are identical.
- **Almost no time saved** on this sample: the skipped rules' runs are the cheapest ones, since
  the chaotic dull stop already ends them at step 250 with only the drop tests' metrics,
  while the time goes to kept runs (1000 steps, stepped twice, all metrics). The skip saves
  16 % of the runs but about 1–3 % of the time. Milestone 2's estimate (8 % for corpus1-5s
  on 1500 rules × 3 seeds) was measured on the batches alone and a different sample; both
  say the skip matters little while dull stops are on.
- **Stage-0 cost**: `runs()` with the skip decision 0.1 s per unit of 1000 rules, the per-rule
  table with cheap features 0.13 s (the cheap features are computed twice, once for the
  skip and once for the table; could be shared).
- So at 64 × 64 with stops, `skip_rules` is about bookkeeping rather than speed. It should pay
  where runs of skipped rules are expensive: without dull stops, on bigger fields (vibe
  000011, milestone 6), or with many seeds per rule. The features in the per-rule table
  (`analysis`) are the part with use now.

## Milestone 4: closed (2026-12-28)

The run view of the web UI already has "Steps per update" (keys `[` and `]` halve and double
it): set to a background's period, every frame shows the background in the same phase, which
is the "every k-th frame" half of the milestone. Two additions were considered and dropped
(user's decision, for clarity and simplicity):

1. **Default steps per update from the rule's background period** (`uniform_period_lcm`).
   There is no single right value: a rule can have several background cycles with different
   periods (e.g. 0 → 1 → 2 → 0 and 3 → 4 → 3, periods 3 and 2); a run can show a blinking
   background next to a still one (0 → 3 → 0 and 3 → 3 in trajectory
   `5n:30-00240332-43--222301-30-0243110|35a65bfd…|64x64|1`), or a still zebra pattern
   with no still uniform field, where one step per update is what you want. The setting has
   other uses that a background period would not fit: oscillating moving objects over a still
   background (`5n:31222011014343-201343133332012-2-|bacb2970…|64x64|1`), many oscillators
   with different periods, fast-forwarding long runs (`4n:000000001033300300310----|2f42e867…|512x512|1`
   and its comment).
2. **A difference view** (each frame drawn against the uniform background's state at that
   step): too complicated for its use; revisit if a good argument comes up.

Done instead: the "steps/update" label and field turn yellow when the value is not 1, so that
viewing every k-th step is not mistaken for viewing every step.
