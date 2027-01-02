# Islands as initial states

Definitions of `ca::init_islands` (`ca/include/ca/init_islands.hpp`) and of the command
`ca_gold_pan islands`. Background and decisions: `vibes/000014_sampling-or-purposeful-search.md`
(milestone A1). Keep this file in step with the code.

## Islands

An **island** is a small pattern on a uniform background: a background state B and a
pattern in a box of w × h cells. Each cell holds an **offset** from the background: offset
k is the state (B + k) mod N, N the state count, so offset 0 is the background itself. The
box is minimal: its first and last row and its first and last column each hold a cell with
an offset other than 0. Placed in a field (`place`), the box sits at ((W − w) / 2, (H − h) / 2)
of a field W × H filled with B.

**Island code**: `B<background>:<w>x<h>:<rows>`, rows separated by `/`, each row the offsets
of its cells without separators; for example `B0:2x2:10/21` is the background 0 with the
cells 1 0 in the first row and 2 1 in the second. With more than 10 states every offset is
written with the number of digits of N − 1, zero-padded (`B3:2x1:0111` at 12 states: offsets
1 and 11).

## Enumeration

The islands of N states are enumerated in an order that depends on N alone, so an island's
position in it, its **ordinal**, does not depend on how many islands are taken.

- **Symmetries.** The 8 symmetries of the square (4 rotations, 4 reflections) do not change
  how a sum rule acts (the sum over the 8 neighbours is the same), so each pattern appears
  once up to them: in its lexicographically smallest form (offsets row by row) with
  w ≥ h.
- **Boxes** in order of area, then squarer first: 1×1, 2×1, 3×1, 2×2, 4×1, 5×1, 3×2, 6×1, 7×1,
  4×2, 8×1, 3×3, 9×1, …
- **Within a box**: fewer cells with an offset other than 0 first; then patterns invariant
  under more of the box's symmetries first (8 for a square box, 4 otherwise); then by the
  offsets, lexicographically. The background varies fastest: each pattern appears on the
  backgrounds 0, 1, …, N − 1 at consecutive ordinals.

The **budget** is the number of islands taken (the first ordinals); a **box limit** WxH
stops the enumeration after the box WxH in the order above (so `3x3` includes 8×1 and
4×2, which come before it). The last box whose islands were all taken is reported.

Islands per box, all backgrounds:

| box | N=2 | N=3 | N=4 | N=5 |
|---|---|---|---|---|
| 1×1 | 2 | 6 | 12 | 20 |
| 2×1 | 2 | 9 | 24 | 50 |
| 3×1 | 4 | 27 | 96 | 250 |
| 2×2 | 6 | 45 | 180 | 525 |
| 4×1 | 6 | 63 | 312 | 1 050 |
| 5×1 | 12 | 189 | 1 248 | 5 250 |
| 3×2 | 24 | 486 | 3 840 | 18 750 |
| 3×3 | 132 | 7 452 | 131 520 | 1 222 500 |

## Pre-run

The **pre-run** of an island under a rule runs it for T steps (default 64) exactly: as on a
torus too large for anything to wrap around. A change spreads at most one cell per step,
so a torus of side max(w, h) + 2T + 2 is enough; only the box of cells that differ from the
background, plus a margin of one cell, is computed, so islands that vanish or stay small
cost little.

- **Background.** The uniform background evolves by the uniform-field map g of the rule
  (`ca::analysis::uniform_map`, `rule-features.md`): B, g(B), g(g(B)), … A **frame** at step t
  is the background state at t and the **pattern**: the box of cells that differ from it
  and their offsets from it.
- **Repeat.** If the frame at step t equals the frame at an earlier step t₁ (same
  background state, the same pattern up to position and the 8 symmetries), the evolution
  repeats from then on. With the pattern reproduced exactly (no symmetry) and its box shifted
  by (dx, dy), the period is t − t₁. With the pattern reproduced through a symmetry σ, it is
  reproduced exactly after m repeats, m the order of σ (2 for a reflection, 4 for a quarter
  turn): the period is m (t − t₁), the shift the sum of σᵏ d over k < m, d the shift of the
  box centre in one repeat. Life's glider reappears mirrored after 2 steps: period 4, shift
  (±1, ±1). Repeats are looked for from step 0 on, between frames on the same background
  state (so with a background of period k, every k-th frame).
