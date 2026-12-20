# Finding interesting rules: concepts

- Created: 2026-12-20
- Kind: design concepts, agreed with the user in discussion (2026-12-20); the basis for the
  API and Python packaging that come next. Context: vibe 000005 (metric space and
  navigation), vibe 000006 and vibe 000003 "M7.1 in detail" (metrics against tags).

## Why concepts

People hold few things at a time, so a technology is easier to understand, and to plan with,
when it is packaged as a hierarchy of a few simple concepts, each with few connections.
That suits AI agents working on it too. Where possible the concepts reuse established
names from statistics, machine learning and artificial-life research, so they connect to
known material instead of adding jargon.

## The goal, and what it is not

The goal is to **find interesting rules**. Automatic tagging (a classifier trained on tags,
e.g. a neural network) is neither necessary nor sufficient for that: a detector finds more
of what is already tagged, not something new, and with 5–20 runs per tag it would mostly
memorize them.

Tags are still essential, in three roles:

1. **Checking the space**: do the metrics tell apart what the eye tells apart? Where they
   do, distance in feature space means something; where they don't, the space is blind
   (input to metric engineering, concept 6).
2. **Explaining**: a tag says why a run looks interesting (at this size and start it shows
   this behavior); vocabulary to reason with, not a training target.
3. **Measuring the search**: the hit rate of a strategy, the share of the runs it showed
   that were marked interesting, compares strategies.

## Concepts

Each depends only on the ones above it.

```
1. Feature space      how a run becomes a row of comparable numbers
   ├─ metric          a record column (ca::metrics, C++)
   ├─ feature         a metric reduced to one number (scalar, element, series reduction)
   └─ reference       the runs a feature is ranked against (percentile within a group)

2. Question           what the tags let us ask
   ├─ tag, aspect     the labels
   ├─ labelled set    positives / negatives / unknown, per tag
   └─ stratum         the start: comparisons only within one

3. Evidence           how well a feature answers a question
   ├─ separation      AUC over pairs within a stratum
   ├─ chance          permutation test, best of all features
   └─ stability       bootstrap over rules

4. Search             where candidate rules come from
   ├─ sampling        random rules (the corpus scans)
   ├─ neighborhood    one-entry mutations of liked rules (the user's manual method)
   └─ protocol        more sizes, starts, steps for selected rules

5. Selection          which runs to show, in what order
   ├─ filter          drop the plainly dull
   ├─ quality         how interesting in itself (an absolute estimate)
   └─ coverage        regions of the space, each with its best example

6. Metric engineering whether the space needs a new metric, and which
   ├─ gap             where the space is blind
   ├─ candidate       a proposed metric, prototyped cheaply
   └─ admission       does it add beyond the existing metrics

Loop: search → selection → review → tags → evidence → gaps → metrics → feature space
```

### 1. Feature space (`features.py`)

