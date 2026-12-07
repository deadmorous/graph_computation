# Storing scan results at scale

- Created: 2026-12-07
- Kind: brainstorm (open), to be continued in a separate session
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

## Not in scope here

- Thumbnails: dropped for now (see vibe 000001, decision 18); runs are replayed from run ids.
- Which metrics to keep: a research question for the big iterations (vibe 000001).
