# Searching for cellular automaton rules with interesting behavior

- Created: 2026-12-05
- Updated: 2026-12-06 (iterations, performance, strategic plan; GPU-only metrics;
  answers to open questions, code organization); 2026-12-07 (progress of phase 1; decision 18;
  decision 11 under revision)
- Kind: brainstorm (open)
- Scope: 2D automata as currently implemented by the `cell2d` node: rectangular
  grid on a torus, a small number of states (2–10).

The goal is to find rules that behave in an "interesting" way automatically, or at least
semi-automatically. This note covers four questions in order: what "interesting" might mean,
how to measure it, how to search the rule space with such a measure, and how to implement
that. We only move to the implementation plan once the first three have settled.

## Decisions so far

1. **Rule family:** keep the current sum-based family. We may extend it later, e.g. to rules
   that map the whole neighborhood state, including the cell's own state, to the next state.
   How to represent such rules is still open. Search algorithms and measures should not depend
   on the rule family wherever that costs no performance (see §5).
2. **Topology:** torus only.
3. **Kind of interestingness:** all of them; we don't want to miss anything.
4. **Output:** a diverse atlas of rules, not a single best one. **A single atlas** for all
   initial-condition kinds (the kind is a column), since many specialized atlases are harder to
   scale and maintain. Every metric is a potential axis.
5. **Human input:** at least optional notes on results; may be extended later (ratings, labels).
6. **Language / tooling:** undecided. Order of work: decide what the search tool is (e.g. which
   quality-diversity algorithm), check whether it exists as a C++ library, judge how costly and
   justified it is to use it from C++, and consider a Python alternative, possibly with
   C++ ↔ Python interop via nanobind.
7. **`min_state`:** it's a leftover. Any rule set with `min_state != 0` has an equivalent rule
   set with `min_state = 0` and identical dynamics. The search always uses `min_state = 0`.
   It **stays in the existing code** but is excluded from our experiments. New code (the CA
   library, the GPU backend) does not support it at all. The converter from rules with
   `min_state != 0` to equivalent rules with `min_state = 0` exists: `gc_app::to_ca_rule()`. The
   `ca` library stores states as `uint8_t` (`NoChange` = 255), so 255-state rules, which fit into
   `int8_t` only with `min_state = -127`, convert too. The `cell2d` node still steps rules with
   `min_state != 0` with its original code: it sums cells as signed numbers and tolerates cells
   below `min_state`, which some examples rely on (`cell2d_gen_img.gc`: 256-color PNG offset by
   -127, where the background becomes -128). Rules with `min_state = 0` go through the `ca`
   library.
8. **Metrics run where the simulation runs.** A run, including every metric, executes entirely
   on the GPU, with no host transfers or synchronization during the run ("case A"). Downloading
   the state at every step for metrics on the CPU ("case B") would make the GPU pointless, so
   only metrics with an efficient GPU form are allowed. See §7, "Metrics in case A".
9. **Initial conditions:** the suite in §3 is fine. Parameters of the random distributions are
   not searched over (fixed presets only), since that would blow up the search space.
10. **Atlas data format:** named columns, missing values allowed, so data from different big
    iterations (with different metric sets) stays compatible (§6).
11. **Data repository:** scan results, labels and notes live in a **separate repository**, as
    JSON/CSV files plus Markdown notes, plus any data and scripts needed to reproduce things.
    *Under revision* (2026-12-07): storing all results is needed for coverage and audits, and
    is too large for JSON in git; see `vibes/000002_scan-data-storage.md`.
12. **Viewer:** replay in `gc_visual` first. An HTML gallery (fed with videos, which `gc_visual`
    can already record) comes later.
13. **Code organization:** cellular automata and metrics code moves into two static
    libraries split by backend: `ca` (CPU, always built) and `ca_cuda` (GPU, optional), which
    `gc_app` and `sieve` link against; see §9.
14. **Metric versioning:** a changed metric gets a `_v2`, `_v3`, ... suffix; the first version
    has no suffix.
15. **Dependency direction:** `gc`, `gc_app` and `gc_visual` stay as generic as possible and
    know nothing about the research project; the research project knows about them. So runs are
    replayed in `gc_visual` through **generated `.gc` files** (from a template), not through a
    special command-line option.
16. **Frozen configurations:** judged by experiment on the reference set (§6), starting with
    multi-scale context entropy.
17. **Project name:** the research part of this repository is **`ca_gold_pan`**; the data
    repository is `ca_gold_pan_data`.
18. **No thumbnails** for now: runs are looked at by replaying them from their run ids
    (`gc_visual`, later videos in an HTML gallery). Revisit if the review loop needs them.