- **Metric**: what C++ writes per run (time series of 16 bins, scalars, short vectors).
- **Feature**: a metric reduced to one number: scalars as they are, vectors by element,
  series by mean, trend, von Neumann ratio and a two-phase fit (when the best "flat, then
  flat" step happens, the levels, how clean it is). About 160. *Feature engineering.*
- **Reference**: each feature as a percentile rank within the runs of the same start, state
  count and size, since raw scales are not comparable. *Rank normalization.* The rank
  depends on the population ranked against: a rank among the hand-picked example rules
  means something else than among random corpus rules (*reference drift*, see Transfer).

### 2. Question (`tagstats.comparisons`)

- **Labelled set** per tag: positives have the tag; negatives have another tag of the same
  aspect; the rest is unknown (an untagged run is unseen, not negative). *One-vs-rest
  within an aspect, with missing labels.*
- **Stratum**: the start. Tags depend heavily on it, so positives are compared only with
  negatives of the same start. *Stratified comparison.*

### 3. Evidence (`tagstats.pair_auc`, `chance`, `bootstrap`)

- **Separation**: AUC, the chance that a positive outranks a negative of the same start
  (0.5 nothing, 0 or 1 perfect). *Mann–Whitney U.*
- **Chance**: the tag shuffled within starts, the best AUC over all features each time; a
  real result beats that. *Permutation test with a max statistic* (many features tested).
- **Stability**: resampling whole rules, since runs of a rule are not independent.
  *Cluster bootstrap.*
- Tag similarity (shared runs, feature profiles) relates tags to each other; a side output.

### 4. Search

- **Sampling**: random rules of a family; the corpus scans.
- **Neighborhood**: one-entry mutations of liked rules (vibe 000005); interesting rules
  seem to cluster. Also gives contrasts for metric engineering (one entry kills a behavior).
- **Protocol**: more sizes, starts and steps for selected rules (backlog 000006).

### 5. Selection

- **Filter**: drop runs that are plainly dull (frozen, noise, fast death; 30–90 % of corpus
  runs). The one place where a classifier fits: the classes are clear and examples
  plentiful; partly there already (`is_frozen`, `is_noise`).
- **Quality**: an estimate of how interesting a run or rule is *in itself*, from its own
  metrics only, independent of what else was seen. Candidates: the `interesting` vs `dull`
  evidence (vibe 000006, finding 6: a clear change from noise to structure), complexity
  between frozen and chaotic, persistent structure, long transients. No true absolute
  measure is known; the user's verdicts calibrate the estimate.
- **Coverage**: the feature space split into regions, each keeping its **best** example by
  quality, not its first. *Quality-diversity* (MAP-Elites, Mouret & Clune 2015). Novelty
  (*novelty search*, Lehman & Stanley 2011) orders the review: far from the regions'
  representatives first.

**Quality and novelty are kept apart** (the user's concern: pure novelty makes
"interesting" relative to what happened to be seen first, so a better example in a region
seen early would be passed over):

1. Novelty orders, never discards. Scans keep every run; a ranking is a view.
2. **Challengers**: in a covered region, runs whose quality beats the region's
   representative are still shown; "seen" means "show only if better".
3. **Pairwise judgment**: a challenger is reviewed as "better than the representative?";
   people compare more reliably than they score, and each answer tests the quality
   estimate.
4. Novelty is distance to the representatives, not to everything viewed: viewing a dull
   run does not make its region covered.

Some relativity of "interesting" is irreducible (interesting as what improves the
observer's model, Schmidhuber); the separation confines it to ordering.

Related work: curiosity-driven discovery of diverse patterns in Lenia (Reinke, Etcheverry,
Oudeyer, ICLR 2020), close to this problem; ASAL (Kumar et al. 2024) with a vision model
as the feature space.

### 6. Metric engineering

A fixed metric set limits everything above: quality, coverage and novelty are only as good
as the space. So the questions "do we need a new metric?" and "which one?" belong in the
loop, answered as automatically as possible.

- **Gap** ("do we need one?", automatic from data already there):
  - tags not separated beyond chance (vibe 000006: `maze`, `islands`, `crowded`, ...);
  - pairs of runs tagged differently but close in feature space (the gap report of vibe
    000005);
  - pairwise verdicts the quality estimate gets wrong;
  - neighborhood contrasts: one changed entry kills a behavior, yet the features barely
    move.
- **Candidate** ("which one?", partly automatic): proposed metrics prototyped in Python on
  replayed fields (`core.step_field` from the initial field), as vibe 000006 did for
  connected components and movers, before any C++ work. Sources:
  - a person's idea aimed at a gap (backlogs 000009, 000010);
  - parametrized families searched automatically: coarse-graining scales, period filter
    lengths, neighborhood statistics, compressibility at several scales, component
    statistics, time windows;
  - learned descriptors (vision-model embeddings) as a **probe**: if they separate a tag
    the hand-made metrics miss, a metric is missing, and which frames and regions drive
    them hints at what kind.
- **Admission**: a candidate is kept if it closes a gap *beyond* the existing features
  (its separation given the best existing ones, not alone), beats the chance level of the
  whole family it was chosen from (a search over many candidates finds lucky ones), and is
  cheap enough for CPU and GPU (`ca`, `ca_cuda`). Then it becomes a C++ metric with the
  usual registry entry, golden records and `doc/metrics.md`.

A person still designs the final metric; automation says where the space is blind,
proposes and screens candidates, and tells whether one helped.

This depends strongly on tags, which the user rates as crude for discovery (limited time,
possible bias, deliberate omissions). A tag-free alternative, growing the metric set by
orthogonalization from the ingredients of metrics, is a raw idea in vibe 000008.

## Rules versus runs

"Interesting" is about rules; tags and metrics describe runs (rule × start × size × seed).
A rule's record aggregates its runs, and some aggregates matter in themselves:

- **best**: does the rule do something good from some start;
- **robustness**: does the behavior survive other seeds and sizes;
- **breadth**: how many different behaviors across starts.

## Transfer: example-rules to the corpus

What was learned on example-rules may not hold on `corpus1-*`:

| | example-rules | corpus1-* |
|---|---|---|
| size | 128² (tags almost only there) | 64² |
| starts tagged | fill-uniform, pixel-0-on-1, pixel-1 | fill-uniform, fill-sparse, pixel-1, patch-5, disk-16, flips; no pixel-0-on-1 |
| population | 56 hand-picked interesting rules | random rules, mostly chaos or dead |

Ranks need a fixed reference population (or one per target scan, knowingly); tags learned
only on `pixel-0-on-1` have no matching start; spatial and temporal features may scale with
size.

## Where the code stands

1–3 exist (`features.py`, `tagstats.py`, `tag_report.py`). 4: sampling only. 5: the filter
in part (`is_frozen`, `is_noise`, the stratified review preset). 6: by hand (vibe 000006
prototypes, backlogs 000009, 000010).

## Next

- The API and Python packaging around these concepts.
- The first use on the large scans: rank the corpus for review rather than tag it
  automatically: check that the separations hold at 64² among random rules (existing
  corpus marks); a review list per scan (filter, quality, coverage); neighborhoods of liked
  rules as small new scans.
