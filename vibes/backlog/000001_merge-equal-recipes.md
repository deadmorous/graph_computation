# Merge recipes that produce equal fields

project: ca_gold_pan
type: optimization
priority: low
status: open
created: 2026-12-11
updated: 2026-12-11
related: vibes/000003_scanner-plan.md (M2, open points)

## Description

Under `--flip-sym cover` a suite is closed with `<name>~flip` recipes. A flipped recipe can
produce exactly the field of another recipe in the suite, under a different recipe id, and
then the same runs are made twice. Detecting equal fields (e.g. hashing the initial field per
(recipe, size, seed, N) before running) could merge them.

## How often

Among the presets this happens only for N = 2, where `pixel-1~flip` equals `pixel-0-on-1`
(for N > 2 the flipped background is N-1, not 1). A suite of both pixel presets for 2-state
rules then wastes one recipe's runs in four; 2-state rule spaces are small, so the absolute
cost is small.

## Possible approach

Not worth the extra logic now: the two ids would also have to be reconciled in records and
in lookups of twin runs. Reconsider if user recipes make duplicates common.
