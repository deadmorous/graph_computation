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
changes a new name.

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
ca_gold_pan columns --doc                         # the column registry
ca_gold_pan metrics
ca_gold_pan version
```

`run` writes one JSON record per run: the rule and its provenance (`rule`, `rule_canonical`,
`rule_flipped`, `rule_family`, `rule_index`, `rule_origin`), the initial state (`init_recipe`,
`init_name`), `seed`, `width`, `height`, `steps`, `time_bins`, `code_version`, then
`init_hash` and the metric columns. The **trajectory** (rule, init_recipe, size, seed) is all
a replay needs; `gc --spec` takes exactly these keys (and optionally `init_hash`). Runs are grouped into batches by state count and size; results don't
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
