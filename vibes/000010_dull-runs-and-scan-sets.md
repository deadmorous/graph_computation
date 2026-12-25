# Data management: dull runs apart, queries over sets of scans

Created 2026-12-25. Design proposal (milestones only). Related: vibe 000002 (tiers,
coverage without storing every record), experiment `2026-12-25_trivial-runs` in the data
repository (the flags `vanished` and `chaotic`), vibe 000011 (sieves that skip dull runs
early).

## Wanted (user, 2026-12-25)

- **Isolate dull runs.** What is clearly not interesting should be kept out of exploration, at
  least by default; maybe in a separate storage, so as not to bloat the interesting data and to
  keep the database fast. Dull runs matter only when deciding whether a run is worth trying:
  it is not if it is already known to be dull.
- **Explore across scans.** The UI inspects one scan; the user may want to configure a set of
  scans to look at, and query the concatenation.

## Facts (2026-12-25)

- The catalog's `runs` view already reads every scan: one `read_parquet` over
  `scans/*/units/u*.parquet` with `union_by_name` (`catalog.py`). Only the UI's default query
  adds `WHERE scan = '...'` when a scan is clicked.
- Size today: 2.85 M runs in 2.8 GB. Through `ca_gold_pan sql` (process start included):
  `count(*)` 0.4 s, a per-scan aggregate 0.5 s, a sorted filter over two scans of `runs_marked`
  1.2 s. Not a performance problem yet; at 100 times the data it would be.
- How dull a corpus is (corpus1-5s, flags after the review): `vanished` 5.4 %, `chaotic`
  81.1 %, kept 13.6 %. The flag definitions changed twice within one experiment.

## Dull runs

What "dull" is will keep changing, so the decision should be recomputable, and a run once
dropped should be cheap to get back.

- **Flags as data, versioned.** A flag set (rules over columns, like `flags.py`) with a
  version; computed into a per-scan side table (`scans/<name>/flags/v<k>.parquet`: run index,
  flag names), not into the units, so a new version doesn't rewrite scans. A catalog view
  `runs_kept` = runs without a flag of the current version; the UI uses it by default, with a
  switch to show everything.
- **Records of dull runs are replayable.** A run is restored exactly from (scan, index)
  (vibe 000002), so dropping the records of dull runs loses only the time to recompute them.
  A finished scan could be split: kept runs stay in `units/`, dull ones move to `dull/` (same
  layout, not in the default catalog) or are deleted, keeping only the flag table as proof
  that the run was tried and why it was dull. Not needed at today's size: worth it once
  queries slow down or disk matters.
- **A rule ledger** for "is this worth trying?": per rule (and recipe, size), the verdict of
  the runs tried, which scan holds the evidence, and the flag version. Later scans and the
  sieves of vibe 000011 consult it to skip rules already found dull. A rule counts as dull
  only when all its runs tried are dull.
- **Caution**: flags hide some tagged runs (experiment 2: 34 vanished, 3 chaotic, among them
  balloons and fir proliferators). The flag set's check against tagged runs (as `flags.py`
  prints it) should run whenever the set changes, and hidden tagged runs stay visible under
  "show everything".

## Sets of scans

- **A scan selector** on the scans page: tick several scans, query `runs_marked WHERE scan IN
  (...)`; a saved set is a named list (a preset, `queries/`, or `scan_sets.yaml`).
- **Things that differ between scans**: columns (older scans lack newer metrics:
  `union_by_name` gives NULL); state count and size (metrics differ in scale between groups:
  compare within groups, or by group ranks as `features.py` does); one trajectory in several
  scans (example-rules and a corpus can share runs): duplicate rows, which a set view could
  fold by trajectory.
- The run view already addresses runs by `scan:index`, so rows of any scan open as today.

## Milestones

1. **Scan sets in the UI**: selection of several scans, named sets. Small, since SQL already
   spans all scans.
2. **Flags as data**: a versioned flag set, its side tables, the `runs_kept` view and the
   UI's default; the check against tagged runs as a command.
3. **Rule ledger**: per rule, tried and dull or not; used by later scans (with vibe 000011).
4. **Dull records apart** (only when size calls for it): split or delete dull records of
   finished scans; replay restores them on demand.

## Open questions

- Is a flag set one per data directory (the current definition), or per scan family
  (corpora of other state counts may need other thresholds)?
- Should hiding dull runs apply to the tag reports and tag-metrics too, or only to browsing?
