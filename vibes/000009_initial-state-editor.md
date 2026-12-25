# An editor for initial states in the web UI

Created 2026-12-25. Design proposal; milestone 1 detailed, the others are milestones only
(each is detailed just before it is implemented). Milestones 1–3 implemented 2026-12-25 (see the end). The atlas of moving objects (vibe 000012) builds on it.

## Wanted (user, 2026-12-25)

A way to specify an initial state in the UI: an editor for an N-state image where the user
can

- paint with a square or round pencil of size 1–500 cells, with a palette showing which
  colour is which state;
- copy and paste an area, importantly from a frame of a run;
- shift the image cyclically in both directions (the field is a torus);
- save the image, and load one; a loaded image is normalized to a paletted image of N
  colours, reusing the image's palette colours where possible;
- use the image in a custom run.

## What exists

- **Playground** (`#/play` in `app.js`): rule code, recipe, size and seed make a trajectory
  key; the run view shows it, and marks given there belong to that trajectory. A run of a
  painted state needs nothing new here once the state is a recipe.
- **Recipes are content-addressed** gc graphs (`store.py`). A recipe may refer to a file
  through an input whose destination port is named `file`; `add_text` copies such files into
  `recipes/files/<sha256>.<ext>` and rewrites the reference. The id covers the file's hash,
  so a painted state saved twice is one recipe.
- **`image_loader`** (`gc_app/src/nodes/visual/image_loader.cpp`) reads a paletted PNG
  (bit depths 1–8) into an indexed image with a colour map (inputs `file`, `min_state`).
  **`fit_image`** centres an image on a background of the field's size (cropping a larger
  one), and `clamp_states` makes it the recipe's `initial_state`. A recipe
  `image_loader → fit_image → clamp_states` already works (`tests/test_store_run.py`,
  `IMAGE_RECIPE`); the recipe contract requires the output to have the trajectory's size,
  which `fit_image` guarantees.
- The store (`store/recipes/`, `store/files/`) is committed in the data repository; today it
  holds the 11 named preset recipes only.
- **The run view computes frames in the page** (WebGL2, equal to `ca::step`), so the field at
  any step is in the page: copying an area of a frame needs no server round trip.

## Proposal

- **An editor page**, `#/edit`: a canvas over a `Uint8Array` field of W×H cells and N
  states, shown with the viewer's colours; zoom and pan; tools: pencil (square or round,
  1–500), rectangle selection, copy, cut, paste (placed by dragging, wrapping across the
  edges), fill of a selection with a state, cyclic shift (arrow keys, or drag with a
  modifier), resize (crop or pad with a background state), undo and redo.
- **A clipboard shared between pages and tabs** (`localStorage` plus the `storage` event, or
  a `BroadcastChannel`): cells plus width, height and state count. The run view gets a
  selection tool and "copy", and "edit this frame", which opens the editor with the current
  frame.
- **Saving a state makes a recipe.** The page sends a paletted PNG (one palette entry per
  state, so the image is readable elsewhere) to a new endpoint; the server stores it as the
  file of a generated recipe and returns the recipe id; an optional name goes into the names
  file as for other recipes. "Run" then opens the playground with that recipe.
- **Image versus field size.** Two uses pull apart: a full field (W×H equal to the run's
  size) and a small seed (a glider, an island) to be run on any field. Proposal: the
  generated recipe places the image at the centre of a field of the trajectory's size, on a
  background state, and refuses a field smaller than the image. A full-size image is the
  special case; the same seed runs at 64² and 512².
- **Loading an image**: paletted PNGs only, palette index = state; the image's palette
  colours are used for display (see Decisions).

## Decisions (user, 2026-12-25)

- **Placement**: the image is centred on a background (`fit_image`); fine placement is the
  user's, by cyclic shift in the editor (Shift + mouse drag).
- **Only paletted PNGs** are accepted: palette index = state. No quantization of other images
  (so the former milestone 4, "import", is gone); the image's palette colours are reused for
  display.
