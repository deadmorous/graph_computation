# Staged scans: early stop, judging rules inside a scan, dull runs apart

Created 2026-12-25 as "better experiments: staged sieves, bigger fields, more initial states,
an atlas of features"; **re-planned 2026-12-25** after a discussion (below, "Decisions"): it
now also takes over the dull-runs part of vibe 000010, and the atlas moved to vibe 000012.
Design proposal (milestones only). Related backlog issues: 000004 (lifetime depends on the
field size), 000005 (deterministic initial states), 000006 (per-rule search protocols),
000010 (connected-component metrics); vibe 000013 (rule pre-analysis: stage 0 of the
revised milestone 4). Experiment `2026-12-25_trivial-runs` in the data
repository (`flags.py`: the tests `vanished`, `chaotic`).

## Wanted (user, 2026-12-25)

- **Skip dull runs early**: sieves of different sizes, coarse then fine. Start with 64² runs
  as today; a blank state means no reason to continue the run; if the first runs of a rule
  show nothing promising, no more are scheduled and the rule counts as dull; otherwise go on
  with bigger sizes, more initial states, and so on.
- **Bigger fields when a rule is promising**: worms are dull on 64² but among the most
  exciting examples; they need 256² at least, 512² is enough; other things may need more.
  The trick is to detect automatically whether a bigger run is needed.
- **More initial states.** The four regular ones (pixel-1, pixel-0-on-1 and their flips) don't
  fit every state count: two states need no flips; more states have more cases of a pixel of
  state A on background B. Small X- or XY-symmetric islands up to L×L, with some distribution
  of states, could be interesting, but there are too many: pick randomly, constrain the choice,
  or let the rule suggest it.
- **Dull runs apart** (from vibe 000010): what is clearly not interesting is kept out of
  exploration by default, in a separate storage, so the interesting data stays small and the
  database fast.

## Decisions (user, 2026-12-25)

- **Experiments stay independent** at the scan stage: no lookups across scans, no global
  "already known dull" ledger. A scan knows what it ran from its own indices.
- **What is dull is decided per experiment**, in the scan's description, frozen with the
  scan. No flags as data, no flag versions: changing the rule means a new scan.
- **Clean revisions**: no scanning from a dirty graph_computation tree; the Python side checks
  that the tree is clean and matches the built module's version; the revision is stored
  with the scan.
- **Dull runs stored apart, opt-out**: kept by default in a separate place, not read by the
  default views; a scan can choose not to store them.
- **Fused staging**: a stage is not a separate scan. Per rule, the scan makes a few initial
  runs (each may stop early), judges, and only then schedules more runs of that rule (more
  initial states, seeds, bigger fields), keeping interesting outcomes and dropping dull ones.
  Runs are still identified by indices. On a GPU, runs scheduled by earlier outcomes could be
  gathered into batches: an implementation detail (no GPU scanner yet).
- **Promotion**: the judge can also promote a rule early when a score is promising, not only
  drop it when all runs are dull.
- **Existing corpora are rescanned** (not split in place): labels stay attached (they target
  trajectories).

## Facts (2026-12-25)

- `ca::run` always makes `spec.steps` steps (`ca/src/run.cpp`); a run that is blank or in a
  cycle at step 20 still makes the other 980. `global_cycle` detects the cycle, so the end is
  known; stopping there and filling the remaining time bins from the cycle is exact for the
  metrics of a periodic field.
- A scan is a fixed product rules × recipes × sizes × seeds with index arithmetic
  (`spec.run_at(index)`). Rules may come from codes, `.rul` files or directories, so a
  follow-up scan over an explicit list of rules fits the current design.
- corpus1-5s: 86 % of runs are flagged dull (experiment 2); a quick death is common only from
  a single pixel (about 24 %).
