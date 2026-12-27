# Rule pre-analysis: what a rule table tells before any run

Created 2026-12-27. Design proposal (milestones only). From a discussion after the threshold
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

Cells independent with state shares p; P₈(s) the probability that 8 neighbours sum to s
(the 8-fold convolution of p, a polynomial of degree 8).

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
   backgrounds counted, the memory distortion checked.
3. **Stage 0 of the protocol** (vibe 000011, milestone 4): features in the per-rule table,
   named skip tests with parameters, adaptations as parameters of later stages.
4. **Background-relative view** in the web UI viewer for rules whose background cycles (each
   frame against the known background, or every k-th frame), if milestone 2 finds them
   common.

## Open questions

- Which starting points and series length are enough; how to classify a short series
  (fixed point, cycle, irregular) robustly.
- Weights for the still share: the mean-field sums at the limit, or the sums of a uniform
  field and its single-defect neighbourhood.
- Whether `memory` (and the `chaotic` test) should be made relative to a cycling background,
  or the test skipped when k ≥ 2.
- Where pair approximation (local structure theory) starts paying off.
