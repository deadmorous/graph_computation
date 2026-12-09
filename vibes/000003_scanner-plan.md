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
  settings), versioned init names (Sessions 2–3 of vibe 000002).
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
