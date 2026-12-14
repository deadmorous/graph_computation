# Navigating scans: a metric space anchored by labeled examples

- Created: 2026-12-14
- Kind: brainstorm and design direction for the milestone after M6 (tentatively M7). The
  direction and decisions (a)–(d) below are agreed with the user; M7 is **not detailed yet**:
  the user may add more inputs to shape it first.
- Context: `vibes/000003_scanner-plan.md` (M6, first corpus), `vibes/000004_rule-sampling-and-activity.md`,
  `ca_gold_pan/doc/metrics.md`.

## What the user observed exploring corpus1

- Sorting and filtering on single metrics does find interesting runs (some were marked), but
  a single metric often picks a highly unexpected and seemingly irrelevant behavior: an
  extreme of one number is rarely what makes a run interesting.
- An extra layer on top of the existing metrics should let us navigate scan data more
  reliably, and building it is not trivial.
- The user's idea: manually classify the examples found before ca_gold_pan
  (`examples/cell_aut/rules/`, 51 rule files, 2–5 states) and look at their metrics. A
  *vector* in the space of all metrics could be much more useful than any one metric.
- The metric set probably has serious gaps; analysis of labeled examples may surface them.
- The example set is far from complete, and what the user really wants to see is something
  **new**, without a known way to detect it.

The notes written while marking (24 by 2026-12-14) are already used as informal,
comma-separated tags: `hv-glider,bomb`, `diagonal-spaceship,oscillator`, `labyrinth`,
`maze`, `islands`, `pulsar,flame,torch`, `pulsar-universe`, `fireworks`, `radio-signal`,
`fractal-filler`, `filler,settle-gradually`, `glider-diversity`, `two-speed-1d`,
`population-balance`, `partition`, `rich-dynamics`, ... They are the beginning of a
vocabulary of behaviors.

## Direction (proposed M7: a metric space)

1. **Tags.** Parse the comma-separated words of notes into a `tags` list column and a tag
   view; marking stays as it is. Classify the example rules (all recipes) by tags: they cover
   the behaviors already known to be interesting.
2. **A metric vector per run.** A fixed list of features: every scalar metric plus
   reductions of every series (tail mean, trend, von Neumann ratio). Each feature as a
   percentile rank within its state count, since raw scales differ a lot (5-state runs are
   much hotter than 2-state ones; see vibe 000004).
3. **"Similar runs".** From any run, its nearest neighbors in that space (within a scan or
   across scans): start from something liked and look around it, rather than sorting by one
   column. Brute force is cheap at our size (300k runs × ~100 features ≈ 120 MB per scan).
4. **A gap report.** For each pair of tags, the features that separate them, and pairs of
   runs tagged differently but close in the space. Two behaviors the user tells apart that no
   metric separates point to a missing metric.
5. **A map.** A 2D projection of the space, colored by tags: where the examples sit and how
   much of the space they cover.

**Novelty** comes later, on top of the same space: "new" as far from everything tagged or
already viewed, while neither frozen nor noise. Only as good as the space, which is why the
space comes first.

## The user's manual method: one entry at a time

Before ca_gold_pan the user found interesting rules by purposeful search: changing one rule
table entry at a time and watching the behavior, from one initial state or another. That was
at human pace and covered few cases, yet it worked. A likely reason: interesting rules
cluster, so the one-entry neighbors of an interesting rule are interesting far more often
than random rules.

Automating it is cheap. A rule table has 8(N−1)+1 entries for `n` rules and 9(N−1)+1 for `s`
rules, each with N alternatives (the other states and NoChange): a 3n rule has 17 × 3 = 51
one-entry neighbors, a 5s rule 37 × 5 = 185. The neighborhoods of all 51 example rules are a
few thousand rules; with nine recipes a few tens of thousands of runs, minutes of scanning.

It serves the metrics too: pairs where one changed entry kills the behavior are exactly the
contrasts the gap report needs. So a "mutation neighborhood" rule family belongs to the
metrics work, as a step of M7, not after it. The user's view: understanding how the manual
search succeeded is worth doing, but reliable metrics go first.

## Protocols per rule

Classical Life has protocols to find complex moving structures (large spaceships, puffers,
guns, ...). Rules already known to be interesting get too few chances to show such
structures under the corpus protocol (64², 1000 steps, nine recipes). This is for later and
only for selected rules, not for every rule: parked as `backlog/000006_per-rule-search-protocols.md`.

## Learned descriptors (an option)

If the gap report shows qualities the hand-made metrics can't see, embeddings of frames from
a pretrained vision model are one way to fill gaps (ASAL, Kumar et al. 2024, used CLIP-like
embeddings to search artificial-life substrates). The laptop GPU (RTX 4070) could compute
them for a corpus. An option the gap report might justify, not a first step.

## Decisions (agreed 2026-12-14)

- (a) Scope of M7: steps 1–5 above plus the mutation neighborhood; novelty and learned
  descriptors later.
- (b) Tags: parse the free notes now; tidy the vocabulary after tagging the examples, rather
  than fixing a taxonomy up front.
- (c) "Similar runs" in the UI (run view); the gap report and the map start as a command
  producing an HTML report, and move into the UI if they prove useful.
- (d) This note, and the per-rule protocols in the backlog.

## Open

- More inputs from the user before M7 is detailed.
- How to detect "new" behavior beyond distance in the metric space.
