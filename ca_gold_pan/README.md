# ca_gold_pan

Research tools for finding cellular automaton rules with interesting behavior. The design,
decisions and plan are in [`vibes/000001_interesting-ca-rules.md`](../vibes/000001_interesting-ca-rules.md).

This part of the repository builds on the `ca` library (rules, stepping, metrics) and on the
`gc*` modules; they know nothing about it. The current plan, moving the tools to Python, is in
[`vibes/000003_scanner-plan.md`](../vibes/000003_scanner-plan.md).

## The Python command

The C++ part is a library (`src/`), bound to Python with nanobind (`python/bindings.cpp`); the
entry point is the Python package `python/ca_gold_pan`, run as `ca_gold_pan <command>`.

### Setup

```bash
ca_gold_pan/python/setup_venv.sh        # creates .venv (pyenv's Python 3.12), installs
                                         # python/requirements.txt (pinned versions)
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release \
      -DGRAPH_COMPUTATION_BUILD_PYTHON=ON -DPython_EXECUTABLE=$PWD/.venv/bin/python
cmake --build build/release -j$(nproc)
build/release/ca_gold_pan/python/ca_gold_pan --help
```

The launcher `build/<dir>/ca_gold_pan/python/ca_gold_pan` runs the package with the module of
that build and the venv's interpreter; the venv needn't be activated. To call it as
`ca_gold_pan`, source `python/env.sh` (bash): it picks the build whose module was built last,
or the build directory or launcher given (`source ca_gold_pan/python/env.sh build/release`),
says which, and exports `CA_GOLD_PAN_CMD` (the launcher's path, for programs and scripts) and
the shell function `ca_gold_pan` (also seen by bash scripts started from that shell). To add a Python
dependency, add a pinned line to `python/requirements.txt` and rerun `setup_venv.sh`. The
pytest suite (`python/tests`) runs under `ctest`.

### Initial-state recipes

A run's initial state comes from a **recipe**: a `gc` graph whose `inputs` include `seed`
(U64), `size` (UintSize) and `state_count` (U8), set for each run, and whose node
`initial_state` has an output `image` with the field. Recipes may use any `gc_app` nodes, e.g.
`ca_initial_state` (random cells in a region, deterministic), `image_loader` + `fit_image`
(a hand-drawn pattern centered on a field of any size) and `clamp_states`. They must be
deterministic: randomness only from `seed`.

Presets are in `recipes/` (`fill-uniform`, `fill-sparse`, `pixel-1`, `pixel-0-on-1`,
`patch-5`, `disk-16`).

Recipes are frozen in a **store**, `$CA_GOLD_PAN_DATA/store` (the data directory
`$CA_GOLD_PAN_DATA` defaults to `ca_gold_pan_data` next to this repository, i.e.
`../ca_gold_pan_data` seen from the checkout; it can be a git repository of its own): each recipe is kept under the SHA-256 of its text, files it
refers to are copied under the hash of their contents, and names map to ids. The store only
grows, so a recipe id in a record always means the same recipe. Records also hold `init_hash`,
the hash of the initial field, which `gc` / `show` check.

A recipe may have a top-level section `recipe: {flip: self}`, marking it flip-symmetric in
distribution (`fill-uniform`), or `recipe: {flipped_from: <id>}` (set in generated flipped
variants; see below).

### Rule families and the flip symmetry

Besides rules given by hand (`--rule`, `--rule-file`, `--rule-dir`), `run` takes rules from
**families**, which number rules for a state count N and `count_self` (a space such as `3n`
or `2s`):

- `sum9-enum/v1` (`--rules-enum 2n` or `2n:A..B`): the table read as a number in base N+1;
  all rules for spaces below 2^64 (up to `4n`).
- `sum9-uniform/v1` (`--rules-uniform 3n:A..B`): rule i is drawn at random, each entry
  uniform over the N states and NoChange, from one fixed sequence per space; continue a sample
  by taking the next index range.

What an index means is frozen (golden values in `test/test_rule_family.cpp`); a changed
definition is a new version. Records get `rule_family` and `rule_index`.

**Flip symmetry:** with states `v -> N-1-v` and sums `s -> S-s`, every rule R has a twin R'
that, from the flipped initial state, gives the same evolution with states flipped. Of each
pair one is **canonical** (the smaller table). `--flip-sym`:

- `cover` (default): family rules are canonical, and each initial-state recipe gets its
  flipped variant `<name>~flip` (a `flip_states` node after the recipe; stored like any
  recipe), unless marked `flip: self`. So both twins of every rule are covered at half the
  runs;
- `canonical`: canonical family rules, recipes as given;
- `off`: family rules as drawn, recipes as given.

Rules given by hand always run as given. Records get `rule_canonical` and `rule_flipped`
(whether the canonical rule is the twin of the source table) in every mode. A run of R from
`I~flip` *is* the twin R' from I, colors swapped: `show --twin` replays it that way.

### Columns, golden records

Every record column is registered in `columns.yaml` (append-only, 16-bit ids; type, shape,
pooled or sampled time bins, producing metric, description); `ca_gold_pan columns --doc` lists
it. `run` refuses records with unregistered or mismatching columns, and a test checks that the
registry and the code agree: register a new metric's columns, and give a column whose meaning
changes a new name. What each metric measures, how it is computed and how to read it:
[doc/metrics.md](doc/metrics.md) (update it with the metrics).

`python/tests/test_golden.py` recomputes 30 fixed runs and compares them with
`python/tests/golden/records.jsonl` (floats within an absolute tolerance of 1e-9, everything
else exactly), so no metric changes silently. For an intended change:
new column names as above, then `pytest ca_gold_pan/python/tests/test_golden.py
--update-golden` in the same commit.

### Commands

```bash
ca_gold_pan run --rule-dir examples/cell_aut/rules --init pixel-0-on-1 --init fill-uniform \
    --size 64 --seeds 1..3 -o runs.jsonl          # rules x recipes x sizes x seeds
ca_gold_pan show runs.jsonl --line 5              # replay a run in gc_visual
ca_gold_pan gc runs.jsonl --line 5 -o run.gc      # just write the gc_visual file
ca_gold_pan run --rules-uniform 3n:0..999 --init pixel-1 -o r.jsonl   # + pixel-1~flip
ca_gold_pan run --rules-enum 2n --init fill-uniform -o all2n.jsonl     # all canonical 2n rules
ca_gold_pan show r.jsonl --line 2 --twin          # the twin of the rule, from pixel-1
ca_gold_pan gc --spec '{"rule": "2n:00-100000", "init_recipe": "fill-uniform",
    "seed": 1, "width": 64, "height": 64}' -o life.gc
ca_gold_pan recipe add my_pattern.gc              # freeze a recipe; or pass it to --init
ca_gold_pan recipe list
ca_gold_pan recipe prune [--apply] [--named] [--scratch]   # recipes nothing refers to
ca_gold_pan recipe island B0:2x2:10/21 --name my-island   # a recipe of one island
ca_gold_pan columns --doc                         # the column registry
ca_gold_pan rule 2n:00-100000 [--json]           # what a rule table tells before any run
ca_gold_pan islands 2n:00-100000 --budget 400 [--profile movers,fillers]   # pre-runs of islands
ca_gold_pan metrics
ca_gold_pan version
```

`run` writes one JSON record per run: the rule and its provenance (`rule`, `rule_canonical`,
`rule_flipped`, `rule_family`, `rule_index`, `rule_origin`), the initial state (`init_recipe`,
`init_name`), `seed`, `width`, `height`, `steps`, `time_bins`, `code_version`, then
`init_hash` and the metric columns. The **trajectory** (rule, init_recipe, size, seed) is all
a replay needs; `gc --spec` takes exactly these keys (and optionally `init_hash`).
Recipes live in the store (`$CA_GOLD_PAN_DATA/store`, content-addressed: the id is the
SHA-256 of the recipe, files it refers to are frozen under `files/`). Recipes of trial runs
(the web UI's editor) go to the scratch store `$CA_GOLD_PAN_DATA/tmp/store` instead, which
only the web UI reads; saving (editor) or marking (run view) moves such a recipe into the
store under the same id. `recipe prune` lists (removes with `--apply`) recipes without a name
that no scan (`spec.json`), line of the marks or comments files, or flipped variant refers
to, and then the files (images) no remaining recipe refers to; `--named` lists named recipes
nothing refers to as well (not the presets and their `~flip` twins) and removes their names
with them; `--scratch` empties the scratch store. Runs are grouped into batches by state count and size; results don't
depend on the number of threads. `show` uses `$CA_GOLD_PAN_GC_VISUAL`, set by the launcher to
the build's `gc_visual` when it is built.

`rule` shows features of rules from their tables alone (vibe 000013, rule pre-analysis): table
statistics, the map of uniform fields with its cycles (blinking backgrounds), one-step gates
for seeds of any size on fixed and blinking backgrounds, monotonicity in the background's
frame, mean-field series from several starts with activity, memory and stability at their
ends, and still or periodic tilings. Definitions: [doc/rule-features.md](doc/rule-features.md).
`ca_gold_pan.rule_features.features(codes)` gives them for many rules (all 237 528 corpus1
rules in about 7 s); they are planned as stage 0 of a scan's protocol.

`islands` pre-runs the first islands of the rule's state count (vibe 000014, milestone A1):
small patterns on a uniform background, enumerated up to the symmetries of the square,
simplest first (ordinals and island codes such as `B0:2x2:10/21`); each is run exactly for T
steps and classified (vanished, periodic, spaceship with its period and shift, spaceship with
debris: parts apart forever, each periodic alone, milestone A4; bounded aperiodic, line
growth, growth in all directions with a still or active interior), islands
reaching a frame of an earlier one are merged into it, chaotic growth is stopped early
(step 24), and profiles (`movers`, `fillers`) say which go on to full runs. The budget
(number of islands) is mandatory: it sets the cost (about 0.1 s per 1000 islands of 5
states). Definitions: [doc/init-islands.md](doc/init-islands.md). In scans, the description
key `islands` (in place of `inits` and `seeds`, at the top level or in a stage) makes an
island stage: its slots are the islands, seeds their ordinals, recipe `islands`; only the
islands a profile keeps get runs (milestone A2; see "Islands in scans" there). Ships are
recorded as island codes in the phase of the smallest box (`island_ships` of runs,
`stage<k>_island_ships` per rule, of all islands), usable as Playground recipes.

### Scans

A **scan** runs what a description file says and writes Parquet, resumably:

```bash
ca_gold_pan scan template > my-scan.yaml          # the annotated template: every key
ca_gold_pan scan start my-scan.yaml --dry-run     # what it would run, a time estimate
ca_gold_pan scan start my-scan.yaml               # run it (Ctrl+C stops it)
ca_gold_pan scan resume my-scan                   # run what is missing
ca_gold_pan scan list
ca_gold_pan scan info my-scan                     # spec summary, status, log
ca_gold_pan scan rules my-scan                    # per-rule table with rule features
ca_gold_pan show --run my-scan:1234               # replay run 1234 of the scan
```

- **Descriptions:** the keys are documented in [`scans/TEMPLATE.yaml`](scans/TEMPLATE.yaml),
  generated from the schema in `python/ca_gold_pan/scan_spec.py` (a test keeps them equal; after
  changing the schema, `ca_gold_pan scan template > ca_gold_pan/scans/TEMPLATE.yaml`).
  The descriptions of the first corpus are in [`scans/corpus1/`](scans/corpus1/), the others in
  [`scans/examples/`](scans/examples/), e.g.
  [`example-rules.yaml`](scans/examples/example-rules.yaml) (all example rules),
  [`2n-exhaustive.yaml`](scans/examples/2n-exhaustive.yaml),
  [`3n-uniform.yaml`](scans/examples/3n-uniform.yaml); a test resolves every description under
  `scans/`. Every key is required except
  `description`; unknown keys are errors.
- **Frozen spec:** `scan start` resolves the description into `spec.json` (rule codes read
  from `.rul` files, recipe ids after flip closure, which state counts each recipe applies to,
  seeds and metrics spelled out). Later commands read only `spec.json`, so the scan directory
  and the recipe store reproduce every run.
- **Run ids** are `SCAN:INDEX`. With J recipes, K sizes and L seeds, the run of rule slot r,
  recipe j, size k and seed l has index `((r*J + j)*K + k)*L + l`, rules outermost as in `run`;
  rule slots count given rules, then family indices of each `enum`/`uniform` range. An index
  gives no run (a gap) for a non-canonical `enum` table (unless `flip_sym: off`) and for a
  recipe that doesn't apply to the rule's state count.
- **Directory** `$CA_GOLD_PAN_DATA/scans/<name>/`: `description.yaml` (as given), `spec.json`,
  `log.jsonl` (start, resume, unit, interrupted, finished; code version, revision state and
  host; at the start the expected number of runs), `dull/` (below), and
  `units/u<8 digits>.parquet`: unit u holds the runs of indices `[u*65536, (u+1)*65536)`,
  written whole (zero rows if it has no runs). A crash or Ctrl+C loses at most the unit in
  progress.
- **Clean revisions:** `scan start` and `scan resume` refuse to run unless the module was built
  from a clean tree, graph_computation's tree is still clean (no modified, staged or untracked
  files that git doesn't ignore: the Python package runs from it) and at the commit the module
  was built at (else: rebuild), and, on resume, that commit is the scan's. `--allow-dirty`
  runs anyway and logs the session as unclean; the `scans` view's `clean` is false then.
- **Rows** are `run` records plus `scan` and `run_index`, typed from the column registry
  (array columns are Parquet lists, NaN is null), zstd level 3. Read them with e.g.
  `duckdb -c "select * from read_parquet('$CA_GOLD_PAN_DATA/scans/<name>/units/*.parquet')"`.
- **Dull runs apart:** `drop_runs: [vanished, chaotic]` in the description applies named
  tests (definitions in [`doc/metrics.md`](doc/metrics.md), "Dull tests") to each finished
  run, in order. A run one of them calls dull goes to `dull/u<8 digits>.parquet` (same
  columns plus `dull_reason`, the test; null in the columns of metrics no test reads)
  instead of `units/`, so `runs` and the web UI read
  only kept runs; `runs_dull` reads dropped ones, `runs_all` both. `keep_dull: false` stores
  no dull rows, only counts. With `lookahead` (default true) a run is stepped first with
  the tests' metrics only, and runs the tests keep are stepped again with the others: about
  0.6 of the time on corpus1-5s (82 % dull), 0.8 on corpus1-2s; `lookahead: false` for scans
  with few dull runs or tests that read expensive metrics (same files either way). Tests take
  parameters (`{chaotic: {memory: 0.15}}`; defaults in `TEMPLATE.yaml`). `dull_stops:
  [vanished, chaotic]` ends runs early as dull: `vanished` exactly, when the frames are found
  in a cycle; `chaotic` as a forecast at the end of bin 4 with stricter thresholds; stopped
  runs carry `dull_step` and null metrics (about 0.8 of the time again on corpus1-5s and 2s).
  Unit events in the log count dropped runs per test and list
  dropped runs of tagged trajectories, which the scan prints at the end of each session. A
  dropped tagged run shows in `runs_marked` as an unscanned trajectory. Without `drop_runs`
  a spec is unchanged (same hash), and every run is kept.
- **Similar runs:** `similar: {delta: 0.1}` reduces each rule's kept runs of one stage and
  size to representatives (vibe 000014, A3; definitions in [`doc/metrics.md`](doc/metrics.md),
  "Similar runs"): in index order, a run within distance `delta` of an earlier
  representative is dropped with `dull_reason` `similar` and `similar_to` (the
  representative's run index); representatives count them in `similar_runs`. Runs of
  spaceship islands (with debris too) are similar only to runs with the same ships (their
  canonical codes). With
  `keep_dull`, at most `keep` (20) per representative go to `dull/`, the rest are counted
  (`dull_similar` in the per-rule table).
- **Per-rule table:** each unit also writes `rules/u<8 digits>.parquet`, a row per rule slot
  that meets the unit: the rule (as in run rows), `runs` made, `runs_kept`, `runs_dull`,
  `runs_stopped`, and per drop test `dull_<test>` and per stop `stopped_<test>`. The catalog
  view `rules` has one row per scan and rule (a rule whose slots span two units is summed).
  `scan rules <name>` rewrites the table of every written unit from the scan's files, without
  runs, and adds the rule's features from its table alone (`--analysis full`, the default;
  `cheap` skips tilings and stability, about 8 times faster; `none`); definitions in
  [`doc/rule-features.md`](doc/rule-features.md). corpus1-5s: 30 000 rules in 17 s (full).
  Use it for scans made before the table existed, or to add features; without `dull/` files
  (`keep_dull: false`) the counts per test are NULL then. Columns: `python/ca_gold_pan/rule_table.py`.
- **Stage 0:** `analysis: cheap` (or `full`) in a description writes each rule's features
  to the per-rule table as the scan runs; `skip_rules: [{chaotic: {memory: 0.1, activity:
  0.7}}]` (needs `analysis`) skips rules before any run when a test over their features
  holds: their slots are gaps whose reason names the test, `skipped_by` in the per-rule table
  names it, unit events count `rules_skipped`. Tests: `TEMPLATE.yaml` and
  [`doc/rule-features.md`](doc/rule-features.md). A skip trades runs for time per
  experiment; see [`scans/examples/example-stage0.yaml`](scans/examples/example-stage0.yaml). Without these
  keys a spec is unchanged (same hash).
- **Run stages** (vibe 000011, milestone 4):
  `inits`, `sizes` and `seeds` are run stage 1; `stages:` lists later stages, each with its
  own `inits`, optional `sizes`, `seeds`, `steps`, and an entry `when`: named run tests
  (`kept`, `moving_quiet`, `late_settle`: `python/ca_gold_pan/run_tests.py`, documented in
  `TEMPLATE.yaml`) with `runs: k`, entering the rule when k of its earlier runs pass one. A
  rule's index slots are those of every stage in stage order (one stage: today's indices), a
  unit then holds whole rules, and every slot's run is defined by the spec (replay works for
  stages not entered). Per unit, each stage runs as batches over the rules that entered it,
  with the stage's steps; the per-rule table gets `stage_reached` (0: skipped by stage 0) and
  `stage<k>_runs`, `stage<k>_kept`; unit events count `rules_entered` per stage. `--dry-run`
  shows the stages and estimates stage 1's time. `scan rules` on a staged scan keeps the
  stages recorded in the existing per-rule table.