- **A tidy store.** The store is part of the data repository; intermediate images must not
  pile up there. So a trial run of an edited state doesn't touch the store (the run view
  takes the field from the page), a recipe is made only on an explicit "save", a name is
  given only on request, and unnamed recipes that nothing refers to can be pruned.
- **Zoom and pan** with the mouse wheel and drag; **cyclic shift** with Shift + drag.

## Milestones

1. **Editor**: page, view (zoom, pan), painting, palette, cyclic shift, selection, copy and
   paste within the page, undo; load and save paletted PNG files on the user's disk.
2. **Run it**: a trial run of the edited field from the page (no store); "save as recipe"
   (endpoint, the `image_loader → fit_image → clamp_states` graph, optional name), after
   which marks work; `ca_gold_pan recipe prune` (dry run unless `--apply`): unnamed recipes
   not referred to by any scan spec, mark or comment, and files no recipe refers to.
3. **Copy from runs**: the clipboard shared between pages and tabs, selection and copy in the
   run view, "edit this frame".

## Milestone 1 in detail (2026-12-25)

Page `#/edit` (link "Editor" in the navigation), `static/editor.js` for the page and
`static/field_edit.js` for pure functions (field operations, brush, PNG codec), so they can be
tested without the page.

**Model.** A field: `Uint8Array` of W×H cells (row 0 at the top), the state count N
(2–254, as the viewer), a palette of N colours (the viewer's `paletteRgba(N)` unless an image
brought its own). Two current states: primary (left button) and secondary (right button),
chosen by clicking a palette swatch (left / right click) or keys 0–9 for the primary.

**View.** The field is drawn 1:1 into a canvas (`putImageData`, changed rectangles only) and
shown scaled with CSS (`image-rendering: pixelated`), as the run view does.

| Input | Action |
|-------|--------|
| wheel | zoom about the cursor (×1.25 per notch, from fit-to-window down to 1/4 and up to 64 screen pixels per cell) |
| middle drag, or Space + left drag | pan |
| left / right drag (pencil) | paint with the primary / secondary state |
| left drag (selection tool) | select a rectangle |
| Shift + left drag | cyclic shift of the whole field by whole cells, live; one undo step |
| arrows, Shift + arrows | cyclic shift by 1, by 10 cells |
| `[` `]` | pencil size down / up |
| Ctrl+Z, Ctrl+Shift+Z (Ctrl+Y) | undo, redo |
| Ctrl+C, Ctrl+X, Ctrl+V, Delete | copy, cut, paste, fill the selection with the secondary state |
| Esc | drop the selection or the floating paste |
| `F` | fit the field to the window |

A status line shows the cell under the cursor and its state, the zoom and the field size.

**Pencil.** Square or round, size 1–500 cells (a number field and a slider); a stroke stamps
the brush along the line between mouse events, so fast strokes have no gaps; the brush wraps
on the torus.

**Selection, copy, paste.** A rectangle (shown as a marching outline); copy keeps cells,
width, height and N in a page clipboard (shared between pages in milestone 3). Paste makes a
floating block that follows the mouse; a click places it (wrapping across edges), Esc drops
it. Pasting states not below N is refused with a message.

**Field operations.** New (W×H, N, fill state); resize (crop or pad, centred, padding with the
secondary state, the same arithmetic as `fit_image`); change N (refused if the field holds a
state not below the new N).

**Undo.** A stack of snapshots, one per operation (a stroke, a shift drag, a paste, a
resize); at most 100 steps or 256 MB, the oldest dropped first.

