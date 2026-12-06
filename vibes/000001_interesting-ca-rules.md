# Searching for cellular automaton rules with interesting behavior

- Created: 2026-12-05
- Updated: 2026-12-06 (iterations, performance, strategic plan)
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
4. **Output:** a diverse atlas of rules, not a single best one.
5. **Human input:** at least optional notes on results; may be extended later (ratings, labels).
6. **Language / tooling:** undecided. Order of work: decide what the search tool is (e.g. which
   quality-diversity algorithm), check whether it exists as a C++ library, judge how costly and
   justified it is to use it from C++, and consider a Python alternative, possibly with
   C++ ↔ Python interop via nanobind.
7. **`min_state`:** it's a leftover. Any rule set with `min_state != 0` has an equivalent rule
   set with `min_state = 0` and identical dynamics. The search always uses `min_state = 0`.
   Whether to also remove the parameter from the code is a separate question.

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
- **Compressed size** of the frame (e.g. zstd/PNG) relative to the raw size. A cheap estimate
  of complexity: noise compresses badly, uniform fields compress to nothing. This also covers
  frozen configurations: a complex final frame is what makes a frozen run interesting.
- **Spatial correlation length** (from the autocorrelation or power spectrum).

### Temporal measures (on the period-filtered sequence)

- **Activity**: fraction of cells that change per (filtered) step. Its level and how it
  changes over time.
- **Global cycle detection**: hash frames and detect exact repeats (also up to a shift,
  to catch the whole field translating).
- **Transient length**: steps until activity or the histogram becomes stationary or periodic.
  Also how it scales with field size.
- **Temporal mutual information** between frame t and t+Δ: high for frozen fields, ~0 for
  noise, intermediate for structured dynamics.
- **Compressed size of the space-time volume** (or of frame differences).
- **Growth**: for localized starts (pixel, small patch), how the occupied region grows over
  time (area, radius, shape) and whether the region's interior is structured.

### Sensitivity

- **Damage spreading**: run two copies whose initial conditions differ in a few cells, and track
  the Hamming distance over time. If it dies, the rule is ordered; if it saturates quickly at
  the random level, the rule is chaotic; if it spreads slowly or partially, the rule is a candidate.

### Structure detection (harder, more specific)

- **Localized objects**: connected components of non-background cells. Track how many
  there are, how big, how long they live, and how they move. This can detect gliders directly.
- **Domain coarsening**: how the average domain size grows over time (e.g. power-law growth).

### From runs to a rule's record

- Per run: hard rejection filters, then a vector of descriptors and a few "interest" scores,
  some of which reward being in a middle band (activity, compression ratio, damage spreading).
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
- Compression-based measures don't map well to the GPU. Either replace them with proxies
  (block entropy at several scales), or compress only a few downloaded frames on the CPU.
- Damage spreading = a pair of runs in the same block; the Hamming distance is cheap.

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
guesses. The main risk is the measures, not the speed, so they come first; but they should be
designed as streaming metrics from the start, so they port to the GPU without redesign.

**Phase 1 — headless harness and metrics on the current simulator.**
- Factor the stepping code out of the `cell2d` node into a plain function (the node calls it),
  so it can run without the graph engine. This becomes the reference simulator.
- A headless tool: takes a list of rules, an initial-condition suite, seeds, sizes and steps;
  runs them on a thread pool; writes a metrics record per run, plus thumbnails of selected frames.
- Deterministic initial states (counter-based RNG), run ids.
- New metrics in `sieve` as streaming accumulators: period detection, activity on the
  period-filtered sequence, block entropy at several scales, temporal mutual information,
  damage spreading, growth for localized starts. Also as graph nodes, where useful, to watch
  them live in `gc_visual`.
- Measure the baseline throughput.
- Exit: the metrics clearly separate the example rules from trivial ones (dead, uniform,
  noise) for 2 and 3 states.

**Phase 2 — review loop.**
- Exhaustive scan of the 2-state rules; random sampling for 3 states.
- A way to look at results: a gallery of thumbnails (an HTML page is the quickest), each entry
  replayable in `gc_visual` from its run id.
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

## Open questions

1. Is the initial-condition suite in §3 right? What else do we use in practice (images from
   `examples/cell_aut/images/`)?
2. Which 2–3 descriptors form the atlas axes? Candidates: activity, compression ratio of the
   (filtered) frames, damage-spreading rate, dominant period, domain size.
3. Should "interesting only from a single pixel" and "interesting from random starts" go into
   separate atlases, or one atlas with initial-condition kind as an axis?
4. How to judge a complex frozen configuration: compression, multi-scale entropy, or something
   that recognizes self-similarity?
5. Remove `min_state` from the code (`Cell2dRules`, `.rul` reader, editors, examples), or just
   ignore it in the search?
6. Where do scan results and labels live: in the repository, or in a separate data directory?
   Which format: one SQLite file, or JSON/CSV files?
7. Viewer for scan results: an HTML gallery, a new `gc_visual` view, or both?
8. Phase 1 refactoring: is it fine to move the stepping code out of the `cell2d` node into a
   plain function?