- A scan's indices run over slots, 0 .. `total_slots` − 1; a slot is a gap (no run) for a
  non-canonical table or a recipe that doesn't apply to the rule's state count. Slots and
  runs follow from the spec alone; nothing is looked up, within or across scans (a run is
  defined by its index). Resume is per unit (a unit's Parquet file exists or not).
- The code version is `git describe --always --dirty` baked into the module at build time
  (`ca_gold_pan/cmake/version.cmake`), logged at each start and resume and stored in every
  row (`code_version`). Holes: a dirty build is accepted (example-rules ran on
  `a29621234c1c-dirty`), and the Python package runs from the source tree, so Python edited
  after the build runs under the build's version.
- Disk and time: about 1.1 KB per stored run (corpus1-5s: 358 MB, 270 k runs); about 370
  runs/s on the CPU (a unit of 65 536 runs in 178 s). Queries take up to about 1 s on 2.85 M
  runs (vibe 000010): storing dull runs apart is wanted already, for responsiveness.
- Labels (tags, comments, marks) target the trajectory key `rule|recipe|WxH|seed`; their
  `run` column (`scan:index`) is only a link. A rescan of the same trajectories under a new
  scan name keeps every label attached.

## Decisions on the protocol (user, 2026-12-25, second discussion)

- **Configured in the scan description**: stage budgets, dull stops, drop tests and
  promotion are parameters, so that corpus1 is reproduced verbatim by a one-stage protocol.
- **Two stages for now** (stage 1, and stage 2 entered on promotion); revisit if two are not
  enough (unlikely). **Revisited 2026-12-27**: any number of stages, with a stage 0 that
  analyzes the rule without runs (see "Milestone 4 revised").
- **Fixed named tests** for dull stops (and, proposed and accepted with the rest, for drop
  tests and promotion): a name plus parameters, implemented once; no general expressions.
- **Thresholds independent of state count and field size**, by choice of normalized metrics
  (below); worked out on tagged runs before the drop tests' thresholds are fixed.
- **No database in the scan loop**: the judge works on the batch's columns in memory.

## The protocol in the description

A sketch (names not final):

```yaml
protocol:
  stage1:
    recipes: [pixel-1, pixel-0-on-1]       # with sizes and seeds: stage 1's run slots
    sizes: [64]
    seeds: [1]
    steps: 1000
    dull_stop:                             # ends a run early and marks it dull
      - {test: blank, from_step: 20}
      - {test: uniform-noise, bins: 3}
  stage2:                                  # optional
    when: [{test: active-tail, value: 0.05, at_least: 2}]   # any entry promotes the rule
    recipes: [islands-8-d4]
    sizes: [64, 256, 512]
    seeds: [1, 2, 3, 4]
drop_runs: [vanished, chaotic]             # named tests after a run: dull runs go to dull/
keep_dull: true
```

Two kinds of stopping, kept apart:

- **Exact stop**: at a confirmed cycle the run stops and the remaining time bins are filled
  from the cycle. The record is the same as if the run had gone on: not a judgement, always
  allowed (milestone 2).
- **Dull stop**: a named test over the streaming metrics of the current time bin, checked in
  the C++ run loop from a given step; the run ends, is marked dull with the test's name and the
  step, and its metrics past that point are abandoned.

**Stage 1's budget** is its slot list (recipes × sizes × seeds) and `steps`. **Promotion** may
end stage 1 early: once `at_least` runs pass a `when` test, stage 2 is entered and stage 1's
remaining runs needn't run (decided: whether they still run, for a complete stage 1; open).
A drop needs every run dull, so it can't end stage 1 early. A rule that doesn't enter stage 2
keeps its non-dull stage-1 runs; only dull runs go to `dull/`.

## Run indices in a staged scan

- `index = r * S + s`, S = slots of stage 1 + slots of stage 2. Stage 1's slots come first in
  today's order, `s = (j * K + k) * L + l` (recipe, size, seed), so a one-stage protocol gives
  exactly today's indices: **corpus1 is reproduced verbatim**; a test rescans a corpus1 scan
  and compares the rows (only `code_version` and newer columns may differ). Today's
  descriptions stay valid: they mean one stage, no dull stops, no drop tests.
- A slot's run is fully defined by the spec: `run_at(index)` and replay work as today. A
  stage-2 slot of a rule that wasn't promoted, or a stage-1 slot skipped after promotion, is
  a gap with the reason ("stage 2 not entered", "skipped after promotion").
- The result depends only on the spec and the code revision. Resume stays per unit.
- The `scans` view gets slots, expected runs (without the judge), runs made, runs kept.

## Judging in memory, per unit and stage

`core.run_batch` returns a batch's metrics as numpy columns; nothing goes through the database
until browsing. A unit (a range of rules) runs **stage 1 of all its rules as one batch**,
judges all of them at once (vectorized: runs of a rule are contiguous; microseconds per rule,
against about 178 s to run a unit of 65 536 runs), then runs the promoted rules' stage 2 as one
batch. Batches stay large for the CPU's threads, and this is the batch shape a GPU scanner
wants.

Named tests are implemented once, in C++ (dull stops run inside the run loop; drop and
promotion tests over finished records), and also exported as SQL macros of the catalog, so a
query shows which runs a test passes, with the scan's parameters.

A per-rule table per unit records the outcome: rule, stage reached, runs made, runs dull,
verdict and the test that decided. A few bytes per rule; it says what happened to a rule even
when its runs were not stored.

**Side fix**: `run_unit` turns the batch's columns into one Python dict per run and back into
an Arrow table (`pa.Table.from_pylist`); building the table from the columns directly saves
that round trip (milestone 3).

## Thresholds independent of state count and size

- Entropy over log N (1: uniform over all states, for every N).
- Neighbour correlation against its expectation for independent cells with the same state
  frequencies, not against 0.
- Blank: a count of non-dominant cells, or a share with a tolerance scaled by 1/area, not a
  fixed 0.9999 (one stray cell in 10 000 depends on the area).
- Time: from-steps relative to the side, steps ≈ c · L (signals cross the torus in time ∝ L;
  backlog 000004: lifetimes depend on size).
- Activity is already a share of cells per step; its typical scale may still depend on N.

Each candidate checked across corpus1's state counts and at two sizes, on tagged runs, before
the drop tests' thresholds are fixed (milestone 3).

## Dull runs apart

- Kept runs: `units/u*.parquet` (read by `runs`, `runs_marked` and the UI as today).
- Dull runs: `dull/u*.parquet`, the same schema plus `dull_reason`; a view `runs_dull` (and
  `runs_all`, both together). Default views read about 7 times less on corpus1-5s (86 % dull
  there).
- `keep_dull: false` in the description: dull runs are only counted (in the per-rule table and
  the log).
- A tagged run that a scan drops stays reachable: under `runs_dull`, or as an unscanned
  trajectory when dull runs aren't stored. The scan reports how many tagged trajectories it
  dropped, and which, at its end (as `flags.py` printed it).

## Early stop

Within a run: stop at a cycle (blank or still: immediately; periodic: after the cycle is
confirmed), and fill the remaining bins from the cycle. Saves most of the cost of the 5 %
vanished runs and more in sparse state spaces. On the GPU each run is a block, so a block
may finish early.

## Bigger fields

Signs that a run is limited by the field (to be checked on tagged runs, worms first):

- late death relative to the field size (backlog 000004: fat_worms die at 64² and 128², live
  at 512²);
- structures that grow to the field's scale: the largest component or the correlation length
  reaching a fair share of L (needs backlog 000010);
- moving objects that meet their own traces across the torus (translation cycles, collisions);
- activity still trending at the end (not steady).

As a stage of the protocol: rerun at 2L, 4L, ... with the early stop, until the run lives
through the step budget or the budget is spent; the lifetime against L (lifetime ~ L^a) is a property of the
rule worth a column.

## More initial states

- **Pixel A on background B** for every ordered pair: N(N−1) recipes (2 for two states, 20 for
  five; today's four are a subset). The flip (s → N−1−s) maps pair (A, B) to the pair
  (N−1−A, N−1−B), which is in the set already, so the set is closed under the flip and needs
  no `~flip` variants: all pairs on canonical rules cover both twins. Deterministic: seed 1
  only (backlog 000005).
- **Symmetric islands** up to L×L: with D4 symmetry an L×L island has about L²/8 free cells,
  N^(L²/8) islands (L = 8, N = 5: 5^10, about 10^7): too many to enumerate. Random draws with a
  seed (the recipe takes one), constrained: symmetry group (mirror X, mirror XY, D4),
  density, which states (only those the rule doesn't turn into background at once).
- **Rule-informed choice**: states and small patterns that survive a few steps of the rule
  alone (a quick pre-run per candidate) as the alphabet for islands.

## Milestones

1. **Clean revisions**: `scan start` and `scan resume` refuse a dirty graph_computation tree or
   one whose revision differs from the built module's (`--allow-dirty` to try things out,
   recorded in the spec); the revision goes into `spec.json`; the `scans` view shows slots
   and runs.
2. **Exact early stop** in `ca::run`: stop at a confirmed cycle, fill the remaining time bins
   from it; golden records unchanged. (`ca_cuda` when a GPU scanner exists.)
3. **Dull runs apart**: normalized metrics and thresholds checked on tagged runs; named tests
   (C++ and SQL macros); dull stops; `drop_runs`, `dull/` files, `keep_dull`, the views; the
   report of dropped tagged trajectories; units written from columns. Rescan corpus1 with it
   (labels stay attached) and compare query times.
4. **Staged protocol** (revised 2026-12-27, below): a list of stages, stage 0 the rule
   analysis of vibe 000013, run stages entered by named tests over the rule's outcome so far;
   judging per unit and stage; the per-rule table; the verbatim test (a one-stage rescan
   equals corpus1); a multi-stage experiment on one corpus: time saved, tagged runs and
   recipe-dependent rules lost. (4a–4c done 2026-12-28; the experiment became a narrow sieve, see "4c result".)
5. **Initial states**: pixel A on B for all pairs; symmetric random islands; seed-independent
   recipes run once (stage 2 material). (Paused 2026-12-29: the choice of initial states depends on
   sampling against purposeful search, vibe 000014; replaced 2026-12-30 by track A of vibe
   000014: islands chosen per rule by exact pre-runs.)
6. **Bigger fields** as stage 2 material: the signs above checked on tagged runs (worms
   first).

## Open questions

- After promotion, do stage 1's remaining runs still run (a complete stage 1 for every
  promoted rule), or are they skipped?
- Which named tests: dull stops `blank`, `uniform-noise`; drop tests `vanished`, `chaotic`,
  `frozen`; promotion `active-tail`, ... (from experiment 2 and the tag-metrics of vibe 000006).
- Thresholds per state count are not needed while thresholds are normalized (above); a scan
  mixing state counts (like example-rules) is where it would show.

## Milestone 1 in detail: clean revisions (2026-12-25)

- **The check** (`ca_gold_pan/revision.py`), at `scan start` and `scan resume` (not
  `--dry-run`): the built module's version (`core.code_version()`, `git describe --always
  --dirty --abbrev=12` at build time) must not be `-dirty` or `unknown`; graph_computation's
  tree must have no changes (`git status --porcelain`: modified, staged or untracked files not
  ignored); the tree's `git describe` must equal the module's version (else: rebuild).
  Python runs from the tree, so a clean tree equal to the build means the code that runs is
  the commit.
- **Resume** must also run the version the scan started with (today: a warning); a scan is
  its spec plus one revision.
- **`--allow-dirty`** on both commands skips the refusals; the session is logged as unclean.
- **Recorded** in the scan's `log.jsonl` (start and resume events): `code_version` (as
  today), `tree` (the tree's describe), `clean` (true or false), and at the start
  `expected_runs` (from the spec: slots minus gaps, exact or estimated). `spec.json` stays the
  spec alone (its hash identifies the scan).
- **`scans` view**: `expected_runs`, `clean` (false if any session was unclean; NULL for scans
  from before).
- **Tests**: the check against a temporary git repository (clean, modified, untracked,
  built dirty, built at another commit, no git); start and resume refused and allowed; the
  log fields; the view. Other tests run scans with the check replaced by a clean result.

### Milestone 1 as implemented (2026-12-25)

As planned. Details:

- `start` checks before writing the scan's directory, so a refused start leaves nothing
  behind; `execute` checks again (start and resume) and logs `code_version`, `tree`,
  `clean`, and at the start `expected_runs`, `expected_exact`.
- A resume with `--allow-dirty` at another version warns and logs the session unclean.
- The `scans` view: `expected_runs`, `expected_exact`, `clean`. For scans from before, `clean`
  is false if a logged version ends in `-dirty` (example-rules), else NULL (corpus1).
- Any commit after the build makes the tree differ from the module (a commit touching only
  `vibes/` too): rebuild before scanning (`cmake --build`: version.cpp and a relink).
- Tests: `test_revision.py` (the check against a temporary repository; refusals, the log, the
  view); `conftest.py` reports a clean revision to every other test. 157 tests.

## Milestone 2: replay instead of fast-forward (2026-12-26)

Measured before implementing (one thread, 64², 1000 steps, 5 states, all metrics: 32 ms per
run): the CA step with cycle detection 10.2 ms, `damage` (a twin run of its own) 9.5 ms,
`periods` 3.8, `shift_matching` 3.2, `state_entropy` 2.8, the other six metrics 2.0. Share of
corpus1's steps after a cycle started: 63 % (2n), 55 % (2s), 30 % (3n), 27 % (3s), 13 % (4n),
12 % (4s), 7 % (5n, 5s); periods are short (mean 2–4, at most 64).

Two ways: **replay** (stop stepping, feed metrics the stored frames of the cycle: exact by
construction, saves only the stepping) or **fast-forward in every metric** (sum the counters
of the remaining cycles: saves up to the shares above, but eleven exact implementations).
Decided (user): replay for now; per-metric fast-forward only if 2- and 3-state scans become
the bottleneck. Bigger levers noted: metrics per stage (stage 1 without `damage`, `periods`,
`shift_matching`: about half the cost; milestone 4) and the dull stop (milestone 3).

### As implemented

- `ca::CycleReplay` (`ca/include/ca/cycle_replay.hpp`): compares each new frame with a probe
  frame byte by byte (no hashes) for up to 64 steps, then moves the probe; keeps the frames
  since the probe, so a match gives the whole cycle; the period found is the smallest when the
  probe is in the cycle. At most 64 frames and 64 MiB per run (huge fields: shorter periods,
  above 64 Mi cells none).
- `ca::run` replays after a cycle is found: metrics and observers get the same frames, the
  CA isn't stepped. `damage` replays its twin the same way. `RunSpec::replay_cycles` (and
  `RunInfo::replay_cycles` for the twin), on by default, turns it off for comparisons.
- Tests: the class on synthetic frame sequences (a cycle, a probe moved on, off, memory
  limits); 96 random runs (2–5 states, both neighbourhoods, 300 steps) with records and final
  frames equal with and without replay, about half of them cycling; observers see the same
  frames. Golden records unchanged; `ca_cuda` tests (GPU against `ca::run`) pass.
- Measured on the first 4096 slots of a scan, all threads: corpus1-2n 3.8 s → 2.9 s (−24 %),
  corpus1-5s 9.4 s → 9.0 s (−4.5 %): more than the stepping alone, since `damage`'s twin stops
  too.

## Milestone 3 in detail: dull runs apart (2026-12-26)

Split in three (user, 2026-12-26):

- **3a. Analysis**: the tests of experiment 2 in normalized form, checked on all corpus1
  scans, on tagged runs and on example-rules' pairs of 64² and 128² runs (data repo,
  `experiments/2026-12-26_normalized-dull-tests/`).
- **3b. Tests after the run, dull runs apart**: named tests in C++ evaluated on each finished
  record, giving `dull_reason`; `drop_runs`, `keep_dull`, `dull/` units, the views
  `runs_dull` and `runs_all`; units written straight from the columns; the tagged
  trajectories a scan drops, reported at its end; rescan corpus1, compare query times.
- **3c. Dull stops**: a probe in the run loop, every 10 or 100 steps if that is cheaper,
  that stops a run failing a named test from a given step; time saved on corpus1-5s.

Decisions (user, 2026-12-26): a dull-stopped run is stored with its spec, `dull_reason` and
`dull_step`, metric columns null (partial bins would mislead); runs dropped after a full run
keep their whole record in `dull/`. No SQL macros of the tests: `dull_reason` says why, and a
second implementation would drift.

### 3a result

The new tests (details and numbers in the experiment's README):

- **vanished**: as before with cell counts instead of shares: uniform = 0 cells off the
  dominant state; blank = at most 4. The 20 steps stay steps (a collapse is local). Equal to
  the old test on 64².
- **chaotic**: no cycle, and over the last third of the bins: activity / (1 − Σp²) > 0.55
  (mean); |neighbour correlation| < 0.2 and MI / H < 0.1 in every bin; standard deviation
  of activity over the bins < 0.03 · activity · √(4096 / area).
- Effect: no tagged run changes verdict; vanished unchanged on 64²; chaotic drops about 4 %
  of the runs fewer at N ≥ 3 (low-entropy chaos with MI/H just above 0.1; 0.12 would hide
  the tagged 8230); verdicts change with size as often as before (10 of 1947 pairs for
  chaotic), 17–19 with a steadiness threshold not scaled by area.
- Σp² is not in the records; the experiment estimated it from the final dominant share.
  3b needs it per bin: a series column `state_sumsq` (Σp² of the bin's pooled histogram)
  from the `state_entropy` metric, so the test is a function of the record alone.

### 3b as implemented (2026-12-26)

User approved the 3a thresholds and a `state_sumsq` column.

- **`state_sumsq`** (id 61, series, pooled, metric `state_entropy`): Σᵢ pᵢ² of each bin's
  histogram. Golden records: only this column added.
- **`ca::dull`** (`ca/include/ca/dull.hpp`): `test_names()`, `required_metrics(name)`,
  `is_dull(name, record, info)`; `vanished` and `chaotic` as in 3a, with the exact
  `state_sumsq` (means over the tail) instead of the estimate. Definitions in
  `ca_gold_pan/doc/metrics.md`, "Dull tests".
- **`run_batch`**: `BatchSpec::drop_tests`, evaluated per run on its record; the column
  `dull_test` (first test that matched, or -1) comes last. Refused before running: unknown
  tests, unmeasured metrics. Bindings: `run_batch(drop_tests=...)`, `dull_test_names()`,
  `dull_test_metrics(name)`, `dull_test(name, row, width, height)` (for checks from Python).
- **Description**: optional top-level `drop_runs` (test names, in order) and `keep_dull`
  (default true; needs `drop_runs`). `spec.json` has them only if `drop_runs` is given, so
  every existing spec keeps its hash (corpus1 checked).
- **Units from columns**: `run.run_batches` yields the batches' numpy columns; `scan.unit_table`
  builds the Arrow table from them (non-finite floats null, as before). Equal to the old
  table; 0.59 s → 0.03 s per 4096 corpus1-5s runs (about 7 % of the run time).
- **dull/**: `dull/u<unit>.parquet`, the unit's dropped rows plus `dull_reason`, written
  before the unit's file (which marks the unit done). Views `runs_dull`, `runs_all`; the
  `scans` view gets `runs_dull`. Unit log events: `dull`, `dull_tests` (per test),
  `dropped_tagged` ([run index, test] of runs of trajectories with current marks); printed at
  the end of each session and by `scan info`.
- Not done: dropped tagged runs show in `runs_marked` as unscanned trajectories (reading
  `dull/` there would cost what the split saves).
- Check: the first 8192 slots of corpus1-5s with `drop_runs: [vanished, chaotic]`: vanished
  5.6 %, chaotic 76.3 %, every verdict equal to the experiment's (estimated Σp²).

### 3b result: corpus1 rescanned at 3f42ef1 (2026-12-26)

- **Kept**: 1.09 M of 2.85 M runs (38 %); corpus1-5s 47 693 of 270 000 (18 %). `units/` of
  the eight scans 3.0 GB → 1.1 GB; corpus1-5s 358 MB → 81 MB.
- **Scan time**: 3–9 % shorter per scan (the units written from columns); 5s 673 s → 646 s.
- **Tagged runs dropped**: 42, all in corpus1-5s (the only tagged corpus1 scan); the user
  confirmed every one is dull.
- **Verdicts on all runs** against 3a's estimated Σp²: equal except 800 runs (0.03 %) that
  the exact test adds to chaotic at N ≥ 3 (270, 166, 125, 139, 69, 31 for 3n … 5s), none
  removed: spreading the non-dominant states evenly maximizes 1 − Σp², so the estimate
  understated the normalized activity.
- **Query times** (best of 3, in-process, warm; built-in presets through `catalog.query`, so
  count plus first page):

  | query | 5s before | 5s after | all 8 before | all 8 after |
  |---|---|---|---|---|
  | all | 0.38 s | 0.17 s | 0.79 s | 0.47–0.50 s |
  | unmarked | 0.39 s | 0.16 s | 1.19 s | 0.55 s |
  | review | 0.95 s | 0.28 s | 5.5–6.0 s | 2.1–2.8 s |
  | tagged | 0.38 s | 0.15 s | 1.12 s | 0.48 s |
  | not-frozen-not-noise | 0.24 s | 0.15 s | 0.67 s | 0.34 s |
  | most-active | 0.40 s | 0.18 s | 0.92 s | 0.53 s |
  | rules | 0.15 s | 0.09 s | 0.41 s | 0.19 s |

  `runs_all` (via a `runs_marked` over it) is as fast as the old `runs` within noise; plain
  `count(*)` is 10–30 ms either way. Gains are 2–3× on 5s, about 2× on all eight: the
  remaining cost is the joins of `runs_marked`, not reading runs.

## Milestone 3c in detail: dull stops (2026-12-26)

### Where the time goes (corpus1-5s, 1024 runs per verdict, 32 threads)

| verdict | share of runs | all metrics | no metrics | without `damage` |
|---|---|---|---|---|
| vanished | 5.4 % | 43 ms | 1 ms | 26 ms |
| chaotic | 77 % | 72 ms | 19 ms | 56 ms |
| kept | 18 % | 85 ms | 24 ms | 67 ms |

(ms per run per thread; ±5 % noise.) Chaotic runs are **76 %** of the scan's time, vanished
runs 3 %, kept runs 21 %. Stepping is a quarter of a chaotic run and almost nothing in a
vanished one (replayed cycle): the metrics cost the rest. `damage` (a twin run) is the
largest, then `periods`, `shift_matching`, `state_entropy`.

So a stop pays where it ends the metrics too (before the lookahead): the chaotic stop is what matters on 5s (stopping
at step 300 saves about 0.7 × 76 % ≈ 50 % of the scan); the vanished stop is worth 3 % on 5s
and about 20 % on corpus1-2n/2s (26 % of runs vanish there).

### Lookahead (3c-1, first; user, 2026-12-26)

Judge first, measure the rest only for runs that stay: pass 1 steps the run with the metrics
the drop tests read (`global_cycle`, `activity`, `state_entropy`, `spatial_corr`,
`temporal_mi` for vanished + chaotic); a run a test calls dull ends there; a kept run is
stepped again from its initial state with the other metrics, and its record merges both
passes in the usual column order. Exact: a kept run's record is the one a single pass gives.

Measured (ms per run per thread; judging pass = the five metrics):

| scan | verdict | all metrics | stepping only | judging pass |
|---|---|---|---|---|
| 5s | vanished | 39.6 | 0.9 | 10.3 |
| 5s | chaotic | 63.4 | 15.8 | 27.9 |
| 5s | kept | 78.0 | 22.5 | 35.7 |
| 2s | vanished | 27.6 | 1.1 | 10.7 |
| 2s | chaotic | 69.7 | 18.6 | 32.9 |
| 2s | kept | 46.6 | 8.9 | 20.0 |

A kept run pays one extra stepping (+29 % on 5s, +19 % on 2s); a dull run saves the metrics
no test reads. Break-even at about 40 % dull runs (5s) or 25 % (2s); estimated scan time
against today's: 2n/2s 82–86 %, 3n/3s 84–85 %, 4n/4s 70–71 %, 5n/5s 60–61 % (3 and 4 states
from the 5s costs, rough); with a chaotic stop at step 300 on top, 5s about 38 %.

- **Description key `lookahead`** (boolean, default true; needs `drop_runs`). Without effect
  when the tests read every measured metric (nothing to save). `false` for scans with few
  dull runs or tests that need expensive metrics (e.g. a damage-based test). In `spec.json`
  only when false, so today's specs keep their hashes.
- **The same files either way** (user, 2026-12-26: fine to drop dull metrics): in `dull/`,
  the columns of metrics no drop test reads are null, with or without lookahead. The tactic
  changes only the time. A full record of a dropped run: `show` / `run` from its spec.
- **`run_batch`**: `BatchSpec::lookahead`; in a dull run's row the columns of the other
  metrics are unspecified (the scan nulls them). If every run of a batch is dull, one run is
  measured fully, only for the columns' shapes.
- **Checks**: lookahead on and off give identical unit and dull files; golden records
  unchanged; time on the first slots of corpus1-5s and corpus1-2s against the estimate.

### 3c-1 as implemented (2026-12-26)

- `BatchSpec::lookahead` (C++ default false; `run_batch(lookahead=...)`): pass 1 with the
  metrics the drop tests read, pass 2 with the rest for kept runs, finished in the order of
  `metrics`; rows wait until a complete record gives the columns' shapes; if every run of a
  batch is dull, run 0 is measured fully for them. Without effect when the tests read every
  metric.
- Description `lookahead` (default true, needs `drop_runs`; in `spec.json` only when false).
  `scan.unit_table` nulls the unread metrics' columns of dull rows in either mode
  (`scan.judged_metrics`), so the files don't depend on the tactic. `scan start --dry-run`'s
  timing batch uses the drop tests and lookahead.
- Checks: C++ test (kept rows equal, dull rows' judged columns equal, all-dull batch keeps
  its shapes); Python test: lookahead on and off give identical unit and dull files; on the
  first 16 384 slots of corpus1-5s and corpus1-2s, both tactics give identical files and the
  kept rows equal the committed rescan (except `code_version`).
- Time (those slots, 32 threads): **5s 37.8 s → 21.9 s (0.58**; estimate 0.61); **2s 13.4 s →
  10.2 s (0.76**; estimate 0.82, but these slots are 63 % dull against 48 % for the scan).

### Two stops (after the lookahead)

- **vanished: exact.** When `CycleReplay` finds the cycle, `cycle_start`, `cycle_period` and
  the final frame (`frame(steps)`) are known, so the full-run test's verdict is known: stop
  if it is dull. Same verdict as after the full run, by construction.
- **chaotic: a forecast.** The full test needs "no cycle in 1000 steps" and the last third of
  the bins; a stop at step t can only judge a window before t. A probe every `every` steps
  (10 by default) measures, on the frame pair (t−1, t): activity, Σp² of the frame, the
  neighbour correlation at distance 1, MI(t−1; t) / H; the test over the probes of the last
  `window` steps uses the full test's thresholds (activity / (1 − Σp²) > 0.55 on the mean,
  |corr| < 0.2 and MI/H < 0.1 on every probe, sd(activity) < 0.03 · activity · √(4096/area)),
  from step `from_step` on. Its own small accumulator, not the metrics' (they keep counters
  per bin and finalize at the end); cost about 4 cheap metrics × 1/`every`.

### Calibration of the chaotic stop (3c-2)

A forecast can stop runs the full test keeps. Before choosing `from_step` and `window`:

- The chaotic probe in `ca::dull` with a **dry mode**: nothing stops; a column lists the
  probe steps at which the test held. For any `from_step` F, the stop step is the first
  listed step ≥ F (also "k probes in a row" variants).
- Run it on samples of every corpus1 scan (e.g. one unit each) and on all tagged runs; for
  F in {100, 200, 300, 500} and a few windows: runs stopped that the full test keeps (and
  which of them are tagged), runs the full test drops that aren't stopped, time saved.
- Experiment in the data repo; the user picks F and window from it.

### 3c-2 in detail (2026-12-26)

The probe needs no new code for the calibration: `spatial_corr` and `temporal_mi` measure one
frame per bin (the bin's last), `activity` and `state_entropy` pool over the bin. The judging
metrics with **100 time bins** (10 steps each) give exactly what a probe every 10 steps
measures; the stop test at step t over a window of W steps is the chaotic test over the bins
of (t − W, t], plus "no cycle detected by t" (`cycle_start + cycle_period > t`, or none).

- Data (repo `experiments/2026-12-26_chaotic-stop/`): 16 384 random runs per corpus1 scan
  plus every tagged corpus1 run, with their verdicts from the rescan (`runs_all`).
- Variants: first probe F ∈ {100, 200, 300, 500}; window W ∈ {60, 100, 200, 300}; the
  steadiness test over sub-windows (bin means of about 60 steps, as in the full test) or
  over the 10-step bins; probes from F to the end, or at F only.
- Per variant: runs stopped that the full test keeps (all, and tagged), stopped vanished
  runs (still dull, other reason), full-test chaotic runs not stopped, time saved (judging
  pass ∝ steps).
- 3c-3 can then compute the probe with the same metric classes on fine bins (a second set,
  `finish` into a scratch record at each probe), so the stop equals what was calibrated.

### 3c-2 result (2026-12-26)

Details in the data repo, `experiments/2026-12-26_chaotic-stop/README.md`.

- With the full test's thresholds a stop is a bad forecast: 1–11 % of kept runs stopped,
  3–6 of them tagged (crystallization, slow drain, drain); they look like noise at step 300
  and gain memory (MI/H > 0.1) or correlation later.
- With margins (|corr| < 0.15, MI/H < 0.05; activity ratio 0.55 as before) 0.05–0.1 % of
  kept runs are stopped, none tagged, and about two thirds of the chaotic runs.
- A probe at the protocol's bin boundaries (reading the judging metrics' completed bins
  mid-run; no probe code, no cost), at the end of bin 4 (step 312) over bins 2–4, checked on
  all 2.85 M runs: 1081 kept stopped (0.10 %), 0 tagged, 35 % of chaotic runs missed; time
  against the lookahead alone 0.93 / 0.91 (2n / 2s), 0.90 / 0.91 (3), 0.81 / 0.83 (4),
  0.72 / 0.75 (5). A probe every 10 steps is about as good once its own cost (~6 %) is
  counted.

### 3c-3 in detail (user, 2026-12-26: parameters, stops on/off, review afterwards)

- **Test parameters**: `drop_runs` items are a name or `{name: {param: value}}`; defaults are
  today's constants (`vanished`: steps 20, dominant 0.99, period 2, cells 4; `chaotic`:
  activity 0.55, corr 0.2, memory 0.1, steady 0.03). In `spec.json` in the same form, so
  plain names keep their hashes. `ca::dull::Test {name, params}`, `parameters(name)`.
- **Stops**: `dull_stops` items in the same form, off unless given; each forecasts a drop test
  that must be in `drop_runs`.
  - `vanished`: exact, no parameters. When the frame replay finds the cycle, the global
    cycle metric already has its final `cycle_start` and `cycle_period` (it finds a cycle at
    start + period), and the final frame is the replay's; the drop test's own function
    decides. Only when the replay finds the cycle (not with `replay_cycles` off).
  - `chaotic`: at the end of bin `at_bin` (4), over bins at_bin − bins + 1 .. at_bin
    (`bins` 3), the chaotic test with the stop's thresholds (activity 0.55, corr 0.15,
    memory 0.05, steady 0.03) on the judging metrics finished mid-run (completed bins are
    final), and no cycle by then. Refused if looser than the drop test's thresholds.
  - `ca::RunStop` (ca/run.hpp): `after_step` and `at_cycle` hooks of `ca::run`;
    `ca::dull::Stopper` implements them.
- **Batch**: `drop_tests` and `dull_stops` as `ca::dull::Test`; column `dull_step` (-1: not
  stopped) after `dull_test` when there are stops; a stopped run's row has no metric values.
- **Scan**: `dull/` rows get `dull_step` (null if judged after the whole run, and in older
  files); a stopped run's metric columns are null. Unit events count stopped runs per test
  (`dull_stopped`). Registry id 63.
- **Checks**: on a batch, the chaotic stop ends exactly the runs whose full 16-bin record
  passes the stop's window test at `at_bin` with no cycle by then; vanished-stopped runs are
  vanished by the full test; lookahead on and off give identical files with stops; time on
  the first slots of corpus1-5s and 2s.

### 3c-3 as implemented (2026-12-26)

- `ca::dull`: `Test {name, params}`, `parameters()`, `validate()`; `is_dull(Test, ...)`;
  `chaotic_over_bins()`; stops `stop_names()`, `stop_parameters()`, `validate_stops()`
  (known, test among the drop tests, metrics measured, `at_bin` a bin, 2 ≤ bins ≤ at_bin + 1,
  thresholds no looser than the drop test's) and `Stopper`. `ca::RunStop` with `after_step`
  and `at_cycle`, called by `ca::run` (at_cycle only when the replay finds a cycle: within
  about 64 steps of its start, so a pixel that dies at step 1 stops at about step 65).
- Batch: `drop_tests`, `dull_stops` as `ca::dull::Test`; column `dull_step`; a stopped run's
  row is partial (dull_test, dull_step). Bindings take names or (name, {parameter: value});
  `dull_test_params`, `check_dull_test`, `dull_stop_names`, `dull_stop_params`,
  `check_dull_stops`, `dull_test(..., params)`.
- Description: `drop_runs` and `dull_stops` items as name or `{name: {param: value}}`
  (`dull_stops` needs `drop_runs`); `spec.json` the same way, only what is given. `dull/`
  gets `dull_step` (null for runs judged after the whole run); a stopped run's metric columns
  are null; unit events `dull_stopped` per stop; registry id 63; `scan info` prints them.
- Checks: C++ (parameters, validation, the vanished stop in `ca::run`, and on a batch: the
  chaotic stop ends exactly the runs whose full record passes the window test, vanished
  stops only full-test vanished runs, both with and without lookahead); Python (description
  errors, spec round trip, a scan with both stops: null metrics, dull_step, identical files
  with and without lookahead, the view). On the first 16 384 slots:

  | scan | lookahead | + stops | vanished stopped | chaotic stopped | of them kept by the full test |
  |---|---|---|---|---|---|
  | corpus1-5s | 22.2 s | 17.9 s (0.80) | 897 | 8 362 (at step 313) | 2 |
  | corpus1-2s | 10.3 s | 8.6 s (0.83) | 3 294 | 1 063 | 0 |

  Every vanished-stopped run is vanished by the full test; the chaotic-stopped runs are
  exactly those `stop16.py` predicts from the 16-bin records; kept rows are identical to the
  scan without stops. Against 3c-2's estimate: 5s 0.80 against 0.75 (the vanished stop
  saves little there, and the judging pass isn't quite proportional to steps), 2s 0.83
  against 0.91 (the vanished stop, not in the estimate, matters there).
- corpus1's descriptions are unchanged: stops after the threshold review.

### Stops (3c-3)

- **`ca::run`**: `RunSpec::dull_stops` (test, from_step, every, window); the result says
  whether and where a run stopped and why. Metrics are abandoned at the stop.
- **Batch**: `BatchSpec::dull_stops`; columns `dull_stop` (index of the stop test or −1) and
  `dull_step`; for a stopped run every metric column is null (floats NaN → null; integer
  columns by a validity mask).
- **Description**: `dull_stops: [{test: chaotic, from_step: 300}, {test: vanished}]` (as
  sketched in "The protocol in the description"); in `spec.json` only when given (hashes
  of today's specs unchanged). Stopped runs go to `dull/` with `dull_reason` = the test's
  name and `dull_step` (new column, id 63; null for runs judged after the full run); with
  `keep_dull: false` only counted. The log's per-test counts and `dropped_tagged` include
  them.
- **Checks**: without `dull_stops` records unchanged (golden); with the vanished stop, the
  same runs land in `dull/` as with `drop_runs: [vanished]`; time saved on corpus1-5s.

### Not in 3c (idea)

Vanished runs still cost 43 ms against 1 ms of stepping because every metric sees each
replayed frame. Metrics that know the cycle could add one period's counters × repetitions
(exact, for every cycling run, kept ones too). Ten metrics to change, `damage` with its twin:
a backlog item rather than part of 3c.

### Threshold review (2026-12-26)

Data repo, `experiments/2026-12-26_threshold-review` (the tests as SQL over features of all
2.85 M corpus1 runs; equal to the rescan's verdicts at the defaults). Kept runs looking dull:
34 000 nearly blank in a cycle (remnants of 9–64 cells, periods up to 64), and 294 000
noise-like with memory 0.1–0.2. The most aggressive candidates:

| test | parameters | kept runs dropped | tagged |
|---|---|---|---|
| vanished | period 64, cells 64 | 56 727 (5.2 %) | 34 |
| chaotic | memory 0.3 | 286 972 (26.4 %) | 3 (8230, 38687, 136886: noise) |

The user looked at the tagged ones and accepted them (they stay viewable and taggable: a
dropped tagged run appears in `runs_marked` as an unscanned trajectory, checked on the 42
tagged dull runs of today's rescan). Presets `review-vanished-loose`, `review-chaotic-loose`
(`queries/`) list the runs each drops.

Chaotic stop against the new verdicts (`recalibrate.py`): at its defaults 842 kept runs
stopped (0.11 %), 46 % of chaotic runs missed, time over lookahead alone 0.93 (2n) … 0.67
(5s); with memory 0.1, 2040 stopped (0.27 %; tagged 9092, 24165, 153059, accepted), 21 %
missed, 0.90 … 0.49. Corpus1 descriptions now:

```yaml
drop_runs: [{vanished: {period: 64, cells: 64}}, {chaotic: {memory: 0.3}}]
dull_stops: [vanished, {chaotic: {memory: 0.1}}]
```

Expected kept shares: 2n/2s 48/44 %, 3n/3s 29/27 %, 4n/4s 11/10 %, 5n/5s 3.5/3.3 %. The code
defaults stay as they were; the parameters live in the descriptions. Next: the rescan.

## Milestone 4 revised: any number of stages, stage 0 (2026-12-27)

Why: the rule pre-analysis of vibe 000013 is a stage of its own (its unit is the rule, it
makes no runs), and more run stages are likely (small fields, then bigger ones; more
recipes; more seeds). After the threshold review, 94–95 % of five-state rules have only
dull runs, 56 % only chaotic ones: the ceiling for skipping rules before running them.

**Stages.** The protocol is an ordered list of stages; the sketch in "The protocol in the
description" becomes its two-stage case.

- **Stage 0, analysis**: the features of vibe 000013 for each rule of the unit (microseconds
  per rule), no runs, no slots.
- **Run stages 1, 2, …**: each with its slots (recipes × sizes × seeds), steps, and, as open
  question, its own dull stops and drop tests or the scan's global ones.
- **Entry conditions**: a stage is entered when a named test with parameters (like the drop
  tests) passes over the rule's outcome so far: stage-0 features, and the counts and verdicts
  of earlier run stages. Skipping a rule means entering no further stage; promotion means
  entering one early. Stage 1 may itself have a condition (a skip by stage 0).
- **Adaptation** (later): a stage's parameters (background, size) may depend on stage-0
  features only. Those are a pure function of the rule, so a slot's run stays defined by the
  spec and the code revision, and `run_at(index)` and replay keep working. Selection may
  depend on earlier outcomes; parameters may not.

**Indices.** `index = r * S + s`, S the sum of the run stages' slots, in stage order; stage 0
has none. One run stage reproduces today's indices, so the verbatim test stands. A slot of a
stage not entered is a gap with the reason.

**The per-rule table** (`rules/u*.parquet` next to `units/` and `dull/`, a catalog view
`rules`): rule, stage-0 features, stages entered, runs and dull runs per stage, verdict and
the deciding test. It records what happened to every rule, also when none of its runs is
stored, and is where calibration (vibe 000013, milestone 2) reads from.

**Judging in memory**, per unit, as before: stage 0 over the unit's rules (vectorized), then
each run stage as one batch over the rules that entered it, judged before the next.

**Directed search** (later) is orthogonal. A scan consumes a rule source fixed by its spec
(a family range, codes, files); a search produces rules, and may use stage 0 as a filter or
objective. To keep indices and replay, a scan's rules must be fixed when it starts: a
search's output enters a scan frozen as a list (or as a deterministic, seeded rule source).
The stage machinery does not depend on how the rules were chosen.

**Order of work** (detailed before it starts):

1. The stage list in the description; today's descriptions mean one run stage (verbatim
   test).
2. The per-rule table and its view.
3. Stage 0 with the features of vibe 000013, milestone 1.
4. Entry conditions as named tests; a multi-stage experiment on one corpus.

**Open questions** (in addition to those above): per-stage or global dull stops and drop
tests; whether a stage may make runs at several sizes in sequence until a sign appears
("Bigger fields"), or each size is a stage.

## Milestone 4 in detail: run stages and entry conditions (2026-12-28, approved)

Of the order of work above, items 2 (the per-rule table) and 3 (stage 0) were done in vibe
000013, milestone 3: `rules/u*.parquet`, the view `rules`, the description keys `analysis`
and `skip_rules`. A stage-0 skip is already an entry condition of stage 1. What remains is
more than one **run stage** (a set of runs per rule: recipes × sizes × seeds, made together
as one batch per unit), and **entry conditions** for the stages after the first.

### 4a. Stages in the description and the index layout

- **Description**: the top-level `inits`, `sizes`, `seeds` stay as they are and are run
  stage 1. A new optional key `stages` lists the later run stages, in order:

  ```yaml
  inits: [fill-uniform, fill-sparse, pixel-1, patch-5, disk-16]   # run stage 1
  sizes: [64]
  seeds: 1
  stages:
    - when: [{kept: {runs: 1}}]        # entry condition: named tests, any one enters
      inits: [fill-uniform, fill-sparse]
      sizes: [256]
      seeds: 2
      steps: 4000                      # optional; default: the protocol's steps
  ```

  (`when` as sketched here was revised in 4b: entry tests look at the earlier runs.)

  Without `stages` the spec JSON and its hash are unchanged (as for `analysis`), so every
  existing scan stays valid (the verbatim test).
- **What stays global**: `protocol.time_bins` and `metrics` (they fix the record's columns),
  the drop tests and the dull stops (their thresholds are normalized and do not depend on
  the field size; the open question "per-stage or global" is answered "global" for now).
  `steps` may differ per stage, since bigger fields need more steps.
- **Indices**: `index = r * S + s`, S the sum of the stages' slots (recipes × sizes × seeds
  of each stage), stage 1's slots first, in today's order. One stage gives today's indices.
- **Units hold whole rules** when there are later stages: `unit_slots` is rounded down to a
  multiple of S, so that a rule's stage 2 is judged in the same unit as its stage 1, and
  units stay independent (resume per unit as today). Scans without `stages` keep 65 536.
- **`run_at(index)`** gives the run of any slot, of any stage: the run is defined by the spec
  alone, whether the rule entered the stage or not, so replay works for both. Whether it was
  made is in the per-rule table (below).
- **Index space**: `run_index` is a signed 64-bit integer (`i64`, DuckDB `BIGINT`), a run's
  position in the scan, not an encoding of family index, recipe or seed (seeds are values in
  the spec, labels attach to trajectory keys). Even 10^6 rules × (20 pixel pairs + 3 island
  recipes × 1000 seeds) × 3 sizes ≈ 9·10^9 ≈ 2^33 leaves about 30 bits. A rarely entered
  stage reserves its slots for every rule; gaps take no storage.
- **Gap messages that say what to open** (side item, asked 2026-12-28): today a gap of a
  non-canonical table reads "rule slot 47 is sum9-enum/v1 index 47, a non-canonical table
  (its twin runs instead)", without the rule's code. The message names the rule's code, its
  twin's code and the twin's run index; a gap of a rule skipped by stage 0 or of a stage not
  entered names the trajectory key, which the UI opens with `#/view?key=…` (the run is
  defined by the spec even if it was not made).

