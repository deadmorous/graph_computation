# Metrics against tags: first findings (M7.1 exploration)

Created 2026-12-20. Research notes from exploring the tagged example-rules scan before the
M7.1 code (vibe 000003, "M7.1 in detail"). Results, caveats, and what they change in the plan.
Prototype scripts lived in the session scratchpad (not kept); the definitions below are
enough to redo them.

## Data

- example-rules: 3762 runs (56 rules × 11 recipes × 2 sizes × 3 seeds; 66 trajectories occur
  twice). 172 tagged trajectories, all at 128², seed 1 (2 at 64²): each of the 56 rules in
  about 3 starts, `fill-uniform`, `pixel-0-on-1` and `pixel-1` (a few `patch-5`,
  `fill-sparse`).
- Tagged runs per aspect: overall 108, dynamics 86, texture 82, moving_structures 40,
  periods 35.

## Method (what worked)

- **Compare within a start.** Tags depend heavily on the start: `fast-drain`, `glider`,
  `islands` only on `fill-uniform`; `fractal`, `sierpinski`, `blank` almost only on
  `pixel-0-on-1`; `seen`-only runs nearly all pixel starts. A pooled comparison finds
  "single pixel vs uniform fill". So the AUC (area under the ROC curve: the chance that a
  run with the tag ranks above one without) is computed within each start and pooled by
  pairs. Within a start each rule appears about once, so runs are close to independent.
- **Negatives** per tag: runs with another tag of the same aspect (decision (b) of M7.1).
- **Coverage.** A feature must cover at least 60 % of a tag's pairs; otherwise features
  defined only for some runs (`euler_final[4]` for 5-state rules, `extent` for localized
  starts) reach AUC 1.0 on 2 against 3 runs by chance and win every tag.
- **Chance level**: the best |AUC − 0.5| over all features with the tag shuffled within
  each start (300–500 shuffles). With 159 features it is 0.74–0.96 depending on the
  tag's size, so a single high AUC means nothing without it.
- Features: 159 (scalars, fixed-length columns by element, per series mean, trend, von
  Neumann ratio and the two-phase fit: split time, level before and after, share
  explained, 0 for a constant series), ranked within start × state count × size.

## Findings

1. **Most tags are separated by existing metrics** beyond chance, and the leaders make
   sense: `blank` final entropy 0; `periods 4` `period_hist_final[4]` (AUC 1.00), `periods
   3` `period_hist_final[3]` (0.95); `coarse` neighbour correlation; `noise` context
   entropy; `underpopulated` low state entropy; `crystallization` rising temporal mutual
   information and falling filtered activity; `oscillator` high `temporal_mi_final`.
2. **Not separated** (p > 0.05 against the shuffle): `maze`, `islands`, `crowded`,
   `self-sustained`, `scatter`, `fractal-fill` (marginal), `periods 1` and `2`. Mostly
   spatial geometry (see 4).
3. **The reductions lose little.** Per tag, the best reduced feature against the best raw
   time bin and the best third-mean: reductions win or tie almost everywhere and beat
   their chance level more often. With these tags the time-scale worry does not show; the
   two-phase fit carries what bins carry.
4. **Connected components help geometry tags.** A prototype (8-connected components on the
   torus, the most common state as the ocean): the true object count separates `crowded`
   (AUC 0.77, p 0.03; the Euler number `objects_final` 0.55, nothing), `scatter` (0.87 vs
   0.79), `size-diversity` (0.76 vs 0.69), `islands` (0.80 vs 0.78). Modest, consistent;
   `maze` still not (7 runs). Backlog 000010.
5. **`shift_match` points the wrong way for gliders** (AUC 0.27 against oscillator runs):
   static and oscillating mass matches itself under small shifts, so a few gliders in a
   busy field change nothing. A prototype restricted to aperiodic cells (not repeating
   with a period ≤ 12 over 25 frames) and measured as the best shift's match minus the
   median over shifts separates runs with movers from oscillator-only runs at AUC 0.82
   (p 0.001, one feature). Backlog 000009.
6. **Verdicts.** `interesting` (and the 2 `cool`) against `dull`: `ctx_entropy_s2.explained`
   0.99, `ctx_entropy_s2.mean` 0.03 (p 0.01 over all features). Interesting runs go from
   noise to structure in a clear phase change; dull ones stay noisy. Only 22 runs, mostly
   `fill-uniform`.

## Caveats

- Small numbers: most tags have 5–20 runs; ~35 tags tested, so one or two p < 0.05 are
  expected by chance alone.
- The example rules were chosen as interesting: the results tell behaviors apart, not
  interesting rules from random ones.
- Proxies: `dominant_state_frac_final` separates movers best (0.95) because the tagged
  gliders sit on quiet backgrounds; it will not carry over to gliders in busy fields.
- Tags describe what the user saw while watching (often early); metrics mostly describe
  bins or the last frame. Some movers are frozen by step 250.

## What this changes in M7.1

- Stratify by start (and pool by pairs); feature coverage ≥ 60 %; shuffle within starts.
- Show per tag the starts its runs come from.
- The new metrics are C++ work (`ca::metrics`, `columns.yaml`, golden records), parked as
  backlog items rather than added in M7.1.
