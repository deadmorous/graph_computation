# An atlas of features: moving objects with seeds that reproduce them

Created 2026-12-25. Design proposal (milestones only). Split from vibe 000011 (which became
"staged scans") on 2026-12-25. Related backlog issues: 000006 (per-rule search protocols),
000009 (moving-object detection), 000010 (connected-component metrics). Builds on vibe 000009
(initial-state editor) and vibe 000011 (early stop, initial states).

## Wanted (user, 2026-12-25)

- **An atlas of moving objects** for selected rules (interesting dynamics): sample random
  initial states on a small area; once a moving object (a puffer, a worm, another dynamic
  feature) is detected, make an initial state that reproduces that feature alone, so it can be
  referred to unambiguously. Today a frog is hard to find in a run tagged `frog`.
- **Atlas editing in the UI**: explore and update the atlas.

## The atlas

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

1. **Atlas search**: soups on an empty field, object tracking, extraction and verification,
   for a few selected rules (worms, frogs, `rich-dynamics`). Needs the early stop (vibe
   000011) and connected components (backlog 000010).
2. **Atlas store and UI**: the gallery per rule, "add to atlas" from a run view's selection,
   editing a seed in the editor (vibe 000009).

## Open questions

- Which rules get the atlas search first: tagged `rich-dynamics`, the example rules, or the
  rules with `frog` and `worm`? (A run showing a frog was added to the examples on
  2026-12-25.)
- Atlas storage: entries as CSV in the data repository (like labels), or as a scan of their
  own?
