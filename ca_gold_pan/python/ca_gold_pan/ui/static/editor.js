// The initial-state editor (#/edit; vibes/000009, milestone 1): paint an N-state field on a
// torus, select, copy and paste, shift it cyclically, load and save paletted PNG files.
// The field operations are in field_edit.js.

import { api, el, setPageKeys, toast } from "/static/util.js";
import { paletteRgba } from "/static/viewer.js";
import * as F from "/static/field_edit.js";
import { getClipboard, idbGet, idbSet, onClipboardChange, setClipboard, takeEditorImport }
  from "/static/clipboard.js";

const PNG_KEY = "editor.png";              // until milestone 3: the field as a base64 PNG
const FIELD_KEY = "editor.field";          // IndexedDB: {width, height, n, data, rgb}
const SETTINGS_KEY = "editor.settings";
const UNDO_STEPS = 100, UNDO_BYTES = 256 << 20;
const ZOOM_MAX = 64, ZOOM_STEP = 1.25;

// The last known clipboard (clipboard.js keeps it, shared by pages and tabs).
let clipboard = null;

function defaultRgb(n) {
  const rgba = paletteRgba(n), rgb = new Uint8Array(n * 3);
  for (let s = 0; s < n; ++s) rgb.set(rgba.subarray(4 * s, 4 * s + 3), 3 * s);
  return rgb;
}

function toBase64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000)
    s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

function fromBase64(text) {
  return Uint8Array.from(atob(text), c => c.charCodeAt(0));
}

function inTextField(target) {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement ||
    (target instanceof HTMLInputElement && !["range", "checkbox", "button"].includes(target.type));
}

