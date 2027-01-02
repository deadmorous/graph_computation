# Random sampling or purposeful search: how to choose rules and initial states

Created 2026-12-29. **Open question / brainstorm**, started by the user while planning
milestone 5 of vibe 000011 (staged scans: new initial states), aiming to promote purposeful
search for, or construction of, rules.

## Why this note

Until now the project has sampled: random rules (corpus1: uniform draws from a rule space),
a fixed product of recipes × sizes × seeds per rule, then sieves (drop tests, dull stops,
run stages) to throw away what is dull. Vibe 000013 (rule pre-analysis) said directed
search "may come later" and is orthogonal: a search would use the analysis, not the other
way round.

The design of initial states (vibe 000011, milestone 5) depends on which approach is
chosen, so it is paused until this note settles it.

## The question raised by initial islands (2026-12-29)

**Island**: a small pattern on a uniform background B, placed in the middle of the field;
its bounding box minimal (its first and last row and column each have a cell other than B;
cells inside may equal B).

A proposal discussed for milestone 5 (by the user, then worked out): one recipe that maps an
**ordinal number** (given as the seed) to an island, in an order fixed by the state count N
alone, so that seeds 0 .. budget−1 give a sensible selection that grows towards exhaustive
with the budget:

- islands counted once up to the 8 symmetries of the square (the rules, sums over the 8
  neighbours, are invariant under them); not up to permutations of states (no symmetry of a
  rule);
- cells as offsets from the background (offset k is state (B + k) mod N), so one pattern
  serves every background; the first ordinals are single pixels of every state on every
  background;
- ordered by bounding box (smaller area first, squarer first), then by symmetry (patterns
  invariant under all 8 symmetries first), then a fixed pseudo-random order, the background
  innermost.

Islands per bounding box, over all N backgrounds, up to the 8 symmetries (brute-force
count):

| box | N=2 | N=3 | N=4 | N=5 |
|---|---|---|---|---|
| 1×1 | 2 | 6 | 12 | 20 |
| 1×2 | 2 | 9 | 24 | 50 |
| 1×3 | 4 | 27 | 96 | 250 |
| 2×2 | 6 | 45 | 180 | 525 |
| 1×4 | 6 | 63 | 312 | 1 050 |
| 1×5 | 12 | 189 | 1 248 | 5 250 |
| 2×3 | 24 | 486 | 3 840 | 18 750 |
| 3×3 | 132 | 7 452 | 131 520 | 1 222 500 |

**The user's objection** (2026-12-29):

- There are many distinct islands: even with two states, over 100 up to 3×3.
- Looking at many of them for every rule is wasteful: 100 distinct islands are not expected
  to give 100 distinct run outcomes.
- A reasonable choice could probably be made from rule analysis. If so, encoding every
  island into its ordinal does not fit: it supports random sampling or enumeration up to a
  budget, not a choice made for the rule.

So the design of initial islands follows from the approach: an ordinal enumeration serves
sampling; a choice per rule serves purposeful search.

## Questions for this note

- Random sampling against purposeful search for rules: what each is good for, and what the
  project should do next.
- Purposeful search, or construction, of rules: aiming at a behaviour (e.g. gliders,
  growth that freezes into a pattern) instead of finding it among random rules.
- Initial states chosen per rule, from rule analysis (vibe 000013: uniform-field map, seed
  gates, mean-field series), instead of a fixed set for every rule.
- What happens to milestones 5 and 6 of vibe 000011 (initial states, bigger fields) under
  the chosen approach.

## Why random sampling may miss most interesting rules (user, 2026-12-30)

- With more than two cell states, random sampling may find only a very small fraction of the
  really interesting automata: interesting rules may follow a few common patterns that a
  random draw has very little chance to hit.
- **Monotonicity** is an example. (Monotone, as meant here: the next state as a function of
  the neighbour sum never decreases as the sum grows, or never increases. Entries that keep
  the state, `-` in a rule code, are not covered; the definition can be generalized to
  them.) A random draw is
  almost never monotone, yet monotonicity plays a huge role in behaviour:
  - monotonically increasing: averaging, partitioning;
  - monotonically decreasing: similar, but blinking;
  - a monotone rule disturbed by outliers in its table: something interesting may happen,
    or it may fall into chaos.
- The fraction of monotone rules is tiny, and so may be the fraction of interesting rules
  near them. There are probably more patterns like this one.
- This suggests limiting the set of rules to look into, or starting from a simple trivial
  rule and seeing what happens when a single entry of the table is changed. This is how the
  user found their own examples.

## The user's path through cellular automata (user, 2026-12-30)

Years back, in this order:

- 2 states, rules 2n and 2s (sum of the 8 neighbours, without and with the cell itself),
  given explicitly as tables.
- N states, Nn and Ns for small N, up to 5, also given explicitly.
- Nn and Ns with N = 255, rules given by formulas of the sum (the `.gen` files in
  `examples/cell_aut/gen-rules/` of this repository). Qualitatively new things appeared,
  e.g. the birth of a whirl, never seen at lower state counts (which does not make it
  impossible there). More importantly, with many states the evolution can be read as the
  numerical integration of an initial value problem for a PDE, second order in space and
  first order in time, with the integer states as approximations of real numbers, scaled to
  use the available integer range.
- Then second order in time: the state at step k depends on the states at steps k−1 and
  k−2, with rules that can in principle approximate the wave equation, and more fun from
  extra terms in the formulas.

A search over rules with many states may be wanted, and it should not be completely random
sampling.

## Can a first-order CA, watched every second step, model the wave equation? (2026-12-30)

**Question (user).** A first-order CA (the state at step k+1 depends only on step k) can
blink: cells alternate between states at consecutive steps. Watched at even steps only, it
is a CA with a more complicated rule (the two-step rule). Can such a case model the wave
equation, as a second-order CA can?

**Assessment (Claude)** (the checkerboard way checked afterwards, below):

- **One number per cell, linear, the same rule everywhere: no.** Linearize the rule around a
  uniform field: δu′ = Σ c_d δu(x + d). A Fourier mode e^{i k·x} is multiplied by
  λ(k) = Σ c_d e^{i k·d} at each step: one multiplier per wave vector. Sums over the
  neighbours are symmetric (c_d = c_−d), so λ(k) is real. A wave needs two modes per wave
  vector, e^{±iωt}, i.e. complex multipliers of modulus 1. Watching every second step only
  squares λ: still one real multiplier. The wave equation needs two numbers per point (the
  value and its rate of change); a first-order field with one number per cell carries one.
- **Uniform blinking gives diffusion, not waves.** A monotonically decreasing rule near a
  linear one, u′ = C − u − εΔu (Δ the discrete Laplacian), written as
  u_k = C/2 + (−1)^k v_k, gives v_{k+1} = v_k + εΔv_k: the heat equation for the envelope v.
  This matches "similar to averaging, but blinking".