- **Merging.** An island whose frame equals a frame that an earlier island (in ordinal
  order) went through has the same future from there: it is **merged** into that island and
  its pre-run ends. Frames are compared by a 128-bit hash, free of position and symmetry;
  merging is checked on frames whose box has at most `merge_cells` cells (default 1024),
  since islands meet early, while small, and hashing every frame of large patterns would be
  most of the cost. A repeat within one island is always found (a cheap invariant first,
  then the hash, then the cells).
- **Early stop.** At step `early_step` (default 24; 0 never; it applies only strictly
  between t₀ and T) an island whose box grew in width and height by G or more since t₀, at
  `growth_speed` of at least `early_speed` (default: `max_speed` of the profiles), with more
  than `early_share` (default 0.25) of its interior changed (both measured as at T, below,
  with the early step in place of T) ends as `grows_active_interior` and `steps_run` is the
  early step. Such chaotic growth is most of the cost of pre-runs: the box grows as t, the
  work as t³. `early_share` is well above `still_share` because fractal fills may still be
  settling at step 24. Measured (vibe 000014, A2): on 80 random rules of 5 states, 1000
  islands each, 0.10 s per rule instead of 1.07 s, the same kept islands but for about 1 in
  100; at step 24, chaotic growth changes 0.48 or more of the interior in 90 % of the
  islands, fractal fills at most 0.37, almost all below 0.2; on the 24 example rules of
  experiment `2026-12-30_init-islands`, 7 kept islands are lost (movers growing fast at
  step 24 and slower later), the others are the same.

**Outcomes** (column `outcome`):

| outcome | meaning |
|---|---|
| `vanished` | the field became uniform (only the background) |
| `periodic` | still life or oscillator: a repeat with no net shift |
| `spaceship` | a repeat with a net shift (dx, dy) per period |
| `spaceship_debris` | the last frame (at T, else at `debris_steps`) splits into parts apart forever, each periodic alone, at least one a spaceship (below, "Spaceships with debris") |
| `bounded_aperiodic` | ran T steps; the box's width and height grew by less than G from step t₀ to T |
| `grows_line` | the width or the height grew by G or more, not both (puffers, line growers) |
| `grows_still_interior` | both grew; the interior is still: at most `still_share` of its cells changed, and it has at least 2 states (fractal fillers) |
| `grows_active_interior` | both grew; the interior changes more, or is empty (chaotic growth, methuselahs) |
| `merged` | reached a frame of an earlier island |

Parameters: T `steps` 64; t₀ `transient` 10; G `growth` 8; d `interior_depth` 4;
`still_share` 0.05; `merge_cells` 1024; `early_step` 24, `early_speed` (`max_speed`),
`early_share` 0.25; `debris_steps` 256, `part_steps` 256.

- The **interior** is the cells of the last frame's box at least d cells from its edge; it
  is compared with the latest earlier frame on the same background state (one period of the
  background before). **`interior_change`** is the share of its cells that differ. Measured
  on the example rules: fractal fillers 0–0.07 (mostly below 0.03), chaotic growth 0.13–0.6.
- **`growth_speed`**: the mean growth of the box per side and step from t₀ to T, in the
  direction that grew more: max(Δw, Δh) / (2 (T − t₀)). 1 is the light speed (one cell per
  side per step), the most a rule over the 8 neighbours allows. Measured on the example
  rules: chaotic growth 0.8–1; Life's methuselahs about 0.2–0.3.

Other columns: `period`, `dx`, `dy` (spaceships, for `spaceship_debris` of the fastest
ship; `period` also for `periodic`); `found_step` (the step at which the outcome was seen:
the field became uniform, the repeat or merge was found, the step of the frame that was
split, else T); `merged_into` (the earlier island whose frame was reached) and
`merged_root` (the end of the chain of merges), −1 if not merged; `width`, `height`, `cells`
(box and count of non-background cells of the last frame, or of the frame that was split);
`steps_run`; `ships`, `ship_codes`, `debris_cells` (below).

### Spaceships with debris

A ship that leaves debris behind (still pixels, a block, an oscillator) never repeats as a
whole, so its pre-run ends as `grows_line` or `bounded_aperiodic` (vibe 000014, A4; runs
39823 and 39915 of `islands-examples` in the A3 experiment). Such an island is split into
parts and the parts are run alone.