### 4b. Entry conditions and judging per stage

- **Entry tests look at the earlier runs** (revised 2026-12-28, for narrow stages): a
  stage's `when` is a list of entries, any one of which enters the rule; an entry is a named
  **run test** with parameters and `runs: k`, passing when at least k runs of the rule's
  earlier stages pass the run test. Run tests are implemented once, in Python over the
  batch's columns (vectorized), and documented with their parameters in TEMPLATE.yaml:
  - `kept`: the run was not dropped by a drop test (the simplest entry: `{kept: {runs: 1}}`).
  - `moving_quiet`: something moves rigidly over a quiet background (the signature "gliders
    on a quiet background" of `metrics.md`): no global cycle (`cycle_period` 0), the most
    common state covers at least `background` (0.85) of the last frame
    (`dominant_state_frac_final`), and the best shifted match beats the unshifted one by at
    least `margin` (0.3: `shift_match_final − shift_match_zero_final`). Only kept runs.
    Caveat: it reads the last frame only and misses gliders among debris (57003 scores 0.38
    against 0.41 unshifted).
  - `late_settle`: the field first repeats after step `from_step` (500): `cycle_start` ≥
    500, a long transient. Dropped runs count too (the vanished test needs the cycle, so the
    column is there).
  - Counts on corpus1 (rules with at least one passing run): `moving_quiet` 3 / 8 / 12 / 7 /
    7 / 1 / 2 / 3 rules in 2n / 2s / 3n / 3s / 4n / 4s / 5n / 5s, `late_settle` 410 / 1295
    / 874 / 738 / 279 / 204 / 65 / 71 (of 9 882 / 29 646 / 36 000 / 36 000 / 33 000 /
    33 000 / 30 000 / 30 000 rules). The thresholds are checked again on corpus1 before the
    experiment.
  - Later, when wanted: tests over stage-0 features.
- A run test needs the columns it reads in the stage's records: with `lookahead`, dropped
  runs carry only the drop tests' metrics, so a test over a column they lack sees only kept
  runs (stated per test).
- **`run_unit`**: stage 1 of the unit's rules as one batch (as today), the counts per rule,
  the entry tests, then stage 2 of the rules that entered it as one batch, and so on. Each
  run goes to `units/` or `dull/` as today.
- **No early promotion**: a rule's stage is always run whole; a stage begins after the
  previous one is judged. This answers the open question "do stage 1's remaining runs still
  run": yes, there are no remaining runs.
- **Per-rule table**: today's totals stay (runs, runs_kept, runs_dull, …, over all stages);
  new columns `stage_reached` (the last run stage the rule entered: 0 if stage 0 skipped it,
  1 for no later stage entered) and per stage `runs_<k>`, `kept_<k>` for k ≥ 1 (runs made in
  stage k, of them kept). Only with `stages`.
- **Log**: per unit, the rules entering each stage.

### 4c. A multi-stage experiment on one corpus

There are no new recipes yet (milestone 5) and no "bigger field" signs (milestone 6), so the
experiment uses what exists: bigger fields and more seeds.

A bright, narrow experiment (user, 2026-12-28): aim at non-trivial dynamics, with an
aggressive entry test passing for a narrow set.

- Rules: all of corpus1-5s (30 000). Stage 1 as corpus1-5s (5 recipes and flips, 64 × 64,
  seed 1, 1000 steps, the same drop tests and dull stops); stage 2 entered by
  `moving_quiet {runs: 1}` or `late_settle {runs: 1}`: fill-uniform and fill-sparse at
  256 × 256, seeds 1–2, 4000 steps. The rationale for a bigger field: worms die at 64² and
  live at 512²; fir dies to one 2×2 square at 64² and grows at 500².
- Cost: about 70 rules expected to enter; a stage-2 run costs about 64 corpus1 runs (16 × the
  area, 4 × the steps), so stage 2 adds about 18 000 run equivalents to stage 1's 270 000.
- Measured: rules entering stage 2, and what they do at 256² that they did not at 64² (kept
  at 256², longer transients, cycle start against the side); a preset listing them to look
  at. Tagged runs are not used as evidence.
- If this finds no non-trivial dynamics, other metrics and initial states are a separate
  topic.
- Descriptions (2026-12-28): `ca_gold_pan/scans/examples/stages-5s.yaml` (the two-stage scan;
  dry run: 15 slots per rule, stage 1 about 4 min on 32 threads) and
  `stages-5s-all.yaml`, the comparison: the stage-2 runs for each of the first 3000 rules,
  with no entry test (18 000 runs, about 10 min), to see what the entry test lets through and
  what it misses among these rules.

### 4a as implemented (2026-12-28)

- **Description**: key `stages`, a list of mappings with `when` (required), `inits`
  (required), `sizes`, `seeds` (default: the top-level ones) and `steps` (default: the
  protocol's). In `TEMPLATE.yaml` it is shown commented out (a test uncomments and parses
  it). Errors: unknown run test or parameter, `runs` not a whole number ≥ 1, a run test whose
  metrics the protocol does not measure, dull stops invalid with the stage's steps.
- **Run tests** (`ca_gold_pan/python/ca_gold_pan/run_tests.py`): `kept`, `moving_quiet`
  (`background` 0.85, `margin` 0.3), `late_settle` (`from_step` 500), each with its doc,
  defaults, the metrics it reads and a vectorized predicate over a batch's columns (used in
  4b). `late_settle` takes a run ended by the vanished stop at its `dull_step` (its
  `cycle_start` is not stored; the step is an upper bound of the cycle's start).
- **Spec**: `ScanSpec.stages` (`Stage`: when, recipes, sizes, seeds, steps), in `spec.json`
  only when given (one-stage specs keep their hashes). `stage_slots`, `stage_offsets`,
  `per_rule` (their sum), `locate(index)` → rule slot, stage, recipe, size, seed;
  `stage_layout(k)`, `stage_steps(k)`; `runs(start, stop, stage=None)` lists the runs of every
  stage or of one. `resolve` rounds `unit_slots` down to a multiple of the slots per rule
  (corpus1-5s with the planned stage 2: 15 slots per rule, units of 65 535).
  `expected_runs` with stages: every rule entering every stage (an upper bound); the
  dry run's time estimate is of stage 1 only.
- **Not run yet**: `scan start` refuses a description with `stages` before writing anything
  (milestone 4b, done).
- **Gap messages**: corpus1-2s:1295 now reads "rule slot 47 is sum9-enum/v1 index 47
  (2s:-0-1000000), a non-canonical table; its twin 2s:1111110-1- runs instead, at index
  1367981 (rule slot 50665)" ("(not in this scan)" when the twin's family index is outside
  the block); a rule skipped by stage 0: "…skipped by the stage-0 test chaotic; its run, not
  made: trajectory <key>", which the UI opens as `#/view?key=<key>`.
