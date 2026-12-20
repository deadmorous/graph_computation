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

Goal: a Python `scan` that replaces the C++ tool, writing Parquet. Detailed below: "M3 in
detail".

- Scan description (format, strict validation; brainstorm below), expansion into batches grouped
  by state count and size, run indices (scan, 64-bit index), Parquet chunk files, scan metadata,
  resume after interruption, progress and cancellation.
- `gc` / `show` accept a run id (scan, index): the spec is restored from the scan description.
- Retire the C++ `ca_gold_pan scan` command and its YAML parsing (`scan_config.cpp`).
- Re-run the example-rules trial scan in the new format (deterministic, so the old JSONL is not
  converted).

### M4. Querying and marks

Goal: look at results by SQL and mark runs. Detailed below: "M4 in detail".

- `catalog.sql` (views over all scans, derived quantities as views/macros), marks
  (`marks.csv`, `aspects.yaml`, pivot), the `mark` and `sql` commands over a Python API that a
  later web UI uses as its backend.

### M5. Our own web UI (reframed 2026-12-12; was "Links")

Goal: explore scans and mark runs in a local web UI: tables from SQL, runs played in the page
(WebGL), marks, "open in `gc_visual`". Detailed below: "M5 in detail".

### M6. First corpus

Goal: data to learn what the metrics mean.

- Small scans: all 2-state rules exhaustively, 3-state uniform samples, the example rules; look,
  mark, compare with the metrics.
- Outcome: first partial grades and their aspects; feeds the research plan of vibe 000001.

### Later (not planned yet)

- Next: M7, a metric space anchored by tagged examples, "similar runs", a gap report, a
  map, mutation neighborhoods; see vibe 000005. Its first part, M7.1 (metrics against
  tags), is detailed below; the rest is not detailed yet.

- GPU backend behind the same batch interface (`ca_cuda` with all metrics).
- Grades, thresholds, audit sampling, retention (threshold 0 until M6 says otherwise).
- Keyed permutation sampler; evolutionary and QD (quality-diversity) search.
- Formula families, other rule classes (general 3×3, outer-totalistic).
- The data repository (its own milestone, designed separately) / gallery.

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

## M3 in detail (2026-12-11)

Status: decisions 1–8 confirmed by the user (2026-12-11); compression (section 5) and the
documentation approach (section 6a) added after the user's questions. Implemented
(2026-12-11), see Progress.

### Facts and what M1/M2 already settled

- `run` already does the product rules × recipes × sizes × seeds in Python, grouped into
  `run_batch` calls by (N, `count_self`, size), with registry-checked records, flip closure,
  rule families, Ctrl+C. What it lacks for scans: a description file, run ids, durable output,
  resume. It holds all runs and records in memory (hence its 10⁶ rules guard).
- `sum9-enum/v1` and `sum9-uniform/v1` give rule i of a family by arithmetic (enum) or a
  counter-based draw (uniform), so a rule is restored from (family, space, index) alone.
- The C++ tool (`src/main.cpp`, `scan.cpp`, `scan_config.cpp`, their tests,
  `configs/example_rules.yaml`) is used by nothing else; yaml-cpp is linked to `ca_gold_pan`
  only for `scan_config.cpp`. `parallel.hpp` (the thread pool) stays: `run_batch` uses it.
- Speed today: ~500 runs/s (64², 1000 steps, all metrics, 32 threads), i.e. ~1.8·10⁶ runs/hour.
- Not installed yet: pyarrow, duckdb (current pip versions 26.0.1 and 2.0.1).

### Scope

In: the scan description (YAML, strict) and its resolution into a frozen spec; run indices
(scan, 64-bit index) with index → run by arithmetic; execution in fixed units of indices, one
Parquet file per unit; scan metadata and a log; resume; progress and cancellation;
`gc` / `show --run SCAN:INDEX`; `scan` subcommands; retiring the C++ tool; the example-rules
scan re-run in the new format.
Out: catalog views, marks (M4); links (M5); compaction of unit files, grades, retention,
adaptive search (later; adaptive methods will need a stored rule per run, see vibe 000002,
Session 4).

### 1. The scan description (option 3 of the brainstorm: data, YAML for now)

