# Let one mark count for both flip twins

project: ca_gold_pan
type: feature
priority: normal
status: open
created: 2026-12-12
updated: 2026-12-12
related: vibes/000003_scanner-plan.md (M4, decision 1); ca_gold_pan/python/ca_gold_pan/labels.py; ca_gold_pan/sql/catalog.sql

## Description

A mark's target is the trajectory key `rule|init_recipe|WxH|seed`. The runs (R, I~flip) and
(flip R, I) show the same frames with states flipped (v -> N-1-v), so a mark given to one
applies to the other. Today they are separate targets: a mark on one doesn't show on runs
of the twin (e.g. a `flip_sym: off` scan, or a hand-made `--spec` run of the flipped rule).

## Context

Scans with `flip_sym: cover` or `canonical` run canonical rules only, so within such scans
the twin rarely appears as a separate run; it matters when scans of different `flip_sym`
modes or hand-made runs are compared with marks.

## Possible approach

A canonical target: the lexicographically smaller of the trajectory key and its twin's key
(needs the twin recipe id, `RecipeStore.twin`, and the flipped rule code). Either store it
next to the target in `marks.csv`, or compute it in the catalog (a `trajectory_canonical`
column of `runs`, needing the twin recipe ids as a small table) and join marks on it.
