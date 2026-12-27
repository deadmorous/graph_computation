# Rule features: what a rule table tells before any run

Features of a rule computed from its table alone, without running it (vibe 000013, rule
pre-analysis): `ca::analysis::rule_features` in C++ (`ca/include/ca/rule_analysis.hpp`),
`_ca_gold_pan.rule_features` and `ca_gold_pan.rule_features` in Python, and the command
`ca_gold_pan rule CODE...`. They are planned as stage 0 of a scan's protocol (vibe 000011,
milestone 4) and are not record columns yet.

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

## Seeds on a fixed background, in one step

These are per state v, and NaN unless v is fixed. A seed is a group of defect cells, each in
any state other than v, on a background of v.

Consider a background cell next to j defect cells in states w₁ … w_j. Its neighbor sum is
8v + Σ (wᵢ − v). So one step of any seed of any size depends only on the set of offsets
o = Σ (wᵢ − v) that j defects can reach. For each j from 1 to 8 this set is built by adding
the single-defect offsets {w − v : w ≠ v} j times. No seed is enumerated.

- **`seed_birth_min`**: the smallest j for which some reachable offset makes a background cell
  leave v, that is next(v, 8v + o) ≠ v. 0 if no j from 1 to 8 can.
  - 1: a single pixel can make the seed grow.
  - Larger values: the background is robust. Majority-like rules need several defects.
  - This is only the first step. Whether a seed really grows, and into what, takes a run
    (sampled small seeds: vibe 000011, milestone 5).
- **`seed_birth_share`**: the share of reachable pairs (j, o) at which the background cell
  leaves v.
- **`defect_stays`**: the share of defect states w for which an isolated defect keeps its state,
  next(w, 8v) = w. For `n` rules, f(8v) = v already holds on a fixed background, so an isolated
  defect stays only through NoChange at sum 8v.
- **`mf_growth`**: the linearized growth of a sparse density ε of defects, all other states
  equally likely, in one mean-field step (below):

  mf_growth = 1/(N − 1) · Σ_{w ≠ v} ( [next(w, 8v) ≠ v] + 8 · [next(v, 7v + w) ≠ v] )

  - The first term: an isolated defect is still a defect after the step.
  - The second term: a background cell next to exactly one defect leaves v. With 8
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

Assume the cells are independent with state shares p = (p₀ … p_{N−1}).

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
    log₂ N (1 if that entropy is 0). These are the quantities the `chaotic` test reads.

On uniform fields (the vertices of the simplex) the mean field is exact and reproduces g.

The series start from 2N + 5 points, in this order:
- the N vertices;
- N near-vertex points: 1 − 0.01 on v, the rest spread evenly over the other states;
- the centre, 1/N each;
- 4 random points uniform on the simplex, from a counter-based random number generator with a
  fixed seed (stream `RuleAnalysis`).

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

The mean field is the dynamics without spatial structure. Where a run's measured activity and
memory match it, the run is noise; where they depart, spatial correlations matter. Calibrating
this against corpus1 is milestone 2 of vibe 000013.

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