A scan is described by data; a YAML file is its usual form, and Python code may build the same
structure. Strict: every key known, required keys present, errors list the expected keys and
types (the `mpk::mix::serial::yaml` principles, in Python, extending `spec.py`'s checks).

```yaml
# ca_gold_pan/scans/example-rules.yaml
name: example-rules          # the scan id: [a-z0-9][a-z0-9.-]*, unique in the data directory
description: All rules from examples/cell_aut/rules, the preset recipes.   # optional
rules:                       # rule sources, in order; each item has exactly one key
  - dir: ../../examples/cell_aut/rules     # paths relative to this file
  # - file: some.rul
  # - code: 2n:00-100000
  # - enum: 2n                 # all of sum9-enum/v1 for the space; or 2n:0..999
  # - uniform: 3n:0..99999     # sum9-uniform/v1, an index range
flip_sym: cover              # cover | canonical | off, as in `run`
inits: [fill-uniform, fill-sparse, pixel-1, pixel-0-on-1, patch-5, disk-16]   # name, id, path
sizes: [64, 128]             # N or WxH
seeds: 1..3                  # as in `run`: 1..3, 5, 1..3,10
protocol:
  steps: 1000
  time_bins: 16
  metrics: all               # or a list
```

Execution settings that don't change results (threads, unit size override for tests) are
command-line options, not part of the description.

### 2. Resolution: the frozen spec

`scan start` resolves the description into `spec.json` in the scan directory, the only thing
later steps read (resume, index → run, `show --run`):

- `rules`: a list of **rule blocks**, each `{kind: list, codes: [...], origins: [...]}` (from
  `code`, `file`, `dir`: the codes are read now, so later edits of `.rul` files don't matter)
  or `{kind: family, family: sum9-uniform/v1, space: 3n, first, last}`. Under `cover` /
  `canonical` explicit codes stay as given (as in `run`); family rules are canonical.
- `recipes`: recipe ids with names, after flip closure (`~flip` variants included), each with
  the state counts it applies to (checked once at resolution, for every N the rules have).
- `sizes`, `seeds` (an explicit list), `protocol` with `metrics` expanded, `flip_sym`,
  `index_version: 1`, and the original description (verbatim text) for reference.
- `spec_hash`: SHA-256 of the canonical JSON of the above; recorded in the metadata.

The recipes are in the store (content-addressed), so the scan directory plus the store
reproduce every run.

### 3. Run index (index layout `v1`)

- **Slots:** rule slot r ∈ [0, R), recipe j, size k, seed l;
  `index = ((r·J + j)·K + k)·L + l` (rules outermost, as in `run`). R is the sum of block
  slot counts: a list block has one slot per code, a family block one per family index in
  [first, last].
- **Gaps:** a slot that gives no run is simply not written: a non-canonical table in
  `sum9-enum` under `cover`/`canonical` (about half of them), and a recipe not applicable to
  the rule's N. So index → run is pure arithmetic (no replay of skips), and "is index i a run"
  is decided by the same arithmetic plus `canonical`/applicability.
- The product must be < 2⁶³ (fits Parquet's int64), checked at resolution.
- Changing this layout means `index_version: 2`; the code keeps v1.

### 4. Execution in units; the scan directory

```
$CA_GOLD_PAN_DATA/scans/<name>/
  description.yaml        the description as given (copy)
  spec.json               the frozen spec (section 2)
  log.jsonl               one line per event: start, resume, unit written (runs, seconds),
                          interrupted, finished; with code_version and host
  units/u00000000.parquet one file per unit, written whole (temp file, then rename)
```

- A **unit** is a fixed range of slots, `[u·U, (u+1)·U)`, with U = `unit_slots` stored in
  `spec.json` (default 65 536; at ~500 runs/s about 2 min of work). Its runs are grouped into
  `run_batch` calls by (N, `count_self`, size) as in `run`; rows are written in index order.
  A unit with no runs still writes a file with zero rows, so "done" = all unit files exist.
- **Resume:** `scan resume <name>` runs the missing units. A crash or Ctrl+C loses at most the
  open unit. Resuming with a different `code_version` is allowed with a warning (every row
  carries `code_version`; the log shows when it changed).
- **Progress** on stderr: runs, units, runs/s, ETA. **Ctrl+C** stops the current batch (as in
  `run`), logs "interrupted", and prints the resume command.
- Memory is bounded by one unit, so the 10⁶-rules guard of `run` doesn't apply to scans.

### 5. Parquet rows

- A row is **exactly a `run` record** (same columns, registry-checked) plus two new registered
  columns first: `scan` (the scan name) and `run_index` (int64). Identity columns that are
  derivable from the spec (`rule`, `init_recipe`, `steps`, ...) are stored anyway, as vibe
  000002 (Session 4) suggested: per-unit constants and sorted indices cost almost nothing in
  Parquet (dictionary / delta encoding), and every row is then self-contained for queries
  across scans and for `gc` / `show` from a row.
- Types from the registry: `i64`/`u64` → int64/uint64, `f64` → float64, `bool`, `str`
  (dictionary-encoded); array columns are Parquet lists. NaN → null, as in JSON lines.
  float64 kept (decided in vibe 000002, Session 2).
- **zstd** compression, level 3 (pyarrow's default level). Written with **pyarrow**; DuckDB reads them (`read_parquet('.../units/*.parquet')`)
  and is used in a test now; the catalog of views is M4.

#### Compression: what it does and costs (measured 2026-12-11)

- **Not per row.** Parquet stores a file as row groups, each row group column by column; a
  column chunk is split into pages (~1 MB). Values are first *encoded* (dictionary, run-length,
  delta), then each page is *compressed* as a whole. So zstd sees long runs of one column's
  values, which is what makes it effective; a query decompresses only the pages of the columns
  it reads.
- **Measured** on 20 000 real records (3n uniform rules, 2 recipes, 64², 1000 steps, all
  metrics, 59 columns), pyarrow 26 / DuckDB 2.0, file in the page cache:

  | Codec | Bytes/run | Write 20k rows | Filter query | Sort query (+ list column) |
  |-------|----------:|---------------:|-------------:|---------------------------:|
  | JSON lines (for reference) | 5043 | | | |
  | Parquet, none | 1223 | 0.14 s | 1.4 ms | 6.5 ms |
  | snappy | 989 | 0.15 s | 1.5 ms | 8.4 ms |
  | zstd 1 | 902 | 0.19 s | 1.6 ms | 11.9 ms |
  | zstd 3 | 871 | 0.19 s | 1.5 ms | 13.0 ms |
  | zstd 9 | 866 | 0.31 s | 1.7 ms | 13.5 ms |

- **Ratio:** most of the gain is Parquet's encoding (JSON → 1223 B, ×4); zstd adds ×1.4 on top
  (→ 871 B). Metric floats are close to random bits, so no codec does much better; float32
  would (a later decision, if size starts to matter).
- **Compression cost:** ~10 µs per row against ~2 ms of computing per run (0.5 %).
- **Decompression cost:** a selective filter query is unaffected; a query reading a wide list
  column takes up to ×2 when the file is already in RAM. When files come from disk, reading
  30 % fewer bytes compensates, roughly (NVMe at 2–3 GB/s reads 10⁸ runs of zstd in ~35 s,
  uncompressed in ~50 s).
- **Use:** zstd is a standard Parquet codec (in the format since 2.4); it is the default codec
  of Apache Iceberg tables and of Polars' Parquet writer; Spark and pyarrow default to snappy.
  Every Parquet reader we'd use (DuckDB, pyarrow, Polars, Spark) reads it.
- **Not a lock-in:** the codec is recorded per column chunk, files with different codecs are
  read together, and a unit file can be rewritten with another codec at any time (e.g. by a
  later compaction step).

### 6. Commands

- `ca_gold_pan scan start DESC.yaml [-j N] [--dry-run]`: resolve, create the directory, run.
  Refuses if a scan of that name exists (the message points to `resume`). `--dry-run` prints
  the resolved spec summary: slots, expected runs (exact for list/uniform blocks, estimated for
  enum gaps), units, a time estimate from a short timing batch, and writes nothing.
- `ca_gold_pan scan resume NAME [-j N]`.
- `ca_gold_pan scan list` (name, status, runs done / expected, created) and
  `scan info NAME` (the spec summary, log, units missing).
- `ca_gold_pan gc --run NAME:INDEX` and `show --run NAME:INDEX` (with `--twin`): the
  trajectory from `spec.json` by index arithmetic; `init_hash` is checked if the row exists
  (read from its unit file), otherwise replayed unchecked with a note. A gap index is an error
  saying why (non-canonical table, recipe not applicable).
- `run` stays for ad-hoc JSON lines; it and `scan` share the expansion, batching and record
  code (`run` becomes a thin layer over the same module).

### 6a. Documentation of the scan description

Requirement (user): a reference for every key the description accepts, plus examples, easy
to keep in step with the code.

- **One source of truth: the schema in code.** `scan_spec.py` declares the description as data:
  per key its type, whether it is required, the default, allowed values and a one-line doc.
  The strict parser is driven by it (unknown keys, missing keys, types and error messages
  come from the same table), so the parser and the documentation can't disagree.
- **An annotated template generated from it:** `ca_gold_pan scan template` prints a complete
  description with every key, its doc, type, default and allowed values as comments;
  alternatives (e.g. the other rule source kinds) are commented-out lines. The template is
  itself a valid description (it runs a tiny scan), so a user copies and edits it.
- **Checked in and guarded by tests:** `ca_gold_pan/scans/TEMPLATE.yaml` is the generated
  template; a test fails if it differs from what the code generates (regenerate with
  `scan template > ...`, as with golden records), and another test resolves it.
- **Examples** in `ca_gold_pan/scans/` (`example-rules.yaml`, `2n-exhaustive.yaml`,
  `3n-uniform.yaml`), each resolved by a test (`--dry-run`), so a schema change that breaks
  one fails the tests.
- **README**: a short section on what a scan is, pointing to the template and examples
  instead of repeating the key list.

### 7. Retiring the C++ tool

Delete `src/main.cpp`, `scan.cpp`, `scan_config.cpp`, their headers and tests, the executable
target, and `configs/` (its config becomes `ca_gold_pan/scans/example-rules.yaml`); drop
yaml-cpp from `ca_gold_pan`'s link libraries if nothing else needs it. The Python command has
`metrics` and `version`. README and CLAUDE.md lose the C++ scan section.

### 8. Example-rules scan

`scan start ca_gold_pan/scans/example-rules.yaml`: all example rules × the six presets (plus
`~flip` variants) × 64, 128 × seeds 1..3. Checks: rows equal `run`'s records for the same
runs; an interrupted and resumed scan has the same rows as an uninterrupted one;
`show --run example-rules:<i>` opens a run.

### Layout

```
ca_gold_pan/python/ca_gold_pan/
  scan_spec.py     description parsing (strict), resolution, frozen spec, index ↔ run
  scan.py          execution in units, Parquet writing, resume, log, list/info
  run.py           shared expansion / batching / records (refactored), `run`
ca_gold_pan/scans/example-rules.yaml
```

### Steps

1. Dependencies: pyarrow, duckdb pinned in `requirements.txt`; registry entries `scan`,
   `run_index`.
2. `scan_spec.py`: strict description parsing, resolution, `spec.json`, index ↔ run (pytest:
   index → run equals the expansion order of `run`; gaps; strict errors; the 2⁶³ limit).
3. Refactor `run.py` so `run` and `scan` share batching and records (golden test unchanged).
4. `scan.py`: units, Parquet, log, `start` / `resume` / `list` / `info`, progress, Ctrl+C
   (pytest: rows equal `run` records; interrupted + resumed = uninterrupted; units independent
   of `-j`; DuckDB reads the scan).
5. `gc` / `show --run`.
6. The schema-driven template (`scan template`, `scans/TEMPLATE.yaml`) and the example
   descriptions, with their tests.
7. Retire the C++ tool; run the example-rules scan.
8. Docs: README, CLAUDE.md, Progress.

**Done when:** `ca_gold_pan scan start ca_gold_pan/scans/example-rules.yaml` writes the scan,
interrupted with Ctrl+C and resumed it gives the same rows, DuckDB reads it, and
`ca_gold_pan show --run example-rules:<i>` opens a run in `gc_visual`; the C++ tool is gone.

### Decisions (confirmed 2026-12-11)

1. Description: YAML (or the same structure built in Python), strict; `name` is the scan id,
   unique in the data directory; execution settings only on the command line.
2. Frozen `spec.json` resolves everything (rule codes read from files, recipe ids after flip
   closure, applicability, seeds, metrics); scan dir + store reproduce every run.
3. Run index: mixed radix over (rule slot, recipe, size, seed), rules outermost; gaps for
   non-canonical enum tables and inapplicable recipes; < 2⁶³; layout versioned.
4. Fixed units of 65 536 slots, one Parquet file per unit, zero-row files for empty units; no
   compaction in M3 (backlog).
5. Parquet row = the `run` record + `scan`, `run_index`; float64; zstd; pyarrow writes, duckdb
   in tests.
6. Resume across code versions allowed with a warning.
7. Replay by `--run NAME:INDEX` (not positional `<scan> <index>`, which would clash with the
   records-file argument); the URL scheme of M5 will carry the same `NAME:INDEX`.
8. The C++ executable goes entirely (Python has `metrics`, `version`).

## M4 in detail (2026-12-11)

Status: implemented (2026-12-12); see Progress.

### Facts and what earlier work settled

- Scans write Parquet units (`$CA_GOLD_PAN_DATA/scans/<name>/units/*.parquet`); each row is a
  `run` record plus `scan`, `run_index`. Scans with different metric lists have different
  column sets (`read_parquet(..., union_by_name = true)` handles that).
- Earlier sessions settled: **marks on runs** (Session 4 of vibe 000002), long format, latest
  line wins per (target, aspect, author), an aspect vocabulary (`aspects.yaml`), a pivot for
  sorting, derived quantities as views/macros, not stored columns (Session 2).
- DuckDB 2.0 (Python): `PIVOT` with values taken from the data can't be used in a view; a view
  needs the values listed (`PIVOT ... ON aspect IN (...)`). The aspect vocabulary gives that
  list, so the pivot view is generated from `aspects.yaml`.
- The DuckDB CLI is not installed. The DuckDB UI is a DuckDB extension (`ui`, a native
  library downloaded from extensions.duckdb.org on first use) that runs an HTTP server inside
  the process holding the connection; the browser page (any current browser, no browser
  extension) is fetched from `ui.duckdb.org` through that server, so it needs internet.
- The user's data directory already has the example-rules scan.

### Scope

In: what a mark refers to; the labels files and their validation; the `mark` command (set,
remove, list); the catalog (views over all scans, scans and their status, marks, derived
quantities); `ca_gold_pan sql` with paginated and machine-readable output; a Python API
under these commands that a future GUI calls directly.
Out:
- the data directory as a git repository: its own milestone later, with its own design;
- `mark review` (a terminal loop with `show`): too rigid; our own UI replaces it;
- the DuckDB UI command; our own web UI (e.g. Streamlit) is a later milestone, and M4 is its
  backend;
- grades, thresholds (later); links and the HTML table (M5, to revisit: a local web UI can
  start `show` itself); marks aware of the flip symmetry (see 1).

### 1. What a mark refers to: the trajectory (settled)

- A mark's **target is the trajectory key** `rule|init_recipe|WxH|seed` (M2's
  `Trajectory.key`, with the full recipe id). What the user judges is what they see in
  `gc_visual`: the sequence of frames, not the measurement protocol of one scan.
- So a mark joins to every run of that trajectory in any scan, and needs no scan to exist.
- The run id the mark was given from (`scan:index`) is kept as provenance, not as the target.
- **Twins:** (R, I~flip) and (flip R, I) are the same frames with states flipped. Not in M4;
  a backlog item covers joining twins.

### 2. Labels files

```
$CA_GOLD_PAN_DATA/labels/
  aspects.yaml     the vocabulary
  marks.csv        the marks
```

Location and separation from scan data: settled.

`aspects.yaml` (starting aspects, settled: `overall`, `moving_structures`, `texture`):

```yaml
- name: overall
  doc: How interesting the run is, all things considered.
  zero: Nothing to see (frozen, empty, uniform noise, a trivial cycle).
  one: Worth showing to someone.
  since: 2026-12-12
  status: active          # or retired (kept, so old marks stay readable)
```

`marks.csv` (header fixed, one mark per line):

```
target,aspect,value,author,time,run,note
2n:00-100000|bacb2970…|64x64|1,overall,0.8,stepan,2026-12-12T20:15:00+00:00,example-rules:12,gliders after ~200 steps
```

- `value` in [0, 1]; `author`: `$CA_GOLD_PAN_AUTHOR`, else the login name.
- Validation (by the `mark` command and `labels check`): known, active aspect; value range;
  target parses as a trajectory key; the recipe id exists in the store.
- Aspect names follow the column-name rules (lower case, `_`), since the pivot turns them into
  columns.
- **An append-only log** (settled 2026-12-12): the commands offer set / change / remove; the
  file keeps the history (latest wins per (target, aspect, author), removal = a line with an
  empty value). `ca_gold_pan labels compact` drops superseded and removed lines, to really
  erase mistakes. Arguments: history is data (rater drift, AI raters vs. humans, what a
  result was based on); appending a line is safe with several writers (a CLI and a GUI);
  undo and crash safety. Cost: growth (~100 bytes per mark), awkward hand edits.
- "Latest" is by `time` (microseconds; the writer keeps times strictly increasing in file
  order), so SQL (which has no reliable line numbers) and Python agree; `labels check`
  reports times out of order (e.g. after a hand edit).

### 3. The `mark` command

```bash
ca_gold_pan mark example-rules:12 overall=0.8 --note "gliders after ~200 steps"   # set / change
ca_gold_pan mark --spec '{...trajectory...}' overall=0                         # without a scan
ca_gold_pan mark example-rules:12 --remove overall                             # remove
ca_gold_pan marks [--run SCAN:INDEX | --aspect A | --author X] [--log] [--json]
ca_gold_pan aspects [--json]
ca_gold_pan labels check | compact
```

(Implemented as `marks` rather than `mark list`: `mark` takes the run as a positional.)

### 4. The catalog

| View / macro | What |
|---|---|
| `runs` | all rows of all scans (`union_by_name`), plus `trajectory` (the key, computed) |
| `scans` | one row per scan from `spec.json` and `log.jsonl`: name, description, flip_sym, protocol, created, code versions, units done / total, status |
| `aspects` | the vocabulary |
| `marks_log` | `marks.csv` as written |
| `marks` | the current mark per (target, aspect, author) |
| `marks_wide` | one row per target, one column per active aspect (mean over authors), `mark_count` |
| `runs_marked` | `runs` left-joined with `marks_wide` |
| macros | derived quantities: `tail_mean(list, fraction)`, `head_mean`, `series_trend(list)`, `is_frozen(activity)`, `is_noise(state_entropy, ...)` (first guesses, tuned in M6) |

- Derived quantities are SQL, never stored: changing an idea changes a macro.
- The user's own views and macros: `$CA_GOLD_PAN_DATA/local.sql`, appended if present.
- **The form** (settled 2026-12-12, option (c)): a SQL file in this repository
  (`ca_gold_pan/sql/catalog.sql`) is the source of truth, rendered into an in-memory
  connection by every command; `ca_gold_pan catalog --db FILE` writes a DuckDB database file
  with the same views, a generated file for outside tools (regenerate it when the vocabulary
  or the code changes). Rejected: (a) alone (outside tools need more work), (b) a database
  file as the source (one writer at a time, stale view copies, binary, version-bound).

### 5. `sql` and the backend API

- Python API (`catalog.py`), what a GUI imports: `connect(data_dir) -> connection`,
  `query(sql, params, order_by, offset, limit) -> Page` with `columns` (names, types), `rows`,
  `total` (count of the unpaginated query), `offset`; plus `scans()`, `aspects()`,
  `marks(target | run)`, `set_mark(...)`, `remove_mark(...)`, `run_record(scan, index)`.
- `ca_gold_pan sql "SELECT ..."` (or `-f query.sql`): a table (DuckDB's box format), or
  `--csv` / `--json` (JSON: columns, rows, total, offset); `--page N --page-size K` (default
  page size 50, `--page-size 0` for all); the footer says `rows 51-100 of 3762`.
- `ca_gold_pan sql` without a query: an interactive prompt (Python's line editing, history in
  `$CA_GOLD_PAN_DATA/.sql_history`).
- `ca_gold_pan catalog -o FILE` writes the rendered SQL (and `--db FILE`, if (c) is chosen).

### Layout

```
ca_gold_pan/sql/catalog.sql            the catalog (templated)
ca_gold_pan/python/ca_gold_pan/
  labels.py        aspects, marks: read, validate, set, remove, current marks
  catalog.py       rendering, the connection, paginated queries; sql / catalog commands
```

### Steps

1. `labels.py`: aspects and marks, validation, set / remove, current marks (pytest).
2. `catalog.sql` and `catalog.py` (pytest: views over a tiny scan and marks; pivot columns
   from aspects; union of scans with different metrics; macros on known series; pages and
   totals).
3. `sql`, `catalog`; `mark` set / remove / list, `aspects`.
4. Docs: README, CLAUDE.md, Progress.

**Done when:** marks set on example-rules runs from the command line show in
`ca_gold_pan sql "SELECT ... FROM runs_marked ORDER BY overall DESC NULLS LAST"`, a page of a
large result prints with its total, and `--json` gives the same page as the Python API.

### Decisions

1. Target = trajectory key, run id as provenance, twins later (backlog). **Settled.**
2. Labels in `$CA_GOLD_PAN_DATA/labels/`, apart from scan data, as an append-only log
   with `labels compact`. **Settled.** Data repository: **not in M4** (own milestone).
3. Starting aspects `overall`, `moving_structures`, `texture`. **Settled.**
4. Catalog: option (c). **Settled.**
5. No `mark review` in M4. **Settled.**
6. No DuckDB UI command; our own web UI later, with M4's Python API as its backend.
   **Settled.**

## M5 in detail (2026-12-12)

Status: implemented (2026-12-12), awaiting the user's check in a browser; see Progress.
Approved with all eight decisions; the user's notes:
sorting by a column is ORDER BY over the whole result, then one page (as `query()` does);
the palette is to be revisited later (any reasonable one for now); keys must be
discoverable in the UI.

M5 is reframed: from "links" (a URL scheme opening `gc_visual` from a generated table) to
**our own web UI**, the explorer: browse scans and runs, watch runs in the page, mark them.

### Facts and what earlier work settled

- M4 is the backend: `catalog.query()` (pages with totals, `order_by`), the views (`runs`,
  `runs_marked`, `scans`, `marks*`), `labels` (set / remove marks, aspects), `run_at(index)`,
  `gc_export` (replays, `init_hash` check), `show` (starts `gc_visual`).
- The WebGL spike (Progress, 2026-12-12) showed the browser steps our rules exactly (equal to
  `ca::step`) and fast: 1024² at ~1200 steps/s on the Intel iGPU, ~27 000 on the RTX 4070,
  up to 254 states; the user saw 165 frames/s in Firefox and Chrome (display-bound).
- Initial fields come from recipes (`gc` graphs, C++): the server makes them
  (`core.initial_state`), the page steps them.
- `gc_visual`'s palette (`gc_export.PALETTE`): 10 colours for states 0..9, magenta beyond.

### Scope

In: a local web server and the `ca_gold_pan ui` command; a JSON API over M4's functions; the
pages: scans, runs table (SQL, server-side pages and sorting), run view (the WebGL viewer,
the run's metrics and time series, marks); keyboard navigation and marking through a
result; "open in `gc_visual`".
Out: remote / multi-user access; editing aspects in the UI; video export; saved queries
beyond the browser's history (later); the gallery; DuckDB UI. The old M5 items (URL scheme
handler, generated HTML table) are dropped: the UI replaces them.

### 1. Architecture

- **Server:** FastAPI on uvicorn (new pinned dependencies `fastapi`, `uvicorn`; `httpx` for
  tests), in-process with the `ca_gold_pan` package, so the API calls the M4 functions
  directly. Typed endpoints, request validation, generated API docs at `/docs`: the API is
  the contract a CLI and other clients can rely on too. Alternative: the standard library's
  `http.server` (as the spike): no dependencies, but routing, validation and errors by hand.
- **Database:** a new DuckDB connection with the rendered catalog per request (a few ms), so
  new scans, units and marks are always seen and threads share nothing.
- **Frontend:** no build step, no Node: plain ES modules, HTML, CSS, served as static files;
  small vendored libraries with their licences: **Tabulator** (MIT; tables with remote
  pagination and sorting) and **uPlot** (MIT; fast time-series plots). Works offline.
- **Layout:**
  ```
  ca_gold_pan/python/ca_gold_pan/ui/
    server.py        app, security, static files, `ui` command
    api.py           endpoints
    static/          index.html, app.js, viewer.js (WebGL, from the spike), table.js,
                     run.js, marks.js, style.css
    static/vendor/   tabulator, uplot (+ LICENSE, VERSIONS)
  ```
  The spike directory is removed once the viewer is in the UI (it stays in git history).

### 2. The `ui` command and security

```bash
ca_gold_pan ui [--port 8765] [--no-browser]
```

- Listens on 127.0.0.1 only; opens the browser (`webbrowser`) unless `--no-browser`; prints
  the URL; Ctrl+C stops it.
- The API can write marks and start processes (`gc_visual`), and any web page the user
  visits could send requests to localhost. So: a random **session token** per server start,
  in the URL the command opens, then kept in a cookie (`SameSite=Strict`, `HttpOnly`); every
  API request needs it; the `Host` header must be `127.0.0.1:<port>` or `localhost:<port>`
  (against DNS rebinding). No CORS.

### 3. API (JSON)

| Endpoint | What |
|---|---|
| `GET /api/scans` | the `scans` view |
| `POST /api/query` `{sql, order_by, offset, limit}` | a `Page` (columns, types, rows, total) |
| `GET /api/columns` | views and their columns (for the column chooser and SQL help) |
| `GET /api/run/{scan}/{index}` | the run's row (all columns), its trajectory key, marks of all authors |
| `GET /api/trajectory?key=...&size=WxH` | the rule table, state count, count_self, size, and the run's `init_hash` check result |
| `GET /api/trajectory/field?key=...&size=WxH` | the initial field, raw bytes (1 MB at 1024²) |
| `POST /api/trajectory/check` `{key, size, steps, field}` | compare a field after n steps with `ca::step` (debugging aid from the spike) |
| `GET /api/aspects` | the vocabulary |
| `POST /api/marks` `{target, values, remove, note, run}` | set / change / remove marks (`labels`) |
| `GET /api/marks?target=...` | current marks of a target, all authors |
| `POST /api/show` `{target or run, size}` | start `gc_visual` on it (as `ca_gold_pan show`) |

- Trajectories are addressed by key (`rule|init_recipe|WxH|seed`), so the viewer also plays a
  trajectory at another size or one typed by hand (a playground: rule code + recipe), not
  only scan runs.
- Errors: HTTP 400 with `{error}` (the messages of the CLI's `ValueError`s).

### 4. Pages

**Scans:** the `scans` view as a table; a click opens the runs of that scan.

**Runs table:**
- A SQL box (default `SELECT * FROM runs_marked WHERE scan = '...'`), run with Ctrl+Enter;
  history in the browser (localStorage). Presets: "unmarked runs, random order", "highest
  `overall`", "not frozen".
- Server-side pages (`query()` with offset / limit) and sorting by clicking a header
  (`order_by`), so tables of 10^6 rows stay fast.
- Column chooser (shown columns remembered per browser); time-series columns as small
  sparklines; NULL shown as empty.
- A click on a row opens the run view; the result's order is the navigation order there.

**Run view:**
- **Viewer** (the spike's shader, as a module): play / pause, steps per frame, single step,
  reset, "go to step n" (stepped fast, not drawn), current step, zoom (integer scales) and
  pan for fields larger than the window; palette: `gc_visual`'s 10 colours for states 0..9,
  generated colours beyond (up to 254), so both views of a run look the same.
- **Size override:** play the same rule, recipe and seed at another size (another
  trajectory: its key is shown, marks then go to it).
- **Run data:** the trajectory and provenance; scalar metrics in a compact table; time
  series as uPlot charts (x: time bins mapped to steps), with a marker at the viewer's
  current step.
- **Marks:** one slider (0..1, step 0.1, or empty) per active aspect, a note, Save; the
  current marks of all authors.
- "Open in `gc_visual`" (`/api/show`).

**Keyboard** (the review flow, in the GUI rather than a terminal): `j` / `k` next / previous
run of the result (the next page is fetched when needed), `space` play / pause, `0`..`9` set
`overall` to 0.0 .. 0.9 and `1` twice in a row (or `shift+1`) for 1.0, `s` save, `?` help.

### Steps

1. Server skeleton: FastAPI app, token and Host checks, static files, `ui` command; pytest
   with FastAPI's `TestClient` (requests without token or with a foreign Host refused).
2. API endpoints over M4 (pytest: each endpoint on a tiny scan; marks round trip; field
   bytes equal `core.initial_state`; `check` against `step_field`).
3. Viewer module from the spike; run view with viewer and marks.
4. Runs table (Tabulator, remote pages and sorting, column chooser), scans page, navigation
   and keys.
5. Time-series charts (uPlot), sparklines.
6. Viewer exactness test in headless Chrome when available (skipped otherwise): the page's
   field after n steps equals `step_field`, as in the spike. Docs (README, CLAUDE.md),
   Progress; remove the spike.

**Done when:** `ca_gold_pan ui` opens the explorer; the user can go from the scans page to
a sorted, filtered runs table of example-rules, open runs, watch them at 64² and at 1024²,
step through the result with the keyboard and mark runs; the marks show in
`ca_gold_pan marks` and `sql`.

### Decisions (confirmed 2026-12-12)

1. M5 becomes "our own web UI"; the URL scheme handler and the generated table are dropped.
2. Server: FastAPI + uvicorn (new dependencies) rather than the standard library.
3. Frontend without a build step: ES modules, vendored Tabulator and uPlot.
4. Security: localhost only, a session token (URL, then cookie), Host check.
5. A fresh DuckDB connection with the catalog per request.
6. Viewer palette: `gc_visual`'s colours for states 0..9, generated beyond.
7. Keyboard review flow and marking in the run view are part of M5.
8. Headless-Chrome exactness test of the viewer, skipped where Chrome isn't available.

## M5.1 in detail: marks, filters and presets in the UI (2026-12-13)

Status: implemented 2026-12-13, awaiting the user's check.

From the first use of the M5 UI.

1. **Marks panel as a grid**: one row per active aspect with the name, slider, value, a
   clear button (×), a note box and a revert button (↺, back to the saved value and note).
   Values and notes load from the author's current marks. An aspect is dirty if its value
   or its note changed; dirty rows are tinted. One Save (`s`) writes the dirty aspects
   only. A note needs a value on its aspect (no value = no mark). The API takes a note per
   aspect (`notes: {aspect: note}`); `Labels.set_marks` too.
2. **Notes in `runs_marked`**: `<aspect>_note` per active aspect (notes of all authors,
   joined by ` | `) and `mark_notes` (`aspect: note`, all of them), via `marks_wide`.
   `<aspect>_note` and `mark_notes` are reserved: no aspect or run column may take them.
3. **Filter bar** over the runs table: chips `[reduction(]column[)] op value`, column names
   suggested. The server wraps the query, `SELECT * FROM (<sql>) WHERE ...`, checks columns
   against the query's columns, takes operators from a fixed list and passes values as
   parameters.
   - numbers: `= != < <= > >=`; text: `~` / `!~` (case-insensitive regex), `=`, `!=`;
     booleans: `=`; any column: `is null`, `not null`.
   - series (lists) need a reduction: `min max mean std first last trend vn`, catalog
     macros usable from `ca_gold_pan sql` too (`series_min`, ..., `von_neumann`).
   - `vn`, the von Neumann ratio: sum of squared successive differences over the sum of
     squared deviations from the mean: about 2 for noise, near 0 for a smooth trend, near
     4 for alternating values. No Fourier coefficients (they depend on the bin size).
   - Filters are in the URL (`#/runs?sql=...&f=...`) and in the navigation state, so j / k
     in the run view walk the filtered rows.
4. "Run" (the query button) becomes "Query".
5. **Own presets**: `$CA_GOLD_PAN_DATA/queries/<name>.yaml` with `title`, `sql` (`$scan`
   is replaced by the scan opened last, as an SQL string), optional `filters`, `sort` and
   `hidden` (hidden columns; without it the global choice applies). "Save as preset..."
   saves the current view; the presets list shows built-ins and these. API
   `GET/POST /api/presets`; CLI `ca_gold_pan sql --preset NAME` (its SQL; filters and sort
   applied too).
6. Sort arrows in column headers: a vivid blue when the column is sorted.

## M6 in detail: the first corpus (2026-12-13)

Status: scans run (2026-12-13), see Progress; review (marking) by the user next.

### Facts

- Exhaustive enumeration is possible for 2 states only: 3n has 4¹⁷ ≈ 1.7·10¹⁰ tables
  (~8.6·10⁹ canonical: ~170 days of CPU and ~5 TB for one run per rule); 4n, 5n are far
  beyond. The user: 3+ states exhaustively is off the table.
- Pilot (vibe 000004): `sum9-uniform` rules are mostly high-activity (72 / 92 / 98 % of
  3n / 4n / 5n runs from fill-uniform), and the share of NoChange entries drives activity.
  The user: don't steer generation by it yet (NoChange was ad hoc; the share is not
  Langton's λ; fillers are noisy from random fields and interesting from a pixel).
- Speed ~600 runs/s (64², 1000 steps, all metrics). Parquet bytes per run: ~560 for the 2n
  enumeration, ~1.5–1.8 K for random 3n–5n rules (their values compress worse).

### Scope

1. **Scans** (descriptions `ca_gold_pan/scans/corpus1-*.yaml`), all 64², 1000 steps, 16
   time bins, all metrics, `flip_sym: cover`, recipes fill-uniform, fill-sparse, pixel-1,
   patch-5, disk-16 and their flips (9 recipes):
   - `corpus1-2n`, `corpus1-2s`: every rule (`enum`), seeds 1..3.
   - `corpus1-3n`, `-3s`, `-4n`, `-4s`, `-5n`, `-5s`: `sum9-uniform/v1` samples, one seed,
     about 0.5 GB each (1 GB per state count, split between n and s): 36k, 33k, 30k rules
     for 3, 4, 5 states.
   - The example-rules scan stays as the hand-picked reference.
2. **Columns**: `nochange_share` in `runs` (the share of NoChange entries of the rule
   code), a definition like `state_count`, so it can be filtered and sorted; reserved as an
   aspect name. Macro `activity_band(x)`: `0`, `<0.01`, `<0.05`, `<0.2`, `>=0.2`.
3. **Stratified review**: built-in preset "Review: stratified (unmarked)": unmarked runs,
   strata (state count, count_self, recipe, NoChange share in fifths, activity band of the
   last quarter), a stable random order inside a stratum; rank 1 of every stratum first,
   then rank 2, ... So the first few hundred runs cover the strata, not the common chaos.
4. **Then**: the user marks; analysis of marks against metrics is detailed once there are
   marks (which metrics separate marks per aspect, tuning `is_frozen` / `is_noise`, first
   grades).

Parked: other rule families (vibe 000004), lifetime vs field size (backlog 000004),
deterministic initial states and repeated seeds (backlog 000005).

### Decisions (2026-12-13)

(a) 2n and 2s enumerated. (b) 3+ states sampled only. (c, e) Generation unbiased
(`sum9-uniform`), review stratified; other families a research track after M6. (d) about
1 GB per state count for 3, 4, 5. (f) split between n and s. (g) recipes as above.

## M6.1 in detail: tags instead of mark values (2026-12-14)

Status: implemented 2026-12-14; real labels migrated 2026-12-15 (48 marks); see Progress.

From classifying the example rules. Mark values in [0, 1] say little: the user can't give a
meaningful value beyond "above 0.5", and has been using notes as comma-separated tag lists
(24 notes by 2026-12-14). Marks become **tags per aspect**, plus a free **comment** per run,
plus **observations** outside the protocol (another size, a later step).

### Facts

- `labels/marks.csv` (52 lines in the real data): `target, aspect, value, author, time, run,
  note`; the latest line per (target, aspect, author) wins, an empty value removes.
  `aspects.yaml`: `name, doc, zero, one, since, status`; three aspects: overall,
  moving_structures, texture.
- The catalog makes `runs_marked` from `marks_wide`: one value column per active aspect,
  `<aspect>_note`, `mark_notes`, `mark_count`, `mark_authors`, `mark_time`.
- "Reviewed" means "has a mark": the review and unmarked presets use `mark_count IS NULL`.
- A trajectory at another size is already its own target: "Show at size" opens it, and marks
  given there belong to it. Steps are not part of anything.
- Filters on lists need a reduction to a number: no way to filter a list of tags yet.

### Scope

1. **Marks: tags per aspect, no values.** A mark is the set of tags one author gives one
   aspect of one target, optionally **at a step**: key (target, aspect, author, step), where
   an empty step means the run as measured (the protocol). The latest line per key wins; an
   empty tag list removes the mark.
   - Tags: lower case letters, digits and `- . = +`, starting with a letter or digit
     (`hv-glider`, `period=2`); no spaces, commas or `_` (it would be used interchangeably
     with `-`). Input is lower-cased; spaces and `_` become `-`.
   - New log `labels/tags.csv`: `target, aspect, tags, author, time, run, step` (`tags`
     comma-separated, sorted, unique).
   - `aspects.yaml` loses `zero` and `one`: `name, doc, since, status`.
   - The verdict tag `seen` (any aspect, usually overall) marks a run as reviewed when there
     is nothing else to say. A "seen" button in the marks panel toggles it in overall
     (key `0`, shown in the button's tooltip and the key help).
2. **Comments: a separate table**, `labels/comments.csv`: `target, author, time, run, text`,
   latest per (target, author) wins, empty text removes. Why separate: comments have
   another shape (one free text per run and author, not per aspect), are not tags (not split,
   not counted in the vocabulary), and keeping them apart leaves the tags log clean for
   analysis (M7). Comments are about a trajectory, not a step: mention steps in the text.
3. **Migration**, one time, by a command (`labels migrate`, a dry run printing the result
   first):
   - every current mark becomes a mark of its aspect with tags = its note split at commas,
     trimmed, lower-cased, spaces to `-` (`fractal-filler 1` → `fractal-filler-1`); a mark
     without a note gets `seen`; values are dropped;
   - `aspects.yaml` is rewritten without `zero` / `one` (docs adjusted);
   - the old `marks.csv` is renamed `marks-v1.csv` and kept as history; nothing reads it.
4. **Catalog.**
   - `marks_log`, `marks` (current) over `tags.csv`, with `tags` as `VARCHAR[]` and `step`;
     `tags_long`: one row per (target, aspect, author, step, tag), for counting;
     `tag_vocabulary`: tag, aspect, count of targets.
   - `comments` (current), `comments_log`.
   - `marks_wide` / `runs_marked` per trajectory, marks without a step only: one column per
     active aspect, the **list** of its tags (all authors, sorted, unique); `tags`: all tags
     of all aspects; `comment` (all authors, `author: text`, joined by ` | `);
     `observations`: the other marks related to the trajectory, i.e. marks at a step on it,
     and marks on the same rule, recipe and seed at other sizes, as text such as
     `chaotizes (500x500, step 1300)`; `mark_count`, `mark_authors`, `mark_time` as now
     (a run with only a comment is not "marked").
   - Reserved names: `tags`, `comment`, `observations` instead of `<aspect>_note`,
     `mark_notes`.
5. **Filters on lists of text.** `texture ~ maze`, `tags ~ glider`: `~` / `=` hold if any
   element matches, `!~` / `!=` if none does. Lists of numbers still need a reduction or an
   element.
6. **Run view.**
   - Marks grid, one row per aspect: name, its tags as chips (× removes one), an input adding
     tags (Enter or comma; suggestions from the tags already used in that aspect, then in
     others), ↺ revert. An aspect is dirty when its tag set differs from the saved one.
   - A comment box under the grid, dirty like an aspect. One Save (`s`) writes dirty
     aspects and the comment; leaving a run saves as now.
   - **Observation selector** above the grid: "the run as measured" (default) or "at step
     N" (the viewer's step), and existing observations of this trajectory. The grid edits
     the marks of the selected one. When the viewer is past the measured steps, a hint
     offers switching to "at step N"; switching is explicit, not automatic, so tags never
     land on a step by accident.
   - "Other observations" list: the related marks (other sizes of the same rule, recipe and
     seed; steps), each a link opening that trajectory at that step (`#/view?key=...&step=N`
     goes to the step on load).
   - A "seen" toggle button (key `0`) adds or removes `seen` in overall; the digit keys of
     values go; `s` saves.
7. **Table and presets.** Tag columns show as text lists. Presets: `highest-overall` goes,
   `noted` becomes "Tagged (latest first)", plus "Commented"; review and unmarked stay
   (`seen` counts as marked). Filter placeholder examples with tags.
8. **CLI and API.**
   - `ca_gold_pan mark RUN texture=maze,islands overall=seen [--step N] [--comment TEXT]`,
     `--remove ASPECT`; `marks` lists tags, `--comments`; `tags` lists the vocabulary with
     counts.
   - `POST /api/marks {target, run, step, tags: {aspect: [..]}, remove: [aspect],
     comment: text|null}`; `GET /api/marks?target=` gives marks, comments and related
     observations; `GET /api/tags` the vocabulary.
9. **Docs and tests.** README, CLAUDE.md, labels docstring; tests of the log (keys with
   steps, removal, tag normalization), migration (on a copy of today's 52-line log
   pattern), views, list-of-text filters, API, the run view (headless Chrome test).

### Steps

1. `labels.py`: tags log, comments log, aspects without zero / one, migration; tests.
2. Catalog views and list-of-text filters; tests.
3. CLI and API; tests.
4. Run view (grid of chips, comment, observation selector, related observations, keys) and
   table / presets; Playwright over a copy of the real labels.
5. Migrate the real labels (dry run shown to the user first); docs; Progress.

### Decisions (2026-12-14)

(a) Values are dropped entirely, overall included. (b) Aspects stay, as input slots; tags are
free per aspect with suggestions, searchable across aspects. (c) Reviewed = the verdict tag
`seen`, not a separate flag. (d) Other sizes via their own trajectories, linked as related
observations; an optional step on marks, instead of a notation inside tags. (e) A free
comment per run and author, in a separate table (`comments.csv`).

Confirmed with changes (2026-12-14): `seen` gets a visible toggle button (key `0`); no `_`
in tags (typed `_` becomes `-`); step observations switched explicitly, with a hint.

## M6.2 in detail: one aspect per tag (2026-12-19)

Status: implemented 2026-12-19; see Progress.

Decided by the user: every tag belongs to exactly one aspect. Now nothing enforces it: the
glossary has `aspects` (a list), the run view suggests tags of all aspects (own first) and
accepts any tag in any aspect, and `set_marks` checks only the tag alphabet.

### Facts

- The real glossary: 93 entries, each with `aspects` of exactly one value; since the
  2026-12-19 clean-up, no tag is used outside its glossary aspect.
- Ways a tag gets into an aspect: the run view (`POST /api/marks`), `ca_gold_pan mark`,
  `labels rename-tag` (rename, `--to-aspect` move), the migration (done).
- A new tag typed in the run view has no glossary entry until `labels glossary
  --add-missing`.

### Scope

1. **Glossary: `aspect`**, one value, required in every entry (instead of `aspects`). An
   entry with `aspects` is rejected ("one aspect per tag: write aspect: X"). The real
   glossary is converted once by a throw-away script (no migration option: one user, and
   such options go stale; see backlog 000008). `--add-missing` writes `aspect:` from where
   the tag is used. Catalog: the `glossary` view's `aspects` list becomes `aspect`.
2. **A tag's aspect** ("owner"), one rule used everywhere: the glossary's `aspect` if the
   tag has an entry, else the aspect of its current marks (a new tag owns nothing until
   first used).
3. **Enforced when writing** (`Labels.set_marks`, so the run view, the API and `mark` all
   get it): a tag owned by another aspect is refused: "'maze' is a texture tag".
   Genuinely new tags (no entry, no marks) are accepted in any aspect, which makes it their
   owner; the same new tag in two aspects of one write is refused. Ownership by usage is
   judged on the state after the write (removing a tag from one aspect and adding it to
   another in one save is fine).
4. **`labels check`** reports tags used in more than one aspect and tags used outside
   their glossary aspect (from old data or hand edits of the glossary or tags.csv).
5. **`labels rename-tag`** keeps one aspect per tag:
   - `--to-aspect B` moves every use of the tag (`--aspect` becomes a check that all uses
     are in that aspect) and sets the glossary entry's `aspect: B`;
   - a rename onto an existing tag of another aspect (`bomb` in dynamics to `bubble` in
     moving_structures) is refused, with a hint to add `--to-aspect`;
   - the dry run shows the glossary change too.
6. **Run view:**
   - each aspect's suggestions list only the tags it owns;
   - a tag owned by another aspect, entered (Enter or comma; never while typing, so `foo`
     of another aspect doesn't interrupt typing `foo-bar`) in the wrong row, goes to its
     own aspect's row instead, without asking; a chip flying there (~0.5 s) shows where
     it went. Unsaved tags count too: a new tag typed in one row and then in another goes
     to the first. An owner that is retired (takes no marks): refused with a message;
   - the owners come from `GET /api/tags` (each tag with its `aspect` from the glossary or
     from usage), reloaded after a save, so a tag new in one aspect is refused in the
     others right away.

Not in scope: the tag cloud navigator (a pop-up per aspect): it waits for the relations
design (backlog 000007); recorded there as a follow-up.

### Steps

1. `labels.py`: `GlossaryEntry.aspect`, parsing, `tag_owners()`, the check
   in `set_marks`, `check()`, `rename-tag` rules, `--add-missing` with `aspect`; catalog
   view; tests.
2. API and run view: owners in `/api/tags`, suggestions per aspect, refusal while typing;
   tests, Playwright.
3. Convert the real glossary (throw-away script; diff checked), README, Progress; backlog
   000008 (remove the stale `labels migrate`; data format versions).

### Decisions (confirmed 2026-12-19)

- (a) `aspect` required in every glossary entry.
- (b) Enforced in `set_marks` (run view, API, CLI alike).
- (c) `rename-tag --to-aspect` moves all uses and updates the glossary; no partial moves.
- (d) A tag entered in the wrong row of the run view moves to its own aspect without
  asking (visual feedback: the chip flies there), rather than being refused.
- No `--migrate` option: a one-off conversion (user's correction).

## M7.1 in detail: metrics against tags (2026-12-19)

Status: implemented 2026-12-20; see Progress. Exploration came first (vibe 000006), which
changed points 2 and 3 below (comparisons within a start, feature coverage).

The first part of M7 (vibe 000005, steps 2 and 4 there): which metrics go with which tags.
The tagged example-rules scan is the input; tagging more by hand is too slow, so the
approach has to work with the tags there are (automatic tagging, e.g. by computer vision,
may come later and reopen decision (b)).

### Facts

- example-rules: 3762 runs, 175 tagged: 88 with specific tags, 87 with only `seen`.
- 94 tags in 5 aspects; half of them have fewer than 5 runs (dynamics 30 tags, 15 with ≥5
  runs; texture 27/17; periods 18/5; moving_structures 15/4; overall 4/3).
- Runs with tags per aspect (all marks): overall 114, dynamics 107, texture 100,
  moving_structures 57, periods 47. Only 4 marks carry a step, so marks say nothing about
  when in a run a thing happens.
- Metric columns (`columns.yaml`): 15 series of 16 time bins, 23 scalars, 5 fixed-length
  columns (`spatial_corr_final` 5, `lag_activity` 8, `temporal_mi_final` 4,
  `period_hist_final` 9, `euler_final` per state). Several can be null (no cycle,
  constant series, not measured).
- Runs of one rule (recipes, seeds, sizes) are not independent; the example rules were
  chosen for being interesting, so results tell interesting behaviors apart, not
  interesting rules from random ones.

### Scope

1. **Features**, one row per run of a scan, computed in Python (numpy) from the catalog:
   - scalars as they are; fixed-length columns element by element;
   - per series, over the whole run: mean, trend (`series_trend`), von Neumann ratio;
   - per series, a **two-phase fit**: the split bin that best divides the series into two
     flat parts (least squares, each part at least one bin), giving the split time (as a
     fraction of the run), the level before, the level after, and the share explained
     (1 − residual ÷ total sum of squares; 0 no change, 1 a clean step). This finds where
     phases like `fast-drain` then `still` change, rather than assuming a boundary;
   - a null (not applicable) becomes its own feature `X_present`, and X is ranked among
     the runs that have it;
   - every feature as a percentile rank within its state count, over all runs of the
     scan (not only tagged ones), since raw scales differ between state counts.

   About 160 features. Raw bins and means over thirds are not features; they appear only
   in the diagnostic of step 3.
2. **Which runs take part, per tag T** (aspect A):
   - positives: runs with T (at any step);
   - negatives: runs with some other tag of A but not T;
   - everything else is unknown and left out: untagged runs (not seen), and runs with no
     tag in A (an empty aspect means "not looked", not "nothing there");
   - so every comparison is "T against the other tags of its aspect". For `overall`, the
     87 `seen`-only runs are negatives of `interesting` and `cool`.
   - marks of trajectories outside the scan (other sizes) take no part: they have no
     records.
   - **within a start** (vibe 000006): tags depend heavily on the initial state
     (`fractal` almost only on `pixel-0-on-1`, `fast-drain` only on `fill-uniform`), so
     AUC is computed within each start and pooled by pairs; shuffles stay within starts.
     Within a start each rule appears about once, so runs are close to independent and
     the bootstrap over rules matters less.
3. **The tag report**, a command writing one self-contained HTML file:
   - per tag: runs and distinct rules; the features separating it best, by AUC (area under
     the ROC curve: the chance that a random positive ranks above a random negative),
     ranked by |AUC − 0.5|, with direction, an interval from a bootstrap over rules (not
     runs), and a small strip plot of positives against negatives;
   - a chance level per tag: the best |AUC − 0.5| over all features when T is shuffled
     among the runs taking part (by rule), so that with ~160 features a lucky one is not
     taken for a finding; tags with fewer than 5 runs or 3 rules are flagged;
   - a feature counts for a tag only if it covers at least 60 % of the tag's pairs
     (otherwise features defined for few runs win by chance); per tag, the starts its
     runs come from;
   - `periods` shown apart, as viewing hints rather than behaviors;
   - a feature × tag table of |AUC − 0.5|: which tags each metric separates (help in
     understanding the metrics, next to `doc/metrics.md`);
   - a diagnostic "did the reductions lose anything": per tag, the best reduced feature
     against the best raw bin and the best third-mean, each against its chance level. A
     tag where raw bins clearly win points to a missing reduction;
   - run lists link to the run view of `ui` (base URL an option).
4. **Tag similarity** (a section of the same report; input to backlog 000007):
   - co-occurrence: pairs of tags on the same runs (Jaccard index of their runs);
   - metric profiles: per tag, the mean rank of its runs per feature; the closest pairs
     of profiles, across aspects too;
   - pairs close in metrics yet never on the same run, and pairs often together but far
     apart in metrics, listed separately.

Not in scope: the gap report (pairs of runs tagged differently but close), "similar runs",
the map, mutation neighborhoods (later parts of M7); finer early time bins (a C++ metrics
change; only if the report shows fast phases poorly separated); `case_of` relations
between tags (backlog 000007; only if sparse tags blur the report).

### Steps

1. `features.py`: the feature table (two-phase fit, null indicators, ranks per state
   count); tests on synthetic series (a clean step, a constant, a trend); timing on a
   corpus scan.
2. Statistics: runs taking part per tag, AUC, bootstrap over rules, shuffle chance
   level, profiles and co-occurrence; tests on synthetic tags with known separations.
3. The report command and its HTML (plain HTML, inline SVG, a little JavaScript for
   sorting tables; no server needed); CLI test.
4. Run it on example-rules and read it with the user; README, Progress.

### Decisions (2026-12-19)

- (a) Series reductions: mean, trend, von Neumann ratio and the two-phase fit; raw bins
  and thirds only in the diagnostic (user: dumb reductions miss time scales; phase
  boundaries are not known in advance).
- (b) Untagged runs are not seen and take no part; an aspect without tags on a seen run is
  unknown, not negative; no "looked, nothing here" tags (user: hand tagging is too slow;
  revisit if automatic tagging comes).
- (c) Steps 1–4 of the earlier sketch; the gap report and "similar runs" later.
- (d) Relations between tags (backlog 000007) deferred.

Settled when starting (2026-12-20, the defaults proposed):

- (e) The command: `ca_gold_pan report tags --scan NAME [-o FILE] [--json]`.
- (f) One scan per report (ranks within the scan); several scans later if needed.
- (g) Features computed on demand, not stored (a 324k-run corpus scan takes ~11 s); not
  exposed to SQL for now.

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

**2026-12-11, M3 implemented** (commits `a296212` .. this one):

- `scan_spec.py`: the description schema (one table of `Field`s) drives the strict parser and
  the annotated template (`scan template`, `ca_gold_pan/scans/TEMPLATE.yaml`, kept equal by a
  test); resolution into `spec.json`; index layout v1 (`runs(start, stop)`, `run_at(index)`
  with the reason for gaps); `expected_runs`.
- `scan.py`: units, Parquet (pyarrow, zstd 3, schema from the registry), `log.jsonl`, a lock
  against two processes running one scan, a spec-hash check on resume, progress with ETA,
  Ctrl+C; `scan start [--dry-run] | resume | list | info | template`; `gc` / `show --run`.
- Examples: `example-rules.yaml`, `2n-exhaustive.yaml`, `3n-uniform.yaml`; registry columns
  `scan` (59) and `run_index` (60); pyarrow 26.0.1 and duckdb 2.0.1 pinned.
- The C++ tool is gone (`main.cpp`, `scan.cpp`, `scan_config.cpp`, tests, `configs/`); yaml-cpp
  stays linked: `recipe.cpp` uses it.
- Checks: index order equals `run`'s expansion for all three `flip_sym` modes; rows equal
  `run` records; interrupted (Ctrl+C mid-unit) + resumed equals uninterrupted, with different
  thread counts (pytest); the example-rules scan (3762 runs, 17 s), interrupted with SIGINT
  after 3 of 8 units (`--unit-slots 500`) and resumed, has exactly the rows of an
  uninterrupted one; `2n-exhaustive` ran in 7 min (207 522 runs, ~490 runs/s, 7 units,
  116 MB, ~560 bytes per run), every run index once.
- A note for testing interruption by hand: a process started with `&` from a non-interactive
  script ignores SIGINT (inherited), so `kill -INT` doesn't stop it; send it from an
  interactive shell, or press Ctrl+C.

Decisions made while implementing:

- **Every key of a description is required** except `description`, following the "everything
  specified" principle (vibe 000002, Session 6); the template shows sensible values.
- **YAML 1.2 booleans** in descriptions: PyYAML follows YAML 1.1, where `off` is false, which
  broke `flip_sym: off`; descriptions are read with a loader that knows only `true`/`false`.
- Unit size and a unit limit are hidden options (`--unit-slots`, `--max-units`) for tests.
- `--dry-run` also times a short batch (2 runs per thread) for an estimate; it may add
  `~flip` recipes to the store (not a scan).
- Compaction of unit files: in the backlog (`backlog/000002_compact-scan-units.md`, low).

**2026-12-12, M4 implemented** (commits `1c58a53` .. this one):

- `labels.py`: the vocabulary (`aspects.yaml`, strict; defaults `overall`,
  `moving_structures`, `texture` written at the first mark; names may not clash with run
  columns or catalog names), the marks log (`marks.csv`, append under a lock, times in
  microseconds kept strictly increasing), current marks, removal, `compact`, `check`.
- `ca_gold_pan/sql/catalog.sql` + `catalog.py`: views `runs` (+ `trajectory`), `scans`,
  `aspects`, `marks_log`, `marks`, `marks_wide`, `runs_marked`; macros `series_tail`,
  `series_head`, `tail_mean`, `head_mean`, `series_trend`, `is_frozen`, `is_noise`;
  `$CA_GOLD_PAN_DATA/local.sql` appended; `query()` returns a `Page` (columns, types, rows,
  total, offset, limit) with a JSON form; `write_db()` for `catalog --db`.
- Commands: `mark`, `marks`, `aspects`, `labels check | compact`, `sql` (query, `-f`,
  interactive prompt with pages, `--csv` / `--json`, `--page`, `--page-size`, `--order-by`),
  `catalog [-o FILE] [--db FILE]`.
- Backlog: `backlog/000003_marks-for-twins.md` (decision 1).
- Checks (pytest, 23 new tests): views on an empty data directory; two scans with different
  metric lists united; `trajectory` equals `Trajectory.key`; `scans` units and status equal
  `ScanSpec.units` and `scan.status` (finished, partial); marks views equal
  `Labels.current()`; aspect columns follow the vocabulary; macros on known series; pages and
  totals; the CLI end to end, including the prompt with scripted input. On a copy of the
  example-rules scan: marks set from the command line show in `runs_marked`, a `--db` file
  opens read-only in DuckDB with the same views. Of the 3762 example-rules runs,
  `is_frozen` holds for 2319 and `is_noise` for 158 (64 both: frozen random fields), so the
  macros need tuning in M6 as planned.

Decisions made while implementing:

- **No PIVOT:** `marks_wide` uses `avg(value) FILTER (aspect = '...')` per active aspect,
  generated from the vocabulary; simpler than DuckDB's PIVOT, which needs the value list in a
  view anyway.
- **Empty sources:** where files don't exist yet (no scans, no marks), the catalog renders
  typed empty sources (for `runs`: every active registry column), so the views always exist.
  A `--db` file renders the state at the time it is written; regenerate it after the first
  scan or mark.
- **Latest by time, not line:** DuckDB's CSV reader gives no reliable line numbers, so
  "latest" is the `time` column; the writer keeps times strictly increasing, `labels check`
  reports violations (e.g. after hand edits).
- **The `scans` status** in SQL follows `scan.status()`; log times have whole seconds, so
  ties in the last event go to the later kind (start/resume < unit < interrupted < finished).
- The total row count of a page runs the query a second time (`count(*)` over it); fine at
  today's sizes.

**2026-12-12, M5 spike: CA stepping in a web page (WebGL2)** (`ca_gold_pan/spikes/webgl/`)

Question: can our own UI show runs natively in a browser, exactly and fast: 1024² at
hundreds of steps per second, rule tables up to 254 states (2278 entries)?

- Approach: field in two `R8UI` textures (ping-pong), a fragment shader per step (9
  `texelFetch` on the torus, sum, table lookup, NoChange keeps the state), the table as an
  `R8UI` texture 256 wide with the 1D table wrapped into rows (WebGL2 guarantees 2048 texels
  per side only), a palette shader for display. Inputs from a small Python server; a new
  binding `step_field(code, field, steps)` (`ca::step` on a torus) is the reference.
- **Exact:** after 1000 steps the page's field equals C++ cell for cell, on both GPUs, for
  example-rules:3500 (5 states) at 64² and 1024², random rules with 2, 10 (count_self) and
  254 states at 1024², 254 states at 1000×600 (not a power of two) and a 1×7 torus.
- **Speed** (headless Chrome 158, ANGLE on OpenGL, no display; steps/s):

  | Field | States | Intel iGPU (Raptor Lake) | RTX 4070 Laptop |
  |---|---:|---:|---:|
  | 1024² | 2 | 1 310 | 17 800 |
  | 1024² | 10 | 1 200 | 26 600 |
  | 1024² | 254 | 1 170 | 29 700 |
  | 2048² | 10 | 314 | 10 100 |
  | 4096² | 10 | 100 | 2 080 |

  The state count costs nothing (the table lookup is one fetch). For comparison, C++ `ca::step` on
  one CPU thread: 350–1300 steps/s at 1024².
- Not measured: display at 60 frames/s while stepping (no screen in headless mode; the page
  shows steps/s and frames/s when played); Firefox; WebGPU (not needed).
- Conclusion: feasible and fast; the viewer of our own UI can run in the browser, with
  initial fields from the server (recipes are `gc` graphs evaluated in C++).
- Headless Chrome with `--use-angle=vulkan` crashed the GPU process here; `--use-angle=gl`
  works. On this hybrid-graphics laptop Chrome picks the Intel GPU unless PRIME offload is
  requested.

**2026-12-12, M5 implemented: our own web UI** (commits `f9fc707` .. this one):

- `ca_gold_pan ui`: FastAPI on uvicorn at 127.0.0.1; a session token per start (URL, then
  a `SameSite=Strict`, `HttpOnly` cookie), `Host` check, no CORS; API docs at `/docs`.
- API (`ui/api.py`): session, scans, query (pages; `sort` = ORDER BY over the whole result),
  columns, run, trajectory (+ field bytes, + check against `step_field`), recipes, aspects,
  marks (get / set / remove), show (starts `gc_visual`); a self-test pair for tests.
- Pages (`ui/static/`, ES modules, no build step; Tabulator 6.7.1 and uPlot 1.6.32 vendored
  with licences, integrity checked against the npm registry): scans; runs (SQL box, presets,
  remote pages and sorting, column chooser, sparklines); run view (the spike's viewer as a
  module: play, steps per frame, step, reset, go to step, zoom / fit / pan, state under the
  cursor, another size, check against C++; metrics with uPlot charts and the viewer's step;
  marks with sliders and keys; j / k through the result); playground; a key help overlay
  (`?`) and keys in tooltips.
- `gc_export.write_show_file`, `cli.start_gc_visual` shared by `show` and the API.
- The spike directory is removed (in git history: `cbe551f`).
- Checks: `tests/test_ui.py` (security, every endpoint on a tiny scan, marks round trip,
  `show` with a fake `gc_visual`, and the viewer in headless Chrome with software WebGL
  (SwiftShader): 4 cases incl. 254 states equal `ca::step`). By hand with Playwright driving
  Chrome over a copy of the example-rules scan: scans → runs → sort by `activity_mean`
  descending gives run 3500 first (whole-result order) → run view (init_hash ok) → `7`, `j`
  saves the mark, `Shift+1`, `s`, `k` shows the saved value → play, check against C++ at the
  reached step and at step 1000 (equal) → help overlay → 1024² view → playground; no console
  errors.

Decisions made while implementing:

- **Large integers reach JavaScript as strings:** `init_hash` (u64) exceeds 2^53, so a JSON
  number would be rounded in the page (this showed up as a false "init_hash mismatch"). The
  UI's API sends integers beyond 2^53 as strings; the init_hash check takes the run id and
  reads the hash on the server.
- **Unsaved marks are saved when leaving a run** (j / k, links), so the review flow is
  "press a digit, press j".
- `httpx2` instead of `httpx` for FastAPI's test client (Starlette deprecates `httpx`).
- Time-series charts plot each bin at its last step (pooled bins span the bin; good enough
  for orientation).
- Fit zoom: integer scales when the field is smaller than the view, any fraction when larger.

**2026-12-12, M5 follow-up (the user's first use):**

- Playback speed: an interval between updates in ms, as in `gc_visual` (default 40 ms = 25
  updates/s; 0 = every display frame); `,` / `.` double / halve it; "steps/frame" became
  "steps/update".
- Columns popup: right-aligned with its button and kept inside the window.
- Sorting kept the table's horizontal scroll at 0 (Tabulator resets it on new data): the
  page saves and restores it.
- Back in the table from a run ("back to the table" or *Runs*): the same query keeps its
  sort, opens the page of the last viewed run (after j / k too), highlights that run and
  restores the horizontal scroll.
- Checked with Playwright: ~25 updates/s at the default interval; popup inside a 1400×900
  window; scroll unchanged after two sorts; run 104 opened on page 3, j j, back: run at
  position 106 highlighted and in view, page 3, sort and scroll restored; the *Runs* link
  the same.

**2026-12-13, M5.1 (marks, filters and presets in the UI):**

- Marks grid with a note and ↺ revert per aspect, dirty aspects tinted, one Save writing
  only the dirty ones; notes load with the marks (the old single note box was emptied after
  saving and never loaded). API and `Labels.set_marks` take a note per aspect.
- `runs_marked` has `<aspect>_note` and `mark_notes`; aspect names ending in `_note` are
  refused.
- `filters.py`: the filter syntax, checked against the result's columns, values as
  parameters; macros `series_min/max/mean/std/first/last`, `von_neumann`. On example-rules
  `von_neumann(activity)` puts 2257 of 3762 runs near 1.07 = 16/15: runs dying after the
  first bin (one drop in 16 bins).
- `presets.py`: built-ins moved from `table.js`; own presets in `queries/*.yaml`;
  `GET/POST /api/presets`; `ca_gold_pan presets`, `sql --preset/--scan/--filter`.
- Runs page: filter bar (chips, column suggestions, bad filters stay in the box with the
  error), "Query" button, "Save as preset...", vivid blue sort arrows.
- Tests: `test_filters.py` (parser, macros, filters, presets, the commands), API tests of
  notes, filters and presets; 110 Python tests pass. Playwright over a copy of the data:
  filters (1650 rows for `state_count = 3`, 332 with `mean(activity) > 0.1`), the error of a
  bad filter, the preset file, per-aspect notes in marks.csv, dirty / revert / save,
  notes loaded after j / k, filters kept by the back link and the run position "1 / 332",
  a filter on `overall_note`, the preset restoring filters and sort.

**2026-12-13, M6 scans (the first corpus):**

- `corpus1-{2n,2s,3n,3s,4n,4s,5n,5s}` run with code `d05392da9277` into the real data
  directory, sequentially, 12:55-14:50 (1 h 55 min, 370-480 runs/s, below the ~600 runs/s
  of the pilot; cause not investigated).
  All finished, every unit written.

  | scan | runs | units | size |
  |---|---|---|---|
  | 2n | 266814 | 9 | 161 MB |
  | 2s | 800442 | 25 | 478 MB |
  | 3n / 3s | 324000 each | 5 | 355 / 367 MB |
  | 4n / 4s | 297000 each | 5 | 348 / 351 MB |
  | 5n / 5s | 270000 each | 5 | 358 / 358 MB |

  2.85 M runs, 2.8 GB. The 3-5 state scans came out at ~0.36 GB each, under the 0.5 GB
  aimed at (the pilot's bytes per run overestimated); 2.1 GB for 3-5 states rather than 3.
  Topping up is cheap: a second scan per state count over the next index range.
- Share of runs by tail activity (`tail_mean(activity, 0.25)`): zero 41 / 38 / 18 / 17 /
  9 / 8 / 5 / 5 %, at least 0.2: 30 / 38 / 66 / 70 / 86 / 88 / 94 / 94 % (2n ... 5s). More
  states, hotter and less often dead, as the pilot showed.
- Strata of the review preset per scan (recipe x no-change fifth x activity band): 195 /
  213 / 165 / 167 / 135 / 135 / 116 / 119. `sql --preset review --scan corpus1-3n` takes
  2.3 s over 324k runs.

**2026-12-13, M6 usability (from reviewing the corpus):**

- `ca_gold_pan/doc/metrics.md`: every metric, its definition, columns, reading and typical
  values on corpus1-3n.
- Rows open from the `run` (`SCAN:INDEX`) or `target` columns too, so the *Marks* preset
  opens runs (it never could: `marks` has neither `run_index` nor `trajectory`).
- Sorting is total: `catalog.query` appends `scan, run_index` (or all scalar columns) to the
  ORDER BY. DuckDB's sort is not stable, so ties came back in another order on the next
  request, and pages and `j` / `k` disagreed.
- The table page stays alive, hidden, while runs are viewed; back shows it without a query
  (under 400 ms headless, versus a full query before), on the last viewed run's page,
  fetching that page again only if `j` / `k` left it or marks were saved. The router waits
  for a leaving run view to save its marks.
- Run view: controls above the field, the field filling the window's height.
- Playwright over a copy of the data (example-rules): ties sorted by run_index and the same
  page twice; controls above the field; row 48, `j` x3 with a mark, back: page 2, run 51
  highlighted and in view, one page fetched; back from page 1: no query; Marks preset opens
  a run and `j` walks it; the browser's Back returns to the table; no page errors.

**2026-12-14, M6.1 (tags instead of mark values):**

- `labels.py`: marks are tag sets per (target, aspect, author, step) in `labels/tags.csv`;
  comments per (target, author) in `labels/comments.csv`; `aspects.yaml` without zero / one;
  tags normalized (lower case, spaces and `_` to `-`, alphabet `a-z 0-9 - . = +`);
  `related_marks` (steps on the target, other sizes of the same rule, recipe and seed),
  `vocabulary`; `migration()` / `migrate()` from `marks.csv` (notes split at commas, no note
  → `seen`, values dropped, `marks.csv` kept as `marks-v1.csv`). Old files make commands
  ask for `labels migrate`.
- Catalog: `marks_log` / `marks` with `tags VARCHAR[]` and `step`, `tags_long`,
  `tag_vocabulary`, `comments_log` / `comments`, `marks_by_base`; `runs_marked` with a tag
  list per aspect, `tags`, `comment`, `observations` (e.g. `texture: chaotizes (64x64, step
  1300) | overall: chaotizes (500x500)`).
- Filters on lists of text: `~` / `=` any element, `!~` / `!=` none.
- CLI: `mark RUN aspect=tag,tag [--step N] [--comment TEXT] [--remove ASPECT]`, `marks
  [--tag T] [--comments]`, `tags`, `labels migrate [--apply]`. API: `POST /api/marks
  {target, run, step, tags, remove, comment}` returning the target's labels, `GET
  /api/marks` (marks, comments, related), `GET /api/tags`.
- Run view: observation selector ("the run as measured" / steps / "at the viewer's step"),
  a hint past the measured steps, per aspect tag chips with suggestions from tags in use,
  ↺ revert, a comment box, a "seen" button (key `0`), related observations as links
  (`#/view?key=...&step=N` opens at the step). Presets: tagged, commented, observed, tags;
  highest-overall and noted gone.
- Tests: 114 pass (labels rewritten: tags, comments, steps, related, migration; views;
  CLI; API). Playwright over a migrated copy of the real labels: chips loaded, a tag typed
  and normalized, seen by button and key, comment, save and stored, revert, the hint past
  1000 steps and an observation at 1300 saved by Enter, back to the run as measured,
  opening at a step, the related 500x500 link, `tags ~ fine` in the table; no page errors.
- Dry run on the real labels: 48 current marks become tags (e.g. `fractal-filler 1` →
  `fractal-filler-1`); applied 2026-12-15 on the user's go: 48 marks on 41 trajectories,
  `labels check` ok.

**2026-12-16, tag glossary and renaming tags (after M6.1):**

- `labels/glossary.yaml` (tag, doc, optional aspects, see, renamed_from), hand-edited;
  `labels glossary [--add-missing]`; `labels check` notes missing entries and empty docs;
  number-like tags must be quoted. Catalog view `glossary`; `tag_vocabulary` gains `doc` and
  an example `run` / `target` (a row of the "Tags in use" preset opens it); preset
  `glossary`. Run view: docs as tooltips on chips and labels of the tag suggestions.
- `labels rename-tag OLD [NEW] [--aspect A] [--to-aspect B] [--apply]`: renames and / or
  moves a tag in all current marks (authors, runs, steps kept), and in the glossary
  (renamed_from, merge into an existing entry, see references follow).
- The user's glossary created with empty docs for the 98 tags in use (on request).
- Tests: 125 pass. Playwright over a copy of the real labels with one doc: chip tooltip,
  suggestion labels, both presets, a tag row opens its example run; no page errors.

**2026-12-19, labelled trajectories without a scan run; glossary clean-up:**

- View `unscanned_trajectories`: trajectories with marks or comments but no run in any scan
  (e.g. marked after "Show at size"), spec columns from the key (init_name from the recipe
  store, view `recipe_names`); found by an anti-join on the spec columns (no slowdown
  measured on 2.85 million runs). `runs_marked` unites them with `runs` (scan, run_index and
  metrics NULL), so tag filters, the glossary's runs-with-tag tables and queries without a
  scan condition include them; scan presets don't. Preset `unscanned`; its rows open the
  trajectory view, `j` / `k` walk them.
- The user's labels: tags moved to their glossary aspects (proliferator, oscillator,
  partition, fractal, multiplex, rich-dynamics), serpinsky renamed sierpinski, typos fixed,
  see_also added where docs named a tag. Relations between tags: backlog 000007.

**2026-12-19, M6.2 (one aspect per tag):**

- Glossary entries have `aspect` (required) instead of `aspects`; the old key is refused.
  `Labels.tag_owners()` (glossary, else usage); `set_marks` refuses a tag of another aspect
  (judged on the state after the write, so moving a tag in one save is fine), and the same
  new tag in two aspects of one write; `check()` reports tags used in several aspects or
  outside their glossary aspect, and unknown glossary aspects. `rename-tag`: all uses
  (`--aspect` is a check), `--to-aspect` also sets the glossary aspect, renaming onto a
  tag of another aspect needs `--to-aspect`; the dry run prints the glossary change.
  `--add-missing` writes `aspect:` from usage. `/api/tags` gives each tag's `owner` and
  lists glossary tags not in use.
- Run view: each aspect suggests its own tags; a tag of another aspect (or an unsaved new
  tag of another row) entered with Enter or a comma goes to its own row, a chip flying
  there for 0.5 s; typing is never interrupted; owners reloaded after a save.
- The real glossary converted by a throw-away script (93 entries; only the `aspects` lines
  and the header changed); `labels check` ok. Backlog 000008: remove the stale
  `labels migrate`; data format versions once there are more users.
- Tests: 131 pass. Playwright over a copy of the real labels: suggestions per aspect
  (disjoint), typing `maze` in dynamics not interrupted (`maze-like` stays), Enter moves
  `maze` to texture with a flying chip, an unsaved new tag typed again goes to its row,
  after save the new tag is suggested only in its aspect and moves back; no page errors.

**2026-12-20, M7.1 implemented: metrics against tags.**

- Exploration first (vibe 000006): tags depend strongly on the start, so comparisons stay
  within a start; features defined for few runs need a coverage rule. Two metrics the
  exploration points to are parked: moving object detection (backlog 000009, with the
  user's view: patch starts of the per-rule protocols, `rich-dynamics` runs, objects that
  leave traces) and connected components (backlog 000010; CPU and GPU, a state reduction
  for many-state rules).
- `features.py`: the feature table of a scan (159 features for example-rules; series reduced
  to mean, trend, von Neumann ratio and a two-phase fit; ranks within start, state count
  and size), read through Arrow; 0.25 s for example-rules, 11 s for a 324k-run corpus scan.
- `tagstats.py`: comparisons per tag (negatives within the aspect), AUC over pairs of the
  same start, coverage ≥ 60 %, chance level and p from shuffles within starts, intervals from
  a bootstrap over rules, distinct best features (|r| ≤ 0.9), the reductions check against
  raw bins and thirds, tag similarity (shared runs, profiles).
- `tag_report.py` and `ca_gold_pan report tags`: one self-contained HTML file (summary, per
  tag details with strip plots and run links, reductions check, feature × tag table,
  similarity) or `--json`.
- On example-rules: 63 tags with two runs or more on each side, 34 separated (p < 0.05), 26
  of the 36 with at least 5 runs and 3 rules; identical verdicts with another seed; 8 s.
  Not separated among the larger tags: `maze`, `islands`, `crowded`, `self-sustained`,
  `scatter`, `fractal-fill`, `population-dance` (marginal), `periods` 1 and 2. Similarity
  finds tags on exactly the same runs (`blow-up`/`fireworks`, `borders`/`rectangles`).
- Tests: 138 pass (series reductions, ranks, AUC within strata, chance and bootstrap,
  distinct features, the command on a tiny scan). The HTML checked in headless Chrome.
