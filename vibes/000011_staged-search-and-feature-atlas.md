# Better experiments: staged sieves, bigger fields, more initial states, an atlas of features

Created 2026-12-25. Design proposal (milestones only). Related backlog issues: 000004 (lifetime
depends on the field size), 000005 (deterministic initial states), 000006 (per-rule search
protocols), 000009 (moving-object detection), 000010 (connected-component metrics). Builds on
vibe 000009 (initial-state editor) and vibe 000010 (flags, rule ledger).

## Wanted (user, 2026-12-25)

- **Skip dull runs early**: sieves of different sizes, coarse then fine. Start with 64² runs
  as today; a blank state means no reason to continue the run; if the first runs of a rule
  show nothing promising, no more are scheduled and the rule counts as dull; otherwise go on
  with bigger sizes, more initial states, and so on.
- **Bigger fields when a rule is promising**: worms are dull on 64² but among the most
  exciting examples; they need 256² at least, 512² is enough; other things may need more.
  The trick is to detect automatically whether a bigger run is needed.
- **More initial states.** The four regular ones (pixel-1, pixel-0-on-1 and their flips) don't
  fit every state count: two states need no flips; more states have more cases of a pixel of
  state A on background B. Small X- or XY-symmetric islands up to L×L, with some distribution
  of states, could be interesting, but there are too many: pick randomly, constrain the choice,
  or let the rule suggest it.
- **An atlas of moving objects** for selected rules (interesting dynamics): sample random
  initial states on a small area; once a moving object (a puffer, a worm, another dynamic
  feature) is detected, make an initial state that reproduces that feature alone, so it can be
  referred to unambiguously. Today a frog is hard to find in a run tagged `frog`.
- **Atlas editing in the UI**: explore and update the atlas.

## Facts (2026-12-25)

- `ca::run` always makes `spec.steps` steps (`ca/src/run.cpp`); a run that is blank or in a
  cycle at step 20 still makes the other 980. `global_cycle` detects the cycle, so the end is
  known; stopping there and filling the remaining time bins from the cycle is exact for the
  metrics of a periodic field.
- A scan is a fixed product rules × recipes × sizes × seeds with index arithmetic
  (`spec.run_at(index)`). Rules may come from codes, `.rul` files or directories, so a
  follow-up scan over an explicit list of rules fits the current design.
- corpus1-5s: 86 % of runs are flagged dull (experiment 2); a quick death is common only from
  a single pixel (about 24 %).

## Staged sieves

- **Within a run**: stop at a cycle (blank or still: immediately; periodic: after the cycle is
  confirmed), and fill the remaining bins from the cycle. Saves most of the cost of the 5 %
  vanished runs and more in sparse state spaces. On the GPU each run is a block, so a block
  may finish early.
- **Within a rule**: stage 1 is a few cheap runs (64², a few recipes, short); the flags of
  vibe 000010 decide. All runs dull: the rule goes into the ledger as dull and nothing more is
  scheduled. Otherwise stage 2 adds recipes, seeds and sizes.
- **Orchestration as scans of scans**: a stage is an ordinary scan; the next stage's rules
  come from a query over the previous stage (a rule-list source, e.g. `- list: rules.txt` or
  `- query: SQL`, frozen into the spec at start). Index arithmetic and resume stay as they
  are; the ledger records which stage dropped a rule.

## Bigger fields

Signs that a run is limited by the field (to be checked on tagged runs, worms first):

- late death relative to the field size (backlog 000004: fat_worms die at 64² and 128², live
  at 512²);
- structures that grow to the field's scale: the largest component or the correlation length
  reaching a fair share of L (needs backlog 000010);
- moving objects that meet their own traces across the torus (translation cycles, collisions);
- activity still trending at the end (not steady).

Protocol: rerun at 2L, 4L, ... with the early stop, until the run lives through the step
budget or the budget is spent; the lifetime against L (lifetime ~ L^a) is a property of the
rule worth a column.

## More initial states

- **Pixel A on background B** for every ordered pair: N(N−1) recipes (2 for two states, 20 for
  five; today's four are a subset). The flip (s → N−1−s) maps pair (A, B) to the pair
  (N−1−A, N−1−B), which is in the set already, so the set is closed under the flip and needs
  no `~flip` variants: all pairs on canonical rules cover both twins. Deterministic: seed 1
  only (backlog 000005).
- **Symmetric islands** up to L×L: with D4 symmetry an L×L island has about L²/8 free cells,
  N^(L²/8) islands (L = 8, N = 5: 5^10, about 10^7): too many to enumerate. Random draws with a
  seed (the recipe takes one), constrained: symmetry group (mirror X, mirror XY, D4),
  density, which states (only those the rule doesn't turn into background at once).
- **Rule-informed choice**: states and small patterns that survive a few steps of the rule
  alone (a quick pre-run per candidate) as the alphabet for islands.

## The atlas of features

Search (per selected rule, backlog 000006):

1. Drop a random small soup (e.g. 16×16, or a symmetric island) at the centre of an empty
   field (e.g. 256²); run with an early stop.
2. Detect objects that separate from the rest: connected components over the background
   (backlog 000010), tracked over steps; a component that keeps its shape up to a shift
   with period p is a spaceship; one that moves and leaves a trace is a puffer or a worm; one
   that emits others is a gun.
3. Extract a seed: at a step after the object separated, crop its bounding box plus a margin.
4. Verify: run the crop alone on an empty field; it must show the same behaviour (period and
   displacement for spaceships, growth for puffers). Shrink the crop while it still does.
5. Canonical form (translation, and D4 when the rule is symmetric) and its hash: the same
   object found twice is one entry.

An **entry** is a trajectory: rule, an image recipe (vibe 000009: the seed placed on a
background) and a size; so marks, tags and the run view work for it as for any run. Fields
of its own: kind, period, displacement (speed and direction), first found in (run, step,
place), the search that found it.

**Atlas in the UI**: per rule a gallery of entries (thumbnail, kind, speed), each opening in
the run view; "add to atlas" from a selection in a run view (copy, then the editor's crop
and verify); edit an entry's seed in the editor and save it as a new entry or replace it.

## Milestones

1. **Early stop** in `ca::run` and `ca_cuda` (bins filled from the cycle; golden records must
   not change for runs that don't stop).
2. **Staged scans**: rule lists from a query; a two-stage experiment on one corpus, using the
   flags and ledger of vibe 000010; measure the cost saved and what tagged runs stage 1 drops.
3. **Initial states**: pixel A on B for all pairs; symmetric random islands; seed-independent
   recipes run once.
4. **Bigger fields**: the signs above checked on tagged runs; the escalation protocol as a
   stage.
5. **Atlas search**: soups on an empty field, object tracking, extraction and verification,
   for a few selected rules (worms, frogs, `rich-dynamics`).
6. **Atlas store and UI** (needs vibe 000009, milestones 1–2).

## Open questions

- Which rules get the atlas search first: tagged `rich-dynamics`, the example rules, or the
  rules with `frog` and `worm`?
- Stage 1's budget: how many runs and steps before a rule is judged dull?
- Atlas storage: entries as CSV in the data repository (like labels), or as a scan of their
  own?
