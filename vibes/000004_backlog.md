# Backlog

Created 2026-12-11. A living list of work that is wanted but not scheduled: ideas parked
during milestones, known limitations worth fixing some day. Not a plan: when an item is
picked up, it goes into a milestone of the relevant plan (e.g. `000003_scanner-plan.md`) and
is removed here, with a note where it went. Rejected items are removed with a one-line reason
in the log at the end.

Priorities: **high** (next time there is room), **normal**, **low** (only if it becomes cheap
or starts to matter).

## Items

### Merge recipes that produce equal fields — low

Added 2026-12-11 (open point of M2 in `000003_scanner-plan.md`).

Under `--flip-sym cover` a suite is closed with `<name>~flip` recipes. A flipped recipe can
produce exactly the field of another recipe in the suite, under a different recipe id, and
then the same runs are made twice. Detecting equal fields (e.g. hashing the initial field per
(recipe, size, seed, N) before running) could merge them.

How often: among the presets this happens only for N = 2, where `pixel-1~flip` equals
`pixel-0-on-1` (for N > 2 the flipped background is N-1, not 1). A suite of both pixel
presets for 2-state rules then wastes one recipe's runs in four; 2-state rule spaces are
small, so the absolute cost is small. Not worth the extra logic (the two ids would also have
to be reconciled in records and in "run twins" lookups) unless user recipes make it common.

## Log

- 2026-12-11: created, with the item above.