- **Gaps** say what to open instead: a non-canonical table names its code, its twin and the
  twin's index; a rule skipped by stage 0 names the trajectory key of the run, which the UI
  opens as `#/view?key=…`.

### Marks (tags), comments and SQL

A **mark** is the set of **tags** one author gives one named **aspect** of a run, by people
(later also AI raters). A mark belongs to the run's **trajectory** (`rule|init_recipe|WxH|seed`):
what is judged is the sequence of frames, so the mark applies to that trajectory in every
scan. A mark may be an **observation at a step** (e.g. after the steps a scan measured);
another size is another trajectory, and its marks show as *related observations* of the
runs of the same rule, recipe and seed. The tag `seen` says "reviewed, nothing else to
say". Tags: lower case letters, digits and `- . = +` (spaces and `_` become `-`). Besides
marks, each author may leave one free **comment** per trajectory.

```bash
ca_gold_pan aspects                               # the vocabulary
ca_gold_pan mark example-rules:12 texture=maze,islands moving_structures=hv-glider
ca_gold_pan mark example-rules:12 overall=seen    # replaces overall's tags
ca_gold_pan mark example-rules:12 --remove texture
ca_gold_pan mark example-rules:12 overall=chaotizes --step 1300   # an observation at a step
ca_gold_pan mark example-rules:12 --comment "collapses at 128, chaotizes at 500"
ca_gold_pan mark --spec '{"rule": "2n:00-100000", "init_recipe": "fill-uniform",
    "seed": 1, "width": 500, "height": 500}' overall=fireworks     # without a scan
ca_gold_pan marks [--run SCAN:INDEX] [--aspect A] [--tag T] [--author X] [--log] [--comments]
ca_gold_pan tags [--aspect A]                     # the tags in use, most used first
ca_gold_pan labels check                          # validate the labels files
ca_gold_pan labels compact                        # drop the history of changed marks
ca_gold_pan labels migrate [--apply]              # marks of values and notes -> tags
ca_gold_pan labels glossary [--add-missing] [--sort]  # what each tag means
ca_gold_pan labels rename-tag fractal-filler-2 fractal-fill [--apply]
ca_gold_pan labels rename-tag crystallization --aspect texture --to-aspect dynamics --apply
```