## 1. What we are searching over

The current rule model (`gc_app/types/cell2d_rules.hpp`, `gc_app/src/nodes/cell_aut/cell2d.cpp`):

- States are `0 .. k-1` (with `min_state = 0`, see decision 7).
- The new state of a cell depends only on the **sum** of the states in its Moore
  neighborhood: 8 neighbors, plus the cell itself if `count_self` is set.
- `map9[sum]` gives the new state, or `-128` (`NoChange`), which keeps the current state.
  (`map6`/`map4` are used only on a rectangle, which is out of scope.)

So a rule is a lookup table from neighborhood sum to {a state, or no change}, plus the
`count_self` flag. With `k` states there are `8(k-1)+1` sums (`9(k-1)+1` with `count_self`)
and `k+1` choices for each:

| k  | table entries | rules        |
|----|---------------|--------------|
| 2  | 9             | 3^9 ≈ 2·10^4 |
| 3  | 17            | 4^17 ≈ 10^10 |
| 4  | 25            | 5^25 ≈ 3·10^17 |
| 10 | 73            | 11^73 ≈ 10^76 |

Notes:

- We can enumerate every 2-state rule. From 3 states up we need to search.
- `NoChange` is the only way a rule can depend on the cell's own state. That makes this family
  narrower than outer-totalistic rules (new state = f(own state, sum)).
- Sum-based rules mean the numeric values of the states matter: relabeling states is
  generally **not** a symmetry. Flipping states, `v -> k-1-v`, together with
  `sum -> N(k-1) - sum` (N = number of summed cells) is a symmetry and roughly halves the
  space. Treating such pairs as one rule saves evaluations.

## 2. What "interesting" might mean

There is no single definition. A few points shape everything below.

**Interesting is a property of a run, not of a rule.** What a run shows depends on:

- **The initial state.** Some rules are interesting only from particular starts and look like
  noise from a random one. The fillers in `examples/cell_aut/rules/2-state/fillers/` grow
  intricate patterns from a single pixel in the middle.
- **Luck.** A rule can have several attractors, e.g. all zeros and never-ending complex
  dynamics, and which one a run reaches depends on the random start
  (`examples/cell_aut/gen-rules/humanity.gen`, though that one has 256 states).
- **The field size.** In `examples/cell_aut/rules/4-state/fat_worms.rul`, the smaller the
  field, the more likely the run degrades to a single state everywhere.

So a rule has to be evaluated over a suite of initial conditions, several random seeds, and
more than one field size. What we learn about it is a *distribution* of outcomes: which
starts make it interesting, and how often.

**Frozen can be interesting.** A run that reaches a fixed point is not boring if the final
configuration is highly non-trivial: fractal fillers, Sierpinski-like patterns, weavers
(see the fillers directory). How the pattern grows on the way there matters too. So "freezes"
is not a reason to reject; "freezes into something simple" is.

**Periodic background.** Many rules make large numbers of cells cycle through a few states
with some period n. In practice we already watch such rules by looking at every n-th frame
(the `skip` in `ComputationThread::advance_evolution`). With that filter, cells cycling in
step look still, and what remains may be interesting. Measures should do the same: detect
the dominant local period and evaluate the run as seen every n-th frame (see §3).

**Clearly not interesting** (cheap to detect, and useful as filters):

- It dies out, or freezes into a simple configuration (uniform, or with only trivial patterns).
- It becomes uniform or nearly uniform (one state dominates) and stays that way.
- It falls into a short cycle across the whole field, *and* the configuration seen every n-th
  frame is simple.
- It looks like white noise: every step looks random, with no spatial correlations, and
  consecutive frames (or every n-th frame) are unrelated.

**Possibly interesting:**

- Complex frozen configurations, and the process of growing them.
- Long transients, ideally growing with field size.
- Localized persistent structures: gliders, oscillators, still lifes on a quiet or periodic
  background (like Life).
- Domains and fronts: regions with different "phases" separated by moving boundaries
  that coarsen, compete, or form patterns (like the war/crystallization rules).
- Multi-scale structure: patterns at several sizes at once, or fractal-like growth.
- Ongoing but structured activity: the system keeps changing, yet each frame is far from random.
- Several attractors, one of them complex.

**The examples as a reference set.** Most rules in `examples/cell_aut/rules/` are interesting.
They are hand-picked, some are similar to each other, and they probably don't cover every
kind of interestingness. They're good for checking that the measures score known-good rules
well, and the measures should not be tuned to these examples alone. Finding rules unlike any
of them is a goal in itself, which argues for novelty and diversity in the search.

