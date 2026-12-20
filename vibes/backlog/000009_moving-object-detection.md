# Detecting moving objects (beyond gliders)

project: ca, ca_gold_pan
type: research
priority: normal
status: open
created: 2026-12-20
updated: 2026-12-20
related: vibes/000006_metrics-vs-tags-findings.md (finding 5); ca_gold_pan/doc/metrics.md (`shift_matching`); backlog/000006_per-rule-search-protocols.md

## Description

`shift_match` does not detect gliders: against oscillator-only runs, runs tagged `glider`
score lower (AUC 0.27). It matches all object cells under a shift, and static or
oscillating mass matches itself under small shifts, so a few moving things in a busy field
make no difference.

## The user's view (2026-12-20)

- Skeptical that detection works from uniformly filled starts. More promising: many runs of
  one rule from different random patches at the centre of an empty field, i.e. the per-rule
  search protocols of backlog 000006, for selected rules only.
- Candidates for such hunting: runs tagged `rich-dynamics` ("many aspects of dynamics, many
  moving structures").
- Small moving objects can probably be found this way; larger spaceships need a more
  sophisticated search (not now).
- Not only gliders: there is a huge diversity of what can move, including objects that leave
  traces (e.g. the fat-worms runs on a larger area). Detecting runs with such objects is the
  goal; a rigid-translation match misses objects that leave traces or change shape as they
  move.

So the prototype below is a first step on the wrong kind of start; the next attempt belongs
with the patch protocol of 000006, where an empty background makes moving and trailing
objects separable (e.g. by tracking components, backlog 000010).

## Possible approach

Prototype (Python, on the 40 runs tagged in moving_structures):

- Keep the last 25 frames before a time t. A cell is **periodic** if it repeats with some
  period L ≤ 12 over the whole window. Candidate cells: aperiodic and not in the most common
  state at t.
- For each lag L ≤ 12 and shift `(dx, dy)` with `|dx|, |dy| ≤ 3`, not zero: the share of
  candidate cells whose state equals the cell shifted by `(dx, dy)` at t − L.
- Score: the best shift's share minus the median share over all shifts (a chance
  correction; noise gives about 0). Fewer than 5 candidate cells: no motion (0).
- At t = 60, 125, 250, 500, 1000; the maximum.

Result: movers (`glider`, `hv-glider`, `spaceship`, `hv-train`, `frog`, `worm`, `rake`)
against oscillator-only runs, AUC 0.82 (p 0.001). Misses: gliders inside a chaotic field
(90 % of cells aperiodic: score 0.06–0.1); false positives: early transients of oscillator
runs at t = 60.

Open: a series over time bins instead of fixed times (persistent motion vs transients; the
max over times favours transients); the speed (L, shift) as a column; the cost in C++
(25 frames of history per sample; periodicity per cell is cheap with a ring buffer); how it
behaves in the corpus (top runs: do they show gliders?), which needs viewing.
