# Deterministic initial states: a systematic set, and no repeated seeds

project: ca_gold_pan
type: feature
priority: normal
status: open
created: 2026-12-13
updated: 2026-12-13
related: vibes/000003_scanner-plan.md (M6); ca_gold_pan/python/ca_gold_pan/spec.py; ca_gold_pan/recipes/

## Description

Two points the user raised for after M6:

1. **More deterministic initial states**, such as an n×n block of one state, introduced
   systematically (a family of shapes and sizes, which states, where on the field) after a
   discussion, not one preset at a time. Fractal fillers and similar rules show their
   behaviour only from such starts.
2. **Seeds are wasted on deterministic recipes.** A scan runs every recipe with every seed;
   for a recipe that ignores the seed (pixel-1, pixel-0-on-1, and their flips) the runs of
   seeds 2, 3, ... repeat seed 1 exactly. In M6's 2-state scans (seeds 1..3) a third of the
   pixel-1 runs, and of their flips, are copies.

## Possible approach

- Find out whether a recipe depends on the seed: evaluate it with two seeds at resolution
  time and compare the fields (or the recipe declares it). Store it in `spec.json`.
- Run seed-independent recipes with the first seed only. This changes the index → run
  mapping, so it is a new `index_version` of the spec (old scans keep theirs).
