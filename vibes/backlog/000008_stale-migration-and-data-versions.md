# Remove the stale `labels migrate`; data format versions when there are more users

project: ca_gold_pan
type: cleanup
priority: low
status: open
created: 2026-12-19
updated: 2026-12-19
related: ca_gold_pan/python/ca_gold_pan/labels.py (migration, migrate, _Legacy, migrate_aspects_text, LEGACY_*); vibes/000003_scanner-plan.md (M6.1, M6.2)

## Description

`ca_gold_pan labels migrate` converted the marks of the first format (values in [0, 1] and
notes, `labels/marks.csv`) to tags in M6.1. The only data directory was migrated on
2026-12-15, so the command, its code (`Labels.migration`, `migrate`, `_Legacy`,
`migrate_aspects_text`, `LEGACY_MARK_COLUMNS`, `LEGACY_ASPECT_KEYS`, `MIGRATE_HINT` and the
checks for `marks.csv`), its test and its README section are dead weight. Remove them.

M6.2 (one aspect per tag) converted the glossary with a throw-away script instead of adding
another such option, for this reason.

## Context

Migration commands make sense once there are several users with data directories of
different ages. Then one would need, first, a **data format version** recorded in the data
directory (e.g. a file `$CA_GOLD_PAN_DATA/VERSION` with a number), and a single command
migrating all data from version n to the current one, step by step, instead of one option
per change. Not needed today (one user); noted so it is not reinvented piecemeal.
