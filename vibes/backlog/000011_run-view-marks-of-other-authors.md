# Run view: show other authors' marks, adopt them, filter by author

project: ca_gold_pan
type: feature
priority: normal
status: open
created: 2026-12-20
updated: 2026-12-20
related: ca_gold_pan/python/ca_gold_pan/ui/static/run.js (`loadSaved`, `othersBox`); ca_gold_pan/python/ca_gold_pan/labels.py (`default_author`); vibes/000003_scanner-plan.md (marks, append-only log)

## Description

The Run view's tag boxes hold only the current author's marks (`m.author === me.author`);
other authors' tags and comments are dim text lines under the marks grid, easy to miss. On a
machine whose login name differed from the author of the existing marks (`stepanastyk` vs.
`stepan`, no `$CA_GOLD_PAN_AUTHOR`), the run seemed to have no tags at all.

## Context

The per-author model is intended and stays: the current mark is the latest line per (target,
aspect, author, step); saving replaces only one's own tags, never another author's; history
and authorship are data (rater agreement, drift, AI raters vs. humans). Elsewhere all authors
are already visible: the API returns all marks, `marks_wide` / `runs_marked` merge tags of
all authors (`mark_authors`), `ca_gold_pan marks --author X` filters. Only the Run view
splits "mine" from "theirs", and shows "theirs" weakly.

## Possible approach

1. Other authors' tags as read-only chips in the aspect rows, styled differently, author
   on hover.
2. Adopt: a click on such a chip (or a per-row "take theirs") copies the tag into one's own
   editable set, so agreeing costs one click and authorship stays correct.
3. Author filter in the marks panel (me / all / chosen authors) for the read-only chips and
   comments; perhaps a `mark_author` filter on the table pages too.
4. A warning when a target has marks only by other authors and none by the current one
   (e.g. "marks by stepan, none by stepanastyk"), which catches a wrong or unset
   `$CA_GOLD_PAN_AUTHOR` at once.

1 and 4 are small and confined to `run.js`. Possibly also: keep the author in the data
directory (a config file) instead of only the environment.