- Tests: `test_stages_index_layout` (three flip modes: stage 1 equals the scan without
  stages, moved to the new bases; every index's place, run or gap; JSON round trip),
  `test_stages_not_run_yet`, `test_template_stages_parse`, `test_stages_description_errors`,
  `test_stage_run_test_needs_its_metrics`, `test_gap_messages_say_what_to_open`.

### 4b as implemented (2026-12-28)

- **`scan.run_stages`** (called by `run_unit`): stage 1 over the unit's rules not skipped by
  stage 0; before each later stage, the entry over all runs made so far (kept and dropped,
  the columns as written: dropped runs have the drop tests' metrics, stopped runs none);
  candidates are the rules that entered the previous stage. Each stage runs as batches with
  its own steps (`steps` column per run). Rows of all stages are written together, in index
  order, to `units/` and `dull/` as before. A scan without `stages` runs exactly as before.
- **`run_tests.entering`**: per entry, the run test's parameters (defaults, then those
  given) and `runs`; a rule enters when its count of passing runs reaches `runs` for any
  entry.
- **Per-rule table**, only with stages: `stage_reached` (0 skipped by stage 0, else the last
  run stage entered), `stage<k>_runs`, `stage<k>_kept` for every run stage k (names chosen so
  that the view `rules` does not sum them: units hold whole rules, nothing straddles). The
  totals (`runs`, `runs_kept`, …) count only runs of stages entered.
- **Log**: unit events get `rules_entered` {stage: rules}.
- **`scan rules`** on a staged scan reads `stage_reached` from the existing per-rule table
  (which stages ran is a fact of the scan, not recomputable from kept runs alone when dull
  runs are not stored).
- Tests: `test_staged_scan` (stage 1 equal to the scan without stages; stage-2 entry
  recomputed from the stage-1 rows; steps per stage; per-stage counts; `rules_entered`;
  `scan rules` rewrites the same table), `test_staged_scan_with_drop_tests` (`kept {runs: 7}`
  over kept runs only; rules ending in stages 1, 2 and 3), `test_run_tests_on_columns`
  (the run tests on hand-made columns, including a run ended by the vanished stop).

### 4c result (2026-12-28)

Data repository: experiment `2026-12-28_stages-5s` (README, queries, `results.txt`), preset
`queries/stages-5s-stage2.yaml`; scans `stages-5s` (3 min 45 s on 32 threads) and the
comparison `stages-5s-all` (the stage-2 runs for each of rules 0..2999 with no entry test;
18 000 runs, 11 min).

- **Entry**: 84 of 30 000 rules entered stage 2 (82 by `late_settle`, 3 by `moving_quiet`,
  one by both). The stage-1 runs passing `late_settle` are mostly from seeded recipes
  (disk-16, patch-5, pixel-1), while stage 2 runs only fill recipes.
- **At 256 × 256** a rule is put in a class by its six runs. Class 1: a kept run with no
  global cycle (period ≤ 64) after 4000 steps and at least 5 % of cells not periodic in place
  (periods 1..8). Class 2: otherwise a kept run with no global cycle. Class 3: every kept run
  cycles, one from step 1000 or later. Class 4: all cycle before step 1000. The 84 rules:
  20 / 33 / 13 / 18. Class 1 are the rules whose settling at 64 × 64 is a finite-size
  effect; class 2 is practically settled (activity < 1 %).
- **What the entry misses** (rules 0..2999): 64 are class 1 without an entry test, 2 of them
  entered. The 62 others are busier (median activity 0.36, 94 % of cells aperiodic, against
  0.12 and 35 % for the 20 entered) and were already kept without a cycle at 64 × 64, so
  `late_settle` cannot pass them: active at every size, nothing the bigger field adds. All 3
  class-3 rules of the sample entered. 2875 of the 3000 rules have all 256 × 256 runs
  dropped, nearly all as chaotic.
- Whether a class-1 rule shows non-trivial dynamics is for viewing; the metrics only say
  "active, not chaotic by the test, not periodic". Idea: a stage 2 with the recipe that
  passed the entry (e.g. pixel-1 at 256 × 256) would ask the question the entry asked.

### Not in milestone 4

Adaptation (stage parameters from stage-0 features), several sizes in sequence within a
stage, early promotion, per-stage drop tests and dull stops.
