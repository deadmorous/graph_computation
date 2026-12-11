# Backlog

Work that is wanted but not scheduled: ideas parked during milestones, known bugs and
limitations worth fixing some day. One issue per file.

## Files

Name files `<number>_<slug>.md` like other notes (six-digit number, the next free one in this
directory; dashes only inside the slug), e.g. `000001_merge-equal-recipes.md`. Numbers are never
reused: a closed issue keeps its file, with its status changed.

Each file starts with a title and a block of fields, one `key: value` per line, at the start of
the line, so they can be filtered with grep or rg:

```markdown
# Merge recipes that produce equal fields

project: ca_gold_pan
type: optimization
priority: low
status: open
created: 2026-12-11
updated: 2026-12-11
related: vibes/000003_scanner-plan.md (M2, open points)
```

| Field | Values |
|-------|--------|
| `project` | a top-level directory (`gc`, `gc_app`, `gc_visual`, `ca`, `ca_cuda`, `ca_gold_pan`, ...) or `repo` for the whole repository; several separated by `, ` |
| `type` | `bug`, `feature`, `optimization`, `limitation` (known, accepted for now), `cleanup`, `docs`, `research` |
| `priority` | `high` (next time there is room), `normal`, `low` (only if it becomes cheap or starts to matter) |
| `status` | `open`; `planned` (taken into a plan, say where in `related`); `done`; `rejected` (say why in Resolution) |
| `created`, `updated` | dates, `YYYY-MM-DD` |
| `related` | optional: notes, files, commits, other issues |

Sections follow the fields: `## Description` (required), then as needed `## Context`, `## How
often` / `## Impact`, `## Possible approach`, and `## Resolution` when the issue is closed.

## Filtering

Search the numbered files only (`vibes/backlog/[0-9]*.md`), since this README's example
has the same fields:

```bash
rg -l '^status: open' vibes/backlog/[0-9]*.md                   # open issues
rg -l '^priority: high' vibes/backlog/[0-9]*.md | xargs rg -l '^status: open'
rg '^(priority|status):' vibes/backlog/[0-9]*.md                # overview
rg -l '^project: .*\bca_gold_pan\b' vibes/backlog/[0-9]*.md     # by project
grep -l '^status: open' vibes/backlog/[0-9]*.md                 # same with grep
```
