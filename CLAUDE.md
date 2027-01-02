# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build

Core + CLI (no Qt needed):
```bash
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release
cmake --build build/release -j$(nproc)
```

With Qt GUI (`gc_visual`), point CMake at the Qt 6 prefix from `qmake -query QT_INSTALL_PREFIX`, ensuring `qmake` refers to Qt 6. On systems using `qtchooser`, use `qtchooser -l` to find the right version name, then set `QT_SELECT`:
```bash
QT_SELECT=<qt6-version> cmake -S . -B build/release \
      -DCMAKE_BUILD_TYPE=Release \
      -DGRAPH_COMPUTATION_BUILD_VISUAL=ON \
      -DCMAKE_PREFIX_PATH=$(QT_SELECT=<qt6-version> qmake -query QT_INSTALL_PREFIX)
cmake --build build/release -j$(nproc)
```

On systems where `qmake` already refers to Qt 6, `QT_SELECT` can be omitted.

With the CUDA backend of the `ca` library (`ca_cuda`). CUDA 12.6 supports host GCC up to 13, so name an older host compiler if the default GCC is newer; the rest is still built with the default compiler:
```bash
cmake -S . -B build/cuda -DCMAKE_BUILD_TYPE=Release \
      -DGRAPH_COMPUTATION_BUILD_CUDA=ON \
      -DCMAKE_CUDA_COMPILER=/usr/local/cuda-12.6/bin/nvcc \
      -DCMAKE_CUDA_HOST_COMPILER=/usr/bin/g++-13
cmake --build build/cuda -j$(nproc)
./build/cuda/ca_cuda/test/ca_cuda-test       # GPU vs. CPU, bit for bit
./build/cuda/ca_cuda/bench/ca_cuda-bench     # GPU vs. CPU throughput
```

With the Python module and command of `ca_gold_pan` (nanobind; see `ca_gold_pan/README.md`). The venv is created by a script from pinned requirements:
```bash
ca_gold_pan/python/setup_venv.sh
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release \
      -DGRAPH_COMPUTATION_BUILD_PYTHON=ON -DPython_EXECUTABLE=$PWD/.venv/bin/python
cmake --build build/release -j$(nproc)
./build/release/ca_gold_pan/python/ca_gold_pan --help
source ca_gold_pan/python/env.sh   # optional: `ca_gold_pan` and $CA_GOLD_PAN_CMD for the newest build
```

Key CMake options:
- `GRAPH_COMPUTATION_BUILD_VISUAL` (OFF) — build `gc_visual` Qt GUI and `plot_visual`
- `GRAPH_COMPUTATION_BUILD_PYTHON` (OFF) — build the `ca_gold_pan` Python module (`_ca_gold_pan`) and its launcher; turns on position-independent code for all static libraries
- `GRAPH_COMPUTATION_BUILD_DOC` (OFF) — build the PDF notes of `ca_gold_pan/doc` (LaTeX, needs `latexmk`) into `build/<dir>/ca_gold_pan/doc/`, target `ca_gold_pan-doc`; auxiliary files stay in the build directory
- `GRAPH_COMPUTATION_BUILD_CUDA` (OFF) — build `ca_cuda`, the CUDA backend of `ca` (architectures default to `native`)
- `GRAPH_COMPUTATION_SANITIZE_ADDRESS` (OFF) — enables `-fsanitize=address`
- `GRAPH_COMPUTATION_LOG_ENGINE` — `GC_LOG_QUILL` (default) or `GC_LOG_NONE`

Warnings are treated as errors (`CMAKE_COMPILE_WARNING_AS_ERROR ON`, `-Wall -Wextra`).

## Tests

```bash
ctest --test-dir build
# Or directly:
./build/gc/test/gc-lib-test
./build/gc_app/test/gc_app-lib-test
./build/ca/test/ca-test
./build/ca_gold_pan/test/ca_gold_pan-test
```

## Run

```bash
./build/release/gc_visual/src/gc_visual examples/cell_aut/cell2d_life.gc   # GUI (file optional)
./build/release/gc_cli/gc_cli examples/cell_aut/cell2d_life.gc            # Headless
```

## Architecture

This is a **C++20 dataflow computation engine** that executes directed acyclic graphs (DAGs) described in YAML `.gc` files.

### Execution Pipeline

1. YAML `.gc` file parsed into a typed graph of nodes and edges (`gc/src/yaml/parse_graph.cpp`)
2. `gc::compile()` performs topological sort → level grouping → `ComputationInstructions`
3. `gc::compute()` executes level-by-level with **timestamp-based incremental evaluation** (nodes skip re-execution if no upstream change)
4. Optional **evolution loop**: feedback edges copy outputs back to inputs for cellular-automaton stepping (`ComputationThread::set_feedback()`)
5. Qt GUI renders results via layout declared in the YAML file

### Computation Model