- **Locality.** A cell's next state depends on its 3 × 3 neighbourhood, so groups of cells
  (other than the background) at Chebyshev distance 3 or more do not affect each other in
  the next step; groups can interact only by first coming within 2 cells of each other.
- **Parts.** The **initial parts** of a frame are the groups of its cells linked at
  Chebyshev distance 2 or less. A part **alone** is the part on the background, nothing
  else.
- **Split.** All parts run alone, in step, on the plane. After each step, two parts within
  2 cells of each other are merged into one part (their cells in the frame united), which
  runs again from the frame (the other parts' runs stay valid: they do not depend on it).
  So until two parts approach, the parts' runs are exactly the real evolution, and parts
  that never approach are really independent. A ship whose own pieces are apart for a few
  steps (run 19237062 of `islands-5s`: a ship of period 37 in two halves for up to 6
  steps) is merged back into the whole ship.
- **Repeat of a part**: its frame equals an earlier one shifted (background state and
  pattern, without symmetries, so the period is the true one). A part that vanishes
  counts as repeated (debris that dies). A repeated part is not stepped any more: its
  frames follow from its cycle.
- **Apart forever.** When every part has repeated, each pair of parts must have an axis
  along which their boxes are at least 3 cells apart at every step of a common period (the
  least common multiple of their periods) and their relative shift over that period does
  not shrink the gap. Then the gap never shrinks, the parts never interact, and the
  island's future on the plane is the union of the parts' futures.
- **Outcome.** The island is `spaceship_debris` if the split succeeds with at least one part
  a spaceship. Without a result (fewer than 2 parts, no ship, a part not repeated within
  `part_steps`, a part alone growing past 2 c + 64 cells with c the frame's cells (a
  puffer's engine rebuilds its trail), a common period above 4 `part_steps`, a frame of
  more than 4096 cells), the outcome stays.
- **When.** Islands ending as `bounded_aperiodic` or `grows_line` are split at T; if that
  gives no result and `debris_steps` (default 256; 0: no analysis) is above T, the island
  is evolved again to `debris_steps` and split there (a ship may separate from its debris
  only later). Frames after T are not used for merging, so merges and the other outcomes do
  not depend on the analysis.
- **Ships.** Each ship is recorded as an island: its cells on the background in the phase
  of its cycle with the smallest box area (ties: fewer cells, then the smallest canonical
  island: background, then offsets; so the choice does not depend on the phase the cycle was
  first seen in, nor on a cycling background's phase), in
  canonical form (the view under the symmetries of the square with width ≥ height and the
  smallest offsets, as in the enumeration), so the same ship from different islands has the
  same code. Columns: `ships` (ship parts), `ship_codes` (the distinct ships' codes),
  `debris_cells` (the cells of the other parts in the frame that was split). A `spaceship`
  island records its own ship the same way (the phase of the smallest box over its repeat).
  A ship's code is an initial state: in the web UI's Playground, or as a recipe, the ship
  runs alone and clean (the ship of 39915 orbits the torus instead of crashing into its
  debris).
- **Cost.** On rules of `islands-5s` with candidates, about 2 ms per candidate island.
- **Not found.** Puffers (the moving engine alone does not repeat), ships beside growing
  or chaotic debris, ships separating only after `debris_steps`.

## Profiles

A **profile** says which outcomes go on to full runs (column `kept`):

| outcome | `movers` | `fillers` |
|---|---|---|
| `vanished`, `periodic`, `merged` | drop | drop |
| `spaceship`, `spaceship_debris` | keep | drop; keep with `keep_spaceships` |
| `bounded_aperiodic`, `grows_line` | keep | drop |
| `grows_still_interior` | drop | keep |
| `grows_active_interior` | keep if `growth_speed` < `max_speed` (methuselahs), else drop | drop |

`max_speed` default 0.75 (chaotic growth is at 0.8–1 on the example rules). Several
profiles can be given: an island is kept if any of them keeps it.

## Command

```
ca_gold_pan islands RULE --budget N [--box WxH] [--profile movers|fillers|movers,fillers]
                         [--max-speed 0.75] [--keep-spaceships] [--steps 64]
                         [--transient 10] [--growth 8] [--depth 4] [--still-share 0.05]
                         [--merge-cells 1024] [--early-step 24] [--early-speed S]
                         [--early-share 0.25] [--debris-steps 256] [--part-steps 256]
                         [--all] [--json]
```

The budget is mandatory: it sets the cost (about 0.1 s per 1000 islands of 5 states on
one thread with the early stop; up to about 1 s without it). The command prints the counts per
outcome (all islands and kept ones), a table of the kept islands (with the debris cells of
`spaceship_debris`) and the distinct ships of all islands as codes; `--json` gives the kept
islands (all with `--all`) as JSON lines.

## Islands in scans

A scan description takes islands in place of `inits` and `seeds`, at the top level (run
stage 1) or in a stage of `stages` (vibe 000014, A2):

```yaml
islands:
  budget: 1000                 # mandatory: it sets the cost
  box: 2x2                     # optional: no island past this box
  profiles: [movers, fillers]  # default [movers]
  # optional pre-run parameters: steps, transient, growth, interior_depth, still_share,
  # merge_cells, max_speed, keep_spaceships, early_step, early_speed, early_share,
  # debris_steps, part_steps
sizes: [64]
```

- **Slots.** The stage's slots are the islands of the **complete boxes** within the budget
  (and up to `box`), per state count of the scan: at 5 states a budget of 1000 covers the
  boxes up to 2x2, 845 islands. The flip (states i and N−1−i swapped) turns an island into
  another island of the same box, so such a set holds the flips of all its islands and
  `flip_sym: cover` needs no flipped recipe. A scan with several state counts has as many
  slots as the largest set; ordinals beyond a state count's set are gaps.
- **Runs.** The recipe is the preset `islands` (node `ca_island_state`): the seed is the
  island's ordinal, the island's box is centred on the field of each of the stage's
  `sizes`. A run is still (rule, recipe, size, seed), so it replays (`run_at`, `show`, the
  web UI) like any run. For each rule that enters the stage, the worker pre-runs the
  stage's islands; only those a profile keeps get runs, which then go through `drop_runs`
  and `dull_stops` as usual. The slots of the other islands are runs not made, like the
  slots of a stage the rule did not enter. Units hold whole rules.
- **Columns of island runs** (null in other runs; only in scans with an island stage):
  `island` (the code), `island_outcome`, `island_period`, `island_dx`, `island_dy`
  (spaceships; with debris, of the fastest ship), `island_speed` (growth outcomes),
  `island_ships` (the ships' codes, a list; the run view links each to the Playground at
  the run's size), `island_debris` (debris cells of `spaceship_debris`).
- **Per-rule table**: for each island stage k, `stage<k>_island_<outcome>` (islands per
  pre-run outcome) and `stage<k>_island_kept`, and `stage<k>_island_ships`: the distinct
  ships of the rule's islands in the stage, kept or dropped (merged islands have the ships
  of the island they merged into), in the order of the first island giving each, as codes;
  null for rules that did not enter the stage. Scans before A4 (no `debris_steps` in their
  spec) read as `debris_steps: 0`.
  `scan rules` redoes the pre-runs (they are exact, so the counts are the same).
- **With other stages.** Later stages' `when` tests read island runs like any runs:
  islands then random fills, or the other order, are plain descriptions. Rerunning the
  kept islands on a bigger field is a second island stage with the same parameters, a
  bigger `sizes` and a `when` test: the pre-runs are deterministic, so it keeps the same
  islands.
- `scan start --dry-run` times the pre-runs of the first rules and the runs of their kept
  islands for its estimate.
- **Similar runs.** Islands that grow alike but not identically are not merged (merging
  needs the same frame), so a rule may keep hundreds of nearly identical runs. The
  description key `similar` reduces them to representatives, simplest island first
  (`metrics.md`, "Similar runs"); spaceship islands (with debris too) are similar only to
  runs with the same ships (their codes).
- **Lone spaceships** on a W × W torus have a global period of at least W (W for a ship
  moving one cell per step whose period divides W): `vanished` with `period` below W
  (e.g. `{period: 63, cells: 64}` at 64 × 64) keeps them.

**One island as a recipe**: `ca_gold_pan recipe island B0:2x2:10/21 [--name NAME]` stores
the preset with its input `island` set to the code, for runs from that island whatever the
seed (`ca_gold_pan run --init NAME`). Unlike the preset it is not flip-symmetric: with
`flip_sym: cover` it gets a `~flip` variant.