- **Two numbers per point make it possible**, and they can come from three places:
  - **In the state**: a second-order rule s_{k+1} = f(s_k, s_{k−1}) is a first-order rule on
    pairs (s_k, s_{k−1}), with N² states per cell. Lattice gases (HPP, FHP) are first-order
    CAs whose states hold particle directions; their large-scale behaviour has sound waves.
  - **In space, a two-sublattice pattern** (staggered grids, the leapfrog scheme). With the
    5-point Laplacian and c² = 1/2, the leapfrog step
    u^{k+1} = 2u^k − u^{k−1} + c²Δu^k loses its centre term:
    u^{k+1}(x) = ½ Σ (4 neighbours of x) u^k − u^{k−1}(x). On a checkerboard in space and
    time, a cell that updates needs its 4 side neighbours at step k (the other colour) and
    its own value at step k−1. So a first-order CA in which the two colours take turns,
    one updating while the other keeps its value, is exactly this wave scheme. A rule the
    same everywhere must then know a cell's colour, e.g. from the state (two ranges of
    states, a cell moving between them at each step: blinking).
  - **A blinking checkerboard background**, emerging from the rule itself: perturbations
    over a pattern of period 2 in space and time see a different rule on the two colours,
    so they have two modes per wave vector, and wave-like propagation becomes possible in
    principle.
- **Obstacles**:
  - Rules of the sum of the 8 neighbours cannot tell side neighbours from diagonal ones; on
    a checkerboard the diagonal neighbours have the cell's own colour, so the clean scheme
    above does not fit Nn / Ns rules directly. A background whose two colours are told
    apart by their state ranges might work around it, untested.
  - Undamped waves need a two-step map of determinant 1 (reversible, like leapfrog);
    integer rounding and typical rules damp or blow up. Slowly damped waves are more
    likely than exact ones.
- **Related**: `volt.gen` (255 states) is meant to be watched every 4 frames; the second-order
  technique and the Margolus neighbourhood (Toffoli and Margolus, *Cellular Automata
  Machines*, 1987) are the classic ways to get reversibility and phase-dependent updates
  from first-order CAs.

**Checked (2026-12-30)**: experiment `2026-12-30_blinking-wave` in the data repository. The
checkerboard rule (a cell's state: a colour bit and a value; an "old" cell becomes "fresh"
with ½ · (sum of its 4 side neighbours) − its own value, a "fresh" cell becomes "old",
keeping its value) equals the leapfrog wave scheme cell for cell, with wave speed 0.70
cells/step (theory 0.707). In integers it is exactly reversible, but rounding of the half
makes the mean run away (a uniform field growing linearly solves the wave equation); a small
mass term (Klein–Gordon) bounds it. With 256 states the wave is visible but noisy; with
16-bit values it is clean. It needs the side neighbours apart from the diagonal ones, so it
is outside the Nn / Ns families.

**Decision (user, 2026-12-30)**: not pursued. It is a smart way to pack two time steps into
one, but it needs an alternating checkerboard and a special rule, and adds nothing to what a
second-order automaton does naturally.

## Numbers on the chance (2026-12-30)

**Rule spaces.** An Nn rule has 8(N − 1) + 1 entries (one per sum of the 8 neighbours), an
Ns rule 9(N − 1) + 1 (the sum includes the cell); each entry is a state or "keep" (`-`), so
there are (N + 1)^entries rules. **Monotone** here: non-decreasing, with no keep entries:
C(entries + N − 1, N − 1) rules (non-increasing doubles it). "Within 1 change": a monotone
rule with one entry set to another value (an upper bound).

| space | entries | rules (log₁₀) | share monotone (log₁₀) | share within 1 change of monotone (log₁₀) |
|---|---|---|---|---|
| 2n | 9 | 4.3 | −3.3 | −2.0 |
| 2s | 10 | 4.8 | −3.7 | −2.4 |
| 3n | 17 | 10.2 | −8.0 | −6.3 |
| 3s | 19 | 11.4 | −9.1 | −7.4 |
| 4n | 25 | 17.5 | −14.0 | −12.0 |
| 4s | 28 | 19.6 | −15.9 | −13.9 |
| 5n | 33 | 25.7 | −20.9 | −18.6 |
| 5s | 37 | 28.8 | −23.8 | −21.5 |

**What random sampling yields**: the share of corpus1 rules with at least one kept run (the
others have all runs dropped as dull, mostly chaotic): 2n 74 %, 2s 70 %, 3n 42 %, 3s 41 %,
4n 17 %, 4s 16 %, 5n 5.6 %, 5s 5.3 %.

**The user's example rules are near monotone.** Outliers of a rule: the fewest entries to
change so that its non-keep entries are monotone (increasing or decreasing), i.e. their
count minus the longest monotone subsequence. Example rules (`examples/cell_aut/rules/`)
against 20 000 random rules of the same space:

| space | example rules (outliers) | random: median / 1st percentile / minimum |
|---|---|---|
| 2n (20 rules) | 10 at 0, 9 at 1, 1 at 2 | 1 / 0 / 0 |
| 3n (25 rules) | 6 at 0, 12 at ≤ 2; median 3 | 5 / 2 / 0 |
| 4n (8 rules) | 6 at ≤ 3; fat_worms 7, all_way_transfer 8 | 9 / 5 / 2 |
| 5n (4 rules) | rectangles-1..3 at 0; dynamic_partition 12 | 15 / 10 / 6 |

Caveats: the measure skips keep entries, so rules with many of them come out near monotone
almost by construction (t1..t4_4, noop_4 in 4n). The example rules are not a random sample
of interesting rules: they show where the user looked, found by small changes to simple
rules. Still, random sampling would practically never reach them: at 5 states a sample of
30 000 rules has a chance of about 10⁻¹⁴ to contain one rule within one change of monotone.

## Purposeful search: an approach (discussion, 2026-12-30)

**User's proposal**: reduce the dimension of the rule space by limiting rules to certain
representations, as Ritz's method turns a functional into a function: e.g. a few "Fourier
harmonics" plus a few outliers, far fewer parameters than table entries; then sample the
representations at random, or search their space in a smarter way. Other representations,
or none, may serve better; numbers on the chance should help decide.

**Assessment (Claude)**: in favour, in three steps, each a new rule source of the scanner
(everything else, stages, per-rule table, presets, stays):