export async function renderEditor(root) {
  // ---- state
  const settings = JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}");
  let field = null, rgb = null;
  let primary = settings.primary ?? 1, secondary = settings.secondary ?? 0;
  let tool = settings.tool ?? "pencil", shape = settings.shape ?? "square";
  let size = settings.size ?? 1;
  let brush = F.makeBrush(shape, size);
  let zoom = 1, panX = 0, panY = 0;        // screen position (px) of the field's top-left cell
  let selection = null;                    // {x, y, w, h}
  let floating = null;                     // {block, x, y}: a paste following the mouse
  let undoStack = [], redoStack = [];
  let drag = null, spaceDown = false, hover = null;   // hover: {x, y} cell, or null
  let persistTimer = null;

  // ---- elements
  const fieldCanvas = el("canvas", { class: "editor-field" });
  const overlay = el("canvas", { class: "editor-overlay" });
  const viewport = el("div", { class: "editor-viewport", tabindex: 0 }, fieldCanvas, overlay);
  const ctx = fieldCanvas.getContext("2d");
  const octx = overlay.getContext("2d");
  let image = null, lut = null;            // ImageData of the field; state -> RGBA (uint32)
  const status = el("div", { class: "viewer-stats editor-status" });
  const palette = el("div", { class: "palette" });

  const num = (value, attrs = {}) => el("input", { type: "number", value, ...attrs });
  const sizeRange = el("input", { type: "range", min: 1, max: 500, value: size });
  const sizeNum = num(size, { min: 1, max: 500 });
  const toolSel = el("select", {}, el("option", { value: "pencil" }, "Pencil (P)"),
                     el("option", { value: "select" }, "Select (S)"));
  const shapeSel = el("select", {}, el("option", { value: "square" }, "square"),
                      el("option", { value: "round" }, "round"));
  toolSel.value = tool; shapeSel.value = shape;
  const wIn = num(64, { min: 1, max: F.MAX_SIDE }), hIn = num(64, { min: 1, max: F.MAX_SIDE });
  const nIn = num(5, { min: 2, max: F.MAX_STATES });
  const nameIn = el("input", { type: "text", value: settings.name ?? "initial-state.png",
                               size: 22 });
  const fileIn = el("input", { type: "file", accept: ".png,image/png", hidden: true });
  // the run panel (milestone 2): rule (shared with the playground), size, padding state
  const ruleIn = el("input", { type: "text", size: 30, placeholder: "rule code, e.g. 5s:...",
                               value: localStorage.getItem("playRule") ?? "2n:00-100000" });
  const runSizeIn = el("input", { type: "text", size: 9, value: settings.runSize ?? "",
                                  placeholder: "field size" });
  const padIn = num(settings.padding ?? 0, { min: 0, max: F.MAX_STATES - 1 });
  const recipeNameIn = el("input", { type: "text", size: 16, placeholder: "name (optional)" });
  const savedNote = el("span", { class: "dim mono" });
  const undoBtn = el("button", { onclick: () => undo(), title: "Ctrl+Z" }, "Undo");
  const redoBtn = el("button", { onclick: () => redo(), title: "Ctrl+Shift+Z, Ctrl+Y" }, "Redo");

  // ---- drawing

  function rebuildLut() {
    lut = new Uint32Array(256);
    const bytes = new Uint8Array(lut.buffer);
    for (let s = 0; s < field.n; ++s) bytes.set([rgb[3 * s], rgb[3 * s + 1], rgb[3 * s + 2], 255], 4 * s);
  }

  // After the field object changed (new, loaded, resized, undo): canvas size, colours, all.
  function fieldReplaced({ fit = false } = {}) {
    if (rgb.length < field.n * 3) {
      const more = defaultRgb(field.n);
      more.set(rgb.subarray(0, Math.min(rgb.length, field.n * 3)));
      rgb = more;
    }
    primary = Math.min(primary, field.n - 1);
    secondary = Math.min(secondary, field.n - 1);
    if (fieldCanvas.width !== field.width || fieldCanvas.height !== field.height) {
      fieldCanvas.width = field.width; fieldCanvas.height = field.height;
      fieldCanvas.style.width = field.width + "px"; fieldCanvas.style.height = field.height + "px";
      image = null;
      fit = true;
    }
    if (selection && (selection.x + selection.w > field.width || selection.y + selection.h > field.height))
      selection = null;
    wIn.value = field.width; hIn.value = field.height; nIn.value = field.n;
    rebuildLut();
    renderPalette();
    layout();                // the palette's height may have changed
    drawRect(0, 0, field.width, field.height);
    if (fit) fitView(); else drawOverlay();
    changed();
  }

  function drawRect(x, y, w, h) {
    if (!image) image = ctx.createImageData(field.width, field.height);
    const px = new Uint32Array(image.data.buffer), W = field.width, d = field.data;
    for (let j = y; j < y + h; ++j)
      for (let i = x, k = j * W + x; i < x + w; ++i, ++k) px[k] = lut[d[k]];
    ctx.putImageData(image, 0, 0, x, y, w, h);
  }

  // Dirty cells, in unwrapped coordinates; drawn at the next animation frame.
  let dirty = null, frame = null;
  function markDirty(x0, y0, x1, y1) {
    const W = field.width, H = field.height;
    if (x0 < 0 || x1 >= W) { x0 = 0; x1 = W - 1; }
    if (y0 < 0 || y1 >= H) { y0 = 0; y1 = H - 1; }
    dirty = dirty ? { x0: Math.min(dirty.x0, x0), y0: Math.min(dirty.y0, y0),
                      x1: Math.max(dirty.x1, x1), y1: Math.max(dirty.y1, y1) }
                  : { x0, y0, x1, y1 };
    frame ??= requestAnimationFrame(() => {
      frame = null;
      if (dirty) drawRect(dirty.x0, dirty.y0, dirty.x1 - dirty.x0 + 1, dirty.y1 - dirty.y0 + 1);
      dirty = null;
    });
  }

  function applyTransform() {
    fieldCanvas.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
    drawOverlay();
  }

  function fitZoom() {
    return Math.min(viewport.clientWidth / field.width, viewport.clientHeight / field.height);
  }

  function fitView() {
    zoom = fitZoom();
    if (zoom >= 1) zoom = Math.floor(zoom);
    panX = (viewport.clientWidth - field.width * zoom) / 2;
    panY = (viewport.clientHeight - field.height * zoom) / 2;
    applyTransform();
  }

  function zoomAt(mx, my, factor) {
    const zmin = Math.min(fitZoom(), 0.25);
    const z = Math.min(ZOOM_MAX, Math.max(zmin, zoom * factor));
    panX = mx - (mx - panX) * z / zoom;
    panY = my - (my - panY) * z / zoom;
    zoom = z;
    applyTransform();
  }

  const toScreen = (x, y) => [panX + x * zoom, panY + y * zoom];

  function blockCanvas(block) {
    const c = el("canvas", { width: block.width, height: block.height });
    const cx = c.getContext("2d"), img = cx.createImageData(block.width, block.height);
    const px = new Uint32Array(img.data.buffer);
    for (let k = 0; k < block.data.length; ++k) px[k] = lut[block.data[k]];
    cx.putImageData(img, 0, 0);
    return c;
  }
  let floatingCanvas = null;

  function drawOverlay() {
    if (!field || !lut) return;
    const W = viewport.clientWidth, H = viewport.clientHeight;
    if (overlay.width !== W || overlay.height !== H) { overlay.width = W; overlay.height = H; }
    octx.clearRect(0, 0, W, H);
    const [fx, fy] = toScreen(0, 0), fw = field.width * zoom, fh = field.height * zoom;
    octx.strokeStyle = "#555"; octx.lineWidth = 1;
    octx.strokeRect(Math.round(fx) - 0.5, Math.round(fy) - 0.5, Math.round(fw) + 1, Math.round(fh) + 1);
    if (floating) {
      octx.save();
      octx.beginPath(); octx.rect(fx, fy, fw, fh); octx.clip();
      octx.imageSmoothingEnabled = false; octx.globalAlpha = 0.85;
      for (const ox of [0, -field.width, field.width])
        for (const oy of [0, -field.height, field.height]) {
          const [sx, sy] = toScreen(floating.x + ox, floating.y + oy);
          octx.drawImage(floatingCanvas, sx, sy, floating.block.width * zoom, floating.block.height * zoom);
        }
      octx.globalAlpha = 1;
      const [sx, sy] = toScreen(floating.x, floating.y);
      octx.setLineDash([4, 3]); octx.strokeStyle = "#ffcb6b";
      octx.strokeRect(sx + 0.5, sy + 0.5, floating.block.width * zoom - 1, floating.block.height * zoom - 1);
      octx.restore();
    }
    if (selection) {
      const [sx, sy] = toScreen(selection.x, selection.y);
      octx.setLineDash([5, 4]);
      octx.strokeStyle = "#000"; octx.lineDashOffset = 0;
      octx.strokeRect(sx + 0.5, sy + 0.5, selection.w * zoom - 1, selection.h * zoom - 1);
      octx.strokeStyle = "#fff"; octx.lineDashOffset = 4.5;
      octx.strokeRect(sx + 0.5, sy + 0.5, selection.w * zoom - 1, selection.h * zoom - 1);
      octx.setLineDash([]);
    }
    if (hover && tool === "pencil" && !floating && !drag?.kind?.match(/pan|shift/)) {
      const lo = -Math.floor(size / 2);
      const [sx, sy] = toScreen(hover.x + lo, hover.y + lo);
      octx.strokeStyle = "#5aa9e6"; octx.setLineDash([]);
      if (shape === "round" && size > 2) {
        octx.beginPath();
        octx.arc(sx + size * zoom / 2, sy + size * zoom / 2, size * zoom / 2, 0, 2 * Math.PI);
        octx.stroke();
      } else octx.strokeRect(sx + 0.5, sy + 0.5, Math.max(1, size * zoom - 1), Math.max(1, size * zoom - 1));
    }
    renderStatus();
  }

  function renderStatus() {
    const z = zoom >= 1 ? `${+zoom.toFixed(2)}×` : `${Math.round(zoom * 100)}%`;
    const at = hover ? `${hover.x}, ${hover.y}: state ${field.data[hover.y * field.width + hover.x]}`
                     : "";
    const sel = selection ? `   selection ${selection.w}×${selection.h} at ${selection.x}, ${selection.y}` : "";
    const clip = clipboard ? `   clipboard ${clipboard.width}×${clipboard.height}` : "";
    status.textContent = `${field.width}×${field.height}, ${field.n} states   zoom ${z}   ` +
      `${at}${sel}${clip}${floating ? "   click: place the paste, Esc: drop it" : ""}`;
    undoBtn.disabled = !undoStack.length; redoBtn.disabled = !redoStack.length;
  }

  function renderPalette() {
    palette.replaceChildren();
    for (let s = 0; s < field.n; ++s) {
      const [r, g, b] = rgb.subarray(3 * s, 3 * s + 3);
      const light = 0.299 * r + 0.587 * g + 0.114 * b > 140;
      const sw = el("button", {
        class: "swatch" + (s === primary ? " primary" : "") + (s === secondary ? " secondary" : ""),
        style: `background: rgb(${r}, ${g}, ${b}); color: ${light ? "#000" : "#fff"}`,
        title: `State ${s}: left click: primary (left button), right click: secondary (right button)`,
        onclick: () => { primary = s; renderPalette(); saveSettings(); },
        oncontextmenu: e => { e.preventDefault(); secondary = s; renderPalette(); saveSettings(); },
      }, String(s));
      palette.append(sw);
    }
  }

  // ---- undo

  function undoBytes() { return undoStack.reduce((s, f) => s + f.data.length, 0); }

  // Call before changing the field; `snapshot`: the field as it was (default: a copy now).
  function pushUndo(snapshot = F.cloneField(field)) {
    undoStack.push(snapshot);
    redoStack = [];
    while (undoStack.length > UNDO_STEPS || (undoStack.length > 1 && undoBytes() > UNDO_BYTES))
      undoStack.shift();
  }

  function undo() {
    if (!undoStack.length) return;
    redoStack.push(field);
    field = undoStack.pop();
    fieldReplaced();
  }

  function redo() {
    if (!redoStack.length) return;
    undoStack.push(field);
    field = redoStack.pop();
    fieldReplaced();
  }

  // ---- persistence

  function changed() {
    renderStatus();
    clearTimeout(persistTimer);
    persistTimer = setTimeout(persist, 800);
  }

  async function persist() {
    persistTimer = null;
    try {
      await idbSet(FIELD_KEY, { width: field.width, height: field.height, n: field.n,
                                data: field.data, rgb });
    } catch (e) { console.error("The editor's field was not kept:", e); }
  }

  function saveSettings() {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(
      { primary, secondary, tool, shape, size, name: nameIn.value.trim(),
        runSize: runSizeIn.value.trim(), padding: +padIn.value || 0 }));
  }

  // ---- recipes and runs (milestone 2)

  // The rule's state count, checked against the field and the padding.
  function checkRule() {
    const rule = ruleIn.value.trim();
    const m = /^(\d+)[ns]:/.exec(rule);
    if (!m) throw new Error("A rule code such as 5s:0-300-11-... (the playground's format)");
    const n = +m[1], top = F.maxState(field), padding = +padIn.value;
    if (top >= n) throw new Error(`The field has state ${top}; the rule has ${n} states`);
    if (!(Number.isInteger(padding) && padding >= 0 && padding < n))
      throw new Error(`The padding state must be below the rule's ${n} states`);
    localStorage.setItem("playRule", rule);
    return { rule, padding };
  }

  // A recipe of the field: in the scratch store (a trial run) or the store (saved).
  async function makeRecipe({ scratch, name = null, padding }) {
    const png = toBase64(await F.encodePng(field, rgb));
    return api("/api/recipes/image", { png, padding, name, scratch });
  }

  function runSize() {
    const text = runSizeIn.value.trim();
    if (!text) return [field.width, field.height];
    const m = /^(\d+)(?:x(\d+))?$/.exec(text);
    if (!m) throw new Error("Size: N or WxH, e.g. 256 or 300x200");
    const w = +m[1], h = +(m[2] ?? m[1]);
    if (!(w >= 1 && h >= 1 && w * h <= 8192 * 8192)) throw new Error(`Size ${w}x${h} is out of range`);
    return [w, h];
  }

  async function runField() {
    try {
      const { rule, padding } = checkRule();
      const [w, h] = runSize();
      saveSettings();
      const r = await makeRecipe({ scratch: true, padding });
      const url = "#/view?key=" + encodeURIComponent(`${rule}|${r.id}|${w}x${h}|1`);
      if (!window.open(url, "_blank")) {      // a blocked popup: here, the field is kept
        await persist();
        location.hash = url;
      }
    } catch (e) { toast(e.message, true); }
  }

  async function saveRecipe() {
    try {
      const { padding } = checkRule();
      const name = recipeNameIn.value.trim() || null;
      const r = await makeRecipe({ scratch: false, name, padding });
      savedNote.textContent = `saved ${r.name ? r.name + " " : ""}${r.id.slice(0, 12)}`;
      savedNote.title = r.id;
      toast(`Saved recipe ${r.name ?? r.id.slice(0, 12)} (padding ${padding})`);
    } catch (e) { toast(e.message, true); }
  }

  // ---- operations

  function setTool(t) { tool = t; toolSel.value = t; saveSettings(); drawOverlay(); }

  function setSize(s) {
    size = Math.min(500, Math.max(1, Math.round(s) || 1));
    brush = F.makeBrush(shape, size);
    sizeRange.value = size; sizeNum.value = size;
    saveSettings(); drawOverlay();
  }

  function shiftBy(dx, dy) {
    pushUndo(field);
    field = F.shifted(field, dx, dy);
    drawRect(0, 0, field.width, field.height);
    drawOverlay(); changed();
  }

  function copySelection(cut = false) {
    if (!selection) { toast("Select an area first (S, then drag)", true); return; }
    clipboard = { ...F.copyRect(field, selection.x, selection.y, selection.w, selection.h),
                  source: "editor" };
    setClipboard(clipboard).catch(e => toast("The clipboard is not shared: " + e.message, true));
    if (cut) {
      pushUndo();
      F.fillRect(field, selection.x, selection.y, selection.w, selection.h, secondary);
      markDirty(selection.x, selection.y, selection.x + selection.w - 1, selection.y + selection.h - 1);
      changed();
    }
    toast(`${cut ? "Cut" : "Copied"} ${clipboard.width}×${clipboard.height}`);
    renderStatus();
  }

  async function startPaste() {
    clipboard = (await getClipboard().catch(() => null)) ?? clipboard;
    if (!clipboard) { toast("The clipboard is empty", true); return; }
    let m = 0;
    for (const v of clipboard.data) if (v > m) m = v;
    if (m >= field.n) { toast(`The clipboard has state ${m}; the field has ${field.n} states`, true); return; }
    const c = hover ?? { x: Math.floor(field.width / 2), y: Math.floor(field.height / 2) };
    floating = { block: clipboard, x: c.x - Math.floor(clipboard.width / 2),
                 y: c.y - Math.floor(clipboard.height / 2) };
    floatingCanvas = blockCanvas(clipboard);
    drawOverlay();
  }

  function placePaste() {
    pushUndo();
    F.pasteBlock(field, floating.block, floating.x, floating.y);
    const { x, y } = floating, { width: w, height: h } = floating.block;
    floating = null;
    markDirty(x, y, x + w - 1, y + h - 1);
    // the pasted area becomes the selection when it lies inside the field
    selection = x >= 0 && y >= 0 && x + w <= field.width && y + h <= field.height
      ? { x, y, w, h } : null;
    drawOverlay(); changed();
  }

  function fillSelection() {
    if (!selection) return;
    pushUndo();
    F.fillRect(field, selection.x, selection.y, selection.w, selection.h, secondary);
    markDirty(selection.x, selection.y, selection.x + selection.w - 1, selection.y + selection.h - 1);
    changed();
  }

  function readFieldInputs() {
    const w = +wIn.value, h = +hIn.value, n = +nIn.value;
    if (!(n >= 2 && n <= F.MAX_STATES && Number.isInteger(n)))
      throw new Error(`States: 2 to ${F.MAX_STATES}`);
    return { w, h, n };
  }

  function newField() {
    try {
      const { w, h, n } = readFieldInputs();
      const fill = Math.min(secondary, n - 1);
      const f = F.makeField(w, h, n, fill);
      pushUndo(field);
      field = f;
      selection = null; floating = null;
      fieldReplaced({ fit: true });
    } catch (e) { toast(e.message, true); }
  }

  function resizeField() {
    try {
      const { w, h, n } = readFieldInputs();
      const m = F.maxState(field);
      if (m >= n) throw new Error(`The field holds state ${m}: it needs at least ${m + 1} states`);
      if (secondary >= n) throw new Error(`The padding state ${secondary} is not below ${n}`);
      const f = F.resized(field, w, h, secondary);
      f.n = n;
      pushUndo(field);
      field = f;
      fieldReplaced();
    } catch (e) { toast(e.message, true); }
  }

  async function loadFile(file) {
    try {
      const img = await F.decodePng(await file.arrayBuffer());
      const f = F.fieldFromImage(img);
      pushUndo(field);
      field = f;
      rgb = img.rgb.slice(0, f.n * 3);
      selection = null; floating = null;
      nameIn.value = file.name; saveSettings();
      fieldReplaced({ fit: true });
      toast(`Loaded ${file.name}: ${f.width}×${f.height}, ${f.n} states`);
    } catch (e) { toast(`${file.name}: ${e.message}`, true); }
  }

  async function saveFile() {
    let name = nameIn.value.trim() || "initial-state.png";
    if (!/\.png$/i.test(name)) name += ".png";
    nameIn.value = name; saveSettings();
    const bytes = await F.encodePng(field, rgb);
    const url = URL.createObjectURL(new Blob([bytes], { type: "image/png" }));
    const a = el("a", { href: url, download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function defaultColours() {
    rgb = defaultRgb(field.n);
    rebuildLut(); renderPalette(); drawRect(0, 0, field.width, field.height);
    if (floating) floatingCanvas = blockCanvas(floating.block);
    changed();
  }

  // ---- mouse

  function cellAt(e) {
    const r = viewport.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    return { mx, my, x: Math.floor((mx - panX) / zoom), y: Math.floor((my - panY) / zoom) };
  }
  const inField = c => c.x >= 0 && c.y >= 0 && c.x < field.width && c.y < field.height;
  const wrapCell = c => ({ x: ((c.x % field.width) + field.width) % field.width,
                           y: ((c.y % field.height) + field.height) % field.height });

  function paintAt(x, y, state, from = null) {
    if (from) F.strokeTo(field, from.x, from.y, x, y, brush, state);
    else F.stamp(field, x, y, brush, state);
    const lo = -Math.floor(size / 2), hi = lo + size - 1;
    const ax = Math.min(x, from?.x ?? x), bx = Math.max(x, from?.x ?? x);
    const ay = Math.min(y, from?.y ?? y), by = Math.max(y, from?.y ?? y);
    // unwrapped extents; markDirty widens to the full field when they cross an edge
    markDirty(ax + lo, ay + lo, bx + hi, by + hi);
  }

  viewport.addEventListener("contextmenu", e => e.preventDefault());
  viewport.addEventListener("pointerdown", e => {
    viewport.focus({ preventScroll: true });
    const c = cellAt(e);
    if (floating) {
      if (e.button === 0) placePaste();
      else if (e.button === 2) { floating = null; drawOverlay(); }
      return;
    }
    if (e.button === 1 || (e.button === 0 && spaceDown)) {
      e.preventDefault();
      drag = { kind: "pan", mx: c.mx, my: c.my, panX, panY };
      viewport.classList.add("panning");
    } else if (e.button === 0 && e.shiftKey) {
      drag = { kind: "shift", mx: c.mx, my: c.my, base: field, dx: 0, dy: 0 };
      viewport.classList.add("panning");
    } else if (tool === "pencil" && (e.button === 0 || e.button === 2)) {
      if (!inField(c)) return;
      pushUndo();
      const state = e.button === 0 ? primary : secondary;
      drag = { kind: "paint", state, last: { x: c.x, y: c.y } };
      paintAt(c.x, c.y, state);
      changed();
    } else if (tool === "select" && e.button === 0) {
      drag = { kind: "select", ax: c.x, ay: c.y };
      selection = F.rectFromCorners(field, c.x, c.y, c.x, c.y);
      drawOverlay();
    } else if (tool === "select" && e.button === 2) {
      selection = null; drawOverlay();
    } else return;
    viewport.setPointerCapture(e.pointerId);
  });

  viewport.addEventListener("pointermove", e => {
    const c = cellAt(e);
    hover = inField(c) ? { x: c.x, y: c.y } : null;
    if (!drag) {
      if (floating) {
        floating.x = c.x - Math.floor(floating.block.width / 2);
        floating.y = c.y - Math.floor(floating.block.height / 2);
      }
      drawOverlay();
      return;
    }
    if (drag.kind === "pan") {
      panX = drag.panX + c.mx - drag.mx; panY = drag.panY + c.my - drag.my;
      applyTransform();
    } else if (drag.kind === "shift") {
      const dx = Math.round((c.mx - drag.mx) / zoom), dy = Math.round((c.my - drag.my) / zoom);
      if (dx !== drag.dx || dy !== drag.dy) {
        drag.dx = dx; drag.dy = dy;
        field = F.shifted(drag.base, dx, dy);
        markDirty(0, 0, field.width - 1, field.height - 1);
      }
      drawOverlay();
    } else if (drag.kind === "paint") {
      // strokes may leave the field: the brush wraps on the torus
      paintAt(c.x, c.y, drag.state, drag.last);
      drag.last = { x: c.x, y: c.y };
      drawOverlay();
    } else if (drag.kind === "select") {
      selection = F.rectFromCorners(field, drag.ax, drag.ay, c.x, c.y);
      drawOverlay();
    }
  });

  function endDrag() {
    if (!drag) return;
    if (drag.kind === "shift" && (drag.dx || drag.dy)) { pushUndo(drag.base); changed(); }
    if (drag.kind === "paint") changed();
    drag = null;
    viewport.classList.remove("panning");
    drawOverlay();
  }
  viewport.addEventListener("pointerup", endDrag);
  viewport.addEventListener("pointercancel", endDrag);
  viewport.addEventListener("pointerleave", () => { if (!drag) { hover = null; drawOverlay(); } });

  viewport.addEventListener("wheel", e => {
    e.preventDefault();
    const c = cellAt(e);
    zoomAt(c.mx, c.my, e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP);
  }, { passive: false });

  viewport.addEventListener("dragover", e => { e.preventDefault(); });
  viewport.addEventListener("drop", e => {
    e.preventDefault();
    const file = e.dataTransfer.files[0];
    if (file) loadFile(file);
  });

  // ---- keys (own handler: Ctrl combinations and key release are needed)

  const keys = [
    { display: "Wheel", label: "zoom about the cursor" },
    { display: "Middle drag, Space+drag", label: "pan" },
    { display: "Left / right drag", label: "paint with the primary / secondary state (pencil); select (select tool)" },
    { display: "Shift+drag", label: "shift the field cyclically" },
    { display: "← → ↑ ↓", label: "shift by 1 cell (with Shift: 10)" },
    { display: "P / S", label: "pencil / select tool" },
    { display: "[ ]", label: "pencil size down / up" },
    { display: "0 … 9", label: "primary state" },
    { display: "X", label: "swap the primary and secondary states" },
    { display: "F", label: "fit the field to the window" },
    { display: "Ctrl+Z, Ctrl+Shift+Z / Ctrl+Y", label: "undo, redo" },
    { display: "Ctrl+C, Ctrl+X, Ctrl+V", label: "copy, cut, paste (click places the paste)" },
    { display: "Delete", label: "fill the selection with the secondary state" },
    { display: "Esc", label: "drop the paste, else the selection" },
  ].map(k => ({ ...k, docOnly: true }));
  setPageKeys([{ title: "Editor", keys }]);

  function onKeyDown(e) {
    if (document.getElementById("help") && !document.getElementById("help").hidden) return;
    if (e.key === "Escape") {
      if (floating) { floating = null; drawOverlay(); }
      else if (selection) { selection = null; drawOverlay(); }
      return;
    }
    if (inTextField(e.target)) return;
    const k = e.key.toLowerCase();
    if (e.ctrlKey || e.metaKey) {
      const act = { z: () => (e.shiftKey ? redo() : undo()), y: redo,
                    c: () => copySelection(false), x: () => copySelection(true), v: startPaste }[k];
      if (act) { e.preventDefault(); act(); }
      return;
    }
    if (e.altKey) return;
    const arrows = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] };
    if (arrows[k]) {
      e.preventDefault();
      const d = e.shiftKey ? 10 : 1;
      shiftBy(arrows[k][0] * d, arrows[k][1] * d);
    } else if (e.key === " ") {
      e.preventDefault();
      if (!spaceDown) { spaceDown = true; viewport.classList.add("pan-ready"); }
    } else if (k === "p") setTool("pencil");
    else if (k === "s") setTool("select");
    else if (e.key === "[") setSize(size <= 10 ? size - 1 : size / 1.25);
    else if (e.key === "]") setSize(size < 10 ? size + 1 : size * 1.25);
    else if (/^[0-9]$/.test(e.key) && +e.key < field.n) { primary = +e.key; renderPalette(); saveSettings(); }
    else if (k === "x") { [primary, secondary] = [secondary, primary]; renderPalette(); saveSettings(); }
    else if (k === "f") fitView();
    else if (e.key === "Delete") fillSelection();
    else return;
  }
  function onKeyUp(e) {
    if (e.key === " ") { spaceDown = false; viewport.classList.remove("pan-ready"); }
  }
  document.addEventListener("keydown", onKeyDown);
  document.addEventListener("keyup", onKeyUp);

  // ---- layout

  toolSel.onchange = () => setTool(toolSel.value);
  shapeSel.onchange = () => { shape = shapeSel.value; setSize(size); };
  sizeRange.oninput = () => setSize(+sizeRange.value);
  sizeNum.onchange = () => setSize(+sizeNum.value);
  nameIn.onchange = saveSettings;
  runSizeIn.onchange = saveSettings;
  padIn.onchange = saveSettings;
  fileIn.onchange = () => { if (fileIn.files[0]) loadFile(fileIn.files[0]); fileIn.value = ""; };
  const sep = () => el("span", { class: "sep" });

  root.append(
    el("div", { class: "run-head" }, el("h1", {}, "Initial-state editor"),
       el("span", { class: "dim" }, "Paint an N-state field on a torus; load and save " +
          "paletted PNG files (palette index = state). Keys: ?")),
    el("div", { class: "controls" },
       el("label", {}, "Tool "), toolSel, sep(),
       el("label", {}, "Pencil "), shapeSel, sizeRange, sizeNum, sep(),
       undoBtn, redoBtn, sep(),
       el("button", { onclick: () => fitView(), title: "Zoom to fit the field into the window (F)" }, "Fit")),
    el("div", { class: "controls" },
       el("label", {}, "Width"), wIn, el("label", {}, "Height"), hIn,
       el("label", {}, "States"), nIn,
       el("button", { onclick: newField, title: "A new field filled with the secondary state" }, "New"),
       el("button", { onclick: resizeField,
                      title: "Crop or pad about the centre (padding: the secondary state); " +
                             "change the number of states" }, "Resize"),
       sep(),
       el("button", { onclick: () => fileIn.click(), title: "Or drop a PNG file on the field" }, "Open PNG…"),
       fileIn, nameIn,
       el("button", { onclick: saveFile }, "Save PNG")),
    el("div", { class: "controls" },
       el("label", {}, "Rule"), ruleIn,
       el("label", { title: "The run's field; the image is centred on it (cropped if larger)" }, "Size"),
       runSizeIn,
       el("label", { title: "The state around the image when the field is larger" }, "Padding"), padIn,
       el("button", { onclick: runField,
                      title: "Opens the run in a new tab (a trial recipe: kept only when " +
                             "you save it or mark the run)" }, "Run ▶"),
       sep(), recipeNameIn,
       el("button", { onclick: saveRecipe,
                      title: "Saves the field (with the padding) as a recipe in the store" },
          "Save recipe"),
       savedNote),
    el("div", { class: "controls" }, el("span", { class: "dim" }, "States:"), palette,
       el("button", { onclick: defaultColours, title: "The viewer's colours instead of the image's" },
          "Default colours")),
    status,
    viewport);

  function layout() {
    const top = viewport.getBoundingClientRect().top;
    viewport.style.height = Math.max(240, window.innerHeight - top - 14) + "px";
    drawOverlay();
  }
  const observer = new ResizeObserver(() => drawOverlay());
  observer.observe(viewport);
  window.addEventListener("resize", layout);

  // ---- start: the field of the last visit, else a new one; then a frame sent by a run view
  try {
    const kept = await idbGet(FIELD_KEY);
    if (kept) {
      field = { width: kept.width, height: kept.height, n: kept.n, data: kept.data };
      rgb = kept.rgb;
    }
  } catch (e) { console.error(e); }
  const saved = localStorage.getItem(PNG_KEY);          // kept before milestone 3
  if (saved) {
    if (!field) {
      try {
        const img = await F.decodePng(fromBase64(saved));
        field = F.fieldFromImage(img);
        rgb = img.rgb.slice(0, field.n * 3);
      } catch (e) { console.error(e); field = null; }
    }
    localStorage.removeItem(PNG_KEY);
  }
  if (!field) { field = F.makeField(64, 64, 5, 0); rgb = defaultRgb(5); }
  const imported = await takeEditorImport().catch(() => null);
  if (imported) {
    undoStack.push(field);                // undo returns to the field the editor had
    field = { width: imported.width, height: imported.height, n: imported.n, data: imported.data };
    rgb = defaultRgb(imported.n);
    selection = null;
    if (imported.rule) { ruleIn.value = imported.rule; localStorage.setItem("playRule", imported.rule); }
    toast(`From ${imported.source || "a run"}: ${field.width}×${field.height}, ${field.n} states`);
  }
  clipboard = await getClipboard().catch(() => null);
  const stopClipboard = onClipboardChange(async () => {
    clipboard = await getClipboard().catch(() => clipboard);
    renderStatus();
  });
  requestAnimationFrame(() => { layout(); fieldReplaced({ fit: true }); });
  fieldCanvas.width = 0;      // forces fieldReplaced to size the canvas
  rgb ??= defaultRgb(field.n);
  rebuildLut();

  return async () => {
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    window.removeEventListener("resize", layout);
    observer.disconnect();
    stopClipboard();
    if (frame) cancelAnimationFrame(frame);
    if (persistTimer) { clearTimeout(persistTimer); await persist(); }
  };
}