## 3. Candidate measures

Measures are computed from runs: a rule × an initial condition × a seed × a field size.
Field sizes e.g. 64–256, T steps e.g. 500–2000. They need to be cheap, since a search will
run thousands to millions of evaluations.

Measures look only at the sequence of states (frames), so they don't depend on the rule
family.

### Initial condition suite

- Random fill of the whole field (several densities / state distributions).
- Random disk in a uniform field (the current `random_image` node with `radius`).
- A single non-zero pixel in the middle (as for the fillers), for each non-zero state.
- A small random seed patch, e.g. 5×5, in the middle.
- Possibly: a uniform field with sparse noise.

Random distributions use a few fixed presets; their parameters are not part of the search.

### Period filtering

- Per cell, detect a short period n (1..~8) over a time window, e.g. by comparing with
  frames t-1..t-8. The histogram of per-cell periods is itself a descriptor.
- Pick the dominant n (or the least common multiple of the common ones), and compute the
  other temporal measures on the frames seen every n-th step.
- Treat cells that cycle with the dominant period as "background", e.g. when looking for
  localized structures.

### Per-frame (spatial) measures, recorded as time series

- **State histogram** (already in `sieve`: `StateHistogram`).
- **Edge histogram**: distribution of |difference| between neighbors (already in `sieve`:
  `EdgeHistogram`). A measure of boundary density.
- **Plateau sizes**: average run lengths of equal states (already in `sieve`:
  `PlateauAvgSize`). A measure of domain size.
- **Block entropy at several scales**: entropy of 2×2 / 3×3 block patterns, and of the coarse-
  grained field. Structure shows up as entropy that is low compared to random, but not zero.
- **Context entropy** (instead of compressed size, which can't run on the GPU): the entropy of
  a cell's state given its already-seen neighbors (left, top-left, top, top-right). This is
  what context-modeling image compressors exploit, so it estimates the compressed size per cell,
  but it's a histogram, which is a reduction. Noise gives high values, uniform fields zero. It
  also covers frozen configurations: a complex final frame is what makes a frozen run
  interesting. At several scales, using the coarse-grained field.
- **Spatial correlation**: fraction of equal pairs at offsets 1, 2, 4, 8, 16 (no FFT needed).
- **Euler number** per state: the number of connected regions minus the holes in them. It's computed
  from counts of 2×2 patterns (bit-quads), so it's a reduction. A cheap stand-in for counting objects.

### Temporal measures (on the period-filtered sequence)

- **Activity**: fraction of cells that change per (filtered) step. Its level and how it
  changes over time.
- **Global cycle detection**: hash frames and detect exact repeats (also up to a shift,
  to catch the whole field translating).
- **Transient length**: steps until activity or the histogram becomes stationary or periodic.
  Also how it scales with field size.
- **Temporal mutual information** between frame t and t+Δ: high for frozen fields, ~0 for
  noise, intermediate for structured dynamics.
- **Space-time context entropy**: the entropy of a cell's state given its previous state and
  already-seen neighbors in the current frame. Stands in for compressing the space-time volume.
- **Growth**: for localized starts (pixel, small patch), how the occupied region grows over
  time (area, radius, shape) and whether the region's interior is structured.

### Sensitivity

- **Damage spreading**: run two copies whose initial conditions differ in a few cells, and track
  the Hamming distance over time. If it dies, the rule is ordered; if it saturates quickly at
  the random level, the rule is chaotic; if it spreads slowly or partially, the rule is a candidate.

### Structure detection (harder, more specific)

- **Localized objects**: connected components of non-background cells, tracked over time.
  Exact connected-component labeling is iterative and costly on the GPU, so do it rarely (every
  m-th step) or replace it with cheaper signals: the Euler number of the non-background mask
  (object count), and **shift matching** (below).
- **Shift matching**: on period-filtered frames, the fraction of non-background cells that match
  the frame n steps earlier shifted by (dx, dy), |dx|, |dy| ≤ 2. A high match at a non-zero
  shift means moving structures (gliders). Sampled every m-th step.
- **Domain coarsening**: how the average domain size grows over time (e.g. power-law growth).

### From runs to a rule's record

- Per run: hard rejection filters, then a vector of descriptors and a few "interest" scores,
  some of which reward being in a middle band (activity, context entropy, damage spreading).
- Per rule: aggregate over seeds and sizes per initial-condition kind. Use **max** and the
  **fraction of interesting runs**, not the mean or median: one interesting outcome in five
  runs still makes the rule interesting. Keep the best run's seed so it can be reproduced and
  viewed.
- A rule's atlas entry records *which* initial-condition kinds make it interesting.

## 4. Search strategies

- **Exhaustive** for k = 2 (≈2·10^4 rules ×2 for `count_self`, fewer after symmetry). This is
  also a good place to calibrate the measures, since the known 2-state rules (Life,
  labyrinths, fillers) should score well.
- **Random sampling + filtering**: sample rules, discard boring ones with the cheap filters,
  and keep the rest for scoring and viewing. Simple, and it shows what the landscape looks like.
- **Local search / evolutionary**: mutate a table entry, or a few, and keep improvements
  (hill climbing, simulated annealing, GA with crossover between tables).
- **Quality-diversity (MAP-Elites)**: choose 2–3 behavior descriptors (e.g. activity level,
  domain size, damage-spreading rate), divide the descriptor space into a grid, and keep the
  best rule per cell. The output is an atlas of different kinds of behavior, which is what we
  decided we want. Variants worth knowing: CVT-MAP-Elites (for more descriptors), and archives
  keyed by learned descriptors.
  With a single atlas and many metrics, a plain grid doesn't scale (the number of cells grows
  exponentially with the number of axes). Options: CVT-MAP-Elites (a fixed number of cells
  placed in the full descriptor space), or an unstructured archive that accepts a run if it's
  far enough from its nearest neighbors. For viewing, project onto any 2–3 chosen axes.
