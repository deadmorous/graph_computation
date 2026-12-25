# Data management: dull runs apart, queries over sets of scans

Created 2026-12-25. Design proposal; milestone 1 detailed below (each milestone is
detailed just before it is implemented). Related: vibe 000002 (tiers,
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

## Milestone 1 in detail: scan sets in the UI (2026-12-25)

**The current scan becomes the current scan set**: the scans the runs page and the presets
work on, one or more, remembered in the browser (`localStorage`, replacing `lastScan`; a
remembered single scan becomes a set of one).

**Scans page.** A tick column selects scans; "Query selected" makes the ticked scans the
current set and opens the runs page with `SELECT * FROM runs_marked WHERE scan IN ('a',
'b')`. A click on a row (not on its tick) still opens that one scan (a set of one). The
current set's rows are ticked when the page opens.

**Named sets**, `$CA_GOLD_PAN_DATA/scan_sets.yaml` (`name: [scan, ...]`; in the data repo,
so shared like presets; not in `queries/`, whose every file is a preset): a "Sets…" list on the scans page ticks a set's
scans; "Save set…" names the ticked scans (a name as for presets: a-z, 0-9, `_`, `-`);
"Delete" removes the chosen set. Scans a set names that no longer exist are skipped with a
note.

**Presets.** `$scans` stands for the current set as an SQL list, `('a', 'b')`; built-in
presets use `scan IN $scans`. `$scan` keeps meaning one scan's name: a preset using it needs a
set of exactly one. "Save as preset" offers to turn the set's literal list into `$scans` (as
it does for one scan's name today). `ca_gold_pan sql --preset NAME --scan A --scan B`:
`--scan` becomes repeatable.

**Not in this milestone**: folding a trajectory that several scans share into one row (the
`scan` column tells them apart); comparing metrics across scans of other state counts or
sizes (group ranks, as `features.py` does).

**Tests**: presets with `$scans` and `$scan` (one, several, none); the scan-set API (save,
list, delete, bad names, unknown scans); the CLI's repeatable `--scan`; every built-in preset
over two tiny scans.

### Milestone 1 as implemented (2026-12-25)

As planned, except:

- The scans page's button reads "Query ticked (N)", with "Clear" beside it. Ticking does not
  change the current set; querying does (a click on a row makes a set of one).
- A set of one keeps the familiar query `scan = 'x'`; several give `scan IN ('a', 'b')`.
  "Save as preset" turns the former into `$scan`, the latter into `$scans`.
- The built-in "tagged" preset orders by `scan, run_index`.
- The web UI's named sets are edited only on the scans page; there is no command for them
  (the YAML file is short to edit by hand).
- Tests: substitution, `ScanSets`, the API, `sql --scan A --scan B`, every built-in preset over
  two scans (154 in all). Checked in headless Chrome with three scans: tick two, save a set,
  query them (16 rows), the "all" preset over both, ticks kept on return, a row click opens
  one scan, choosing a set ticks its scans, "Save as preset" writes `scan IN $scans`, delete.
