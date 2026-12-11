# Plan: the `ca_gold_pan` scanner in Python

- Created: 2026-12-09
- Kind: plan (active). Level 1 (milestones) only; each milestone is detailed here right before
  it is implemented, and the next one only after that (two-level planning).
- Context: `vibes/000002_scan-data-storage.md` (decisions of Sessions 3–6: grades, column
  registry, (scan, index) run ids, Python orchestration, Parquet + DuckDB) and
  `vibes/000001_interesting-ca-rules.md` (the research, phase 1 done).

## Target architecture

- **C++ (`ca`, `ca_cuda`, `ca_gold_pan`)**: libraries. `ca_gold_pan` provides batch runs, rule
  samplers and canonicalization, initial-state and rule-file generation for replay, and the
  schema of metric columns. Bound to Python with **nanobind** (a small C++/Python binding
  library) as an extension module.
- **Python package `ca_gold_pan`**: **one facade** (a single command, `ca_gold_pan`, also
  `python -m ca_gold_pan`) **with subcommands** (`run`, `gc`, `show`, `scan`, `mark`, ...), scan
  descriptions, search methods, the column registry, writing results with DuckDB.
- **Data**: per scan a directory with the scan description, metadata (code version, protocol)
  and Parquet chunk files; DuckDB views over all scans; marks in CSV. Local disk; the data
  repository `ca_gold_pan_data` is postponed until there are results (Session 3).
- **Viewing**: DuckDB UI / CLI / notebooks for SQL; `show` replays a run in `gc_visual`; later a
  generated HTML table with links in a URL scheme.

## Milestones

### M1. Python binding foundation, initial-state recipes, replay of a record

Goal: call a batch of CPU runs from Python and get columnar numpy arrays back; initial states
come from frozen `gc` graph recipes; from any record produced, get a `gc_visual` input (the
user needs this from the very first batch).

- nanobind, a CMake option for the Python module, `.venv`, the Python package skeleton.
- Initial-state recipes (`gc` graphs), the recipe store, recipe evaluation in C++.
- A batch call: run specs in, one array per column out, GIL released.
- The facade with its first subcommands: `recipe add`, `run` (JSON lines), `gc`, `show`.
- Detailed below: "M1 in detail".

### M2. Run identity, rules and the column registry

Goal: everything needed to name a run and to say what its columns are.

- Trajectory id (rule, init, seed, size) and protocol (steps, time bins, measurement
  settings); versioned init names are already solved by M1's content-addressed recipes.
- Detailed below: "M2 in detail".
- Canonical rule form (flip symmetry); families `sum9-table` (explicit, and exhaustive
  enumeration) and `sum9-uniform/v1` (independent counter-based draws), N ≤ 10, in C++, exposed
  to Python.
- The column registry: append-only 16-bit ids, names, types and shapes, status; checked against
  the schema the C++ side reports.

### M3. The `scan` command

Goal: a Python `scan` that replaces the C++ tool, writing Parquet.

- Scan description (format, strict validation; brainstorm below), expansion into batches grouped
  by state count and size, run indices (scan, 64-bit index), Parquet chunk files, scan metadata,
  resume after interruption, progress and cancellation.
- `gc` / `show` accept a run id (scan, index): the spec is restored from the scan description.
- Retire the C++ `ca_gold_pan scan` command and its YAML parsing (`scan_config.cpp`).
- Re-run the example-rules trial scan in the new format (deterministic, so the old JSONL is not
  converted).

### M4. Querying and marks

Goal: look at results by SQL and mark runs.

- `catalog.sql` (views over all scans, derived quantities as views/macros), marks
  (`marks.csv`, `aspects.yaml`, latest-wins view, pivot), a small Python/CLI helper to add marks.
- Try the DuckDB UI on real data.

### M5. Links

Goal: from a run in a table to `gc_visual` in one click. (`gc` and `show` for a record exist
since M1; `show <scan> <index>` since M3.)

- URL scheme handler (Linux `.desktop` registration, strict parsing), a generated HTML table with
  a link column (e.g. Tabulator).

### M6. First corpus

Goal: data to learn what the metrics mean.

- Small scans: all 2-state rules exhaustively, 3-state uniform samples, the example rules; look,
  mark, compare with the metrics.
- Outcome: first partial grades and their aspects; feeds the research plan of vibe 000001.

### Later (not planned yet)

- GPU backend behind the same batch interface (`ca_cuda` with all metrics).
- Grades, thresholds, audit sampling, retention (threshold 0 until M6 says otherwise).
- Keyed permutation sampler; evolutionary and QD (quality-diversity) search.
- Formula families, other rule classes (general 3×3, outer-totalistic).
- The data repository / gallery.

## M1 in detail (2026-12-09)

Status: implemented (2026-12-09), awaiting the user's check of replays in `gc_visual`; see
Progress.

### Facts found in the code