- **Novelty search**: reward rules that behave unlike anything seen so far. This helps find
  kinds of interestingness that the hand-picked examples don't cover.
- **Parameterized sampling**: bias random rules using something like Langton's λ (the
  fraction of entries that map to a "quiescent" state or to `NoChange`). This targets the
  ordered/chaotic boundary directly and could be used as a prior for other methods.

Practical points:

- Results are noisy (they depend on the seed) and initial-condition dependent; see the
  aggregation in §3.
- Two-stage evaluation: small fields, short runs and few seeds to filter, then larger fields,
  longer runs and more seeds for survivors.
- Cost per run: 256² cells × 1000 steps ≈ 6.5·10^7 cell updates, roughly 0.05–0.1 s on one core
  with the current code. With an initial-condition suite × seeds × sizes, a rule may cost
  10–50 runs, mostly at small sizes. So about 10^4–10^5 rules per day on a multicore machine,
  before any optimization. The cheap filters and a faster stepper matter.

## 5. Family-agnostic design

To extend the search to new rule families later without rewriting it:

- **Measures** only see frames (`I8Image` sequences), so they are already family-agnostic.
- **The search** needs only a few operations on a rule: random sample, mutate, (optionally)
  crossover, canonicalize under symmetries, serialize. A rule family provides these, plus a
  stepping function.
- In C++ this can be a template parameter (a concept for "rule family"), so the stepping
  inner loop is specialized per family and costs no performance. The search loop and the
  archive work on opaque genomes.
- For a richer family (e.g. full-neighborhood tables), the genome becomes much larger and
  mutation and crossover may need to know its structure. Leave that open until the family is defined.

## 6. Iterations: review, regressions, labels

We expect the search to go through several big iterations. In each, a human looks at the
runs marked "interesting", marks false positives as "not interesting", and the measures,
filters and thresholds are adjusted so that fewer false positives get through. Together these
iterations act as a kind of learning, with the human as the teacher.

### Reproducibility

Re-running a scan must give exactly the same results, otherwise regressions can't be checked.

- A **scan** is fully defined by its configuration: rule family, rules or search parameters,
  initial-condition suite, seeds, field sizes, step counts, version of the measures and of
  the classifier (filters and thresholds). Store the configuration with the results.
- Initial states come from a **counter-based RNG** (e.g. a hash of seed, run id and cell
  index), never from a shared generator, so the result does not depend on thread scheduling or
  on CPU vs. GPU.
- Simulation is integer-only and therefore exact. Measures should prefer integer counters;
  where floating point is needed, compute it from the counters at the end, in one place.
- A **run id** = (canonical rule, initial-condition kind, seed, field size, step count)
  identifies a run and is enough to replay it in `gc_visual`.

### Labels

- A label set: entries of (run id or rule, label: interesting / not interesting / unsure,
  optional note, source: human or AI, date).
- Initial positives: the rules in `examples/cell_aut/rules/` with the starts they're known
  to work with (e.g. a single pixel for the fillers).
- Negatives accumulate from false positives found in reviews.
- Labels are data, kept in the repository or next to the scan results (decide later), and
  grow with each iteration.

### Regression checks