- **Files** `$CA_GOLD_PAN_DATA/labels/`: `aspects.yaml` (name, doc, since, status; written
  with the defaults `overall`, `moving_structures`, `texture`, `dynamics`, `periods` at the first mark; edit it to
  add aspects, retire rather than delete), `tags.csv`
  (`target,aspect,tags,author,time,run,step`) and `comments.csv`
  (`target,author,time,run,text`), **append-only logs**: the latest line per (target,
  aspect, author, step) is the current mark, no tags remove it; the latest line per
  (target, author) the current comment, an empty text removes it. `run` is the run the mark
  was given from. Author: `$CA_GOLD_PAN_AUTHOR`, else the login name.
- **One aspect per tag.** A tag belongs to the aspect its glossary entry names, else (no
  entry yet) to the aspect it is used in; a new tag belongs to the aspect of its first use.
  Writing a tag into another aspect is refused (`mark`, the API; the run view moves it to
  its own aspect instead), and `labels check` reports tags used in several aspects or
  outside their glossary aspect.
- **Glossary** `labels/glossary.yaml`, hand-edited: per tag `doc` (its meaning), `aspect`
  (required) and optionally `see_also` (related tags: shown in the run view's tooltips; `labels
  check` reports ones neither in the glossary nor in use), `renamed_from`. `labels glossary
  --add-missing` adds an entry with an empty doc and the aspect it is used in for each tag
  in use without one (in sorted
  place if the entries are sorted, else at the end; the rest of the file is kept), `--sort`
  sorts the entries by tag (numbers first, by value; each entry moves as written, with the
  comment lines just above it); `labels check` notes missing entries and empty docs. Number-like
  tags must be quoted (`- tag: '2'`). The docs show in the `tag_vocabulary` view and as
  tooltips on the tag chips of the run view.
- **Renaming** `labels rename-tag OLD [NEW] [--aspect A] [--to-aspect B]`: in every current
  mark holding OLD, the tag becomes NEW and / or moves to aspect B (into the same author's
  mark at the same step); authors, runs and steps are kept (new log lines). A tag changes in
  all its uses (`--aspect A` only checks that they are all in A); renaming onto a tag of
  another aspect needs `--to-aspect` that aspect. The glossary entry is renamed (and gets
  `aspect: B`), OLD added to its `renamed_from` (merged into NEW's entry if there is one),
  `see_also` references follow, and a sorted glossary stays sorted. Prints what it
  would do; `--apply` does it.
- **Migration** from the first format (`marks.csv`: values in [0, 1] and notes):
  `labels migrate` prints what it would do, `--apply` does it: a note split at commas
  becomes the tags (no note: `seen`), values are dropped, `marks.csv` becomes
  `marks-v1.csv` (history, read by nothing), `aspects.yaml` loses `zero` / `one`. Until
  then, commands touching marks ask for it.

**SQL** over all scans and marks (DuckDB):

```bash
ca_gold_pan sql "SELECT scan, run_index, rule, init_name, tags, activity_mean
                 FROM runs_marked WHERE list_contains(tags, 'fireworks')"
ca_gold_pan sql "SELECT * FROM runs WHERE NOT is_frozen(activity)" --order-by run_index \
    --page 2 --page-size 20                       # pages; --csv, --json for programs
ca_gold_pan sql -f query.sql
ca_gold_pan sql "SELECT * FROM runs_marked WHERE scan = $scan" --scan example-rules \
    --filter 'state_count = 3' --filter 'vn(activity) > 2' --filter 'moving_structures ~ glider'
ca_gold_pan presets                               # built-in and own query presets
ca_gold_pan sql --preset unmarked --scan example-rules
ca_gold_pan sql --preset tagged --scan example-rules --scan corpus-1   # a set of scans
ca_gold_pan sql                                   # interactive prompt (.help)
ca_gold_pan catalog                               # the views' SQL (for duckdb -init FILE)
ca_gold_pan catalog --db catalog.duckdb           # a database file with the views
```

- **Views** ([`sql/catalog.sql`](sql/catalog.sql), rendered for the data directory by each
  command, so new scans, units and marks are always seen): `runs` (every row of every scan,
  columns united by name, plus `trajectory`, and `state_count`, `count_self` and
  `nochange_share` (share of NoChange entries) from the rule code, e.g.
  `WHERE state_count = 3`), `scans` (one row per scan: protocol, units
  done / total, runs, status, code versions), `aspects`, `marks_log` (every line, `tags`
  as a list), `marks` (current marks), `tags_long` (one row per tag), `glossary`, `tag_vocabulary`
  (tag, aspect, trajectories, the glossary's doc, an example `run` and `target`), `comments_log`, `comments`, `marks_wide` (one row per
  trajectory, a column per active aspect: its tags, all authors, from marks of the run as
  measured; `tags`: all of them; `mark_count`, `mark_authors`, `mark_time` over all marks),
  `unscanned_trajectories` (trajectories with marks or comments but no run in any scan, e.g.
  marked after "Show at size": the spec columns from the key), `runs_marked` (`runs` and
  `unscanned_trajectories` (scan, run_index and metrics NULL) with `marks_wide`, `comment` (`author: text`, all authors) and
  `observations` (marks at a step and of other sizes of the same rule, recipe and seed, as
  `aspect: tags (size[, step N])`)).
- **Macros** for derived quantities (never stored): `tail_mean(xs, fraction)`,
  `head_mean(xs, fraction)`, `series_tail`, `series_head`, `series_trend(xs)` (last third
  minus first third), reductions `series_min`, `series_max`, `series_mean`, `series_std`,
  `series_first`, `series_last`, `von_neumann(xs)` (sum of squared successive differences
  over the sum of squared deviations from the mean: about 2 for noise, near 0 for a smooth
  trend, near 4 for alternating values; note that one drop in 16 bins already gives
  16/15), `activity_band(x)` (`0`, `<0.01`, `<0.05`, `<0.2`, `>=0.2`), `nochange_share(rule)`,
  `is_frozen(activity)`, `is_noise(state_entropy, spatial_corr_d1)`, `memory_series(temporal_mi_lag1, state_entropy)`
  (first guesses). Your own views and macros go in `$CA_GOLD_PAN_DATA/local.sql`, appended
  to the catalog.
- **Pages:** `--page`, `--page-size` (0: all); the total row count goes to stderr, or into
  the JSON (`{columns, rows, total, offset, limit}`). Paging needs a stable order (ORDER BY
  or `--order-by`).
- **Filters** (`--filter`, the web UI's filter bar, presets):
  `[reduction(]column[)] operator value` or `column[n] operator value`. Numbers `= != < <= > >=`; text `~` / `!~`
  (regular expression, any case), `=`, `!=`; booleans `=` / `!=` with `true` / `false`;
  any column `is null`, `not null`; lists of text (tags): `~` / `=` any element matches,
  `!~` / `!=` none does (`texture ~ maze`, `tags = seen`); series need a reduction: `min max mean std first last
  trend vn`, or an element: `lag_activity[2]`, `activity[-1]` (1-based, negative from the
  end; the element's type decides the operators). The query is wrapped as `SELECT * FROM (<query>) WHERE ...`, columns are
  checked and values passed as parameters.
- **Presets:** built-in, and your own files `$CA_GOLD_PAN_DATA/queries/<name>.yaml`
  (`title`, `sql`, optional `filters`, `sort` (`[{field, dir}]`), `hidden` (columns));
  share them by sharing the files. The web UI saves them ("Save as preset..."). In the SQL
  `$scans` stands for the current scan set as an SQL list (`scan IN $scans`; built-in
  presets use it), `$scan` for one scan's name (a set of exactly one): the scans chosen last
  in the web UI, the `--scan` options (repeatable) of `ca_gold_pan sql`.
- `--db` writes a generated file: regenerate it after changing aspects or updating the code.
- **Python API** (for scripts and a future GUI): `ca_gold_pan.catalog` (`Catalog().connect()`,
  `query(con, sql, params, order_by, offset, limit) -> Page`) and `ca_gold_pan.labels`
  (`Labels().set_marks`, `remove_marks`, `set_comment`, `current`, `related_marks`,
  `vocabulary`, `aspects`, `compact`, `check`, `migrate`).

### Metrics against tags

Which metrics separate the runs of each tag from runs with other tags of the same aspect
(vibe 000006 has the method and first findings):

```bash
ca_gold_pan report tags --scan example-rules              # writes tags-example-rules.html
ca_gold_pan report tags --scan example-rules --json > t.json   # the same as data
```

- **Features** (`features.py`, computed on demand): every metric column; per time series its
  mean, trend, von Neumann ratio and a two-phase fit (`X.split`, `X.before`, `X.after`,
  `X.explained`: where the series changes level, the levels, and how much of its variance
  that explains); fixed-length columns element by element. Each feature is ranked within
  runs of the same start, state count and size over the whole scan.
- **Who takes part**, per tag: positives are its runs, negatives the runs with another tag of
  its aspect. Untagged runs (not seen) and runs without tags in that aspect (not looked at)
  take no part.
- **Statistics** (`tagstats.py`): the AUC (the chance that a positive ranks above a negative)
  over pairs of the same start only, since tags depend strongly on the start; a feature counts
  only if it covers 60 % of the pairs; a chance level from shuffling the tag within starts
  (`--shuffles`, `p`); intervals from a bootstrap over rules (`--draws`). The mathematics, with
  proofs, is in [doc/tag-statistics.tex](doc/tag-statistics.tex); its PDF is built with
  `-DGRAPH_COMPUTATION_BUILD_DOC=ON` (needs `latexmk`) into `build/<dir>/ca_gold_pan/doc/`.
- **The report** (`tag_report.py`, one HTML file, links to the run view of `ui`): a summary
  per tag, the best distinct features per tag with strip plots, a check of the series
  reductions against raw time bins and thirds, a feature × tag table, and tag similarity
  (shared runs, metric profiles).
- The tagged runs are a selection: results tell tagged behaviours apart, not interesting
  rules from random ones; with many tags tested, a few p < 0.05 are expected by chance.

### Web UI

```bash
ca_gold_pan ui                    # starts the explorer and opens it in the browser
ca_gold_pan ui --port 8800 --no-browser
```

- **Pages:** *Scans* (click one to query its runs, or tick several and "Query ticked": the
  chosen scans are the current scan set, `$scans` of presets; named scan sets, in
  `$CA_GOLD_PAN_DATA/scan_sets.yaml`, tick their scans, "Save set..." names the ticked
  ones); *Runs*: any SQL over the catalog's views
  (presets: a stratified review of unmarked runs (a few per stratum of state count,
  count_self, recipe, NoChange share and activity band, strata interleaved), unmarked runs
  in a stable random order, tagged, commented, with related observations, marked trajectories
  without a scan run (a row opens the trajectory), tags in use (a
  row opens an example run), the tag glossary (a row opens all runs with the tag in a new
  tab), rules (the per-rule table: run counts, the tags of the rule's runs, some features;
  a row lists all the rule's runs, dropped ones too, in a new tab; as does any row with a
  `rule` column and no run, e.g. of rules-from-runs), ships (one row per rule and ship
  found by the pre-runs of island stages, kept or not: the ship's code, box, period and
  speed, its runs, how many kept and how they ended; a row opens the first run with the
  ship), not frozen / not noise, ..., and your own: "Save as preset..." keeps the query, filters, sort and shown
  columns), a filter bar (chips such as `mean(activity) < 0.3`; click one to edit it;
  changing filters or the query keeps the sort) with the sort keys at its end (× clears
  them), pages and sorting done by the server (a click on a header orders the whole
  result, Shift+click or Ctrl+click adds a key as the first, most significant one, so the earlier keys only break its ties; lists sort lexicographically; ties are broken by `scan, run_index`, or by all scalar columns, so the order is
  the same on every request), a column chooser; in rows with a `rule` column, island codes
  (a code, or a list such as `island_ships`, shown by box) are links to the playground: the
  island alone under the row's rule, in a new tab, at the row's `width` × `height` if it
  has them; a row opens its run if the result has
  `scan` and `run_index`, `run` (`SCAN:INDEX`, as in the marks views), `trajectory` or
  `target`; time series as sparklines; *run view*: the controls above the field, the field
  filling the window's height, the run played in the page (WebGL2, equal to `ca::step` cell for cell; play at an interval in ms (default 40 ms =
  25 updates/s, 0 = every display frame), steps per update, go to step, zoom,
  pan, another size), the rule as a link to all runs of the rule in the scan (a new tab), the run's metrics and time-series charts with the viewer's step, marks
  (for the observation chosen above the grid: the run as measured, or a step; a hint offers
  "tag at step N" past the measured steps; per aspect its tags as chips with an input
  suggesting the aspect's own tags, and ↺ revert; a tag of another aspect, entered (Enter or
  comma) in the wrong row, flies to its own row; a comment box; changed aspects are tinted, Save
  writes them; a "seen" button; links to related observations, opening that size at that
  step, `#/view?key=...&step=N`), "Open in gc_visual", "Check against C++", a selection of cells
  (Shift + drag; Esc drops it) with "Copy" (Ctrl+C: the selection of the current frame, or the
  whole frame, into the clipboard the editor pastes from, in any tab) and "Edit frame ↗" (the
  selection or the frame as a new field in the editor, in a new tab, with the run's rule);
  *Playground*: any
  rule code from any stored recipe, or from one island: an island code (e.g. `B1:3x2:021/211`,
  as in the `island` column) in the recipe field makes its recipe (as `recipe island`, in the
  scratch store until marked or saved); `#/play?rule=R&recipe=X[&size=S][&seed=N]` fills it
  in and shows it at once (the run view links each of an island's ships, `island_ships`, to
  it at the run's size); tables without a sort and without their own ORDER BY
  are ordered by (scan, run_index), so the run view's j / k follow the table; *Editor* (`#/edit`, vibe 000009): an initial state of N
  states on a torus, painted with a square or round pencil (1–500 cells; left button the
  primary state, right button the secondary, chosen on the palette), zoomed with the wheel
  about the cursor, panned with the middle button or Space + drag, shifted cyclically with
  Shift + drag or the arrow keys; rectangle selection, copy, cut, paste (a floating block a
  click places, wrapping across the edges), undo; new, resize (centred, as the `fit_image`
  node) and the number of states; paletted PNG files loaded (palette index = state, the
  image's colours kept) and saved (the smallest bit depth for the states). The field of the
  last visit, and the clipboard, are kept in the browser's IndexedDB (any size), shared by
  its tabs. The run panel: a rule code,
  the run's size (default: the field's) and a padding state (default 0) for a field larger
  than the image (the image is centred, cropped if larger); "Run ▶" opens the run in a new
  tab with a trial recipe (scratch store; the run view says "unsaved recipe"), "Save recipe"
  puts the recipe (image and padding) into the store, with an optional name.
- **Keys:** `?` lists them (they are also in the buttons' tooltips). In the run view: `j` /
  `k` next / previous run of the query result, `Space` play, `0` toggles `seen` in overall, `s` save, `,` / `.` slower / faster; in the table `f` adds a filter. Unsaved marks are saved
  when you leave a run. `j` / `k` walk the filtered result. Back in the table ("back to the
  table", *Runs* or the browser's Back), the table is shown as it was without querying
  again (it stays in the page, hidden, while runs are viewed; playback stops when a run is
  left), moved to the page of the run viewed last, which is highlighted; the page is
  fetched again only if `j` / `k` left it or marks were saved.
- **Security:** the server listens on 127.0.0.1 only; each start makes a session token
  (in the URL it opens, then a `SameSite=Strict` cookie), and the `Host` header is checked,
  so other web pages can't use the API. The page shell (code, no data) opens without the
  cookie, so links from other pages and files (e.g. `report tags`) work in a browser that
  has opened the token URL; the page can't be framed. The API is documented at `/docs`.
- **Code:** `python/ca_gold_pan/ui/` (`server.py`, `api.py`, `static/`); no build step:
  plain ES modules with the vendored libraries Tabulator and uPlot
  (`static/vendor/VERSIONS.md`). `tests/test_ui.py` checks the viewer against `ca::step` in
  headless Chrome (software WebGL) when Chrome or Chromium is installed, and the editor's
  field functions (`static/field_edit.js`, page `static/editor_selftest.html`): PNG decoding
  against `image_loader`, PNG files it writes read by `image_loader`, resizing against
  `fit_image`, brushes and wrapping, the clipboard (`static/clipboard.js`).
