# Metric ingredients and tag-free orthogonalization

- Created: 2026-12-20
- Kind: brainstorm, raw (the user's idea, discussed 2026-12-20); not planned. Context: vibe
  000007 (concepts; this note is a tag-free alternative to its concept 6, metric
  engineering), `ca_gold_pan/doc/metrics.md`.

## Why tag-free

The user's view of the tags (the initial tagging is theirs):

- done in limited time; things may be missed, the tagging may be biased;
- some tags were left out deliberately: `frog` is not set on some runs of the rule with the
  frog-like moving object although a frog appeared, because it appeared late or lived
  too short;
- tags are good for classification, a gallery, showing to other people; as a driver of
  novelty discovery they may be too crude or naive. At most lighthouses.

So metric engineering should not depend on tags. The idea: grow the metric set by
something akin to **Gram–Schmidt orthogonalization**, starting from a single dumbest
metric, adding new metrics automatically and routinely. That needs a closer look at what a
metric is made of.

## Ingredients of a metric

Nearly every current metric is the same few steps chained:

```
metric = time aggregation ∘ summary ∘ pattern histogram ∘ transforms ∘ trajectory
```

1. **Transforms** (a sequence of fields into a sequence of fields): coarse-graining by 2×2
   majority (`ctx_entropy_s2`, `_s4`); state projection, background vs objects (`euler`,
   `shift_matching`, `growth`); temporal difference, "did it change" (`activity`); period
   filtering (`periods`, the movers prototype of vibe 000006); shift (`shift_matching`);
   perturbation, a twin run (`damage`).
2. **Pattern histogram**: counts of a small space-time pattern: one cell
   (`state_entropy`), a pair at offset d (`spatial_corr`), a cell with 4 neighbours
   (`ctx_entropy`), a cell and itself a lag later (`temporal_mi`, `lag_activity`), local
   topology (`euler`).
3. **Summary** of the histogram: a share, entropy, conditional entropy, correlation
   normalized by chance, mutual information, a count.
4. **Time aggregation**: pooled or sampled per bin, final; then the Python reductions
   (mean, trend, two-phase fit; `features.py`).

The current metrics are a few hand-picked points in this space of compositions, mostly
summaries of local space-time pattern statistics. There is theory behind that basis: block
entropies and entropy densities (Grassberger, Crutchfield and others), local statistical
complexity over light cones (Shalizi).

## Orthogonalization

Gram–Schmidt on 1, x, x², … in order of increasing complexity gives the Legendre
polynomials: the order makes the result canonical. Here:

1. **Enumerate candidate metrics by complexity**: the number of ingredients composed, the
   window size and scale; the dumbest first (e.g. the density of one state).
2. **Project out what is known**: predict the candidate's values across runs from the
   accepted metrics and keep the residual. Non-linearly (nearest neighbours or trees on
   ranks): metrics depend on each other non-linearly, and linear orthogonalization removes
   only linear dependence.
3. **Accept if the residual is signal**: the most orthogonal metric is noise (a hash of
   the last frame). A property of a rule repeats across seeds, ideally sizes too: the
   residual must vary between rules much more than between seeds of one rule (*intraclass
   correlation*). `corpus1-2n` / `2s` and example-rules have 3 seeds per rule.
4. Repeat: the space grows one new, reproducible direction at a time. Tags only check the
   result afterwards.

## The residual also flags runs

Across runs, the residual admits a metric. Per run, a large reproducible residual says
"this run does something the existing metrics don't predict": novelty without tags and
without "what we have seen before" (the order dependence the user objected to in vibe
000007's novelty).

## Weak points

- **Order still matters**, as in Gram–Schmidt. The complexity order fixes it, but
  complexity needs a definition (number of ingredients, window, cost).
- **Reproducible is not interesting**: a stable but dull difference (e.g. tied to the
  rule's NoChange share) passes. Orthogonalization keeps the space free of redundancy and
  noise; what matters still needs quality and the eye.
- **The candidate space is combinatorial**: enumerate lazily, cheapest first; screen on a
  subsample.
- **Prototypes in Python on replayed fields** (`core.step_field`): slow, fine for screening
  on a few thousand runs; only accepted metrics go to C++ (`ca`, `ca_cuda`, registry,
  golden records).

## Open

- How to define complexity of a composition, so that the order is canonical.
- Which predictor for the projection, and how its own errors affect the residual.
- How the ICC threshold is set; whether sizes, not only seeds, must agree.
- Whether pattern histograms themselves (rather than their summaries) should be the
  coordinates.