- **Label check:** evaluate every labeled run with the current measures and classifier.
  Report labeled positives now rejected (false negatives) and labeled negatives now accepted
  (false positives). Cheap, since labeled runs are few, and it should run after every change.
- **Scan diff:** re-run a reference scan with the same configuration and list runs whose
  classification changed. A human reviews only the diff, not the whole scan.

### Atlas records across iterations

The set of metrics will change between big iterations, and metric definitions will be fixed or
improved. Records stay comparable if:

- Every value is a **named column**; a record from an older iteration simply lacks the newer
  columns (missing, not zero).
- A metric whose definition changes gets a **new name** with a version suffix
  (`ctx_entropy`, then `ctx_entropy_v2`), so old and new values are never mixed under one name.
- Each scan stores its configuration, including the list of metrics with versions and the
  commit of this repository the code was built from.

### Reference set for metric experiments

A small, curated set of runs to walk through whenever a metric is designed or changed:

- Known interesting runs: the example rules with their starts, including frozen-but-complex
  cases (fillers), period-n rules, rules with several attractors (more seeds), size-sensitive
  rules (several sizes).
- Clear negatives: noise, constant fields, short global cycles, simple frozen patterns.

Each new metric is judged by how it separates these. It's the same data as the label set's
seed, used as a test bench rather than for regression checks.

### False negatives

Labeled positives only catch false negatives we already know about. Ideas to find others:

- **Audit of rejects:** in each iteration, review a random sample of rejected runs,
  stratified by the filter that rejected them. This estimates the false-negative rate per filter
  and points at the filter to fix.
- **Near-misses:** review rejected runs that scored just below a threshold.
- **Novelty:** runs unlike anything accepted so far deserve a look even if they score low.
- New positives found this way join the label set, so the same miss becomes a regression check.

### Later: learning and AI in the loop

- Once enough labels exist, the hand-tuned filters and thresholds can be replaced or
  complemented by a classifier trained on descriptor vectors (e.g. logistic regression or
  gradient boosting); the regression checks stay the same.
- A vision model could pre-label thumbnails or short clips, with a human confirming. Out of
  scope for now; the `source` field in labels leaves room for it.

## 7. Performance

The current simulator (`cell2d` node, driven by the graph engine) is fast enough for watching
one run in the GUI, but not for search. Throughput decides how far we get: 2 states is easy,
10 states needs many orders of magnitude more evaluations.

Hardware for the start: a laptop with 32 CPU threads (i9-14900HX) and an RTX 4070 Laptop GPU
(8 GB, compute capability 8.9 / sm_89, CUDA 12.6 installed).

### Batch evaluator

Not a general graph engine on the GPU, only this narrow case:

- Input: a batch of runs (rule table + initial-condition spec + seed + size + steps).
- Output: a descriptor/metrics record per run, plus optionally a few frames (e.g. final frame,
  thumbnails) for selected runs.
- Everything in between, including initial-state generation and the metrics, happens inside the
  evaluator. Frames never leave it, except when explicitly requested.

Two backends with the same interface and bit-identical results:

- **CPU:** a pool of N threads, each running whole runs (one run per thread at a time; no
  synchronization within a run). Also the reference for testing the GPU backend.
- **CUDA:** many runs at once. Upload: rule tables and run specs (bytes per run). Download:
  metrics records. So the ratio of compute to transfers is very high.

Sharing code: the stepping rule and per-cell metric updates as small `__host__ __device__`
inline functions in headers, used by both backends. The CUDA build is optional (CMake option,
`enable_language(CUDA)`); without it, only the CPU backend is built.

### GPU notes

- Rule tables are tiny (≤ 73 entries for 10 states): constant or shared memory.
- Fields of 64²–128² cells as `int8` fit in a block's shared memory (4–16 KB). Then a block can
  run a whole run (many steps) without going to global memory, one run per block. Larger
  fields need tiling, with halo exchange through global memory.
- Memory: 256² cells × 2 buffers = 128 KB per run, so tens of thousands of runs fit in 8 GB.
  Memory is not the limit; occupancy and the metric cost are.
- Metrics must be **streaming**: updated incrementally per step from the current frame and a
  small window of previous frames, without storing the whole history. Period detection needs
  the last ~8 frames, so 8× field memory. Fine for small fields.
- Compression-based measures don't map to the GPU; they are replaced by context entropy (§3).
- Damage spreading = a pair of runs in the same block; the Hamming distance is cheap.

### Metrics in case A

Almost everything we need turns into **counters**: histograms and sums, accumulated in shared
memory and reduced per block, or simple per-cell comparisons with recent frames. These run
on-device with no host involvement.

