# Lifetime depends on the field size: follow promising runs on bigger fields

project: ca_gold_pan, ca
type: research
priority: normal
status: open
created: 2026-12-13
updated: 2026-12-13
related: examples/cell_aut/rules/4-state/fat_worms.rul; vibes/000003_scanner-plan.md (M6); vibes/000004_rule-sampling-and-activity.md

## Description

Some rules die (fall into a short cycle) on small tori only because the field is small. The
user noticed it with `fat_worms` (4-state): for L <= 128 it usually degrades to a periodic
state within 500–1000 steps, at L = 256 it survives 3000+ steps, at L = 512 no degraded
state was reached.

Measured 2026-12-13 (`ca_gold_pan run`, fill-uniform, seeds 1..8, 4000 steps, metrics
activity and global_cycle):

| L | ended in a cycle (period 1 or 2) | at step |
|---|---|---|
| 64 | 7 / 8 (the 8th: constant activity 0.067, likely a moving pattern, periodic up to a shift) | 138–675 |
| 128 | 8 / 8 | 211–1471 |
| 256 | 2 / 8 | ~2981, ~3447 |
| 512 | 0 / 8 | — |

So scans at 64² / 128² and 1000 steps rate such rules as dying, although they would live on
an unbounded plane. The scans' sizes stay as they are for now (M6); this is about handling
it later.

## Possible approach

- **Follow-up runs on bigger fields** for runs that die late (large `cycle_start`, a cycle
  start late relative to the field size) or look promising by marks: rerun at 2L, 4L, ...
  until the run survives the step budget or the budget per run is spent.
- **Stop early** when a cycle is detected (`global_cycle`) so big-field runs that do degrade
  cost little; the remaining frames are known.
- **A lifetime-scaling quantity**: how the time to a cycle grows with L (for example
  lifetime ~ L^a). Growing lifetimes mean finite-size death; a property of the rule worth a
  column (computed over a few sizes, so per rule and recipe, not per run).
- Detect translation cycles too (a pattern moving on the torus repeats only up to a shift):
  `shift_matching` may already see them.
