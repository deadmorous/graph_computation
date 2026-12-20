# Connected-component metrics: count, sizes, thickness

project: ca, ca_gold_pan
type: research
priority: normal
status: open
created: 2026-12-20
updated: 2026-12-20
related: vibes/000006_metrics-vs-tags-findings.md (finding 4); ca_gold_pan/doc/metrics.md (`euler`)

## Description

Texture tags about geometry (`crowded`, `scatter`, `islands`, `size-diversity`, `maze`) are
poorly separated by the existing metrics. `objects_final` is an Euler number (pieces minus
holes), a cheap stand-in for a count that mixes pieces and holes.

## Requirements and concerns (user, 2026-12-20)

- Worth designing, provided it can be computed efficiently on both CPU (`ca`) and GPU
  (`ca_cuda`). Connected-component labelling is not local: on the GPU it needs an iterative
  or union-find scheme (e.g. label propagation, or block-wise labelling then merging across
  blocks); its cost against the per-step metrics decides how often it can be sampled.
- Many-state automata: a phase may carry a low, nonzero gradient of cell value across it,
  so components of equal state split a phase into stripes. A state reduction pre-filter
  (states mapped to fewer classes, or neighbours treated as connected when their states
  differ by little) may be needed before labelling. Not for today.

## Possible approach

Prototype (Python with scipy, last frame and step 250, on the 82 runs tagged in texture):
8-connected components on the torus, the most common state as the ocean, objects = the
other cells:

- object count per 1000 cells; mean size; spread of sizes (std of log sizes); the largest
  object's share of object cells (percolation);
- thickness: the share of object cells whose 8 neighbours are all objects (one erosion);
  the same for the ocean; the ocean's largest component share;
- per state, cell-weighted: thickness, largest share, size spread.

Results, AUC within starts (Euler `objects_final` in brackets): `crowded` 0.77, p 0.03
(0.55); `scatter` 0.87 (0.79); `size-diversity` 0.76 (0.69); `islands` 0.80 (0.78);
`porous-media` thickness 0.91. `maze` not separated (7 runs).

Open: components of a phase rather than a state (islands of a checkerboard phase); maze
corridors (a skeleton or the share of cells with exactly two object neighbours); cost in C++
(union-find per sampled frame, linear in cells); whether a series over bins is needed or
the last frame suffices.