| Metric | GPU form | Relative cost |
|---|---|---|
| State histogram, activity (cells changed) | counters, fused into the step | ~free |
| Edge histogram, plateau sizes | counters over neighbor pairs (avg run length = cells / run starts) | ~free |
| Spatial correlation at a few offsets | counters of equal pairs | low |
| Frame hash for cycle detection | order-independent hash: sum of h(cell index, state), a reduction; ring of recent hashes in shared memory | low |
| Per-cell period, period-filtered activity | compare with frames t-1..t-8 from a ring buffer | moderate (memory) |
| Temporal mutual information at lag Δ | k×k joint histogram of (state now, state Δ ago) | low |
| Block/context entropy, Euler number | histograms of 2×2 patterns or (context, state); k⁴–k⁵ bins | moderate; hash bins for large k |
| Coarse-grained (multi-scale) versions | build a pyramid, then the same counters | moderate |
| Growth (localized starts) | bounding box (atomic min/max), Σx, Σy, Σx², Σy² | low |
| Damage spreading | a pair of runs, Hamming distance | doubles the run cost |
| Shift matching | 25 comparisons per cell | high; sample every m-th step |
| Connected-component labeling | iterative label propagation | high; rare, or replaced |

Guidelines:

- **Budget:** metrics computed every step should cost no more than the step itself; heavier ones
  are sampled every m-th step. Sampling is still case A.
- **Fuse** cheap metrics into the step kernel: the neighborhood is already in registers or shared
  memory.
- **Histogram contention:** with few bins (2 states) all threads hit the same counters. Use
  per-warp private histograms or warp-level aggregation, then merge.
- **Bins for large k:** 2×2 patterns have k⁴ bins (10⁴ for 10 states, 40 KB of counters).
  Above some size, hash patterns into a fixed number of bins; the entropy estimate gets slightly
  biased but stays comparable between runs.
- **Time aggregation on device:** per metric keep running mean, variance, min, max, and a
  downsampled time series (e.g. 64 points). That's the record downloaded at the end of the run.