**Files.** Save: a paletted PNG (bit depth 8, PLTE with the palette's N colours, IDAT
compressed with the browser's `CompressionStream("deflate")`, CRC-32 in JS), downloaded with
a file name the user types. Load: a file picker or drag and drop; the PNG is decoded in JS
(`DecompressionStream`, unfiltering; colour type 3 only, bit depths 1, 2, 4, 8; anything else
is refused with a message); N = the palette length, or the highest index used + 1 if the
palette is longer; the palette's colours are used for display. The editor's state persists in
`localStorage` across reloads (small fields only; larger ones are kept as long as the page
lives).

**Tests.** A self-test page in headless Chrome, as the viewer's (`tests/test_ui.py`): PNG
round trip (encode, decode, equal; bit depths of a few repo images); JS decoding of a repo
image (`examples/cell_aut/images/life/acorn.png`) equals the field of `IMAGE_RECIPE`
(decoded by `image_loader` in C++); brush, stroke, wrapped paste and cyclic shift against
small hand-computed fields.

Not in milestone 1: running the field, the store, the run view's selection.

### Milestone 1 as implemented (2026-12-25)

As planned, with these details:

- The view is a CSS transform of the field canvas (not scrolling), so the wheel zooms about
  the cursor and the field can be panned past the window's edges; an overlay canvas draws
  the selection, the floating paste, the pencil outline and the field's border.
- `X` swaps the primary and secondary states; "Default colours" replaces an image's palette
  with the viewer's. A resize that adds states gives them the viewer's colours.
- The palette shows at most three rows of swatches (it scrolls beyond, e.g. 128 states).
- New fields start at 64×64 with 5 states.
- The self-test (`static/editor_selftest.html`, 52 checks, run by `tests/test_ui.py`) also
  has `image_loader` read the PNG files the page writes (a self-test-only endpoint,
  `/api/selftest/decode`), which milestone 2's recipes rely on.
- Checked by hand in headless Chrome (DevTools protocol): strokes with both buttons, Shift
  + drag across the edges, wheel zoom, middle and Space + drag pan, select, copy, paste,
  undo, load of a 128-state image, resize, save, restore after a reload.

## Milestone 2 in detail (2026-12-25)

**Padding** (user, 2026-12-25): when the image is smaller than the run's field, the user
chooses the padding state (default 0). It is the `background` of `fit_image`, so it is part
of the recipe: the same image with another padding is another recipe.

**The image recipe**, generated by the server from a paletted PNG:
`image_loader` (the PNG, by `store:files/<sha256>.png`) → `fit_image` named
`initial_state` (`size` from the runner, `background` = the padding). No `clamp_states`: the
recipe contract already refuses a field with a state not below the rule's state count, which
is the right answer for an image the rule can't run. `fit_image`'s background is an I8, so
paddings above 127 are written as their two's complement (−56 for 200), as the images'
states are.

**A scratch store**, `$CA_GOLD_PAN_DATA/tmp/store` (ignored by git, like all of `tmp/`),
same layout as the store. A trial run ("Run" in the editor) puts the recipe there. The web
UI's store falls back to it, so a scratch trajectory is viewed like any other; scans, the
command line and the labels see only the store. Recipes are content-addressed, so a recipe
moved from the scratch store into the store keeps its id, and so do trajectory keys and
links.

- **Save** (editor, with an optional name) puts the recipe into the store directly. A name
  must not be a preset's, nor another recipe's name.
- **Marking** a trajectory whose recipe is only in the scratch store moves the recipe into
  the store first (a mark means the recipe is in use); the run view says that a recipe is
  unsaved.

**`ca_gold_pan recipe prune`** (a dry run unless `--apply`): removes from the store the
recipes that have no name and are not referred to by a scan (`spec.json`), a mark, a comment
or another recipe (`flipped_from`), then the files no recipe refers to; with `--scratch`,
also empties the scratch store.

**The editor's run panel**: rule code (shared with the playground), size (default: the
field's size), padding state (default 0); "Run" opens the run view of the scratch recipe in a
new tab (the editor stays as it is); "Save recipe" with an optional name. Checked in the page
before sending: the field's states and the padding below the rule's state count.

**API**: `POST /api/recipes/image` `{png (base64), padding, name, scratch}` →
`{id, name, scratch}`; `/api/trajectory` also returns `scratch`.

**Tests**: Python: the image recipe (any padding, cropping, a state above the rule's count
refused), scratch fallback and promotion on marking, names refused, prune (dry run and apply,
each kind of reference keeps a recipe). Headless Chrome: unchanged plus the endpoint used
from the page.

### Milestone 2 as implemented (2026-12-25)

As planned. Details:

- `RecipeStore.with_scratch()` (the web UI's store), `add_image`, `promote`, `prune`,
  `check_new_name` (names: letters, digits, `.`, `_`, `-`; not a preset's, not taken);
  the API's `POST /api/recipes/image` refuses a name for a trial recipe, and returns the
  store's recipe when the same recipe is already there.
- A comment, like a mark, moves a scratch recipe into the store.
- `recipe prune --named` (user, 2026-12-25): a name alone keeps a recipe, so to see which
  names could go, `--named` also lists named recipes that no scan, label line or flipped
  variant refers to (never the presets and their `~flip` twins); `--apply` removes their
  names too. A source recipe stays as long as one of its flipped variants does (checked
  until nothing changes).
- "Run ▶" falls back to opening the run in the same tab when the browser blocks the new
  tab (the field is saved in the browser first).
- `recipe prune` on the data repository (dry run) found one recipe to remove: an older
  version of `fill-uniform` from the initial commit, referred to by nothing; left for the
  user to decide.
- Tests: `tests/test_image_recipe.py` (padding, cropping, padding above 127, a state above
  the rule's count refused, paletted PNG only, names, scratch fallback and promotion through
  the API, prune with each kind of reference). Checked in headless Chrome: paint, a padding
  not below the rule's states refused, "Run ▶" opens the run view of the scratch recipe in a
  new tab ("unsaved recipe"), a saved mark moves the recipe into the store, "Save recipe"
  with a name.

## Milestone 3 in detail (2026-12-25)

**Transport between pages and tabs: IndexedDB** (`static/clipboard.js`). Frames may be large
(up to 8192² cells), far beyond `localStorage`'s few megabytes; IndexedDB stores the cells as
they are (`Uint8Array`) and is shared by all tabs of the origin. A `BroadcastChannel` tells
open editors that the clipboard changed (their status line shows it).

- **Clipboard**: a block `{width, height, n, data}` plus where it came from (run or
  trajectory, step). Written by copy in the editor and in the run view; paste in the editor
  reads it, so a block copied in one tab pastes in another.
- **Editor import**: "edit frame" in the run view writes the frame (or the selection) with
  the run's rule and opens the editor in a new tab; the editor takes it at start as a new
  field (one undo step back to the field it had), with the viewer's colours, and puts the
  run's rule into its run panel.
- **The editor's own field** moves from `localStorage` (fields up to 2^20 cells) to
  IndexedDB, so fields of any size survive a reload; the old `localStorage` entry is read
  once and removed.

**Run view.**

| Input | Action |
|-------|--------|
| Shift + drag | select a rectangle of cells (left drag still pans) |
| Esc | drop the selection |
| Ctrl+C, button "Copy" | copy the selection of the current frame (the whole frame without a selection) |
| button "Edit frame ↗" | the selection (or the whole frame) at the current step into the editor, in a new tab |

The selection is drawn as an outline over the field, follows zoom and scrolling, and stays
in place as the run steps (cells, not content), so the same area can be copied at another
step. The status line shows it. Keys in text fields (the comment box) are left alone.

**Tests**: the clipboard functions in the editor self-test (a block written and read back,
an import taken once); headless Chrome by hand: select in a run view, copy, paste in an
editor in another tab; "edit frame" of a selection.

### Milestone 3 as implemented (2026-12-25)

As planned. Details:

- The run view's buttons "Copy" and "Edit frame ↗" sit after "Check against C++"; without
  a selection they take the whole frame. A block remembers its source (`run step N`), which
  the editor shows when it takes an import.
- Ctrl+C in the run view is left to the browser when page text is selected or a text field
  has the focus.
- When the browser blocks the new tab (no user gesture), "Edit frame ↗" opens the editor in
  the same tab.
- Tests: three clipboard checks in the editor self-test (round trip, a 4096×4096 frame, an
  import taken once; 55 checks in all). Checked in headless Chrome with three tabs: a
  selection copied in a run view shows in an open editor's status at once, pasted there it
  equals the run's cells; "Edit frame ↗" opens a new editor tab with the selection (2 states)
  and the run's rule, the run view stays; undo there returns to the previous field.
