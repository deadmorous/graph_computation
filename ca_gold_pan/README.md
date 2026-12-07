# ca_gold_pan

Research tools for finding cellular automaton rules with interesting behavior. The design,
decisions and plan are in [`vibes/000001_interesting-ca-rules.md`](../vibes/000001_interesting-ca-rules.md).

This part of the repository builds on the `ca` library (rules, stepping, metrics) and on the
`gc*` modules; they know nothing about it.

## The scan tool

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
