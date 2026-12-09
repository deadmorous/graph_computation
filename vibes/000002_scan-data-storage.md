# Storing scan results at scale

- Created: 2026-12-07
- Kind: brainstorm (open). Session 2 (2026-12-08): the user's preferences, a revised opinion
  ("Start small, keep everything"), and rule representation levels ("Rule representation
  levels"). Session 3 (2026-12-08): the user's answers and remarks; decisions and what's still
  open are in "Session 3". Where Session 3 differs from earlier sections, Session 3 wins.
- Terms are explained in the "Glossary" at the end.
- Context: the CA rule search, `vibes/000001_interesting-ca-rules.md` (read its decisions,
  §6 "Iterations" and the Progress section first). This note revisits its decision 11 (scan
  results as JSON/CSV in a separate git repository, `ca_gold_pan_data`).

## Why this comes up

The original idea: throw away uninteresting results, keep the few interesting ones, store them
as JSON in a git repository. Two things break it:

1. **Coverage.** With random sampling (and later with evolutionary / quality-diversity (QD) search)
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
  number i → rule via a keyed bijection of the rule space (e.g. a Feistel-style permutation (see Glossary) of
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

## Session 3 (2026-12-08)

### Terminology: "grade"

- **Grade** (user): a single number in [0, 1] saying how interesting a run is, computed from
  metrics. It replaces "interestingness". Fitting: in mining, *ore grade* is the concentration of
  gold in the ore.
- **Partial grades** (Claude): one per aspect (e.g. moving structures, growth, texture), each in
  [0, 1], comparable to each other. The user's proposal: grade = max of the partial grades.
- **Marks**: human-made numbers in [0, 1] per aspect (Session 2). Grades are computed, marks are
  given; using the same aspect vocabulary for both lets us compare them (calibration).

### Decisions (user's answers to the questions of Sessions 1 and 2)

1. **Columns are identified by 16-bit ids** in an append-only dictionary: an id is never reused,
   even when its metric is retired. A changed metric gets a new id; there is no other versioning
   (replaces the `_v2` suffixes). (Session 1, Q1.)
2. **Retention:** a full record if grade ≥ threshold; below the threshold, the **grade is always
   stored** (one number, uint8 since it is in [0, 1]), and the full record with some
   probability (an audit sample). (Q3.)
3. **Technology:** Parquet + DuckDB; if it becomes a bottleneck, our own storage optimized for
   fast appends. (Q4.)
4. **Precision:** the user prefers uint16 or uint8 for values normalized to [0, 1]. Claude
   pushes back for raw metrics; see below. (Q5.)
5. **Bulk data on local disk.** `ca_gold_pan_data` as a repository is postponed until there are
   results; it may become a gallery / atlas / encyclopedia. (Q6.)
6. **Viewing:** a table in the browser with links that open runs in `gc_visual`; see below. (Q7.)
7. **Scan output:** a binary format plus tools to read it, for faster writes and less disk than
   JSON. (Q8.)
8. **Rule families:** `sum9-table` and `sum9-uniform` for N ≤ 10 only; others later. **No
   formulas** for now. General 3×3 rules: later, possibly very interesting, but not now.
   (Session 2, Q1, Q2, Q4.)
9. **Steps are part of the run id**; 1000 is the default. Steps differ from the other
   parameters; see below.

### Claude's positions on the remarks

**Steps: the trajectory vs. the measurement protocol.** Steps are already one of the six run id
columns. They differ from the rest because a 2000-step run *extends* the 1000-step run: the
trajectory (sequence of frames) is fully defined by rule, initial condition, seed and size,
while steps say how much of it was measured. Metrics depend on steps (time bins are fractions
of the run), and also on other measurement settings (number of time bins, damage density,
sampled frames). Proposal: split the run id into
- **trajectory id**: rule, init (family, parameters), seed, width × height: enough to replay;
- **protocol**: steps plus all measurement settings, as a small versioned record per scan
  (e.g. `protocol: {steps: 1000, time_bins: 16, ...}`), referred to by an id.
Per-scan constants cost nothing as Parquet columns (dictionary / run-length encoding), so
they can still be stored per row.

**Key–value pairs with 16-bit ids: yes for writing, no for querying.**
- The append-only dictionary is a good idea in any case: a registry file (id, name, type and
  shape, description, normalization, status: active / retired, code version introduced). Ids
  give stable identity; names stay readable.
- In the **binary scan output** (decision 7), records as sequences of (u16 id, typed value) are
  compact and flexible: a writer emits only what it measured, new metrics need no format change.
- In **Parquet**, storing (key, value) rows (the "entity–attribute–value" layout, EAV) loses
  what Parquet is for: filtering or sorting by several metrics needs pivots or self-joins over
  ~300× more rows, and compression per metric is lost. Instead: one Parquet column per id
  (named from the registry); a missing value is a null and costs about one bit. Schema
  evolution is by column name, which the registry makes stable.
- So: **binary (id, value) records from the scan tool → converter → Parquet columns**.

**Quantization: yes for grades, not for raw metrics.**
- Grades and partial grades are designed to be in [0, 1] and compared: uint8 (or uint16) is
  right for them.
- Raw metrics are not all naturally in [0, 1]: periods, counts, Euler numbers (negative,
  unbounded), extents, radius of gyration. Mapping them into [0, 1] means choosing a transform
  now (x/(1+x), log, clamping), which is lossy and can't be undone, against "keep everything
  until we know".
- uint8 resolution (1/256) is too coarse where small differences matter, especially near 0
  (activity 0.001 vs. 0: almost frozen vs. frozen). float32 keeps relative precision there.
- So: raw metrics in their native type (integers exact, reals float32); grades in uint8. Size
  is not the issue: at "keep everything, modest volume", float32 Parquet is ~420 bytes per run.

**Grade = max of partial grades.**
- Max is a logical OR: a run passes if it is interesting in *any* aspect. That matches decision
  3 of vibe 000001 ("we don't want to miss anything").
- Partial grades are **transforms** of raw metrics, not their normalizations: many metrics are
  interesting in the middle (state entropy: 0 is frozen, 1 is noise, interesting in between),
  and trivial runs score high on some metrics (noise has high entropy and high damage
  spreading). So each partial grade needs its own shape and gates (e.g. "not noise").
- Also store **which aspect gave the max** (one byte): it tells why a run passed or failed, and
  stratifies the audit sample (vibe 000001 §6).
- Partial grades are columns with registry ids too; a changed definition gets a new id.

**Below-threshold runs.**
- Stored: run id, grade, argmax aspect. The audit decision must be **deterministic**: keep the
  full record if `counter_random(hash(run id), Retention, 0)` < p · 2⁶⁴, so a re-run of the
  scan keeps the same audit sample.
- Size: the rule code is the bulk of such a row (up to ~85 characters for N = 10; random tables
  hardly compress, ~40 bytes). For `sum9-uniform` the rule can instead be stored as (sampler
  key, index i): consecutive indices compress to ~1–2 bytes. Open: rule code for every row, or
  only for kept records.

### Viewing a run

**`ca_gold_pan show <run id>`** builds the input for `gc_visual` and starts it:
- the initial state as a **paletted PNG** (palette index = state), from the init spec and the
  seed via `ca`;
- the rule as a rule file;
- a `.gc` file from a template like `examples/cell_aut/cell2d_img.gc`;
- all in a temporary directory, then `gc_visual run.gc`.
This keeps `gc`, `gc_app` and `gc_visual` generic (decision 15 of vibe 000001): only
`ca_gold_pan` knows run ids.

**Links from a browser table.**
- Possible: a custom URL scheme, registered on Linux with a `.desktop` file
  (`MimeType=x-scheme-handler/<scheme>`) and `xdg-mime default`. The browser asks for
  confirmation the first time; then a click runs the handler with the URL.
- **`gc_visual_launcher://` is not a valid scheme**: schemes allow letters, digits, `+`, `-`,
  `.` only (RFC 3986), no underscores. E.g. `ca-gold-pan://show?run=<run id>`.
- **Security:** any web page can fire such a link, so the handler accepts only a run id,
  parses it strictly, and never passes paths or arguments through.
- **The table:** DuckDB's own browser UI (`duckdb -ui`) is a SQL notebook; whether it renders
  clickable links is to be checked. A sure path: a generated local HTML page with a standard
  grid component (Tabulator, AG Grid, or Perspective, which handles millions of rows), sortable
  and filterable, with a link column. Or DuckDB-WASM (DuckDB compiled to WebAssembly) reading
  the Parquet files directly in the browser, no server. Links in a URL scheme also work from
  Markdown notes and a future gallery.
- Alternative without a scheme: a local web server that starts `gc_visual` itself on click.

### Session 2, Q3 explained (now moot)

The question was: when two different generators (e.g. two formulas) might give the same rule,
how do we tell? For small classes, compare the expanded tables. For classes whose tables are
too large to write out (general 3×3 with many states), compare *behavior* instead: run both
from a few fixed initial states for k steps and compare frame hashes; equal hashes mean "the
same on these starts", though they may differ on neighborhoods never reached. With only
`sum9-table` and `sum9-uniform` for N ≤ 10 (decision 8) this doesn't arise: the canonical table
code is short and unique, so it *is* the rule's identity.

### Still open

1. Rule code for every row, or (sampler, index) for below-threshold rows.
2. The threshold, the audit probability p, and the first partial grades.
3. The binary scan format: layout, and how the converter reads it (C++ tool or Python).
4. The browser table: DuckDB UI if it renders links, otherwise a generated page; the scheme name.
5. Marks: on runs, rules, or both; where they're entered (Session 2 questions).

## Session 4 (2026-12-08)

### Decisions

- **Threshold 0 at the start**: every run passes, audit probability 0. Filtering starts only
  after the user has looked at a small corpus. (Session 3, open question 2.)
- **Marks on runs** only; aggregation (per rule etc.) is a later layer. (Open question 5.)

### Run index: a scan plus a 64-bit index restores a run (open question 1)

User's idea: store the scan parameters once, and per run only a 64-bit index from which
everything is restored. Claude: yes, with counter-based randomness this works, and the scan tool
nearly does it already.

- `expand_runs()` (`ca_gold_pan/src/scan.cpp`) is nested loops: rules × inits × sizes × seeds.
  Run i is a position in that enumeration (a mixed-radix number, except that inits not applicable
  to a rule's state count are skipped). With `sum9-uniform`, the "rules" loop becomes "rule
  sample j → `sampler(scan seed, j)`"; with exhaustive search, "rule number j".
- So **run = (scan, index)**; the scan's config is stored once and is small.
- Replay works: the rule code is recomputed from config + index. "No rule code" doesn't mean
  "no replay".
- **Conditions:**
  - The enumeration order and the sampler are **versioned code**: changing the loop order, the
    counter layout or canonicalization changes what index i means. Old versions stay in the code
    (`sum9-uniform/v1` never changes); rebuilding an old commit is the fallback.
  - The scan config and the code version are kept as durably as the data (they are tiny).
- **"Did we run rule R?"**
  - Exhaustive search: R → its number, by arithmetic.
  - Keyed permutation (Feistel): invertible, so R → index, and "everything below the watermark
    is done" describes coverage.
  - Independent random draws: not invertible; the question needs the rule code (or a scan of the
    stored codes).
  - **Adaptive search** (evolutionary, QD): run i depends on earlier results, so the index alone
    doesn't define the rule without replaying the search. Store the rule code (or parent index
    + mutation counter) for those runs; they are far fewer.
- **Storage:** within a scan, indices are consecutive and sorted, so Parquet's delta encoding
  stores them in ~0 bytes per row. A below-threshold row is then about one byte (the grade).
- **Now:** store the index as the key, and let the converter also write the rule code as a
  derived column (cheap at today's volume, and convenient for queries and "did we run R" across
  scans). It can be dropped for rejected rows later, since it is recomputable.

### Binary scan output: assessment (open question 3)

**Is it needed?** At CPU rates JSON is ~1 MB/s, no problem. At GPU rates (~25 000 runs/s × ~4 KB)
it is ~100 MB/s of formatted text, i.e. ~7.5 million doubles per second through number
formatting: one or two cores busy just writing. Binary at float32 is ~30 MB/s and nearly free.
So: needed for the GPU phase, and cheap enough to do now.

**Requirements:** fast appends; compact; self-describing via column ids; resumable after a
crash; independent of thread count; trivial to convert to Parquet.

**Two layouts:**
- **A. (id, value) per value** (as proposed in Session 3): per value a 16-bit id plus a type tag,
  ~3 bytes of overhead on ~300 values, i.e. ~900 bytes per record on top of ~1200 bytes of
  float32 payload (+75 %). Flexible, but the flexibility is not needed inside one scan.
- **B. Segment = header + fixed-size rows** (Claude's recommendation): within a scan every
  record has the same columns (the config fixes the metric list and array lengths), so the ids,
  types and shapes go into the segment header once, and each row is just the values. No
  per-value overhead, and the reader maps the file directly (numpy `memmap` with a structured
  dtype built from the header). A schema change starts a new segment, which is still "new
  metrics need no format change".

**Details of B:**
- Header: magic, format version, scan id, code version, list of (column id, type, length).
- Row: run index (u64) first, then the values. Types: i64/i32/u8, f32, f64, fixed-length arrays.
- **Variable lengths:** per-state vectors depend on the rule's state count. Pad to the scan's
  maximum N, or write one segment per N (a scan mixing N is then several segments).
- **Strings** (rule code, init name) are not in rows: they are derived from config + index. For
  adaptive search, a fixed-size byte field for the rule code (sum9, N ≤ 10: 82 entries of
  4 bits = 41 bytes).
- **Crash safety:** rows are appended whole; a truncated last row is ignored on read. Resuming
  = reading which indices are present and running the rest.
- Little-endian, fields aligned to their size.
- **Column ids:** `ca` keeps naming columns by string (it stays independent of the registry);
  `ca_gold_pan` maps names to ids via the registry file and refuses unregistered names, which
  forces every new column into the registry.
- **Converter:** Python, numpy + pyarrow (or DuckDB's Python API), segment → Parquet; ~100
  lines. A C++ converter would need Arrow C++, a heavy dependency we avoid.
- **Estimated effort:** writer ~200 lines of C++ in `ca_gold_pan`, reader/converter ~100 lines of
  Python. JSONL stays as a `--format jsonl` debugging option (the `Record` → JSON code exists).
- Rejected: Arrow IPC or Parquet written from C++ (Arrow dependency), HDF5 (heavy, arrays rather
  than records), one `.npy` file per column (many files, awkward appends).

### DuckDB's own UI (open question 4): not enough for the run links

Findings (docs, the launch blog post, issues of `duckdb/duckdb-ui`, as of 2026-12):
- **Result cells are not clickable**: there is no documented link or HTML rendering. Issue #149
  (custom rendering, open since 2025-05) and #247 (clickable URLs, open since 2026-08) ask for
  it; the maintainer said running user JavaScript is unlikely, URL rendering is "considered".
- **The frontend is closed source** (built by MotherDuck); only the extension and client
  packages are in the repository.
- **Not offline:** the local server fetches the UI from `ui.duckdb.org`; offline use is "worked
  towards", not documented as available.
- Good for: ad-hoc SQL notebooks over the Parquet files, sorting and looking at results.

**So:**
- DuckDB UI (or the CLI) for exploring with SQL; the run id (scan, index) is short, so copying it
  into `ca_gold_pan show <scan> <index>` is quick.
- For clickable runs: a small page of our own, generated from a query: an HTML table with an
  open-source grid component (e.g. Tabulator; Perspective for millions of rows) and a link column
  in our URL scheme. Works offline and also serves the later gallery.

## Session 5 (2026-12-09): scan orchestrated from Python

### Proposal (user)

A scan is orchestrated in **Python**, because search methods (sampling, evolutionary, QD, and
libraries for them) are far easier to use there. Python dispatches **batch run tasks** to the
C++ code of `ca_gold_pan`; results come back as binary arrays or structures; interoperability
via **nanobind** (a small, fast C++/Python binding library). Python writes the results with the
DuckDB API. With Parquet + DuckDB decided, no separate output format decision is needed.

### Assessment (Claude): feasible, and better than an all-C++ scan

- **The custom binary format (Session 4) is dropped.** The boundary between C++ and Python is
  in-memory arrays, and the files are written by DuckDB (Parquet or a DuckDB database). What
  needs deciding instead is the shape of the batch interface.
- **Batch interface, columnar:** one call runs a whole batch (10³–10⁵ runs) and returns one numpy
  array per column (`(batch,)` or `(batch, length)`), i.e. already the layout of Arrow and
  Parquet. nanobind's `nb::ndarray` hands arrays to numpy without copying. Python overhead per
  batch is microseconds, so even GPU rates (~25 000 runs/s) are unaffected; a call per run would
  not be.
- **Inputs** as arrays too: rule tables `(batch, M)` uint8, init ids and parameters, seeds,
  sizes, steps / protocol. Python search methods build rules themselves (mutations), so the
  batch takes explicit tables.
- **Rule samplers stay in C++** (`sample_rules(key, first_index, count) → (count, M)`, plus the
  inverse where one exists): one versioned implementation shared by CPU, GPU and Python.
  numpy's own `Philox` is also counter-based, if Python-side randomness is needed.
- **Threads:** the batch call releases the GIL (Python's global interpreter lock) and runs on
  the existing thread pool or the GPU; Python can write batch k while batch k+1 runs (one worker
  thread), so writing overlaps computing.
- **Ragged columns:** per-state vectors depend on the state count N. Batches are grouped by N
  (and size): natural for the GPU too, and every batch has fixed shapes.
- **Column registry** (16-bit ids, append-only) stays: C++ returns columns by name, Python maps
  names to ids and refuses unregistered ones.
- **Run index** is assigned by Python (scan, 64-bit index), as in Session 4.
- **The C++ `ca_gold_pan scan` tool** (YAML → JSONL) can remain for small scans and debugging,
  or be retired once the Python scanner works.
- **Build:** a nanobind module built by CMake under an option (like the CUDA one); nanobind as a
  `3p/` submodule or from pip. Its headers may need `SYSTEM` includes because warnings are
  errors. Python environment: numpy, duckdb, pyarrow, nanobind (none installed yet; Python 3.12
  via pyenv).

### Writing: DuckDB database file vs. Parquet chunks

Parquet files can't be appended to (the footer is written on close), so writing as results
arrive means one of:

- **A. A DuckDB database file per scan** (`INSERT` from Arrow / numpy). Transactional: a crash
  loses at most the uncommitted batch, and resuming = querying which indices exist. Exported to
  Parquet when the scan ends. Drawback: **one writing process locks the file**: another process
  (DuckDB UI, a notebook) can't open it while the scan runs.
- **B. Parquet chunk files**: each batch group (e.g. ~10⁵ rows or a minute of work) becomes an
  immutable file, `scans/<scan>/part-000123.parquet`; compacted into a few files at the end.
  Readable by any process while the scan runs (closed chunks only); a crash loses at most the
  open chunk; resuming = reading the indices in the chunks.
- **Recommendation: B.** It keeps "immutable files" and allows looking at results during a
  scan, which matters while we're learning what the metrics mean. A DuckDB database file is
  still useful for the small, mutable things (a catalog of scans, the views), opened briefly.

### Open

1. Batch interface details: argument and result layout, how metrics and protocol are passed.
2. The scan description in Python: code, YAML, or both (the YAML config exists).
3. Fate of the C++ `scan` command. (Decided in Session 6.)

## Session 6 (2026-12-09): decisions; planning moves to vibe 000003

- **C++ `ca_gold_pan` becomes a library** bound to Python with nanobind; the entry point is
  Python. **`scan` is a Python command**; the C++ `ca_gold_pan scan` tool goes away. A hard
  decision, justified by Session 5 (search methods are far easier to use from Python).
- **The C++ YAML scan config parsing goes** (`ca_gold_pan/src/scan_config.cpp`). If C++ ever
  parses YAML again, it uses `mpk::mix::serial::yaml` (`3p/mpk_mix/include/mpk/mix/serial/yaml/parse.hpp`),
  which encapsulates important decisions: everything must be specified, nothing extra may be
  specified, error messages make the config structure discoverable. A Python config parser
  should follow the same principles.
- **Writing: Parquet chunk files** (option B of Session 5) unless the plan says otherwise.
- The batch interface and the scan description (open questions 1, 2) are brainstormed in the
  plan, `vibes/000003_scanner-plan.md`, and detailed when their milestone starts.

## Glossary

- **QD, quality-diversity search**: search methods that look for many *different* good solutions
  rather than one best. They keep an **archive** of solutions organized by behavior.
- **MAP-Elites**: the best-known QD method. The space of a few behavior descriptors (e.g.
  activity × context entropy) is divided into **cells** (a grid, or regions in CVT-MAP-Elites,
  which places cells by Centroidal Voronoi Tessellation). Each cell keeps the best solution found
  whose descriptors fall into it: its **elite**. "Elites per cell" is that table; the filled
  archive is an atlas of behavior.
- **Novelty archive**: in novelty search, the set of solutions kept because they were unlike
  everything seen before, regardless of quality.
- **Feistel permutation**: a construction that turns any keyed hash into a bijection of
  [0, 2ᵏ); with "cycle walking" (repeat until the result is < N) it permutes [0, N). Gives "the
  i-th sample" without repeats.
- **EAV, entity–attribute–value**: storing a table as (row id, column id, value) triples instead
  of one column per attribute.
- **Sobol sequence**: a quasi-random sequence that covers a space more evenly than random points.

## Not in scope here

- Thumbnails: dropped for now (see vibe 000001, decision 18); runs are replayed from run ids.
- Which metrics to keep: a research question for the big iterations (vibe 000001).
