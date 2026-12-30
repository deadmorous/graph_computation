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

**Outcomes** (column `outcome`):

| outcome | meaning |
|---|---|
| `vanished` | the field became uniform (only the background) |
| `periodic` | still life or oscillator: a repeat with no net shift |
| `spaceship` | a repeat with a net shift (dx, dy) per period |
| `bounded_aperiodic` | ran T steps; the box's width and height grew by less than G from step t₀ to T |
| `grows_line` | the width or the height grew by G or more, not both (puffers, line growers) |
| `grows_still_interior` | both grew; the interior is still: at most `still_share` of its cells changed, and it has at least 2 states (fractal fillers) |
| `grows_active_interior` | both grew; the interior changes more, or is empty (chaotic growth, methuselahs) |
| `merged` | reached a frame of an earlier island |

Parameters: T `steps` 64; t₀ `transient` 10; G `growth` 8; d `interior_depth` 4;
`still_share` 0.05; `merge_cells` 1024.

- The **interior** is the cells of the last frame's box at least d cells from its edge; it
  is compared with the latest earlier frame on the same background state (one period of the
  background before). **`interior_change`** is the share of its cells that differ. Measured
  on the example rules: fractal fillers 0–0.07 (mostly below 0.03), chaotic growth 0.13–0.6.
- **`growth_speed`**: the mean growth of the box per side and step from t₀ to T, in the
  direction that grew more: max(Δw, Δh) / (2 (T − t₀)). 1 is the light speed (one cell per
  side per step), the most a rule over the 8 neighbours allows. Measured on the example
  rules: chaotic growth 0.8–1; Life's methuselahs about 0.2–0.3.

Other columns: `period`, `dx`, `dy` (spaceships; `period` also for `periodic`);
`found_step` (the step at which the outcome was seen: the field became uniform, the repeat
or merge was found, else T); `merged_into` (the earlier island whose frame was reached) and
`merged_root` (the end of the chain of merges), −1 if not merged; `width`, `height`, `cells`
(box and count of non-background cells of the last frame); `steps_run`.

## Profiles

A **profile** says which outcomes go on to full runs (column `kept`):

| outcome | `movers` | `fillers` |
|---|---|---|
| `vanished`, `periodic`, `merged` | drop | drop |
| `spaceship` | keep | drop; keep with `keep_spaceships` |
| `bounded_aperiodic`, `grows_line` | keep | drop |
| `grows_still_interior` | drop | keep |
| `grows_active_interior` | keep if `growth_speed` < `max_speed` (methuselahs), else drop | drop |

`max_speed` default 0.75 (chaotic growth is at 0.8–1 on the example rules).

## Command

```
ca_gold_pan islands RULE --budget N [--box WxH] [--profile movers|fillers]
                         [--max-speed 0.75] [--keep-spaceships] [--steps 64]
                         [--transient 10] [--growth 8] [--depth 4] [--still-share 0.05]
                         [--merge-cells 1024] [--all] [--json]
```

The budget is mandatory: it sets the cost (about 0.1–1 s per 1000 islands of 5 states,
most of it in islands growing at the light speed). The command prints the counts per
outcome (all islands and kept ones) and a table of the kept islands; `--json` gives the kept
islands (all with `--all`) as JSON lines.
