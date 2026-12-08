# Storing scan results at scale

- Created: 2026-12-07
- Kind: brainstorm (open). Session 2 (2026-12-08): the user's preferences, a revised opinion
  ("Start small, keep everything"), and rule representation levels ("Rule representation
  levels"); the open questions are deliberately left open until we see how far the design
  stretches.
- Context: the CA rule search, `vibes/000001_interesting-ca-rules.md` (read its decisions,
  §6 "Iterations" and the Progress section first). This note revisits its decision 11 (scan
  results as JSON/CSV in a separate git repository, `ca_gold_pan_data`).

## Why this comes up

The original idea: throw away uninteresting results, keep the few interesting ones, store them
as JSON in a git repository. Two things break it:

1. **Coverage.** With random sampling (and later with evolutionary / quality-diversity search)
   we must know what we have already run, so as not to repeat it and to know what part of the
   space is explored. Throwing results away loses that.
2. **Iterations.** The filters and thresholds that decide "uninteresting" change between big
   iterations (§6 of vibe 000001). A run rejected today may be a false negative tomorrow; the
   audit of rejects and the near-misses need the rejected runs' records.
3. **Volume.** Records are larger and come faster than expected (numbers below).

## Facts to design against

- **Determinism.** A run is fully defined by its run id (rule code, initial condition, seed,
  size, steps) and the code version; re-running gives bit-identical frames and metrics (CPU and
  GPU alike). So any record can be **recomputed on demand**; storage is a cache plus an index of
  what was run, not the only copy of the truth. Recomputing requires the same code version, or a
  metric that didn't change (metric versioning, decision 14 of vibe 000001).
- **Record shape.** Today's record (11 metrics): 50 named columns, about 300 numbers: ~30
  scalars and ~20 short arrays (time series of 16 bins, per-lag / per-offset / per-state
  vectors). Columns change between iterations; missing means "not measured" (decision 10).
- **Measured sizes** (trial scan in `ca_gold_pan_data`, 2052 runs):
  | Form | Bytes per run |
  |---|---|
  | JSON lines | ~4200 |
  | Parquet, zstd, float64 | ~590 |
  | Parquet, zstd, float32 | ~420 |
  | Parquet, zstd, float32, scalars only (30 columns) | ~40 (optimistic: only 57 distinct rules) |
- **Rates.** CPU today: ~240 runs/s with all metrics (~10⁶ runs/hour). GPU spike: ~25 000 runs/s
  for a 64², 1000-step run before metrics (~10⁸ runs/hour); with metrics on the GPU, less, but
  the same order of magnitude is the target.
- **So:** storing full records for every GPU run is ~40–60 GB per hour of search. Storing all
  of them at full detail forever is not realistic; storing something about every run is.

## Ideas

### Coverage without storing every record

- **Enumerable sampling.** Make random sampling a deterministic, enumerable sequence: sample
  number i → rule via a keyed bijection of the rule space (e.g. a Feistel-style permutation of
  [0, N), N = number of rules, keyed by a scan seed). "What we ran" is then a set of index ranges
  per sampler key: a few numbers, not a table. Re-running sample i gives the same rule. This
  works for uniform sampling and exhaustive enumeration; for evolutionary search the log of
  generations (parents, mutation seeds) plays the same role.
- **Canonical rules.** Store rules in canonical form (flip symmetry, vibe 000001 §1), so the
  same rule isn't counted twice.

### Tiers

1. **Index of all runs**: run id (or rule index + suite id) + a handful of scalar descriptors
   used by filters and by the QD archive. Tens of bytes per run, kept for everything.
2. **Full records** for runs that pass the filters, near-misses, and a random audit sample of
   rejects (stratified by the rejecting filter, §6). Hundreds of bytes per run.
3. **Recompute on demand** for everything else, from the run id.
4. The **atlas / QD archive** (elites per cell, novelty archive) as its own small table.
5. **Labels and notes**: small, human-made, valuable; they arguably stay in git (reviewable,
   diffable), referring to runs by run id.

### Storage technology

- **JSON lines in git** (today): fine for the trial data and for labels; not for millions of
  runs.
- **Parquet files + DuckDB** (embedded, no server): columnar, compressed, schema evolution by
  column name (`union_by_name`), queried with SQL from Python or the CLI; files partitioned per
  scan (or per scan and chunk), immutable, easy to copy, archive or share. Fits a single-user
  laptop project with no operations cost. Writer: Arrow C++ (`parquet` library) from the scan
  tool, or the tool writes a fast intermediate format and a Python step converts.
- **ClickHouse**: columnar server, excellent compression and aggregation speed at billions of
  rows, concurrent ingestion, arrays and nullable columns are natural. Costs: running and
  maintaining a server; schema changes are explicit (`ALTER TABLE ADD COLUMN`); data lives in
  the server's storage rather than in files we move around. Worth it at TB scale, with several
  writers/readers, or for a long-running service; possibly later.
- **SQLite**: good for small, mutable data (labels, the archive), not for analytics over 10⁸
  rows.
- **HDF5 / Zarr**: array stores; good for frames or long time series, if we ever store those;
  less convenient for tabular records with changing columns.

**Starting opinion** (Claude's, to be discussed): Parquet + DuckDB for run data, tiers as above,
enumerable sampling for coverage, labels/notes/configs in git (`ca_gold_pan_data` keeps those
and the scan metadata, while the bulk data lives in a data directory outside git). Keep the
writer behind an interface in `ca_gold_pan`, so moving to ClickHouse later is a change of sink,
not of design.

## Questions for the session

1. What is stored for **every** run (tier 1), and is that set stable across iterations, or does
   it have to be versioned like metrics?
2. How are **coverage** and **"already ran"** defined for each search method (exhaustive,
   uniform sampling, evolutionary / QD)? Is the enumerable-sampling idea enough?
3. **Retention**: what triggers keeping a full record (filters, near-miss margin, audit sample
   rate)? What happens to stored records when the metric set changes: recompute, keep as is,
   or both under versioned names?
4. **Technology**: Parquet + DuckDB vs. ClickHouse vs. something else; who writes (the C++ scan
   tool directly via Arrow, or a converter); how data is partitioned (per scan, per day, per
   rule-space region).
5. **Float precision** in storage: float32 for metric values (they're computed in double from
   exact counters, so float32 only loses display precision), or keep float64.
6. Where the **bulk data** lives physically (local disk, external drive, object storage), backup,
   and what goes to GitHub (`ca_gold_pan_data` with configs, labels, notes, small samples).
7. How the **viewer** (`gc_visual` replay, later the HTML gallery) and the review loop query the
   store: by run id, by filters, by archive cell.
8. Does the scan tool's output format (`runs.jsonl`) stay as a debugging / small-scan format?

## Session 2 (2026-12-08)

### The user's preferences

- Preferences will shift over time. We start with a **modest data volume**, and until we know
  what the metrics mean and what can safely be discarded, we **keep all data**.
- **Sorting and filtering by metrics** is wanted; details only after the first real results.
- **Human marks**: one or a few columns of numbers in [0, 1], each saying how interesting a
  case is in some aspect.
- Before answering the questions above, explore how far the architecture lets the **problem
  setting** grow (rule classes, state counts): see "Rule representation levels".

### Start small, keep everything (Claude's revised opinion)

**Volume.** Keeping everything is affordable for a long time:

| Source | Runs/hour | JSONL | Parquet (zstd) |
|---|---|---|---|
| CPU, all metrics (~240 runs/s) | ~0.9·10⁶ | ~3.6 GB | ~0.5 GB |
| GPU at full rate (~25 000 runs/s) | ~10⁸ | ~360 GB | ~55 GB |

Months of CPU scans fit on a laptop disk as Parquet. Tiers, retention and enumerable sampling
solve a problem that appears only with long GPU scans with metrics, so they are **deferred**.
What we do now is only what keeps them possible:

- **Immutable scan directories.** A later retention policy deletes or thins whole files instead
  of rewriting tables.
- **"Already ran"** is a query (`SELECT DISTINCT run_key`) while we keep everything; enumerable
  sampling is needed only once we drop records.
- **float64**: at this volume precision doesn't matter.

**A stable run key.** Today a run is identified by six columns (`rule`, `init`, `width`,
`height`, `seed`, `steps`; `rule_origin` is provenance, not identity). Marks, joins across
scans and replay need one key. Weak spots:

- `init` is a **suite name** (`fill-uniform`): if its parameters change under the same name,
  the key silently means another run. Version init names like metrics, or put the parameters
  into the key.
- `rule` is **not canonical** (flip symmetry): one rule can have two keys.

Proposal: the scan tool writes a readable `run_key` column, e.g.
`2n:011111110|fill-uniform|64x64|s1|t1000` (readable rather than a hash, because marks live in a
diffable file people read). Session 2 continues this below: what "rule" in the key should be.

**Human marks: separate, append-only, in git, joined by key.** Run data is bulky, machine-made,
immutable and recomputable; marks are small, hand-made, editable and irreplaceable. So marks are
not in the Parquet files. **Long format**, one mark per line:

```
# labels/marks.csv  (append-only; the latest line per (target, aspect, author) wins)
target,aspect,value,author,date,note
2n:011111110|fill-uniform|64x64|s1|t1000,moving_structures,0.8,stepan,2026-12-10,"gliders after ~200 steps"
2n:011111110|fill-uniform|64x64|s1|t1000,overall,0.6,stepan,2026-12-10,
```

plus `labels/aspects.yaml`: name, description, what 0 and 1 mean. A new aspect is a line in the
vocabulary, not a schema change (preferences shift); several raters (human, AI) fit naturally;
git keeps the history. A `PIVOT` view gives one column per aspect for sorting. The labels of
vibe 000001 §6 (interesting / not / unsure) become one aspect, `overall`.

**Sorting and filtering: DuckDB views over files.**

- The scan tool keeps writing `runs.jsonl` (no Arrow dependency in C++ yet).
- A one-liner per scan converts it:
  `duckdb -c "COPY (FROM read_json('runs.jsonl')) TO 'runs.parquet' (COMPRESSION zstd)"`.
- `catalog.sql` in `ca_gold_pan_data` defines views: `runs` =
  `read_parquet('scans/*/runs.parquet', union_by_name=true, filename=true)`, `marks_latest`,
  `marks_wide`, `runs_marked`.
- **Derived quantities** (e.g. mean activity over the last third, a combined score) are views or
  macros, not stored columns: when the idea of what matters changes, a view changes, not data.
- Browsing: DuckDB CLI, a notebook, or DuckDB's local UI (`duckdb -ui`).

**Tentative answers** (not settled; see the user's preference to first explore extensibility):
Q1 every run gets a full record; Q2 a query over the key for now; Q3 no retention, old metrics
stay under their versioned names; Q4 Parquet + DuckDB, converted from JSONL, ClickHouse and an
Arrow writer only when volume demands; Q5 float64; Q6 Parquet could even be committed to
`ca_gold_pan_data` while small (the trial scan: ~1 MB instead of 8.5 MB of JSONL), JSONL
ignored after conversion; Q8 `runs.jsonl` stays the scan tool's output.

**Questions raised, still open:** marks on runs, on rules, or both; Parquet in git or outside
from the start; where marks are entered (CSV / CLI first, or "rate this run" in `gc_visual`);
which aspects to start with (perhaps `overall` only).

### Rule representation levels

**The problem (user).** Today's setting is roughly 3×3 neighborhood-sum rules with up to N = 10
states: a table of M = 9(N−1)+1 entries of B = ⌈log₂ N⌉ bits, at most 41 bytes, so the rule
code fits in a key. But:

- Interesting **254-state** sum rules already exist (`examples/cell_aut/gen-rules/*.gen`): their
  table is ~2.3 KB. Still storable.
- A **general 3×3 rule** (new state = any function of the 9 cells) is a table of N⁹ entries:
  512 bits for N = 2, but 10⁹·4 bits ≈ 500 MB for N = 10 (2³⁶·4 bits = 32 GB if indexed by
  the bit-packed neighborhood), and astronomically more beyond. (The first estimate, 2^(B·M)
  bits, used the sum count M instead of the 9 cells; the conclusion is the same.) We can't even write such a rule down, let alone store one per run.
- So the class of rules has to be narrowed anyway. The 254-state rules show the way: they are
  written as **formulas** of the sum (`113.1*exp(n/8/127)`, `-63*sin(n/(129*9)*pi)`), which
  compress the table, and a formula with a few free constants **reduces the search space to
  the space of those constants**. The catch: a formula isn't unique, different formulas give
  the same table.
- Hashes as keys are rejected by the user (non-unique); the rule stays part of the key.

**Proposal: three levels** (Claude, to be discussed).

1. **Rule class**: the signature of the transition function, i.e. what it depends on. Examples:
   `sum9` (sum of the Moore neighborhood, optionally with the cell itself, plus `NoChange`; the
   current family), outer-totalistic (own state × neighbor sum), general 3×3, larger or
   weighted neighborhoods. The class fixes what an executable rule looks like on the device.
2. **Rule table** (the semantics): the actual map, in canonical form (flip symmetry applied).
   Two runs with equal tables are the same rule, whatever produced them. Materializable for
   small classes (sum9 up to 255 states: ≤ 2.3 KB; general 3×3 only for N = 2, 3), not for big
   ones.
3. **Generator**: a **family** (with a version, like metrics) plus a **parameter vector**: the
   thing the search actually varies, and short. Examples:
   - `sum9-table(code)`: identity family, the parameter *is* the table: today's rule codes.
   - `sum9-formula("a*sin(b*n)+c"; a, b, c)`: a formula template with numeric constants;
     the 254-state examples are points in such families.
   - `sum9-uniform(scan_key; i)`: the i-th rule of a keyed permutation (the enumerable sampling
     idea above): a uniform sampler *is* a family whose parameter is an index.
   - `sum9-expr(expression)`: open-ended, the expression itself is the parameter (genetic
     programming over formulas); canonicalized syntactically, which removes only part of the
     non-uniqueness.

**Key and identity.**

- The **run key uses the generator** (family, version, canonical parameters): exact, short,
  reproducible, and it is what the search, coverage and the QD archive work in. Coverage becomes
  "which region of which family's parameter space we have sampled".
- **Rule identity across generators** is a separate, non-key column:
  - for materializable tables, the **canonical table** itself when short (e.g. ≤ 64 bytes;
    Parquet compresses repeats), otherwise a **128-bit fingerprint** of it. Collisions at 2⁻⁶⁴
    per pair make it unique in practice for any number of rules we'll ever run; and since it is
    not a key, a collision would only merge two groups in a query, checkable by expanding both
    generators.
  - for non-materializable classes, a **behavioral fingerprint**: hashes of the frames after k
    steps from a fixed small set of initial conditions (the `global_cycle` frame hash already
    exists). Equal fingerprints mean "observationally the same on the probe set", which is the
    notion of sameness that matters for an atlas of behavior anyway.
- The fingerprint answers "these 17 parameter points are the same rule" (grouping, dedup before
  running) without making formulas unique.

**Consequences and notes.**

- **Expansion must be deterministic.** A formula is expanded to a table by evaluating it in
  floating point and rounding (`generate_rules.cpp`, with a `TODO: Clamp & round`). `sin`/`exp`
  may differ in the last bit between libraries, CPU and GPU, so the same generator could give a
  different table on another machine. Expand on the host, in one place, with a pinned rounding
  rule; the device only gets tables. The stored table / fingerprint then also detects such
  drift.
- **Execution:** classes whose tables fit in shared memory (sum9 up to 255 states) run as today.
  Bigger classes evaluate the generator on the device: per-family code, possibly generated and
  JIT-compiled (the `agc` infrastructure already does code generation).
- **Storage:** parameters differ per family. Store a canonical parameter string in the key plus
  typed columns per family (`p_a`, `p_b`, ...), which `union_by_name` handles; partition scans
  by family.
- **Marks** can target a generator, a run, or a rule identity (table or fingerprint): a mark on
  the identity survives a different generator producing the same rule.
- **Initial conditions** have the same structure already: `InitSpec` is a family with
  parameters; its name in the key should be versioned the same way.
- **Search in parameter space** gains continuity: nearby constants in a formula family often
  give similar tables, so local search, QD and Sobol-style coverage have a meaningful metric.
  Uniform sampling of tables (`sum9-uniform`) is just another family.

### Random numbers: random access, no replay

Question (user): can we "fast-forward" the RNG to run N+1 after a restart without seeding and
replaying N draws?

- No state to restore: `ca::counter_random(seed, stream, counter)` (`ca/include/ca/rng.hpp`) is a
  **counter-based** generator, a hash of its coordinates (SplitMix64 finalizer). Number N+1 is
  `counter_random(seed, stream, N)`, computed directly. This is what makes initial states and
  damage patterns order-, thread- and CPU/GPU-independent already.
- Stateful generators (Mersenne Twister, xorshift, PCG) need the state or a position; some (LCG,
  PCG) jump ahead in O(log n), MT's `discard(n)` is linear. Counter-based ones (Philox,
  Threefry, ours) avoid the issue; Philox is an option if statistical quality ever matters.
- **Rule sampling** (not implemented yet; the scan tool only enumerates seeds):
  1. *Independent draws*: entry j of sample i from `counter_random(scan_key, RuleSample, i·M + j)`.
     Any space size, device-friendly; repeats possible (3-state space, ~1.7·10¹⁰ rules: ~0.3
     expected repeats in 10⁵ draws, ~30 in 10⁶), found by the key while we keep everything.
  2. *Keyed permutation* (Feistel with cycle walking): no repeats, and "samples 0..n−1" is a set
     of n distinct rules, so coverage is an index range. Worth it only for mid-sized spaces
     (3 states); 2 states are enumerated, huge spaces make the two equivalent.
  Start with 1.
- The sampler is a **versioned generator family** (`sum9-uniform/v1(scan_key; i)`): changing the
  counter layout, `uniform_below` or canonicalization changes which rule sample i is.
- Evolutionary search: mutations drawn from counters (generation, individual, mutation number);
  an individual is rebuilt from its lineage, and the lineage log is its coverage record.

**Open questions:**

1. Which families first: `sum9-table` and `sum9-uniform` for N ≤ 10, plus one or two formula
   templates distilled from the `.gen` examples?
2. Formula families: templates with numeric constants, or open expressions, or both?
3. Is "observationally the same on a probe set" an acceptable notion of rule identity for
   classes whose tables can't be materialized?
4. Is general 3×3 (or outer-totalistic) a near-term class, or a "later" direction for §10 of
   vibe 000001?

## Not in scope here

- Thumbnails: dropped for now (see vibe 000001, decision 18); runs are replayed from run ids.
- Which metrics to keep: a research question for the big iterations (vibe 000001).