- `ca::run(RunSpec, metrics)` runs one run; `ca_gold_pan::run_scan()` has a chunked thread pool
  with deterministic output order.
- In the trial scan (2052 runs) every record has the **same 50 columns**; the only array whose
  length varies is `euler_final` (length = state count N). A batch with fixed N, `count_self`
  and protocol has fixed column shapes; no "missing" mask is needed yet (NaN stays NaN).
- `gc_visual` accepts the rule **inline** in a `.gc` file (`Cell2dRules` value, as in
  `examples/cell_aut/cell2d_life.gc`). `.rul` files don't store `count_self`; the inline value
  does. `gc_app::cell_aut::read_rules()` + `gc_app::to_ca_rule()` read `.rul` files.
- `gc` has no subgraph / include feature; a graph is computed with `gc::yaml::parse_graph`,
  `gc::compile`, `gc::compute` (see `gc_cli/main.cpp`). Images are `gc_types::I8Image`
  (`int8_t` cells: fine for N ≤ 10).
- `gc_app` already links `ca` (`cell2d` steps with `ca::step`). Its `random_image` node is not
  deterministic (`std::random_device`), so it can't reproduce a run's initial state.
- Python 3.12.2 (pyenv) has numpy 1.26; nanobind, pytest, PyYAML are not installed.

### Scope

In: nanobind build and `.venv`; initial-state recipes as `gc` graphs, new `gc_app` nodes for
them, the recipe store, recipe evaluation in C++; the C++ batch function and bindings; the
Python facade with `recipe add`, `run`, `gc`, `show`, `metrics`, `version`; JSON lines output.
Out (later milestones): Parquet / DuckDB, the column registry, (scan, index) run ids, samplers,
canonical rules, scan descriptions, removal of the C++ `scan` command (M3).

### Initial states: recipes as `gc` graphs

- **Recipe** = a `.gc` file with `graph:` only (`nodes`, `edges`, `inputs`), any `gc_app`
  nodes, so generated and hand-made states (and combinations) are all covered.
- **Contract:** graph inputs named `seed`, `size`, `state_count` are set by the runner (they
  must exist in the recipe); all other inputs are fixed in the recipe. The output is the
  `image` port of the node named `initial_state`.
- **Determinism is required.** Randomness in a recipe comes from the runner's `seed` through
  deterministic nodes; `random_image` (`std::random_device`) is not usable in recipes. Guards:
  - the runner evaluates a recipe twice for the first run of a batch and compares;
  - every record stores **`init_hash`**, a 64-bit hash of the generated field; replay
    recomputes it and reports a mismatch (catches modified files and changed node code).
- **New `gc_app` nodes** (generic image operations, no `ca_gold_pan` knowledge):
  - `ca_initial_state`: inputs region (whole / disk / square), radius, outer_state, weights,
    seed, size, state_count; wraps `ca::generate_initial_state`. Today's presets are recipes
    built on it.
  - `fit_image` (name to settle): centers an image on a background of a given state and size,
    cropping or padding, so a hand-made image works for any field size.
  - `clamp_states` (name to settle): maps states into `0 .. state_count-1` (clamping), so an
    image made for more states fits a rule with fewer.
- **Presets** (`fill-uniform`, `fill-sparse`, `pixel-1`, `pixel-0-on-1`, `patch-5`, `disk-16`)
  become recipe files in `ca_gold_pan/recipes/`. `uniform` weights: the node takes weights
  `[]` to mean "1 for each of `state_count` states". A recipe not applicable to N (e.g. an
  outer state ≥ N) fails validation for that N and is skipped by `run`, as today.