**`gc::ComputationNode`** (pull-style, main model) — nodes declare typed ports; engine supplies inputs, collects outputs:
```cpp
virtual auto compute_outputs(OutputValues result, ConstInputValues inputs,
                             const std::stop_token&, const NodeProgress&) const -> bool;
```
Returns `false` if cancelled. Progress reported via `NodeProgress` (`mpk::mix::FuncRef<void(double)>`).

**`gc::ActivationNode`** (push-style, experimental `agc_*`) — per-input activation algorithms defined as C++ ASTs, emitted to `.cpp`, JIT-compiled by system compiler, dynamically loaded. Used in Mandelbrot benchmarks.

### Key Types

Types formerly in `gc::` / `common::` namespaces are now provided by the **mpk_mix** library (`3p/mpk_mix`) under the `mpk::mix::` and `mpk::mix::value::` namespaces:

- **`mpk::mix::value::Type`** — interned type descriptor. Use `mpk::mix::Type<T>`, `MPKMIX_STRUCT_TYPE`, `MPKMIX_REGISTER_CUSTOM_TYPE` macros.
- **`mpk::mix::value::Value`** — type-erased value. Path navigation via `get(path)`, `set(path, v)`.
- **`mpk::mix::value::ValuePath`** — string path for navigating nested values (e.g. `"/color_map/0"`).
- **`mpk::mix::Strong<Traits>`** / `MPKMIX_STRONG_TYPE` — zero-overhead strong typedefs. Used extensively: `NodeIndex`, `InputPort`, `OutputPort`, `Color`, etc.
- **`mpk::mix::StrongGrouped<T, OuterIndex, InnerIndex>`** — jagged arrays; core structure for per-node port values in computation results.
- **`mpk::mix::FuncRef<Sig>`** — non-owning callable (no heap allocation).
- **`mpk::mix::FastPimpl<Impl, N>`** — fixed-size stack-allocated PIMPL.

### Module Layout

