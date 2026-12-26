# LaTeX notes on the mathematics of the metrics and dull tests

project: ca_gold_pan
type: docs
priority: normal
status: open
created: 2026-12-26
updated: 2026-12-26
related: ca_gold_pan/doc/metrics.md; ca_gold_pan/doc/tag-statistics.tex; ca/src/metrics/; ca/src/dull.cpp; vibes/000011_staged-scans.md (threshold review)

## Description

`metrics.md` says what each column means in a paragraph; the exact definitions live only in
the code. A LaTeX document next to `tag-statistics.tex` (built by `ca_gold_pan-doc`) should
define every metric and dull test as formulas: the frames and cells each sums over, pooled
versus sampled bins, normalizations (log₂ N, 1 − Σp²), the tail and its bins, and the
derived quantities of the tests and stops (normalized activity, memory, steadiness, remnant
cells, the forecast window of the chaotic stop).

## Context

Question that prompted it: what `memory` = `temporal_mi_lag1` / `state_entropy` is exactly.
The two parts are not taken over the same frames: the mutual information is sampled (the
joint histogram of a cell's state at t − 1 and t over all cells, at the bin's last frame),
the entropy pooled (the state histogram summed over all frames of the bin). Such details are
easy to miss in prose and matter when choosing thresholds.

## Possible approach

One section per metric family (as in `metrics.md`), with the definition, its range, its
values for reference fields (noise with given shares, a still field, period 2), and a
section on the dull tests and stops with their parameters. Keep `metrics.md` as the short
reference and link to the PDF; keep both in step with `ca::metrics` and `ca::dull`.