- **Ring buffer memory:** 8 previous frames for period detection is 8× the field. For 64² fields
  that fits in shared memory; above that, global memory (cached in the 4070's L2), which is
  still on-device.
- **No PNG, no zstd** in the run loop. PNG is only for thumbnails, from frames downloaded at the
  end of a run for the few runs we want to look at.
- **The CPU reference uses the same definitions** (same counters, same hash, same sampling
  schedule), so CPU and GPU records are identical.

What we lose: exact compression ratios and exact object tracking. If labels later show we need
them, run them on the CPU over the few runs that pass the GPU filters, as a second stage.

### CPU notes

- Byte-per-cell with SIMD (AVX2) for the neighborhood sums is the straightforward speedup; the
  table lookup is the harder part to vectorize with up to 73 entries.
- Bit-packing (64 cells per word, bit-sliced addition) gives a large speedup for 2 states,
  and possibly bit-planes for more states. Worth it only if the CPU backend is used for real
  search, not just as a reference.

### The search loop

The search algorithm itself (sampling, mutation, archive) is cheap compared to evaluation.
It runs on the CPU and sends batches to the evaluator, so it can be in C++ or Python without
changing the evaluator. Running the search itself on the GPU is not needed for now.

## 8. Strategic plan

Each phase ends with a usable result, so the next phase starts from evidence rather than
guesses. The main risk is the measures, not the speed, so they come first. They are designed
from the start in their case A form (§7, "Metrics in case A"): counters, histograms and
comparisons with recent frames, so they port to the GPU without redesign. A metric with no such
form is not added, even on the CPU.

**Phase 1 — headless harness and metrics on the current simulator.**
- Create the CA library (§9). Move the stepping code out of the `cell2d` node into it (the
  node calls it), so it can run without the graph engine. This becomes the reference simulator.
  The library supports only `min_state = 0`; the `cell2d` node keeps its current behavior.
- A headless tool: takes a list of rules, an initial-condition suite, seeds, sizes and steps;
  runs them on a thread pool; writes a metrics record per run, plus thumbnails of selected frames.
- Deterministic initial states (counter-based RNG), run ids.
- Set up the data repository (decision 11): scan configurations, results, notes.
- New metrics in the CA library as streaming accumulators in their case A form: period detection,
  activity on the period-filtered sequence, context entropy at several scales, Euler number,
  temporal mutual information, damage spreading, growth for localized starts, shift matching.
  Also as graph nodes in `sieve`, where useful, to watch them live in `gc_visual`.
- Walk the metrics through the reference set (§6).
- Measure the baseline throughput.
- Exit: the metrics clearly separate the example rules from trivial ones (dead, uniform,
  noise) for 2 and 3 states.

**Phase 2 — review loop.**
- Exhaustive scan of the 2-state rules; random sampling for 3 states.
- Replay any run in `gc_visual` from its run id: a graph node that generates initial states
  with the library's deterministic generator, so the replay starts from exactly the same state
  as the scan. The research tool writes a `.gc` file for a run from a template (decision 15).
  The node itself is generic (it uses the `ca` library's generator), not research-specific.
- An HTML gallery with videos: later.
- Labels file, label check and scan diff (§6).
- Exit: one full iteration done (scan → review → adjust → re-scan → diff), with the false
  positive rate visibly lower.

**Phase 3 — batch evaluator, CPU backend.**
- The interface from §7, the CPU thread-pool backend, metrics computed inside the run loop.
- Tested against the phase 1 reference: identical frames and metrics.

**Phase 4 — CUDA backend.**
- Shared-memory kernel for small fields, on-device metrics, the same interface.
- Tested against the CPU backend for identical results; throughput compared.

**Phase 5 — search.**
- Decide the tooling (decision 6): MAP-Elites / novelty search from a library (pyribs via
  nanobind, or a C++ library) or our own implementation. By now the evaluator is a single batch
  function, which makes either choice easy.
- Atlases for 3–10 states, per initial-condition kind.

**Phase 6 and later.** More iterations of the review loop; a learned classifier; AI-assisted
labeling; new rule families.

Phases 1–2 can overlap: the review loop is useful as soon as the first metrics exist.

## 9. Code organization

Decision 13: CA and metrics code goes into static libraries that the graph nodes (`gc_app`,
`sieve`) link against. The libraries don't depend on the graph engine (`gc`), on Qt, or on the
`mpk::mix::value` type system; adapters to those stay in the node code.

Options for the split: one library; two (CA and metrics); two (CPU and GPU); four.

**Decided: two libraries, split by CPU/GPU**, each organized internally into CA and
metrics parts (subdirectories, namespaces):

- `ca` (CPU, always built): rule tables, deterministic initial-state generation, stepping,
  metric accumulators, run records, the batch evaluator interface and its CPU thread-pool
  backend. The step and per-cell metric functions live in headers as
  `__host__ __device__`-ready inline functions (a macro that expands to nothing without CUDA).
- `ca_cuda` (optional, built only when CUDA is enabled): the CUDA backend of the same batch
  evaluator, using the shared headers from `ca`.

Reasons:

- **The CA/metrics line is crossed by the GPU design.** In case A the step and the metrics are
  fused into one kernel, with the neighborhood already in registers. A split between CA and
  metrics libraries would cut through the most performance-critical code, and every kernel
  would need both anyway. A namespace/directory split inside one library gives the same
  clarity without that cost.
- **The CPU/GPU line is a real build boundary.** The GPU part needs the CUDA toolchain and
  must be optional (CI, machines without NVIDIA); the CPU part must always build. That's
  exactly what a separate target is good for.
- **Four libraries** add CMake and dependency overhead without solving anything the two don't.
- **One library** with conditional CUDA sources would work, but mixes optional toolchain logic
  into the core target; a separate target is cleaner and is easy to merge later if needed.

Other points:

- Existing `sieve` algorithms (`image_metrics.cpp`) can move into `ca` over time, if they're
  rewritten into case A form. `sieve` then holds only the graph-node adapters.
- Device code constraints apply to the shared headers: plain structs, fixed-size arrays, no
  `std::vector` or exceptions in the step and metric functions.
- A future Python binding (nanobind) would link `ca` (and `ca_cuda` if present).
- The research project itself (the scan tool, `.gc` generation, review tooling) is a separate
  part of this repository, `ca_gold_pan` (decision 17), on top of `ca`/`ca_cuda` and the `gc*`
  modules.

## 10. Directions for later (out of scope)

- **Controlled initial distributions:** searching over parameters of random initial states.
- **Cellular automata for graphics:** apply a rule for a few iterations to a paletted image and
  see what it does, e.g. thickening lines in line art. A different problem setting from ours,
  but practically interesting.
- **Wider rule families** (full neighborhood tables), see decision 1 and §5.

## Progress

**2026-12-07, phase 1 started.** Done:

- `ca` library: `SumRule` with states as `uint8_t` (`NoChange` = 255), `step()` on torus and
  rectangle, `counter_random()` and `InitSpec` (random cells with integer weights in the whole
  field, a disk or a square; outer state elsewhere), rule codes (Life = `2n:00-100000`),
  `run()` with streaming metrics, `Record` of named columns written as JSON.
- Metrics: `activity`, `state_entropy`, `global_cycle` (frame hash, periods up to 64),
  `periods` (per-cell periods, activity at lags 1..8, `best_lag`, `filtered_activity`),
  `context_entropy` (scales 1, 2, 4, sampled at the last frame of each time bin).
- The `cell2d` node steps `min_state = 0` rules with `ca::step`; rules with `min_state != 0` keep
  the original code (decision 7).
- `ca_gold_pan scan`: YAML config → `runs.jsonl`, deterministic for any thread count;
  `ca_gold_pan/configs/example_rules.yaml` scans all example rules.

Findings:

- **Most fillers need the inverted pixel**: a single 0 in a field of 1s (as in
  `fractal_fireworks.gc`). From a single 1 on 0s they stay frozen. The suite needs both.
- **Baseline throughput** (CPU, 32 threads, 64² and 128² fields, 1000 steps, all metrics above):
  about 440 runs/s, i.e. 4.5·10⁹ cell updates/s; with only the basic metrics about 600 runs/s.
  `periods` costs about 37%; `context_entropy` is negligible because it's sampled.
- First look at `context_entropy` on the examples: trivial frozen runs give 0, frozen noise
  about 1 at all scales, fillers grown from a pixel 0.35–0.82 at scale 1, dropping at coarse
  scales.

**2026-12-07, GPU path settled early** (after review of the `step` interface):

- The GPU boundary is the batch of runs, not `ca::step`: `ca::step()` and `ca::run()` are the CPU
  reference and the adapter for the `cell2d` node. The CUDA backend runs whole runs on the device.
- Shared code is per cell: `CA_HOST_DEVICE` functions in `ca/include/ca/cell/` (neighborhood sum,
  initial state, frame hash terms, cycle detector, repeat counts, context bins, block majority).
- Each metric is a plain **counters** struct plus a host-only `finalize(counters) → Record`. Both
  backends fill counters; the GPU downloads them and calls the same `finalize()`. Context
  entropy sums fixed-point `c·log₂c` (`clogc()`, scale 2²⁴), so the sums are exact and
  order-independent. New metrics are written in this form from the start.
- **CUDA spike** (`ca_cuda`, option `GRAPH_COMPUTATION_BUILD_CUDA`): one thread block per run,
  field in shared memory (up to about 220² cells), init + steps + activity counters on the device.
  Bit-identical to the CPU on 300 random runs. The naive kernel does 70–100 Gcell/s on the
  RTX 4070 Laptop GPU, 8–12× the CPU on 32 threads.

**2026-12-07, phase 1 metrics complete.**

- New metrics, all as counters + `finalize()`, per-cell parts in `ca/cell/` (device-compilable):
  `spatial_corr` (offsets 1–16, rescaled against independent cells), `euler` (bit-quads, Euler
  numbers per state and of the objects on the dominant background), `temporal_mi` (lags 1, 2, 4,
  8), `shift_matching` (lags 1, 2, 4, 8, shifts up to ±2; a Life glider gives 1 at lag 4, shift
  (1, 1)), `damage` (twin run with one perturbed cell per 256), `growth` (occupied fraction,
  extent, radius of gyration). Spatial and temporal metrics are sampled at the last frame of each
  time bin.
- With all 11 metrics the CPU makes about 240 runs/s on the example scan (64² and 128², 1000
  steps, 32 threads); damage spreading alone doubles the cost. Records are about 4 KB per run.
- The data repository `ca_gold_pan_data` lives next to this one (`~/my/ca_gold_pan_data`), with
  the first trial scan of the example rules.
- Which metrics we really need is a research question for the big iterations; the set above is
  a starting point, not a decision.

**Throughput and parallelism.** The CUDA spike's 8–12× is whole GPU vs. whole CPU: the GPU ran
4096 runs at once (one block per run), the CPU ran its share on all 32 threads. A single run is
not faster on the GPU, since it occupies one block on one of the 36 SMs. Further GPU gains come
from the kernel (several cells per thread, wide loads, no division per cell, bit-packing for 2
states), not from more parallel runs. At ~100 Gcell/s, a 64², 1000-step run costs ~40 µs of GPU
time: ~25 000 runs/s, ~10⁸ runs/hour, before metrics.

Still to do in phase 1: the walk through the reference set. Thumbnails are dropped (decision 18).
Storage of results at scale moves to `vibes/000002_scan-data-storage.md`.

## Open questions

1. Which archive structure for the single atlas with many axes: CVT-MAP-Elites or a
   novelty-style unstructured archive (§4)? Can wait until phase 5.