1. **Families of rules, sampled at random.** A family is a rule space with a deterministic
   index → rule map (like `sum9-uniform/v1`), so runs keep their indices and scans stay
   reproducible. Families:
   - **monotone + k outliers** (increasing or decreasing; k a parameter): the best
     supported by the numbers above;
   - **placement of keep entries** as a separate part (keep on a few intervals of the sum):
     the 2n and 3n example rules have many;
   - **smooth + outliers** (the Ritz idea): a few coefficients of a smooth function of the
     sum, rounded to states. At N ≤ 5 rounding turns a smooth function into a step function
     with few steps, close to "a few breakpoints"; cosines or polynomials rather than a
     periodic Fourier series, which would force f(0) ≈ f(max). Harmonics pay off at large N
     (the user's 255-state formulas are one- or two-parameter forms), beyond the 10 states
     of rule codes in `ca`.
2. **Neighbourhoods of good rules (mutants)**: every rule within 1 or 2 changes of a seed
   rule (the example rules, the class-1 rules of the stages-5s experiment, monotone
   rules). One change of a 5n rule: 33 × 5 = 165 rules, a tiny scan. A sweep over k
   (monotone, 1, 2, 4, … outliers) shows where order turns into chaos: the user's intuition
   puts interesting rules near that edge, and the sweep would measure it.
3. **Guided search**, later: climbing a single score is hard, "interesting" is not a number.
   **Novelty search** (rewarding rules whose metric vector is unlike those seen so far)
   fits better, with an archive of behaviours (vibe 000012, feature atlas) and the per-rule
   table.

Steps 1 and 2 first: representations make sampling better, mutants are a smart local search
without an objective to define.

## Choosing runs (discussion, 2026-12-30)

The steps above choose rules. Equally needed: which runs of a rule are made, and which go
into the scan's output.

**Aim (user)**: a minimal representative set of runs of a rule, none of them dull: if two
islands give similar runs, keep one. End runs as early as possible, best at stage 0.

**Decisions (user, 2026-12-30)**:

- Still lifes and oscillators grown from islands are dull; spaceships and aperiodic
  outcomes are kept (but see the fillers profile below).
- "Similar" only within one rule for now: comparing across rules would make parallel scans
  hard.
- Dropped runs are kept as counts only (per outcome, in the per-rule table), not as rows.

**Exact pre-runs of islands** (a run stage 0 for islands). In a rule over the 8 neighbours
a change spreads at most one cell per step (a fact, not a criterion): an island of side w
fills at most a box of side w + 2t at step t, so a run on a field of side w + 2T + 2 is exact
for T steps (no wrap around the torus), and cheap (T = 64: about 140 × 140 at most, for
small islands). It shows whatever can happen in the first T steps. Outcomes, after a
transient of t₀ steps (t₀ = 10), from the bounding box of the cells that differ from the
background, their count, and the pattern compared exactly up to shifts and the 8 symmetries
of the square:

- **vanished**: the field is uniform (the background);
- **still life or oscillator**: the pattern repeats in place, with period p;
- **spaceship**: the pattern repeats shifted (velocity, period): exact glider detection;
- **bounded, aperiodic**: the box stays bounded (it may move), no repetition;
- **grows in at most two directions** (puffers, line growers): the box's width or height
  grows, not both. "Grows" is a size that increases; a box shifting at constant size is
  movement (a diagonal glider moves two sides of its box);
- **grows in all directions**: width and height grow; the interior behind the front (cells
  at least d from the box edge, d a parameter) either stops changing, in at least two
  states, or keeps changing.

**Criteria as named profiles** with parameters, frozen in the description like drop tests;
which outcomes go on to full runs:

| outcome after t₀ | `movers` | `fillers` |
|---|---|---|
| vanished | drop | drop |
| still life, oscillator | drop | drop |
| spaceship | keep | drop (or keep: a parameter) |
| bounded, aperiodic | keep | drop |
| grows in at most two directions | keep | drop |
| grows in all directions, still interior of ≥ 2 states (fractal fillers) | drop | keep |
| grows in all directions, active interior | drop | drop |

More profiles may follow. Late events (slow puffers, growth after T) count as bounded and
aperiodic, so they are kept: the safe side.

**Cycling background.** A uniform background B evolves as B → g(B) → g(g(B)) → … (g the
uniform-field map of vibe 000013), exactly uniform in a pre-run, so its period k (1 still, 2
blinking, at most N) and the step its cycle starts at are known from the table. Cells
"differ from the background" against g^t(B), the background's state at step t. The criteria
read every k-th frame once the background is on its cycle, with the same field and the same
T steps (user: no k-times larger fields and longer runs, whose cost grows as k³): T / k
frames (at least 12 for T = 64 at 5 states), at the price of coarser detection (the longest
period confirmed drops from about T/2 to about T/(2k) steps). T can be raised in the
profile's parameters.

**Exact merging.** Different islands often become the same pattern after a few steps, with
identical futures from then on. A hash of the pattern that ignores position and the 8
symmetries, at every pre-run step, finds it: an island reaching a pattern that an earlier
island already went through adds nothing, and its run ends there (a count, "merged").

**Reduction by metrics**, for the islands that go on to full runs: in island order
(simplest first), a run is kept only if its metric vector is farther than δ from every kept
run of the rule. To calibrate on tagged runs (runs with different tags must not merge):
which metrics, normalized how, δ. End-of-run summaries miss transients (the gliders of
5s:1-230214… in the stages-5s experiment), so the time-binned series should take part.

**Per rule, then**: stage 0 (the table) → exact pre-runs of the candidate islands (outcome
counts, merging) → full runs for the islands the profile keeps → reduction by metrics →
the runs in the output and counts in the per-rule table. The outcome counts are themselves
a rule feature (how many islands give spaceships, fillers, …).

**Candidate islands** come from an enumeration fixed by the state count (the order of "The
question raised by initial islands": by box, symmetric first, the background innermost).
Its position numbers serve as the slots of the island stage in the run index, not as seeds:
an island the pre-run drops is a slot without a run, like the gaps of today.

## Milestones (proposal, 2026-12-30; priority set by the user)

Milestones only; each is detailed before it is implemented. **Priority (user, 2026-12-30)**:
the smarter choice of initial states first (track A, which replaces milestone 5 of vibe
000011), the choice of rules after it (track B).

**A. Choosing initial states and runs**

1. **Islands and exact pre-runs** (done 2026-12-30, see "A1 result") in `ca`: the enumeration of islands per state count (up to
   the 8 symmetries, offsets from the background), the exact pre-run on a field fitted to
   the light cone, the outcomes above with the cycling background read every k-th frame,
   merging by the symmetry-free hash, the profiles `movers` and `fillers` with their
   parameters. Python binding and a command to pre-run the islands of one rule and list the
   outcomes. Check on the example rules: the tagged behaviours (gliders, fillers, worms)
   appear among the kept islands.
2. **An island stage in scans** (done 2026-12-31, see "A2 in detail" and "A2 result"): a stage whose slots are the enumerated islands up to a
   given box, with a profile; dropped islands as counts per outcome in the per-rule table,
   kept islands as full runs, replayable and open in the UI (an island recipe given by the
   island's pattern). Experiment: the example rules and the stages-5s class-1 rules.
3. **Reduction of similar runs** (planned in detail 2026-12-31, see "A3 in detail") within a rule by metrics, calibrated on tagged runs;
   counts only.
4. **Spaceships with debris** (proposed 2027-01-02, see "A4 in detail"): islands whose
   pre-run ends with one or more spaceships and periodic debris, proved separate forever by
   locality; a new outcome or flag, protected like spaceships in similar runs.
5. **A table of objects** (proposed 2027-01-02, see "Objects: codes and a table"): the
   distinct objects per rule (still lifes, oscillators, spaceships; later the kinds of A6),
   keyed by rule and island code in canonical form and phase, with kind and metrics as
   columns; runs and the per-rule table refer to them by lists of codes.
6. **Engines with emissions** (proposed 2027-01-02): guns, puffers, rakes (moving guns, e.g.
   the train-runner): a part that repeats, in place or shifted, except for the parts it
   leaves behind, each of them a known object; built on the parts of A4.

**B. Choosing rules**

1. **Distance to monotone as a rule feature**: the outliers count (and the number of keep
   entries) in the per-rule table and in `ca_gold_pan rule`, so existing scans can be read
   by it (corpus1: share of kept runs and of class-like outcomes against the distance).
2. **Family "monotone + k outliers"** as a rule source of descriptions (increasing,
   decreasing; k; keep entries none or on intervals), an indexed space with its own
   version. Experiment: a sweep over k at 3, 4 and 5 states, what kind of runs (kept,
   dropped as vanished or chaotic, the stage-2 classes) against k.
3. **Mutants** as a rule source: all rules within distance 1 (or a sample within 2) of
   given seed rules, with the parent and the changed entries in the per-rule table.
   Experiment: the neighbourhoods of the example rules and of the stages-5s class-1 rules.
4. **Family "smooth + outliers"** (the Ritz idea) and keep placement, compared with B2's
   family on the same budget.
5. **Guided search** (novelty search over the metrics), designed after B1–B4, with vibe
   000012.

### A1 in detail (plan, approved by the user 2026-12-30)

**Where.** Namespace `ca::init_islands` in `ca/include/ca/init_islands.hpp` and
`ca/src/init_islands.cpp`: pure C++ without `gc`, like `ca::analysis`. The name says
"islands as initial states" (user: islands may later be used in another context). Its
definitions in `ca_gold_pan/doc/init-islands.md`. Python binding, and a command
`ca_gold_pan islands`. Scans are untouched until A2.

**1. Enumeration for a state count N.**

- An **island** is a background state B plus a pattern in a minimal bounding box w × h:
  cells hold offsets from B (offset k is state (B + k) mod N); the first and last row and
  column each hold a non-background cell (offset ≠ 0).
- **One per symmetry class**: a pattern appears once up to the 8 symmetries of the square
  (sum rules do not tell its rotated or mirrored copies apart).
- **Order, simplest first**: by box (area, then squarer first), then fewer non-background
  cells, then more symmetric, then lexicographic; the background is innermost. Every
  candidate up to a limit is pre-run, so the order only decides which island is the
  representative when islands merge.
- **Identity**: the position in this order (N, ordinal), and a readable **island code**
  `B<background>:<w>x<h>:<rows>`, rows separated by `/`, each row the offsets without
  separators, as in rule codes: `B0:2x2:10/21`. At more than 10 states each offset is
  written with the same number of digits (zero-padded).
- **Check**: the island counts of the table in "The question raised by initial islands"
  become a test.

**2. Exact pre-run of one island.**

- **Field**: a torus of side w + 2T + 2 (the light cone makes the run exact); only the
  active box plus a margin of one cell is stepped, so islands that vanish or stay small
  cost almost nothing (worst case about 1 s per rule for 845 islands that all grow).
- **Background**: g^t(B) at step t from the uniform-field map; with a background cycle of
  period k the criteria read every k-th frame once the background is on its cycle, with
  the same field and T.
- **Pattern per frame**: the bounding box of the cells that differ from the background at
  that step, and its contents.
- **Outcomes**, read after t₀ (an island that vanishes before t₀ is vanished at once):
  vanished; still life or oscillator (period p); spaceship (dx, dy, p; a repeat up to a
  symmetry counts too, like the glider of Life, which returns mirrored after 2 steps);
  bounded aperiodic; grows in at most two directions (only the width or only the height
  grows by at least G cells between t₀ and T); grows in all directions, with a still
  interior of at least 2 states or an active interior (interior: cells at least d from the
  box edge, compared over the last frames).
- **Growth speed**: the mean expansion of the box per side and step between t₀ and T; the
  light speed is 1 (one cell per side per step).
- **Per island**: outcome, period, shift, the step the outcome was first seen at, the final
  box, the final count of non-background cells, the growth speed.

**3. Merging within a rule.** A 128-bit hash per frame of the pattern, made free of
position and symmetry (the minimum over the 8 symmetries), together with the background
state at that frame (an island on B can meet an island on g(B) one step later). An island
whose frame matches a frame an earlier island went through is "merged into island j at
step t", and its pre-run ends there. The hash stands in for comparing the cells (storing
every frame of every island costs too much memory); a collision is practically impossible.

**4. Profiles.** `movers` and `fillers` as in the table of "Choosing runs", with one change
(user, 2026-12-30): **methuselahs** (Life's R-pentomino grows chaotically for over 1000
steps) look at T = 64 like "grows in all directions, active interior"; `movers` keeps that
outcome when its growth speed is below a parameter `max_speed`, default just below the
light speed (the experiment of A1 sets the default). Parameters: T = 64, t₀ = 10, G, d,
`max_speed`, and for `fillers` whether spaceships are kept. A profile is named with its
parameters, like drop tests. Per island: kept or dropped, and the outcome; merged islands
are dropped and counted.

**5. Budget.** The number of islands pre-run is a **mandatory** parameter (user: to keep
people aware of what it costs), e.g. `--budget 1000`; an optional box limit stops earlier.
The output says where the enumeration stopped (the last box completed).

**6. Command.** `ca_gold_pan islands RULE --budget N [--box 3x3] [--profile movers]
[--steps 64]` prints counts per outcome (merged included) and a table of the kept islands
(ordinal, code, outcome, period, shift, final box, growth speed); `--json` for data.

**7. Tests** (C++ and Python): enumeration counts and stable ordinals; island codes round
trip; exactness (a pre-run equals a run on a much larger field); Life: block still, blinker
period 2, glider spaceship (1, 1) with period 4 (or 2 with the mirror), R-pentomino kept by
`movers` as a methuselah; a rule with a blinking background; merging (two different islands
that reach the same pattern).

**8. Check on the example rules** (gliders, fractal fillers, fat worms): do their tagged
behaviours appear among the kept islands? A short experiment note in the data repo.

**Fit with other initial states (for A2 and later).** A1 adds a library and a command and
changes no recipe or scan. In A2 the island stage is one more kind of stage: its slots are
island ordinals instead of seeds, and the full runs of its kept islands use the stage's
`sizes` (the island centred on its background). Stages with other inits (random uniform,
sparse, other sizes) come before or after it, with or without `when`, as now; an island
stage gated by `when` after a random-fill stage, or a random-fill stage after an island
stage, are both plain descriptions. Not needed at once (user: low priority): a later stage
that reruns **the kept islands of an earlier stage on a bigger size** (an init meaning
"islands kept by stage k", with that stage's ordinals as slots).

**Not in A1**: scans (A2), opening an island in the UI (A2's island recipe), reduction by
metrics (A3).

### A1 result (2026-12-30)

Implemented as planned: `ca::init_islands` (`ca/include/ca/init_islands.hpp`), the binding
functions `enumerate_islands` and `pre_run_islands`, `ca_gold_pan islands`
(`init_islands.py`), definitions in `ca_gold_pan/doc/init-islands.md`, C++ and Python tests
(the island counts of the table above, ordinals not depending on the limits, codes,
exactness against `ca::step` on a large torus with fixed and blinking backgrounds, Life's
block, blinker, glider, lightweight spaceship and R-pentomino, merging, profiles).

Changes against the plan, from the check on the example rules (data repo, experiment
`2026-12-30_init-islands`):

- **Still interior** is "at most `still_share` (0.05) of the interior's cells changed over
  the background's period", not "none changed": fractal fills keep changing a few interior
  cells while their holes fill (measured: fractal fillers 0–0.07, mostly below 0.03; chaotic
  growth 0.13–0.6). With "none", `fillers` found nothing in the Sierpinski rules. The share
  is a column, `interior_change`.
- **`max_speed` default 0.75**, not just below 1: chaotic growth is at 0.8–1 (most of it at
  0.9–1), Life's methuselahs at about 0.2–0.3.
- **Repeats are looked for from step 0**, not after t₀: a repeat at any step is exact (the
  evolution is deterministic), so t₀ matters only for growth.
- **Merging is checked on frames of at most `merge_cells` (1024) box cells**: hashing every
  frame of large patterns was most of the cost; islands meet early, while small (merges on
  the class-1 rule: 396 against 397 with every frame hashed). Repeats within an island are
  still found on every frame: a cheap invariant (background, box sides, count per offset)
  first, then the hash, then the cells.
- The hash is Zobrist-style (random keys per value and position, added up over the cells
  of each of the 8 views); with column sums in the stepping this took the worst example rule
  from 6.4 s to 1.0 s per 1000 islands.

What the check showed (details in the experiment's README):

- Spaceships among the kept islands in 7 of 11 glider rules (the class-1 rule
  5s:123413111…: p1 (1, 0) and p8 (8, 0); hv_gliders: p6 (1, 0); …). Fillers in 8 of 10
  fractal rules.
- The blind spot: behaviour that comes out of chaotic growth. In 3 glider rules and 1
  fractal rule almost every island grows chaotically at the light speed and is dropped.
  Random fills stay needed for such rules; staged scans can combine both (A2).
- Many similar islands kept in some rules (up to 518 fillers, 303 movers): A3.
- Cost: 0.01–1.06 s per rule for 1000 islands on one thread.

### A2 in detail (plan, approved by the user 2026-12-31)

**Cost against a scan.** Stage 1 of `stages-5s` took 3 min 45 s for 30 000 rules on 32
threads: about 133 rules per second, 0.24 s of one thread per rule (about 10 runs of
64 × 64). Pre-runs of islands on 80 random rules of that scan, one thread: 1.07 s per rule
for 1000 islands (about 4.5 times stage 1), 0.20 s for 200. 82 % of these pre-runs end as
chaotic growth at about one cell per step: such a pattern fills a box of side about 2t at
step t, so the cost grows as the cube of the steps. With 24 steps instead of 64 the same
pre-runs take 0.09 s per rule.

1. **Early stop**: option `early_step` (default 24, 0 = off). At that step an island that
   has grown at least at `max_speed` since t₀ and whose interior still changes (share above
   `still_share`) ends as `grows_active_interior`. Both profiles drop such islands anyway,
   so only the cost changes. Check: the kept islands of the 24 example rules stay the same;
   the cost on the random sample.
2. **Island recipe**: a `gc_app` node `ca_island_state` and the recipe `recipes/islands.gc`;
   the seed is the island's ordinal, the island is centred on its background. A run is
   still (rule, recipe, size, seed), so island runs replay and open in the UI like any run.
   The node can also take an island code instead of an ordinal, so `ca_gold_pan run` and the
   UI can start from a chosen island. The recipe is marked `flip: self` (see 3).
3. **Description key `islands`**, in place of `inits` and `seeds`, in a stage or at the top
   level for stage 1: `islands: {budget: 1000, box: 3x2, profiles: [movers]}` plus the
   pre-run parameters. The budget is mandatory. The slots are the islands of the complete
   boxes within the budget: the flip (states i and N−1−i swapped) turns an island into
   another island of the same box, so a complete-box set holds the flips of all its islands
   and `flip_sym: cover` stays exact without a `~flip` variant. An island is kept if any of
   the listed profiles keeps it. With several state counts in a scan the slots are the
   largest island count among them; ordinals beyond a rule's own count are gaps.
4. **Scan pipeline**: for each rule entering the stage the worker pre-runs the islands;
   kept islands become ordinary runs (`drop_runs` and `dull_stops` apply as usual), dropped
   islands are gaps. Run columns `island` (the code), `island_outcome`, `island_period`,
   `island_dx`, `island_dy`, `island_speed` (registered in `columns.yaml`). Per-rule table:
   counts per outcome for each island stage, `stage{k}_island_<outcome>`. The `when` tests
   of later stages see island runs like any runs: islands then random fills, or the other
   order, are plain descriptions.
5. **Bigger size for interesting islands** (low priority): pre-runs are deterministic, so a
   second island stage with the same parameters, bigger `sizes` and a `when` test reruns the
   same kept islands. Nothing new is needed.
6. **Tests**: the node gives the field of `place()`; description parsing (mandatory budget,
   complete boxes only, gaps for other state counts); a staged scan on a glider rule (runs
   equal the pre-run's kept islands, counts add up to the slots, runs replay by id); a later
   stage's entry tests island runs.
7. **Docs**: an "islands in scans" section in `init-islands.md`, the README, the generated
   `TEMPLATE.yaml`, `CLAUDE.md`.
8. **Experiment**: (a) an islands-only scan of the example rules, for viewing (gliders,
   worms, fillers); (b) `islands-5s`: the rules and run protocol of `stages-5s` with island
   stage 1 (both profiles, budget 1000: complete boxes up to 2x2 at 5 states, about 700
   islands), compared with `stages-5s`: which rules keep island runs, against the 84 rules
   that entered stage 2 and the 20 class-1 rules; the cost.

### A2 result (2026-12-31)

Implemented as planned (commit `d3f48ea`): the early stop, the recipe `islands` (node
`ca_island_state`) and `ca_gold_pan recipe island CODE`, the description key `islands`, the
island columns and per-rule counts, docs ("Islands in scans" in `init-islands.md`).
Changes against the plan:

- The early stop needs a second condition, more than `early_share` (0.25) of the interior
  changed: with speed alone it dropped about 900 slow-settling fractal fills of the example
  rules. With it, 7 kept islands of the 24 example rules are lost, and random 5-state rules
  cost 0.10 s per 1000 islands instead of 1.07 s.
- Budget 1000 at 5 states gives 845 islands (boxes up to 2x2), not about 700.

Experiment (data repo, `experiments/2026-12-31_islands`): scans `islands-examples` (57
example rules, 35 s) and `islands-5s` (the 30 000 rules of stages-5s, 14 min 15 s against
3 min 45 s for stages-5s).

- Spaceships: the known gliders of 11 example rules; 188 spaceship islands in 165 random
  5-state rules, 72 of them kept.
- Rules with kept runs: 971 from islands against 1592 from stage 1 of stages-5s, 645 in both.
  Half of stages-5s's class-1 rules keep no island (their islands grow chaotically).
- Active growth below `max_speed` gives 91 % of the runs made, and 93 % of those end chaotic.
- The drop test `vanished` (period 64, cells 64) drops lone light-speed spaceships whose
  period divides 64 on the 64 × 64 field (116 of 188).

Open questions for discussion: a lower `max_speed`; drop tests for island stages;
islands and random fills combined as stages.

### A3 in detail (plan, approved by the user 2026-12-31)

Decisions after A2 (user): `max_speed` 0.3 in the next island scans; runs that cycle with
period 64 are kept (`vanished: {period: 63, ...}` in island descriptions: a lone spaceship
on a W × W torus has a global period of at least W); islands complement random fills; no cap
per pre-run outcome; island ordinals stay explicit in spec.json; the A2 scans are rerun
after A3 (experiment not committed).

Why: nothing compares runs yet; merging is exact (the same frame), so islands that grow
alike but not identically all get runs (429 nearly identical ones in fractal_filler-1).

1. **Run signature and distance** (`similar.py`): a vector of feature groups per run, time
   series (activity, state entropy, occupied share, extent, context entropy, spatial
   correlation at offset 1) and final-frame values (period histogram, dominant state's share,
   context entropy at scale 2, spatial correlation, shift match), normalized to [0, 1].
   Runs with different global-cycle behaviour are never similar. Distance: the largest over
   the groups of the mean absolute difference within a group.
2. **Calibration** (experiment): same-rule pairs of tagged runs (531, 314 with different
   tags): distances of pairs with the same tags against pairs with conflicting tags (both
   tagged in an aspect, differently); the feature set and δ such that about 1 % or fewer
   conflicting pairs fall under δ (proposed by Claude, approved by the user). Then a check
   on the runs of islands-examples (fractal_filler-1 few representatives, fractal_filler-2
   more).
3. **Reduction in scans**: optional description key `similar` (δ and `keep`), per rule,
   stage and size, after the drop tests, in every stage; greedy in index order (simplest
   island first): a kept run is a representative if farther than δ from every earlier
   representative, else similar. Entry tests of later stages count similar runs as dropped.
4. **Where similar runs go** (user): with `keep_dull`, up to `keep` (default 20) per
   representative go to dull/ with `dull_reason: similar` and `similar_to` (the
   representative's index); the others, and all of them without `keep_dull`, are only
   counted: representatives carry `similar_runs` (the group's size). Per-rule table:
   `dull_similar`.
5. **Tests**: distance on hand-made columns; greedy order; a scan collapsing near-identical
   runs, groups and counts adding up; entry after reduction; `scan rules` unchanged.
6. **Docs**: "Similar runs" in `metrics.md`, the template, the README, `CLAUDE.md`.
7. **Experiment descriptions** to rerun (by the user): islands-examples and islands-5s with
   `max_speed` 0.3, `vanished: {period: 63, cells: 64}` (islands-5s) and `similar`.

Not in A3: comparing before the full runs (on the pre-run's last frame) to cut the cost.

### A3 result (implemented 2026-12-31)

- Description key `similar: {delta, keep: 20}` (`similar.py`; definitions in
  `ca_gold_pan/doc/metrics.md`, "Similar runs"). Among a rule's kept runs of one stage and
  size, a run within `delta` of an earlier representative is dropped with `dull_reason`
  `similar` and `similar_to`; representatives carry `similar_runs`; the per-rule table counts
  `dull_similar`. With `keep_dull`, at most `keep` similar runs per representative are stored
  in `dull/`, the rest only counted; `scan rules` gives the same table.
- Signature: each of 6 time series is a group, the final-frame values are one group. An
  earlier version made each final column its own group; single final values then decided
  most representatives of fractal fillers.
- Calibration (data repo, `experiments/2026-12-31_similar-runs`): the closest pair of tagged
  runs with conflicting tags is at 0.053; δ = 0.04 chosen. On the A2 island runs of
  `islands-examples`: fractal_filler-1 429 → 3 representatives, fractal_filler-2 530 → 30.
- Rerun descriptions `islands-examples` and `islands-5s`: `max_speed: 0.3`, `similar:
  {delta: 0.04}`; `islands-5s` uses `vanished {period: 63, cells: 64}`, so that lone ships
  are kept. Dry-run estimates of stage 1: 0:00:31 and 0:05:19.
- Revision (2027-01-02, after the user viewed the A3 rerun and the conflicting tagged pairs):
  too many representatives remained (5749 in `islands-5s`). The user judged 8 of the 9
  conflicting pairs within 0.1 alike (they differ in their start or in oscillators, which
  change the global cycle), and one different (a worm moving for 200 steps, then dying,
  against a plain fill). New definition: global cycles not compared; the `shift_match`
  series added as a group (keeps that pair apart: about 0.2); runs of spaceship islands
  similar only to spaceships of the same period and speed (the user: spaceships are
  privileged for now; rotated copies may collapse); δ = 0.1. Estimated on the stored runs:
  about 1950 representatives in `islands-5s`, all distinct ships kept.

### Objects: codes and a table (discussion, 2027-01-02)

The user: besides spaceships there are other objects worth recording, with their metrics:
oscillators of high period (pulsars among them), puffers, glider guns, moving guns (the
train-runner of rule `5s:123413111--011141-2-0130441231-124220`). Either an "extended island
code" holding the kind and the metrics (scales well), or a database of objects (better
search; several objects per run may need a rule-keyed table).

Claude's view, agreed by the user: island codes stay pure initial states, and a table holds
the objects.
- The metrics follow from the rule and the code (the pre-run is exact), so putting them in
  the code stores results in the key; every refinement of a detector would change the codes
  and break links, tags and notes; an extended code is no longer a recipe; search would
  parse strings instead of filtering columns.
- Runs and the per-rule table carry lists of object codes (as `island_ships` of A4); DuckDB
  joins them to the table with `unnest`, so several objects per run are no problem.
- The table, as `rules/`: a Parquet file per unit in `objects/`, view `objects`; key (scan,
  rule, code); the first island giving the object and the number of islands; `kind`, a
  detector version, the metrics shared by all kinds (period, cells, box) and kind-specific
  ones as nullable columns. Size: `islands-5s` (A3 revision) has 252 282 periodic islands
  (about 8 per rule) before removing duplicates per rule; hundreds of thousands of rows at
  most, small for DuckDB; a threshold (period above 2, a few cells) can cut it.

Kinds, most of them an engine (period, shift) and what it emits:

| kind | engine: period, shift | emits | metrics |
|---|---|---|---|
| still life | 1, 0 | nothing | cells, box, symmetry |
| oscillator (pulsars among them) | P, 0 | nothing | P, cells, box, heat (cells changing per step), rotor and stator sizes, symmetry |
| spaceship | P, (dx, dy) ≠ 0 | nothing | P, dx, dy, speed, cells, heat |
| gun | P, 0 | a ship every P steps | P, the ship's code, direction |
| puffer | P, ≠ 0 | still lifes, oscillators | P, dx, dy, the debris objects' codes |
| rake (moving gun) | P, ≠ 0 | ships | P, dx, dy, the ships' codes and directions |
| breeder | | guns or puffers | growth order, the parts' codes |

The lower rows refer to other objects by code (children), where a table serves better than a
code. Line growers, fillers and methuselahs are not objects with an engine; their metrics
(growth speed, interior change, lifetime, the objects they settle into) may still be rows.
A4 prepares this: ships in the same canonical phase and code format as future objects.

### A4 in detail (plan, approved by the user 2027-01-02)

Why: a spaceship is detected only when the whole pattern repeats shifted. A ship that
leaves debris behind is labelled by the rest of its pattern. In the A3 rerun of
`islands-examples` (corrected 2027-01-02: not `islands-5s`): run 39823 (the fat worm, period 6, shift 6, with 2 still pixels) ended as `grows_line`;
run 39915 (a new ship, period 21, shift 21, with 2 still dominoes) also `grows_line`, and
after the revision it became similar to a filler, because the spaceship kind protects only
pre-run outcome `spaceship`. Kept runs of `islands-5s` with outcomes that may hide such
ships: 3929 `grows_line`, 4303 `bounded_aperiodic` (kept and dull runs, all rules).

**Pre-run versus full run.** The pre-run runs on a field that does not wrap in T steps, so it
is exact on the infinite plane. The ship of 39915 crashes into its debris only in the full
run, after orbiting the 128 × 128 torus; on the plane it moves away forever. So the pre-run
can state "this island makes spaceships plus debris" as a fact about the rule; whether a ship
survives on a torus depends on the torus and the direction, and the full run shows it.

**Locality.** A cell's next state depends on its 3 × 3 neighbourhood, so two groups of
non-background cells whose Chebyshev distance is 3 or more do not affect each other in the
next step. Groups can interact only by first coming within 2 cells at some step.

**Terms.** A **part** of a frame: a set of its non-background cells; the frame's initial
parts are the groups of cells linked by a Chebyshev distance of at most 2. A part **alone**:
the part on the background, nothing else. A **periodic part**: alone, it repeats in place
(still life or oscillator) or shifted (spaceship), as the pre-run detects.

1. **Candidates**: islands whose pre-run ends as `grows_line` or `bounded_aperiodic` (not
   merged; a merged island takes the outcome of its root).
2. **Splitting with correction** (checked on run 19237062 of `islands-5s`: a ship with period
   37 and shift 7 whose own pieces are 3 or more cells apart in 18 of its 37 phases, for up to
   6 steps at a time; a split of one frame would cut it into halves that are not periodic
   alone): split the last frame into initial parts; run all parts alone, in step; after each
   step, if two parts come within 2 cells of each other, merge them into one part and restart
   from the last frame with the merged parts. Until two parts approach, the separate runs are
   exactly the real evolution; so no interaction is missed, and parts that never approach are
   really independent. The ship's halves of run 19237062 approach within a few steps and are
   merged back into the whole ship.
3. **Periodicity**: stop when every part alone has repeated (period and shift, as in the
   pre-run); give up (the outcome stays) if some part has not repeated within a step limit
   (for example 256). A cycling background (period k of the uniform field map) is followed:
   the parts run in phase with the background of the last frame.
4. **Separation forever**: accept if for every pair of parts there is an axis along which
   their gap is at least 3 cells at every step of one common period of the two parts, and
   their relative shift per common period does not shrink that gap. Then the gap never
   shrinks, the parts never interact, and the island's future on the plane is the union of
   the parts' futures.
5. **Late separation**: a ship that has not separated from its debris by step T is not yet
   a candidate; for candidates, the pre-run is extended (for example to 256 steps) and the
   split is tried again. They are few, so the cost is small.
6. **Result** (decided by the user 2027-01-02): a new outcome `spaceship_debris`, not a flag
   on `spaceship` (a flag raises questions about its use elsewhere; to be reconsidered if a
   reason appears). The columns give the ship's period and shift (the fastest ship if there
   are several; the number of ships) and the debris cells. The spaceship kind of similar
   runs (`similar.py`) takes them with the same key as `spaceship` (Claude's proposal): runs
   are similar only to runs with the same ship period and speed, with or without debris.
   Profiles: kept like `spaceship` (`movers`; `fillers` with `keep_spaceships`).
7. **Extracted ships** (decided by the user 2027-01-02: runs of their own): each ship part
   is an island of its own, its cells on the background, in the phase whose box has the
   smallest area over the ship's period (ties: fewer cells, then the earlier phase), in its
   canonical form up to the symmetries of the square, with an island code. `ca_gold_pan
   islands` lists it; it is usable as a Playground recipe. In island stages each distinct
   extracted ship (per rule, by canonical code, skipping ships equal to an enumerated
   island) gets a run of its own: a clean ship that orbits the torus, unlike 39915. How
   these runs are indexed and which column names their source island: detailed before
   implementation. Revised (user, 2027-01-02, with the implementation plan): no runs of
   their own; the ships are recorded as island codes, per rule in the per-rule table and
   per run, and viewed in the Playground.
8. **Tests**: hand-made frames (a glider of `2n:00-100000` next to a block: accepted; a
   glider heading into a block: rejected; a ship whose pieces separate for a few steps:
   kept whole); islands 39823 and 39915 of their rules, and 19237062 unchanged.
9. **Docs**: outcomes and the new steps in `ca_gold_pan/doc/init-islands.md`, the columns
   in `columns.yaml`, the spaceship kind in `doc/metrics.md` "Similar runs".
10. **Experiment** (run by the user): both island scans rerun; ships found against the A3
    revision (188 spaceship runs in `islands-5s`, 12 in `islands-examples`).

Limits:
- **Puffers** (a moving engine that keeps leaving a trail): the engine alone does not repeat,
  so the outcome stays `grows_line`; a separate outcome may come later.
- **A ship next to growing or chaotic debris**: the debris part does not repeat, so the
  island is rejected even when the ship outruns the growth; allowing a ship provably faster
  than the debris's growth may come later.
- A ship that separates only after the extended pre-run is missed.

Decisions (user, 2027-01-02): a new outcome `spaceship_debris` (step 6); extracted ships in
the phase of the smallest box (step 7), first as runs of their own, then (revised) as island
codes in columns.

### A4 implementation (plan, approved by the user 2027-01-02)

Numbers from the A3 revision of the scans: the candidates (pre-run outcomes
`bounded_aperiodic`, `grows_line`, all islands, kept or not) are 5186 + 4628 over the 30000
rules of `islands-5s` and 54 + 163 over the 57 rules of `islands-examples`; their analysis
and the extended pre-run cost little next to the pre-runs themselves.

**1. `ca::init_islands` (C++).**
- `canonical(const Island&, uint8_t state_count) -> Island`: the smallest form up to the 8
  symmetries with `width >= height`, the form of the enumeration (so equal ships get equal
  codes).
- `PreRunOptions`: `debris_steps` (default 256; 0 turns the analysis off), the step of the
  extended pre-run for candidates that fail at T; `part_steps` (default 256), the most steps
  a part runs alone before it must have repeated.
- `Outcome::SpaceshipDebris`, name `spaceship_debris`, after `Spaceship` (the list of outcomes
  in Python and the per-rule columns follow the enum).
- `PreRunResult`: `ships` (the number of ship parts); `debris_cells` (the cells of the other
  parts in the frame of the split); `ship_islands` (the distinct ships, each in the phase of
  the smallest box area, ties: fewer cells, then the earlier phase; canonical); `period`,
  `dx`, `dy` of the fastest ship (speed max(|dx|, |dy|) / period; ties: the first). For
  `spaceship` too, `ship_islands` holds the island's own ship in the phase of the smallest
  box (over the frames of the repeat), so ships can be compared across outcomes.
  `found_step` is the step of the frame that was split; `width`, `height`, `cells` are of
  that frame.
- `split_debris(rule, uniform, frame, options) -> std::optional<Debris>` (in the anonymous
  namespace, with a public wrapper on a `Frame` for tests):
  1. initial parts: groups of non-background cells linked at Chebyshev distance 2 or less;
  2. a `Plane` per part, sized for `part_steps`, all stepped together; after each step the
     pairs whose boxes, grown by 2, overlap are checked cell by cell; two parts within 2
     cells are merged (their cells in the frame united) and the run restarts from the frame;
  3. each part's frames are hashed by background and pattern (translation only, no
     symmetries: the period is the true one); a part has repeated when a frame equals an
     earlier one shifted; the part's cycle is its frames over one period, its shift per
     period recorded; a part that vanishes counts as repeated (still debris);
  4. when every part has repeated, each pair is checked: there must be an axis and an order
     along it such that the gap between their boxes is at least 3 at every step of one
     common period (lcm of the two periods; the boxes read from the cycles shifted), and the
     shift of the pair over that period does not shrink the gap; otherwise no result;
  5. no result if a part has not repeated within `part_steps`, if no part is a ship, or if
     a common period exceeds `part_steps` times 4 (a bound on the check's cost).
- In `pre_run`: an island ending as `bounded_aperiodic` or `grows_line` at T is split at T;
  if that gives no result and `debris_steps` > T, it is evolved again to `debris_steps` (a
  plane of that size, no merging, no early stop) and split there. On a result the outcome
  becomes `spaceship_debris`. Frames after T are not recorded for merging, so merges (and the
  outcomes of later islands) do not depend on the analysis.
- `kept`: `spaceship_debris` as `spaceship` (movers; fillers with `keep_spaceships`).

**2. Binding and the command `ca_gold_pan islands`.** `pre_run_islands` returns the columns
`ships`, `debris_cells`, `ship_codes` (a list of codes per island) and takes `debris_steps`,
`part_steps`; `PreRunParams` and `PARAM_KEYS` gain them. The report lists, for
`spaceship_debris`, the ships and the debris cells, and the extracted ship codes (usable as
Playground recipes). `island_recipe_text` unchanged.

**3. Ship codes in scans (Python; revised by the user 2027-01-02: no runs of their own).**
A ship needs no run: its code is its initial state, opened in the Playground (which takes
island codes as recipes). This keeps run indices, recipes and replay as they are.
- Per-rule table: `stage<k>_island_ships` (list of strings), the distinct ship codes of the
  rule's islands in the stage, of every outcome with ships (`spaceship`, `spaceship_debris`),
  kept or dropped, merged ones excepted (their root has the same ships), in the order of the
  first island giving each: a catalogue of the rule's ships found by the pre-runs. Also
  `stage<k>_island_spaceship_debris` (from the outcome list).
- Run columns: `island_ships` (list of strings), the ship codes of the run's island (one for
  `spaceship`, one or more for `spaceship_debris`), null for other runs; `island_debris`
  (cells of the debris) for `spaceship_debris`; `island_period`, `island_dx`, `island_dy` of
  the fastest ship. All registered in `columns.yaml`.
- Similar runs: `kind_key` gives `spaceship_debris` the key of `spaceship` (period, sorted
  |dx|, |dy| of the fastest ship), so a ship with debris can be similar to the same ship
  alone, never to another ship or to a run without a ship.
- Web UI: the Playground takes `#/play?rule=...&recipe=...` (filled in, then run); the run
  view shows a run's ship codes as links to it. A list of codes in a query table (the
  per-rule table) is shown as text, as other lists; copied into the Playground by hand.

**4. Tests.**
- C++: `canonical` against the enumeration's forms; `split_debris` on hand-made frames of
  `2n:00-100000`: a glider moving away from a block (accepted, one ship, 4 debris cells), a
  glider heading into a block (rejected), two gliders in opposite directions (two ships, no
  debris), a blinker next to a block (rejected: no ship); a part whose pieces separate for a
  few steps (the ship of run 19237062 of `islands-5s` on its rule: kept whole, period 37);
  the islands of runs 39823 and 39915 end as `spaceship_debris` with the ships found on
  viewing (period 6 shift 6; period 21 shift 21); `debris_steps` 0 gives the A3 outcomes.
- Python: the columns of `pre_run_islands`; a small island scan: `island_ships` of runs and
  `stage1_island_ships` of the per-rule table (distinct, merged islands excluded, dropped
  islands included); `kind_key` of `spaceship_debris`; `scan rules` unchanged for scans
  without island stages; the Playground link (UI test of the run view's data).

**5. Docs.** `ca_gold_pan/doc/init-islands.md` (the outcome, the split, the proof, the ship
phase, the options, the profile table), `doc/metrics.md` "Similar runs" (kinds),
`columns.yaml`, README (Playground link), `CLAUDE.md`; this note's "A4 result".

**6. Experiment descriptions.** `islands-examples`, `islands-5s` unchanged; rerun by the
user. To check: 39823 and 39915 relabelled; the ships found (per-rule catalogues, dropped
islands included) against the 188 and 12 spaceship runs of the A3 revision; 39915's ship
from its code in the Playground, orbiting the torus.

Not in A4: puffers; ships beside growing debris; parts of the split as a way to explain
other outcomes (several oscillators without a ship stay as they are).

### A4 result (implemented 2027-01-02)

- `ca::init_islands`: outcome `spaceship_debris`; `split_debris` (parts linked at distance
  2 or less, run alone in step, merged when within 2 cells, apart forever by a gap along an
  axis over a common period); `canonical`; options `debris_steps`, `part_steps` (256 each);
  result fields `ships`, `ship_islands`, `debris_cells`; `spaceship` islands record their
  own ship too. Definitions: `ca_gold_pan/doc/init-islands.md`, "Spaceships with debris".
- Changes against the plan, for the cost: a merge reruns only the merged part (the other
  parts' runs stay valid); a repeated part is not stepped any more (its frames follow from
  its cycle); a part alone growing past 2 c + 64 cells (c the frame's cells) gives up (a
  puffer's engine rebuilding its trail); frames of more than 4096 cells are not split (a
  pattern whose growth turns two-dimensional after T, e.g. 365 × 361 cells at step 256).
  Measured on rules of `islands-5s` with candidates: about 2 ms per candidate island (at
  first up to 365 ms for such patterns); the dry-run estimates are unchanged (0:00:32
  `islands-examples`, 0:05:08 `islands-5s`).
- Checks: islands of runs 39823 (`B3:2x2:11/22`) and 39915 (`B3:4x1:1022`) of rule
  `4n:000000001033300300310----` are `spaceship_debris` (period 6, debris 2 cells; period 21,
  shift 21, debris 4 cells), two more islands of the rule give the ship of 39915, whose code
  alone is a `spaceship`; the ship of 19237062 stays whole when split in two halves.
- Scans: run columns `island_ships` (list of codes; registry shape `list`, new) and
  `island_debris`; per-rule `stage<k>_island_ships` and `stage<k>_island_spaceship_debris`;
  `spaceship_debris` of the spaceship kind in similar runs; specs without `debris_steps`
  (scans before A4) read as `debris_steps: 0` with their hash unchanged. Web UI:
  `#/play?rule=...&recipe=...&size=...` shows at once; the run view links each ship of
  `island_ships` to it at the run's size.
- Experiment descriptions `islands-examples`, `islands-5s` unchanged (the defaults apply);
  to be rerun by the user.
- Revision after the rerun (2027-01-02, the user's viewing): run 39823 (`B3:2x2:11/22`, a worm
  of period 6 with debris) was similar to 39763, a worm alone of the same period and speed
  but another length (28 × 10 against 37 × 10 in the smallest phase). Now the kind of
  spaceship runs is the set of their ship codes, not period and speed (scans before A4 keep
  period and speed). The ship's phase had ties broken by the earlier phase of the cycle, so
  one glider had different codes depending on the phase it was first seen in (runs 17013 and
  16457 of `islands-examples`); now ties go to the smallest canonical island (background,
  then offsets). On the finished scans: 4 similar ship runs of `islands-5s` and 2 of
  `islands-examples` have other ships than their representative (small ships of period 2 in
  different sizes; the worm; a glider and its copy with states swapped under the rule's flip
  symmetry, which codes do not identify). The run view now shows the rows of dull runs (with
  the dull reason and the representative of a similar run) and lists the ships in the
  trajectory panel as selectable codes with Copy and Play links.
