# Rule features: what a rule table tells before any run

Features of a rule computed from its table alone, without running it (vibe 000013, rule
pre-analysis): `ca::analysis::rule_features` in C++ (`ca/include/ca/rule_analysis.hpp`),
`_ca_gold_pan.rule_features` and `ca_gold_pan.rule_features` in Python, and the command
`ca_gold_pan rule CODE...`. They are columns of a scan's per-rule table (catalog view
`rules`, written by `ca_gold_pan scan rules <name>`; see the README), not of run rows, and are
planned as stage 0 of a scan's protocol (vibe 000011, milestone 4).

Notation:
- N is the number of states, v, u, w are states.
- f(s) is the table entry for sum s; `-` (NoChange) means the cell keeps its state.
- A **neighbor sum** s₈ is the sum of the 8 surrounding cells, from 0 to 8(N − 1). The table is
  looked up at s₈, or at s₈ + v for `s` rules (the cell's own state v is counted).
- next(v, s₈) is the next state of a cell in state v with neighbor sum s₈.

Only the torus map (`map9`) is used. Lists per state have N entries, indexed by state.

## Table statistics

- **`rule_nochange`**: the share of NoChange entries. A random `sum9-uniform/v1` table has
  1/(N + 1) on average.
- **`rule_monotone`**: how far the entries grow with the sum, from −1 to 1.
  - Take every pair of entries that are not NoChange and differ. A pair is concordant if the
    entry at the larger sum is larger, discordant otherwise.
  - The value is (concordant − discordant) / (concordant + discordant), the Goodman–Kruskal
    gamma; NaN without such pairs.
  - 1 means a majority-like table, whose fields coarsen.
- **`frame_monotone`**: `rule_monotone` of the rule seen in the frame of the background (below:
  uniform fields), that is with the states relabelled at every step by the map g of uniform
  fields.
  - The relabelled rule is again sum-based only if the relabelling is affine in the state: the
    identity or the reversal v ↦ N − 1 − v. Under the reversal a sum s of the relabelled
    states is the sum 8(N − 1) − s of the true ones, so the order of the entries reverses at
    every step.
  - So `frame_monotone` is −`rule_monotone` when g is the reversal (for two states: 0 and 1
    swap), and `rule_monotone` otherwise.
  - Example: `2n:111110000` has monotone −1 and swaps its uniform fields. In the swapping
    frame it is a majority vote, with thresholds ≥ 5 and ≥ 4 at alternate steps: domains that
    coarsen and freeze.
- **`frame_flip`**: the share of entries that flip the state in that frame. Under the reversal a
  NoChange entry keeps the true state, so the relabelled state flips. It is the NoChange share
  when g is the reversal, else 0. Example: in the frame, `2n:1111-0000` is a majority vote
  that flips on a tie.

## Uniform fields

A uniform field of state v stays uniform: every cell has the neighbor sum 8v. So the rule acts
on uniform fields as a map g on the states, g(v) = next(v, 8v). This is exact.

- **`uniform_next`** (per state): g(v).
- **`uniform_transient`** and **`uniform_period`** (per state): starting from v, how many steps
  of g pass before the orbit enters its cycle, and the cycle's length. g is in general not a
  permutation, so a transient can be any length.
- **`uniform_fixed`**: the number of fixed states (g(v) = v).
- **`uniform_period_lcm`**: the least common multiple of the cycle lengths. Every this-many
  steps, every uniform field is back where it was.
- A blank background that blinks has a period of 2 or more. Every k-th step of the rule is
  then a cellular automaton for which that background is fixed (vibe 000013, "Blinking
  backgrounds").

## Seeds on a cycling background, in one step

These are per state v, and NaN unless v lies on a cycle of g: a fixed state (g(v) = v) or a
state of a blinking background. A seed is a group of defect cells, each in any state other
than v, on a background of v. In one step a background cell should go to g(v); it is born (as
a defect) when it goes anywhere else.

Consider a background cell next to j defect cells in states w₁ … w_j. Its neighbor sum is
8v + Σ (wᵢ − v). So one step of any seed of any size depends only on the set of offsets
o = Σ (wᵢ − v) that j defects can reach. For each j from 1 to 8 this set is built by adding
the single-defect offsets {w − v : w ≠ v} j times. No seed is enumerated.

- **`seed_birth_min`**: the smallest j for which some reachable offset makes a background cell
  miss g(v), that is next(v, 8v + o) ≠ g(v). 0 if no j from 1 to 8 can.
  - 1: a single pixel can make the seed grow.
  - Larger values: the background is robust. Majority-like rules need several defects.
  - This is only the first step. Whether a seed really grows, and into what, takes a run
    (sampled small seeds: vibe 000011, milestone 5).
- **`seed_birth_share`**: the share of reachable pairs (j, o) at which the background cell
  misses g(v).
- **`defect_stays`**: the share of defect states w for which an isolated defect is still a defect
  after the step, next(w, 8v) ≠ g(v). It may change its state, but not into the background's.
  For `n` rules on a fixed background, f(8v) = v, so an isolated defect stays only through
  NoChange at sum 8v.
- On a blinking background these are the gates of the step from v; those of the next step are
  the gates of g(v). Example: on the swapping background of `2n:111110000`, `seed_birth_min`
  is 5 from 0 and 4 from 1, and a single defect falls in with the background.
- **`mf_growth`**: the linearized growth of a sparse density ε of defects, all other states
  equally likely, in one mean-field step (below):

  mf_growth = 1/(N − 1) · Σ_{w ≠ v} ( [next(w, 8v) ≠ g(v)] + 8 · [next(v, 7v + w) ≠ g(v)] )

  - The first term: an isolated defect is still a defect after the step.
  - The second term: a background cell next to exactly one defect misses g(v). With 8
    neighbors, that situation is 8 times as likely as an isolated defect.
  - Greater than 1 means a sparse density of defects grows.

## Still shares

These are per state u.

- **`still_share`**: the share of neighbor sums s₈ at which a cell in state u keeps it,
  next(u, s₈) = u. A large share, typically from NoChange on high sums, means dense patterns
  freeze.
- **`still_share_mf`**: the same, but each sum weighted by its probability at the end of the
  mean-field series from the centre.

Neither measure captures coarsening. In a coarsened field the neighbor sums are correlated
(neighbors agree), which the mean field ignores. For majority-like rules, `seed_birth_min`
shows the robustness instead.

## The mean field

Assume the cells are independent with state shares p = (p₀ … p_{N−1}): p_v is the fraction
of cells in state v, so every p_v ≥ 0 and they sum to 1.

**Terms.** The possible share vectors form the **simplex**: the set of points p with
nonnegative coordinates summing to 1 (for two states a segment, for three a triangle, for
four a tetrahedron). Its **vertices** are its N corners, the points where one state has
share 1 and all others 0, i.e. **uniform fields** (every cell in the same state v); "vertex
v" is the corner of state v. A **non-vertex start** is any starting point of a series other
than these N corners. The **centre** is the point 1/N each.

- **The sum distribution:** P₈(s), the probability that 8 neighbors sum to s, is the 8-fold
  convolution of p, computed as p∗p, squared, and squared again.
- **One step:** a cell in state v with neighbor sum s₈ goes to w = next(v, s₈). So the joint
  probability of (own state v, next state w) is

  J(v, w) = Σ_{s₈} p_v · P₈(s₈) · [next(v, s₈) = w]

  This one formula covers `n` and `s` rules, since next() adds the own state for `s` rules. J
  is normalized to sum to 1 against rounding: in a series, an error in the sum of the shares
  would otherwise grow about eightfold per step.
- **What a step gives:**
  - the next shares, p′_w = Σ_v J(v, w);
  - the **activity**, Σ_{v ≠ w} J(v, w);
  - the **memory**: the mutual information of J over log₂ N, divided by the entropy of p over
    log₂ N, at most 1 (1 if that entropy is below 10⁻¹², where both are roundoff). These are the quantities the `chaotic` test reads.

On uniform fields (the vertices) the mean field is exact and reproduces g.

The series start from 3N + 5 points, in this order:
- the N vertices;
- N near-vertex points: 1 − 0.01 on v, the rest spread evenly over the other states: is a
  uniform field stable against a light sprinkle of other states;
- N far-from-vertex points: 1 − 0.1 on v, likewise: does it survive a real disturbance, a
  rough measure of how far its basin reaches. A uniform field that survives 1 % but not 10 %
  is fragile;
- the centre, 1/N each, moved by a seeded offset of size 10⁻⁶ (summing to 0), so that an
  exactly symmetric unstable fixed point (50/50 under `2n:1111-0000`) is not reported as the
  end;
- 4 random points uniform on the simplex.

The random points, the offset of the centre, the perturbations below and the sampled tiles
come from a counter-based random number generator with fixed seeds (stream `RuleAnalysis`), so
the features depend on the rule alone.

Each series makes 100 steps (`--steps`). Per start:

- **`mf_kind`**: how the series ends.
  - 0, a fixed point: the last step moves p by less than 10⁻⁹ in the max norm.
  - 1, a cycle: p returns within 10⁻⁹ after 2 to 16 steps.
  - 2, irregular: neither. Slow convergence near a bifurcation also ends here, and so do
    chaotic series: a degree-8 map can be chaotic in its own right.
- **`mf_period`**: 1 for a fixed point, the cycle's length, or 0 if irregular.
- **`mf_entropy`**, **`mf_activity`**, **`mf_memory`**: at the end of the series. That means
  the last step for a fixed point, the mean over the last period for a cycle, and the mean over
  the last 16 steps if irregular. The entropy is that of the shares, over log₂ N.
- **`mf_activity_norm`**: activity over 1 − Σᵢ pᵢ², both means over the same window, as the
  `chaotic` dull test normalizes a run's activity (1 − Σᵢ pᵢ² is the activity of noise with
  these shares, so noise scores 1 at any N). NaN at a vertex, where 1 − Σᵢ pᵢ² is 0.
- **`mf_stable`**, for a fixed end (NaN otherwise): the end p* is perturbed N times,
  p = (1 − 10⁻⁴) p* + 10⁻⁴ q with q a seeded random point of the simplex, and each
  perturbed series runs as many steps. 1 (stable) if every distance from p* shrinks to at
  most half, −1 (unstable) if one grows at least twofold, 0 (neutral) otherwise, e.g. along
  a line of fixed points. NaN for every start when stability is not wanted (it and the
  tilings are most of the cost: 0.5 ms per five-state rule with all threads, against 0.06 ms
  without).

Over the non-vertex starts (near, far, centre, random): **`mf_memory_max`**,
**`mf_activity_min`**, **`mf_activity_norm_min`** (NaN entries ignored). A low maximum memory
and a high minimum activity say the mean field is noise from anywhere but the vertices. In
the calibration (vibe 000013, milestone 2), `mf_memory_max` was the best single feature to
rank rules whose mean field is noise by the chance of kept runs (AUC 0.74–0.82: the
probability that a random rule with kept runs ranks above a random rule without).

Caution: a series that collapses onto a vertex ends with memory 1 (a uniform field keeps
every cell's state), so `mf_memory_max` is 1 whenever some non-vertex start collapses, a
prediction of a vanishing field, not of structure. **`mf_vertex_ends`** counts the non-vertex
starts whose series ends on a vertex (one share above 1 − 10⁻⁶ at the last step; a cycle
between uniform fields counts too). Rank by `mf_memory_max` only among rules with
`mf_vertex_ends` = 0.

**Skip tests** (description key `skip_rules`, stage 0 of a scan; `rule_table.py`): a rule
for which a test holds makes no runs.
- `chaotic` (parameters `memory` 0.1, `activity` 0.7): `mf_memory_max` < memory and
  `mf_activity_min` > activity, i.e. the mean field is noise from every non-vertex start.
  Raw activity is capped by 1 − Σᵢ pᵢ² ≤ 1 − 1/N (0.5 at two states), so with the default
  the test hardly acts below four states. On corpus1-5s it holds for 16 % of the rules, whose
  runs took 12 % of the scan's steps; 0.13 % of those rules' runs were kept by the run-level
  drop tests, against 3.3 % of all runs (vibe 000013, milestones 2 and 3a).

The mean field is the dynamics without spatial structure. Where a run's measured activity and
memory match it, the run is noise; where they depart, spatial correlations matter. Calibrating
this against corpus1 is milestone 2 of vibe 000013.

## Tilings

Periodic patterns: the plane tiled by an a × b tile. One step of such a pattern is one step on
the tile's own torus, with the neighbor offsets taken mod a and mod b (also when a or b is 1
or 2, where a neighbor is the cell itself or another neighbor), so the pattern stays tiled
by a tile of that shape. Checking that a pattern is still or periodic is exact and costs a few
table lookups. It proves that an ordered pattern is a state of the rule, not that any seed or
fill reaches it.

- **Which tiles.** Shapes 1 × 2, 1 × 3, 2 × 2, 2 × 3, 3 × 3 in this order (b × a is a rotation of
  a × b). A tile counts only if a and b are its smallest rectangular periods (so it is not
  uniform and belongs to no smaller shape), and only once per class under translation,
  reflection and rotation (a rotation by 90° only for a = b). Moore sums are isotropic, so
  every tile of a class behaves alike.
- **The budget** (`tile_budget`, 32 768 by default): a shape is enumerated completely while its
  N^(ab) tiles fit what is left of the budget. A shape that does not fit, and every larger one,
  share the rest as seeded random tiles drawn over 2 or 3 distinct states (ordered patterns
  mostly use few states; a uniformly random 3 × 3 tile over many states is almost never
  still). The cost per rule is bounded by the budget, whatever N; the tiles do not depend on
  the rule and are drawn once per N. With the default, two and three states are complete;
  four and five states are complete up to 2 × 3 and sample 3 × 3. A budget of 0 skips the
  tilings: `tiles` 0, the shares NaN.
- **`tiles`**: the classes tested; **`tiles_exhaustive`**: 1 if every shape was complete.
- **`tiles_still`**: one step leaves the pattern as it is.
- **`tiles_periodic`**: not still, and after 1 to 4 steps the pattern is itself translated
  (moving patterns included; translated by 0 for an oscillator).
- **`tiles_still_share`**, **`tiles_periodic_share`**: of `tiles`.
- **`tile_still_example`**: the first still tile in the order above, rows separated by `/`
  (states by `,` above 10 states), empty if none.

Example: under `2n:1111-0001` stripes (`01`) are still: a 1 sees two 1s (sum 2 ↦ 1) and a 0 sees
six 1s (sum 6 ↦ 0). So is the checkerboard (`01/10`): every cell sees sum 4, NoChange. This is
the zebra seen in its runs. A rule whose table is mostly NoChange keeps most tiles still, so
the counts partly measure the NoChange share again.

## Examples

- **Life (`2n:00-100000`):**
  - g = (0, 0): live uniform fields die.
  - On the blank background, birth needs 3 defects (`seed_birth_min` 0: 3).
  - The mean field from the centre settles at a live share of 0.37.
- **The parity rule (`2n:010101010`):** every series tends to p = 1/2 with memory 0. An `n`
  rule without NoChange forgets the own state.
- **The majority rule `3n:00000001112222222`:**
  - all three uniform states are fixed;
  - `seed_birth_min` is (4, 2, 4);
  - `rule_monotone` is 1.