| Directory | Role |
|-----------|------|
| `gc/` | Core library: type system, value system, graph compile/compute, YAML parsing, JIT build infrastructure |
| `gc_app/` | Application `ComputationNode` implementations: cellular automata (`cell_aut/`), numerics (`num/`), utilities (`util/`), visual nodes (`visual/`) |
| `gc_types/` | Domain types: `Color`, `Image<Pixel>`, `IndexedPalette`, `LiveTimeSeries` |
| `gc_visual/` | Qt6 GUI: `MainWindow`, `ComputationThread`, `GraphBroker`, layout parser, parameter editors, output visualizers, video recording |
| `plot_visual/` | Time-series charts: painter backend and OpenGL 3.3 backend with incremental GPU upload |
| `ca/` | Standalone cellular automaton library (no `gc`, Qt or `mpk::mix` dependencies): sum-based rules, stepping, deterministic initial states (counter-based RNG), runs with streaming metrics (`ca::metrics`) producing records of named columns; per-cell code shared with `ca_cuda` in `ca/cell/` (`CA_HOST_DEVICE`); named dull tests with parameters over finished records and dull stops during runs (`ca::dull`: `vanished`, `chaotic`; `ca::RunStop` hooks of `ca::run`); rule pre-analysis from the table alone (`ca::analysis`: uniform-field map, seed gates, mean-field series; vibe 000013); islands as initial states (`ca::init_islands`: enumeration up to the symmetries of the square, exact pre-runs with outcomes, merging and profiles; vibe 000014, A1; the split of spaceships with debris into parts apart forever, A4; definitions in `ca_gold_pan/doc/init-islands.md`, keep it in step); reference CPU code for the `ca_gold_pan` research (see `vibes/000001_interesting-ca-rules.md`) |
| `ca_cuda/` | Optional CUDA backend of `ca`: whole batches of runs on the GPU, one thread block per run, using the shared per-cell functions in `ca/include/ca/cell/` (currently a spike: torus, activity metric only) |
| `ca_gold_pan/` | Research tools on top of `ca` and `gc*`: a C++ library (batch runs with results as columns, initial-state recipes as `gc` graphs) bound to Python with nanobind; rule families and the flip symmetry; the Python command `ca_gold_pan` (`scan`, `run`, `gc`, `show`, `mark`, `sql`, `ui`, `report`, `recipe`, `columns`, ...) in `ca_gold_pan/python`; scans write Parquet units into `$CA_GOLD_PAN_DATA/scans/<name>` (runs dropped by the description's `drop_runs` tests into `dull/`, judged first with `lookahead`, ended early by `dull_stops`, views `runs_dull`, `runs_all`; a per-rule table per unit in `rules/`, view `rules`, filled with rule features for existing scans by `scan rules`, or during a scan by stage 0: description keys `analysis`, `skip_rules`: `rule_table.py`; run stages after the first: description key `stages`, entry run tests in `run_tests.py`, vibe 000011, milestone 4) from description files (`ca_gold_pan/scans/`, keys documented in the generated `scans/TEMPLATE.yaml`); marks of runs as tags per aspect, optionally at a step, and comments (`mark`, `marks`, `tags`; `$CA_GOLD_PAN_DATA/labels/`) and SQL views over scans and marks (`sql`, `catalog`; `ca_gold_pan/sql/catalog.sql`), which metrics separate tags (`report tags`: `features.py`, `tagstats.py`, `tag_report.py`; vibe 000006), result filters (`filters.py`), query presets (`presets`; `$CA_GOLD_PAN_DATA/queries/`; `$scans` is the current scan set) and named scan sets (`$CA_GOLD_PAN_DATA/scan_sets.yaml`); the web UI `ca_gold_pan ui` (FastAPI server, JSON API, static pages with a WebGL2 viewer equal to `ca::step` and an initial-state editor; `ca_gold_pan/python/ca_gold_pan/ui/`); the column registry `ca_gold_pan/columns.yaml` (every record column; new metrics must be registered) and golden records guarding metric values; metric definitions in `ca_gold_pan/doc/metrics.md` (keep it in step with `ca::metrics`); rule features (`ca_gold_pan rule`, `rule_features.py`) defined in `ca_gold_pan/doc/rule-features.md` (keep it in step with `ca::analysis`); pre-runs of islands (`ca_gold_pan islands`, `init_islands.py`) and island stages of scans (description key `islands`: slots are island ordinals, recipe `islands` with the `gc_app` node `ca_island_state`, only kept islands run; vibe 000014, A2); reduction of similar runs to representatives (description key `similar`, `similar.py`, definitions in `doc/metrics.md` "Similar runs"; vibe 000014, A3); spaceships with debris (`ca::init_islands::split_debris`, outcome `spaceship_debris`, ships as island codes in `island_ships` and the per-rule `stage<k>_island_ships`; `init-islands.md` "Spaceships with debris"; vibe 000014, A4); the statistics of tag reports and tag-metrics in `ca_gold_pan/doc/tag-statistics.tex` (keep it in step with `features.py`, `tagstats.py`); see `ca_gold_pan/README.md` |
| `sieve/` | Image metrics nodes (`i8_image_metrics`) |
| `agc_rt/`, `agc_app/`, `agc_app_rt/`, `agc_perf/` | Experimental activation graph (JIT code-gen path) |
| `3p/` | Git submodules: googletest, benchmark, magic_enum, quill, yaml-cpp, mpk_mix, nanobind |
| `vibes/` | Design notes, brainstorms, and ideas (Markdown, not built); see below |

### GUI Threading

- **Main thread**: Qt event loop, `GraphBroker` mediator, layout/widget construction
- **Computation thread** (`ComputationThread extends QThread`): runs `gc::compute()` with `stop_token`; no lock-based synchronization during execution — thread is fully stopped (`wait()`) before any state mutation
- **Video recorder thread**: FFmpeg H.264 MP4 encoding

### Conventions

- Trailing return type syntax everywhere: `auto foo() -> ReturnType`
- PIMPL with `struct Storage` (Qt widgets) or `unique_ptr<Impl>` (core types)
- `gc_app` nodes registered via `NodeRegistry` by string name; same names used in `.gc` YAML files
- `GraphBroker` uses `BindingResolver` to translate YAML binding strings (e.g. `"image_colorizer"`, `"image_size/width"`) into typed `ParameterSpec`/`IoSpec`

### Design Notes (`vibes/`)

`vibes/` holds free-form design notes, brainstorm sessions, and ideas; it may later grow into an organized knowledge base. Conventions are in `vibes/README.md` (one topic per file, named `<six-digit number>_<dashed-slug>.md`, e.g. `000001_feedback-edges.md`, using the next free number).

- Read relevant notes there for background on design intent before larger changes.
- Notes may be speculative or stale: when a note and the code disagree, trust the code.
- When asked to record a brainstorm, design discussion, or idea, write it to `vibes/` following those conventions.
- `vibes/backlog/` is the backlog: one issue per file with `key: value` fields (project, type, priority, status) for filtering with grep/rg; conventions in `vibes/backlog/README.md`. Park work that is wanted but not scheduled there.

### Dependencies

| Library | Role |
|---------|------|
| Qt 6 (Widgets, OpenGL, OpenGLWidgets) | GUI |
| yaml-cpp | `.gc` file parsing |
| FFmpeg | Video recording |
| libpng | PNG image loading |
| quill | Async structured logging |
| magic_enum | Enum reflection |
| googletest / Google Benchmark | Tests / benchmarks |
| nanobind | Python bindings of `ca_gold_pan` (optional) |
| numpy, PyYAML, pytest, pyarrow, duckdb, fastapi, uvicorn, httpx2 | Python side of `ca_gold_pan` (`.venv`, `ca_gold_pan/python/requirements.txt`); pyarrow writes scan Parquet files, duckdb reads them; fastapi + uvicorn serve the web UI (httpx2 for its tests) |
| Tabulator, uPlot | Vendored JavaScript of the web UI (`ca_gold_pan/python/ca_gold_pan/ui/static/vendor/`) |
