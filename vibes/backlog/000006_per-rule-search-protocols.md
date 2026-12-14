# Search protocols for selected rules: spaceships, puffers, guns

project: ca_gold_pan, ca
type: research
priority: normal
status: open
created: 2026-12-14
updated: 2026-12-14
related: vibes/000005_metric-space-and-navigation.md; backlog/000004_size-dependent-lifetime.md; backlog/000005_deterministic-initial-states.md

## Description

The corpus protocol (64² torus, 1000 steps, nine recipes, one to three seeds) gives a rule
few chances to show complex structures even when the rule supports them. For classical Life
there are established protocols to find large spaceships, puffers, guns and more. Rules
already known to be interesting (marked runs, the example rules, mutation neighbors that
stay interesting) deserve such a second, deeper protocol. It is **not** meant for every
rule: only for selected ones.

## Context

Raised by the user while exploring corpus1 (2026-12-14): "we don't have enough chances to
find interesting behavior if we already have interesting rules". Explicitly for the future.

## Possible approach

- Soup search in the spirit of Life's census tools (e.g. apgsearch): many small random
  patches (e.g. 16×16 at several densities) dropped onto an empty, large field, run until
  they settle, and a census of what comes out: still lifes, oscillators by period,
  spaceships by speed and direction, unbounded growth (puffers, guns).
- Object separation and identification: connected components of non-background cells,
  canonical forms up to symmetry, period and displacement by tracking.
- Bigger fields and longer runs for the same rule, which also covers rules whose lifetime
  depends on the field size (backlog 000004); early stop once a cycle is reached.
- Results as their own records (a census per rule), linked to the rule's corpus runs, so the
  web UI can show the objects found.
- Selection of rules: by marks, tags or similarity to tagged runs (vibe 000005), never the
  whole corpus.
