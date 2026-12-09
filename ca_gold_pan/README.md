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
that build and the venv's interpreter; the venv needn't be activated. To add a Python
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

Recipes are frozen in a **store**, `$CA_GOLD_PAN_DATA/store` (default
`~/ca_gold_pan_local/store`): each recipe is kept under the SHA-256 of its text, files it
refers to are copied under the hash of their contents, and names map to ids. The store only
grows, so a recipe id in a record always means the same recipe. Records also hold `init_hash`,
the hash of the initial field, which `gc` / `show` check.

### Commands

```bash
ca_gold_pan run --rule-dir examples/cell_aut/rules --init pixel-0-on-1 --init fill-uniform \
    --size 64 --seeds 1..3 -o runs.jsonl          # rules x recipes x sizes x seeds
ca_gold_pan show runs.jsonl --line 5              # replay a run in gc_visual
ca_gold_pan gc runs.jsonl --line 5 -o run.gc      # just write the gc_visual file
ca_gold_pan gc --spec '{"rule": "2n:00-100000", "init_recipe": "fill-uniform",
    "seed": 1, "width": 64, "height": 64}' -o life.gc
ca_gold_pan recipe add my_pattern.gc              # freeze a recipe; or pass it to --init
ca_gold_pan recipe list
ca_gold_pan metrics
ca_gold_pan version
```

`run` writes one JSON record per run: the run spec (`rule`, `rule_origin`, `init_recipe`,
`init_name`, `seed`, `width`, `height`, `steps`, `time_bins`, `code_version`), then `init_hash`
and the metric columns. Runs are grouped into batches by state count and size; results don't
depend on the number of threads. `show` uses `$CA_GOLD_PAN_GC_VISUAL`, set by the launcher to
the build's `gc_visual` when it is built.

## The scan tool (C++, to be replaced by the Python command)

```bash
./build/release/ca_gold_pan/src/ca_gold_pan scan ca_gold_pan/configs/example_rules.yaml -o <output_dir>
./build/release/ca_gold_pan/src/ca_gold_pan metrics    # list metrics
```

A scan runs every rule from every initial condition, with every field size and seed, and
measures each run. The configuration format is documented in
[`include/ca_gold_pan/scan_config.hpp`](include/ca_gold_pan/scan_config.hpp).

Output directory:

| File | Contents |
|------|----------|
| `config.yaml` | Copy of the configuration |
| `scan.json` | Metadata: code version (`git describe --dirty`), metrics, run count, timing |
| `runs.jsonl` | One JSON record per run: the run id (`rule`, `rule_origin`, `init`, `width`, `height`, `seed`, `steps`), then the metric columns |

Results are deterministic: the same configuration and code version give the same
`runs.jsonl`, whatever the number of threads.

Scan configurations and results belong in the separate data repository, `ca_gold_pan_data`,
checked out next to this one (`../ca_gold_pan_data`). `configs/` here only holds examples and
smoke tests.