- **Evaluation in C++:** a recipe is parsed and compiled once per batch and thread (with
  `gc_app`'s registries); per run only `seed` changes and incremental evaluation recomputes
  what depends on it. `ca::run` gets a variant that takes the initial field instead of an
  `InitSpec`. Damage spreading starts from frame 0, so it works with any field.

### The recipe store (content-addressed)

- Location: `$CA_GOLD_PAN_DATA/store` (default `~/ca_gold_pan_local`; to be settled when
  implemented). Append-only.
- `ca_gold_pan recipe add FILE.gc [--name NAME]`:
  - files the recipe refers to (inputs feeding a port named `file`, e.g. `image_loader.file`)
    are copied to `files/<hash>.<ext>` and the recipe's references are rewritten to them;
  - the rewritten recipe is stored as `recipes/<hash>.gc`; its hash is the recipe id;
  - `names.yaml` maps names to ids (like git tags; names may move, ids never change).
- Hash: SHA-256 of the bytes, written in hex; ids are shortened in display only.
- `run` accepts a recipe id, name or path (a path is added to the store first). Records store
  the id, plus the name as a label.
- Not frozen: node code; covered by `code_version` and `init_hash`.
- The user's worry: content-addressed stores can be hard to work with (cf. Nix). Mitigations:
  the store is plain files, readable by hand; names for humans; nothing is ever rewritten in
  place; `recipe add` prints what it stored.

### Layout

```
ca_gold_pan/
  include/ca_gold_pan/batch.hpp     C++ batch API (no Python dependency)
  include/ca_gold_pan/recipe.hpp    recipe evaluation (gc graph → field)
  src/batch.cpp, src/recipe.cpp
  recipes/                          preset recipes (.gc)
  python/
    CMakeLists.txt                  nanobind module _ca_gold_pan, launcher script
    bindings.cpp
    requirements.txt                numpy, PyYAML, pytest (duckdb, pyarrow from M3)
    setup_venv.sh                   creates / updates .venv from requirements.txt
    ca_gold_pan/                    the Python package
      __main__.py, cli.py           the facade: argparse with subcommands
      run_spec.py                   run spec: JSON form, strict validation
      store.py                      the recipe store
      gc_export.py                  .gc generation (run graph + merged recipe)
    tests/                          pytest
gc_app/src/nodes/cell_aut/          ca_initial_state, fit_image, clamp_states
```

### Build

- **nanobind as a `3p/` submodule** (with its `robin_map` submodule).
- Option `GRAPH_COMPUTATION_BUILD_PYTHON` (OFF).
  `find_package(Python 3.12 COMPONENTS Interpreter Development.Module)`.
- nanobind's sources compiled without warnings-as-errors, its headers as `SYSTEM`; the module
  is not built with the address sanitizer.
- The extension is a top-level module `_ca_gold_pan` in the build directory; CMake generates a
  launcher `<build>/ca_gold_pan/python/ca_gold_pan` that sets `PYTHONPATH` (package sources +
  module directory) and runs `<Python_EXECUTABLE> -m ca_gold_pan "$@"`. No install step.
- **Python environment:** `.venv` in the repository root (ignored by git), from pyenv's 3.12:
  ```bash
  ca_gold_pan/python/setup_venv.sh     # creates .venv if missing, then
                                        # .venv/bin/pip install -r ca_gold_pan/python/requirements.txt
  cmake ... -DGRAPH_COMPUTATION_BUILD_PYTHON=ON -DPython_EXECUTABLE=$PWD/.venv/bin/python
  ```
  `requirements.txt` pins versions; a new dependency = a line there + rerun the script. The
  launcher uses the interpreter CMake was given, so the venv needn't be activated.
- `ctest` runs pytest when the option is on.

### C++ batch API (`ca_gold_pan/batch.hpp`)

```cpp
struct BatchSpec final          // shared by all runs of a batch
{
    uint8_t state_count;
    bool count_self;
    ca::Size size;
    uint32_t steps;
    uint32_t time_bins;
    std::vector<std::string> metrics;
    std::vector<std::string> recipes;   // recipe texts (.gc); runs refer to them by index
};

struct BatchRuns final          // B runs
{
    std::span<const ca::State> rules;   // B × M, row-major; M = required_map_size(N, count_self, 9)
    std::span<const uint32_t> recipe_index;
    std::span<const uint64_t> seeds;
};

struct Column final
{
    std::string name;
    size_t length;                      // 0: scalar, else values per run
    std::variant<std::vector<int64_t>, std::vector<double>> data;   // B or B × length
};

auto run_batch(const BatchSpec&, const BatchRuns&, const BatchOptions&) -> std::vector<Column>;
// BatchOptions: thread count, progress callback, std::stop_token
```

- Validates everything first. Recipes are resolved by Python (store) and passed as text, with
  file references already pointing into the store.
- Runs on the thread pool of `run_scan` (moved here; `run_scan` uses it until M3); records are
  gathered into columns. Every record must match the first record's names, types and lengths.
  `init_hash` is one of the columns.
- The run index is not passed to C++: Python keeps runs and results aligned by position.
- Tests (gtest): columns equal the records of `ca::run`; results don't depend on thread count
  or batch split; recipe evaluation equals `ca::generate_initial_state` for preset recipes;
  validation errors.

### Bindings (`_ca_gold_pan`)

- `run_batch(spec, rules, recipe_index, seeds, threads=0, progress=None) -> dict[str, ndarray]`:
  numpy in and out without copies; the GIL is released while computing; the progress callback
  re-acquires it between chunks and calls `PyErr_CheckSignals()`, so **Ctrl+C stops the batch**
  and raises `KeyboardInterrupt`.
- `initial_state(recipe_text, width, height, seed, N) -> ndarray (H, W) uint8` and
  `field_hash(field) -> int`.
- `parse_rule_code(code) -> (N, count_self, table)`, `rule_code(N, count_self, table) -> str`,
  `read_rule_file(path) -> code`, `metric_names()`, `code_version()`.
- C++ exceptions become Python exceptions with the message.

### Records (JSON lines)

```json
{"rule": "2n:00-100000", "init_recipe": "3fa4…", "init_name": "pixel-0-on-1",
 "seed": 1, "width": 64, "height": 64, "steps": 1000, "time_bins": 16,
 "code_version": "...", "rule_origin": "...", "init_hash": 1234…, "activity": [...], ...}
```

Self-contained given the store: `gc` / `show` need nothing else. Input specs are validated
strictly (everything specified, nothing extra, errors list the expected keys and types).

### Subcommands

- `ca_gold_pan recipe add FILE.gc [--name NAME]`, `recipe list`.
- `ca_gold_pan run` — the product rules × recipes × sizes × seeds: `--rule CODE`,
  `--rule-file F`, `--rule-dir D` (repeatable); `--init RECIPE` (id, name or path; repeatable);
  `--size 64|64x48`; `--seeds 1..3` or `--seed N`; `--steps`, `--time-bins`,
  `--metrics all|a,b`; `-j`; `-o out.jsonl`. Batches by (N, `count_self`, size); output in
  product order; progress on stderr.
- `ca_gold_pan gc <records.jsonl> --line K -o FILE.gc`, or `gc -` (one JSON line on stdin), or
  `gc --spec JSON`: one `.gc` file: the inline rule (`Cell2dRules`: `min_state: 0`, `tor: true`,
  `count_self`, `map9` padded to 9(N−1)+1, 255 → −128, `map6`/`map4` filled), the recipe merged
  in (node names prefixed, `seed`/`size`/`state_count` set, `initial_state.image` wired to
  `cell2d`), a default palette for N ≤ 10 (editable), a layout with the rule editor and the
  view. Image files are referenced in the store. Checks `init_hash`.
- `ca_gold_pan show ...`: `gc` into a temporary file, then `gc_visual` (path from
  `--gc-visual`, else `$CA_GOLD_PAN_GC_VISUAL`, else `gc_visual` on `PATH`).
- `ca_gold_pan metrics`, `ca_gold_pan version`.
- Tests (pytest): `run` output equals the C++ records; `gc` output parses and its rule converts
  back; store round trip (add, rewrite of file references, same id for the same content);
  strict validation errors.

### Steps

1. nanobind submodule, `setup_venv.sh`, `requirements.txt`, build option, an empty module, the
   launcher, pytest wired into ctest.
2. `gc_app` nodes `ca_initial_state`, `fit_image`, `clamp_states` (gtest); preset recipes.
3. Recipe evaluation in C++ (`recipe.hpp`), `ca::run` with an initial field, `init_hash`.
4. `run_batch` in C++ with gtest.
5. Bindings.
6. The facade: the store and `recipe add`, `run`.
7. `gc` and `show`; check by eye in `gc_visual` on a few example rules (fillers from
   `pixel-0-on-1`, Life from `fill-uniform`).
8. Docs: `ca_gold_pan/README.md`, the build section of `CLAUDE.md`.

**Done when:** `ca_gold_pan run --rule-dir examples/cell_aut/rules --init pixel-0-on-1 ...
-o x.jsonl`, then `ca_gold_pan show x.jsonl --line 5` opens that run in `gc_visual`.

### Decisions (confirmed 2026-12-09)

1. nanobind as a `3p/` submodule.
2. `.venv` in the repository root, set up by `setup_venv.sh` from pinned `requirements.txt`.
3. Initial states are `gc` graph recipes with the contract above, frozen in a content-addressed
   store; records carry the recipe id and `init_hash`.
4. Randomness in recipes only from the runner's seed; `random_image` is not usable in recipes.
5. JSON lines as M1's output (Parquet in M3).

## M2 in detail (2026-12-10)

Status: confirmed by the user (2026-12-10); implemented (2026-12-10), see Progress.

### Facts and what M1 already settled

- Records carry the full run spec: `rule` (code), `init_recipe` (content id), `seed`, `width`,
  `height`, `steps`, `time_bins`, `code_version`, then `init_hash` and the metrics. The
  "versioned init names" item of M2 is **solved by M1**: a recipe id is a content hash.
- 54 columns today. Arrays come in four shape kinds: per time bin (`activity`, ... : length
  `time_bins`), per state (`euler_final`: length N), and constants (`period_hist_final` 9,
  `lag_activity` 8, `spatial_corr_final` 5, `temporal_mi_final` 4).
- Rule codes (`ca/rule_code.hpp`) are exact but not canonical. Rule spaces (choices per entry:
  N states + NoChange): 2n 3⁹ ≈ 2·10⁴, 2s 3¹⁰ ≈ 6·10⁴, 3n 4¹⁷ ≈ 1.7·10¹⁰, 3s 4¹⁹ ≈ 2.7·10¹¹,
  4n 5²⁵ ≈ 3·10¹⁷ (all < 2⁶⁴), 4s 5²⁸ ≈ 3.7·10¹⁹ (> 2⁶⁴), 10n 11⁷³.
- `ca::counter_random(seed, stream, counter)` gives random access to random numbers.

### Time bins: how the series columns are made

(Defined in `ca/include/ca/metrics/metric.hpp`, `RunInfo::time_bin` / `is_sample`.)

- Frames are numbered 0 (initial) to `steps`. **Steps 1..`steps` are split into `time_bins`
  contiguous bins** of nearly equal length: step `t` is in bin `⌊(t−1)·B/S⌋` (B bins, S steps).
  A bin has `⌊S/B⌋` or `⌈S/B⌉` steps; with S = 1000, B = 16 that is 62 or 63 steps. The initial
  frame belongs to no bin. If S < B, some bins are empty.
- A metric fills a bin in one of two ways:
  - **Pooled** over every step of the bin: integer counters are summed over the bin's steps,
    and the value is computed from the sums at the end.
    - `activity`, `damage`, `filtered_activity` (via `lag_activity`): changed (or differing)
      cells summed over the bin ÷ (cells × steps in the bin). That equals the mean of the
      per-step fractions.
    - `state_entropy`: the entropy of the state histogram pooled over the bin's frames. That
      is **not** the mean of per-frame entropies: a field alternating between all-0 and all-1
      gives 1 pooled, 0 per frame.
  - **Sampled** at one frame, the bin's last step: `ctx_entropy*`, `spatial_corr_*`,
    `object_density`, `temporal_mi_lag1` (pairs of the sampled frame with frames 1, 2, 4, 8
    steps back), `shift_match`, `occupied`, `extent`, `gyration`.
- `*_final` columns are the last bin's value (pooled or sampled, as above), except where the
  code says otherwise: `activity_last` and `damage_final` are the last step alone,
  `state_entropy_final` is the last frame alone.
- Pooled and sampled series of the same run don't describe the same time span, which matters
  when comparing columns or tuning grades. The registry (section 3) records which kind each
  series is.

### Scope

In: flip symmetry and canonical rules; the rule families `sum9-enum/v1` (exhaustive
enumeration) and `sum9-uniform/v1` (random sampling) in C++, bound to Python, usable from `run`;
the column registry and its check; golden records guarding metric definitions; the run spec as
a strict Python data structure with a trajectory key.
Out: (scan, index) run ids, scan descriptions, Parquet (M3); keyed permutation sampler
(later).

### 1. Flip symmetry and canonical rules (in `ca`)

- Flip: states `v → N−1−v`, sums `s → S−s` with `S = (N−1)·(number of summed cells)`. The
  flipped rule is `f'(s) = flip(f(S−s))`, NoChange staying NoChange. Then
  `run(f', flip(I)) = flip(run(f, I))`: the flipped rule from the flipped initial state is the
  same evolution with colors swapped.
- `ca::flip(SumRule)`, `ca::canonical(SumRule) -> (rule, flipped)`: the canonical rule is the
  smaller of the two tables (lexicographically, NoChange after all states).
- **Twins and initial states.** Let `R'` = `flip(R)` and `I'` = `flip(I)`. The identity
  `run(R', I) = flip(run(R, I'))` means: the twin from `I` is the canonical rule from `I'`,
  colors swapped. Three ways to cover twins were considered:
  - (a) run both twins on the same initial states: complete, but if the suite contains `I'`
    whenever it contains `I`, half of these runs repeat others up to colors;
  - (b) run canonical rules only, on any suite: half the cost, but a twin's behavior from `I`
    is seen only if `I'` happens to be in the suite (e.g. fillers that grow only from a 0 on 1s
    are missed when the suite has only `pixel-1`);
  - (c) **chosen: canonical rules only, on a suite closed under flip.** Same coverage as (a)
    at half the runs. For each recipe in a scan's suite its flipped variant is added
    automatically: the recipe with a `flip_states` node after `initial_state`, stored as a
    recipe of its own (own id, name `<name>~flip`), so records and replay need nothing new.
- **Closure, recipe by recipe:**
  - pixel and patch presets on background 0 → the same on background N−1 (for N = 2,
    `pixel-1~flip` is exactly `pixel-0-on-1`; for N > 2 it is pixel N−2 on N−1, not the
    current `pixel-0-on-1`);
  - `fill-sparse` → a dense fill;
  - **random fills with flip-symmetric weights** (`fill-uniform`) are their own twins in
    distribution, not cell by cell: `flip(fill-uniform(seed))` is another uniform random field.
    For finding rules this is enough, so such recipes are marked self-twin (`flip: self`) and
    not doubled. Exact replay of a twin from the very same field then needs the `~flip`
    variant, which `show` can make on demand.
- **Option `--flip-sym` with three values** (for `run` now, `scan` in M3; also a field of the
  scan description):
  - `cover` (default): option (c): canonical rules, the suite closed under flip, so both
    twins of every rule are covered;
  - `canonical`: canonical rules, the suite as given (option (b)): half the runs, twins seen
    only from initial states that happen to be in the suite;
  - `off`: the rule generators don't know the symmetry: samplers and enumeration produce
    tables as drawn (both twins may occur, enumeration covers the whole space), the suite as
    given.
  In all three modes records get `rule_canonical` and `rule_flipped` (cheap to compute), so
  scans made in different modes can be grouped the same way.
- **Records** keep the rule as run (always canonical in samplers' scans), the recipe as run,
  plus `rule_flipped` (whether the canonical rule is the flip of the generated table) and
  `rule_canonical` (equal to `rule` in sampler scans; differs only for rules given by hand or
  from `.rul` files, which are run as given).
- **Viewing a twin:** "rule `R'` from `I`" is the record (`R`, `I'`); `show --twin` replays it as
  `R'` from `I` (same frames, colors swapped back), so the user sees the twin as such.
- **Metrics under flip:** activity, damage, entropies, spatial correlation, temporal MI, shift
  matching and growth (whose background is the most frequent state) are flip-invariant;
  per-state columns (`euler_final`) come in reverse order. Records are not derived for twins:
  grouping by `rule_canonical` is enough, and M4 can define a twin view if needed.
- Exhaustive enumeration of canonical rules on a flip-closed suite thus covers every rule of
  the space on every initial state of the suite, up to colors.

### 2. Rule families (in `ca_gold_pan`, bound to Python)

**Scope.** A rule family is a **source of rules for a scan**: it answers "which rules does this
scan run", where today rules come only from codes given by hand (`--rule`) or `.rul` files. It is
used by `run` options now, by the scan description in M3 (its rule source), and its numbers are
the rules' provenance in records. Search methods that build rules themselves (mutation etc.,
later) don't use families; their rules are recorded as given.

A family maps a **rule index** (u64) to a rule table, for a given state count N and
`count_self`; its name carries a version, and what a (family, N, count_self, index) means is
frozen once used.

- `sum9-enum/v1`: the index is the table read as a number in base N+1 (entry 0 least
  significant; digit N = NoChange). Index → table and table → index. Only for spaces < 2⁶⁴
  (up to 4n); larger spaces are refused.
- `sum9-uniform/v1`: entry j of rule i is
  `uniform_below(counter_random(K, RuleSample, i·M + j), N+1)` (M entries; digit N =
  NoChange), with a fixed constant `K` that is part of the family's definition. So there is
  **one infinite random sequence of rules per (N, count_self)**, and a scan takes a range of
  indices of it. No user-given key: another key would give just another random sequence,
  statistically the same as another index range, and ranges are easier to keep track of
  ("indices 0..999 of 3n are done; continue from 1000"). Index → rule takes microseconds, so
  nothing needs to be looked up. Draws are independent: the same rule may come up at two
  indices; repeats are found by the `rule` column, which is the rule's identity anyway.
- Both families canonicalize unless `--flip-sym off`; `sum9-enum` then enumerates canonical
  tables only (an index whose table isn't canonical is skipped), `sum9-uniform` returns the
  canonical form of the drawn table.
- **Records** get `rule_family` (`sum9-enum/v1`, `sum9-uniform/v1`, or null for rules given by
  hand or from files) and `rule_index` (u64 or null), as separate columns so they can be
  filtered and sorted; N and count_self are in the rule code. `rule_origin` stays for files
  and hand-given rules.
- **Golden values (a test).** A family is a frozen definition: if a later change of the code
  (a different RNG stream, entry order, canonicalization) made index 42 give another rule,
  every stored record saying "`sum9-uniform/v1`, 3n, index 42" would silently point to the
  wrong rule, and resumed scans would repeat or skip rules. So a test holds literal expected
  results, e.g. "`sum9-uniform/v1`, 3n, indices 0..4 → these five rule codes" and "`sum9-enum/v1`,
  2n, index 1234 → this code", and fails if the code ever produces something else. Changing a
  family on purpose means a new version (`sum9-uniform/v2`), with its own golden values.
- `run` options: `--rules-enum 2n[:FIRST..LAST]` (all indices, or a range) and
  `--rules-uniform 3n:FIRST..LAST`.

### 3. The column registry

- `ca_gold_pan/columns.yaml` in this repository (it changes with the code), append-only:
  ```yaml
  - id: 17
    name: activity
    type: f64            # i64, u64, f64, str
    shape: time_bins     # scalar, time_bins, state_count, or a number
    bins: pooled         # for shape time_bins: pooled or sampled (see "Time bins")
    status: active       # active, retired
    since: 2026-12-07
    doc: Fraction of cells changing per step, pooled over each time bin.
  ```
  Ids are 16-bit and never reused; names are unique and never reused either (a changed metric
  gets a new name, e.g. `ctx_entropy_v2`, and a new id; the old one is retired).
- Covers every column: run spec columns, `init_hash`, metrics, and later grades and marks.
- **Check:** `run` (and later `scan`) refuses columns that are unregistered, of another type or
  shape, or retired. A pytest test runs a tiny batch for N = 2, 3, 10 and both `count_self`
  values and checks the registry against it, so a new metric fails the tests until registered.
- `ca_gold_pan columns` lists the registry (id, name, type, shape, status).

### 4. Golden records (guard against silent changes of metrics)

- A small fixed set of runs (a few rules × presets × seeds, small fields, all metrics) with
  their full records stored in `ca_gold_pan/python/tests/golden/records.jsonl`.
- A test recomputes them and compares them: integers and strings exactly, floating-point
  values with an absolute tolerance (1e-9), since bit-identical results across compilers and
  CPUs can't be guaranteed (decided 2026-12-11). Any change of a metric's values
  fails it, forcing an explicit decision: a bug fix that changes meaning → new column name and
  id; otherwise regenerate the golden file (`--update-golden`) in the same commit.
- This is what makes "a column name means one definition" enforceable.

### 5. Run spec and trajectory key (Python)

- A `RunSpec` dataclass with strict JSON (de)serialization (everything required, nothing
  extra, errors list expected keys), used by `run`, `gc`, `show` (replacing the ad-hoc checks)
  and later by `scan`:
  trajectory = (`rule`, `init_recipe`, `width`, `height`, `seed`);
  protocol = (`steps`, `time_bins`, metric list).
- `trajectory_key`: `"<rule>|<init_recipe>|<W>x<H>|<seed>"`, a readable string identifying the
  sequence of frames (replay needs only it). It is derivable from the record, so it is not
  stored as a column; M3 decides what Parquet stores.

### Steps

1. `ca::flip`, `ca::canonical` (gtest: flipped run = flipped evolution; canonical is idempotent
   and equal for twins); the `flip_states` node.
2. Families `sum9-enum/v1`, `sum9-uniform/v1` in C++ with golden values; bindings.
3. `run`: `--rules-enum`, `--rules-uniform`, `--flip-sym`; records get `rule_canonical`,
   `rule_flipped`, `rule_family`, `rule_index`.
4. `columns.yaml` with all current columns; the check in `run`; `ca_gold_pan columns`; the
   registry test.
5. Golden records and their test.
6. `RunSpec` with strict (de)serialization; `gc` / `show` use it.
7. Docs.

**Done when:** `ca_gold_pan run --rules-uniform 3n:0..999 --init pixel-1 --init pixel-0-on-1
-o x.jsonl` gives 2000 records of canonical rules, every column registered, and the golden
test guards the metrics.

### Decisions (confirmed 2026-12-10)

1. Twins: canonical rules only, suites closed under flip automatically (`~flip` recipes via a
   `flip_states` node; flip-symmetric random fills count as self-twins); records keep rule and
   recipe as run plus `rule_canonical` / `rule_flipped`; `show --twin`; `--flip-sym
   cover|canonical|off` (default `cover`).
2. `sum9-uniform/v1`: NoChange as likely as each state (N+1 equal choices per entry); one
   fixed sequence per (N, count_self), no user key; records get `rule_family` and
   `rule_index` columns. A family with a NoChange probability parameter may come later if
   scans show a need; NoChange gets no further special treatment.
3. Exhaustive enumeration only for spaces < 2⁶⁴; canonical rules only unless `--flip-sym off`.
4. Registry in this repository, `ca_gold_pan/columns.yaml`; unique, never-reused ids and names.
5. Golden records test, regenerated explicitly.

## Brainstorm for M3: the scan description

Options:

1. **Python code**: a script builds a `Scan(...)` object; most flexible, but code is a poor
   record of what was run.
2. **Declarative file** (YAML), validated strictly in Python; reproducible, diffable, limited to
   what the format can say.
3. **Both** (Claude's preference): the scan description is **data**: a declarative spec that
   names a search method by name plus its parameters. Simple scans are written as YAML; Python
   code may build the same spec programmatically. Whatever is run, the **resolved spec** (every
   default filled in) plus the code version is saved into the scan directory, so a scan is
   always described by data, never by "the script I ran that day".

Principles (from vibe 000002, Session 6): everything specified, nothing extra, errors that tell
what is expected. In Python: dataclasses or pydantic models with unknown keys forbidden, and
error messages listing the allowed keys and their types.

What the spec contains (sketch): search method (`table` with explicit rules or rule files,
`exhaustive`, `uniform` with key and count), state counts, init specs, sizes, seeds, protocol,
metrics, batch size, output directory. Adaptive methods (later) add their own parameters and log
lineage.

## Progress

**2026-12-09, M1 implemented** (commits `8fdd72f` .. this one):

- Build: nanobind v3.1.0 submodule; option `GRAPH_COMPUTATION_BUILD_PYTHON` (turns on
  position-independent code for all static libraries); `setup_venv.sh` + pinned
  `requirements.txt` (numpy, PyYAML, pytest); launcher `<build>/ca_gold_pan/python/ca_gold_pan`;
  pytest under `ctest`.
- `gc_app`: nodes `ca_initial_state` (type `CaInitSpec`: region, radius, outer_state, weights,
  empty weights = uniform), `fit_image`, `clamp_states`; presets in `ca_gold_pan/recipes/`.
- `ca::run` from a given initial field; `ca_gold_pan::Recipe` (contract checks, incremental
  evaluation); `run_batch` (columns, `init_hash`, determinism check of recipes, progress,
  cancellation); the chunked thread pool moved to `parallel.hpp`, also used by `run_scan`.
- Python: `run`, `gc`, `show`, `recipe add|list`, `metrics`, `version`.
- Checks: `run` reproduces the old C++ scan's records exactly (342 overlapping runs of the trial
  scan, all metric columns); generated `.gc` files compute in `gc_cli` and load in
  `gc_visual` (offscreen). Whether replays *look* right is for the user to check by eye.

Decisions made while implementing:

- Store location `$CA_GOLD_PAN_DATA/store`, default `~/ca_gold_pan_local/store`; `show` writes
  its `.gc` files to `$CA_GOLD_PAN_DATA/show`.
- A **preset name always means the current preset file** (it is re-added on use, so the name
  moves when the preset changes); other names refer to what was stored under them.
- In stored recipes, file references read `store:files/<sha256><ext>`; they become absolute paths
  only when a recipe is evaluated or exported.
- `gc` refuses to replay when `init_hash` doesn't match (`--ignore-hash` overrides).
- `show` uses `$CA_GOLD_PAN_GC_VISUAL`, which the launcher sets to the build's
  `gc_visual/src/gc_visual` when the GUI is built.
- The generated `.gc` layout has spin boxes for seed and size, so the initial state can be
  varied live.

Known issue (not from M1): three `gc_app` tests (`GenCmapReader`, `GenRuleReader`,
`ImageLoader`) read `data/...` relative to the working directory, so they fail when
`gc-app-test` is not started from its build directory; `ctest` starts it there.

**2026-12-10, M2 implemented** (commits `d59b593` .. this one):

- `ca::flip`, `ca::canonical` (tests: the twin from the flipped field gives the flipped
  evolution, torus and rectangle); `gc_app` node `flip_states`.
- `ca_gold_pan::RuleFamily`: `sum9-enum/v1`, `sum9-uniform/v1` (key
  `0x73756d39756e6931 ^ (2N + count_self)`, stream `RngStream::RuleSample`), golden values;
  bound to Python with `canonical_rule`, `flip_rule`, `enum_index`, `enum_space_size`.
- `run`: `--rules-enum`, `--rules-uniform`, `--flip-sym cover|canonical|off`; flipped recipe
  variants `<name>~flip` in the store (`recipe: {flipped_from: <id>}`); `fill-uniform` marked
  `recipe: {flip: self}`; `gc` / `show --twin`.
- `ca_gold_pan/columns.yaml` (58 columns), checked on every record; `ca_gold_pan columns`;
  registry test over N = 2, 3, 10 and both `count_self`.
- Golden records (30 runs) in `ca_gold_pan/python/tests/golden/`.
- `spec.Trajectory` / `spec.Protocol`, strict; `Trajectory.key`.
- Done criterion: `run --rules-uniform 3n:0..999 --init pixel-1 --init pixel-0-on-1` gives
  **4000** records under the default `--flip-sym cover` (each recipe plus its `~flip`; 2000
  with `--flip-sym canonical`), 1000 distinct canonical rules, all columns registered; 8 s on
  this machine (32 threads, 64x64, 1000 steps, all metrics).

Decisions made while implementing:

- The recipe metadata lives in the recipe file itself, as a top-level `recipe` section
  (`flip: self` or `flipped_from`); gc tools ignore it.
- A flipped variant is named after the recipe (`pixel-1~flip`) and flipping it again gives
  back the original's id; if the suite already contains the variant, it isn't added twice.
- `show --twin` of a `flip: self` recipe builds its exact flip on demand
  (`fill-uniform~flip`).
- Registry entries also record the producing `metric`; types include `bool`; `null` is
  allowed for every column (NaN, not measured, not applicable).
- Golden records use copies of the recipes (`tests/golden/recipes`), so preset edits don't
  change their ids; `code_version` is not compared.
- A `--rules-enum` / `--rules-uniform` spec gives at most 10⁶ rules (a guard against e.g.
  all 1.7·10¹⁰ rules of `3n`).

Open points:

- For N = 2, `pixel-1~flip` and `pixel-0-on-1` make the same field under different ids, so a
  suite with both runs those twice. Decided 2026-12-11: not merged now; parked in the backlog
  (`backlog/000001_merge-equal-recipes.md`, low priority).
- Golden values are pinned on this machine; bit identity across compilers/CPUs can't be
  guaranteed. Decided 2026-12-11: golden records compare floats with an absolute tolerance
  (1e-9). Rule-family golden values are integer-only and stay exact.
