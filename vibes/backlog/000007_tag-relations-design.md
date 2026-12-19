# Relations between tags: beyond one-way see_also

project: ca_gold_pan
type: research
priority: low
status: open
created: 2026-12-19
updated: 2026-12-19
related: ca_gold_pan/python/ca_gold_pan/labels.py (glossary, see_also); vibes/000003_scanner-plan.md (M6.1 and after)

## Description

The tag glossary (`labels/glossary.yaml`) lists related tags per tag in `see_also`. The
links are one-way: on 2026-12-19, 40 pairs had A listing B without B listing A (e.g.
`porous-media` lists five tags, none lists it back). Making them symmetric, or checking
symmetry, looks obvious but is not: the user looked for groups in which every tag lists all
the others and did not find any that fit quite right. Such groups might still exist.

Needs a design brainstorm before any code: what relations there are between tags, and how
to record them.

## Context

Relations seen while writing the glossary:

- "a case of": `torch`, `pulsar` are cases of `oscillator`; `mold`, `fractal-fill`,
  `total-fill`, `slow-fill` of `proliferator`; `frog` of `hv-glider`; `night-sky` of
  `underpopulated` texture (a hierarchy, not a symmetric group).
- Degrees of one thing: `slow-drain`, `drain`, `fast-drain`; `crystallization`,
  `fast-crystallization`.
- Contrasts within a scale: `seen`, `dull`, `interesting`, `cool` (verdicts).
- Loose neighbourhoods of textures: `maze`, `broken-maze`, `islands`, `scatter`, `noise`,
  `sponge`, `porous-media`.
- Cause and result across aspects: `fractal-fill` (dynamics) makes `fractal` (texture).

## Possible approach

Open questions for the brainstorm: typed relations (`case_of`, `degree_of`, `contrast`,
`makes`) instead of or next to `see_also`; whether the UI should show reverse links
(computed, not written); whether `labels check` should report anything about them; whether
relations should help queries (e.g. a filter on `oscillator` also finding `torch`).

## Follow-up: a tag cloud navigator

Wanted by the user (2026-12-19): a pop-up in the run view to navigate the "tag cloud" of
one aspect (to find and pick tags). Its layout probably depends on the relations decided
here (groups, hierarchies), so it waits for this design. Since M6.2, every tag belongs to
exactly one aspect, so a cloud per aspect is well defined.
