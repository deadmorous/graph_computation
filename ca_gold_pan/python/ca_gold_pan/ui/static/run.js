// The run view: the WebGL viewer, the run's data and charts, marks (tags per aspect, at a
// step or for the run as measured) and comments.
// Opened for a scan's run (#/run/<scan>/<index>) or any trajectory (#/view?key=...);
// `pos` is the run's place in the last query result, for j / k.

import { Viewer, base64 } from "/static/viewer.js";
import { api, apiBytes, el, formatValue, keyHint, setPageKeys, sqlString, toast } from "/static/util.js";
import uPlot from "/static/vendor/uplot/uPlot.esm.js";
import { runsHash, rowTarget } from "/static/table.js";
import { sendToEditor, setClipboard } from "/static/clipboard.js";

function inTextField(target) {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement ||
    (target instanceof HTMLInputElement && !["range", "checkbox", "button"].includes(target.type));
}

// Columns shown in the info panel rather than among the metrics (aspect columns too).
const SPEC_COLUMNS = new Set(["scan", "run_index", "rule", "rule_canonical", "rule_flipped",
  "rule_family", "rule_index", "rule_origin", "init_recipe", "init_name", "seed", "width",
  "height", "steps", "time_bins", "code_version", "init_hash", "trajectory", "state_count",
  "count_self", "tags", "comment", "observations", "mark_count", "mark_authors", "mark_time"]);
const SEEN = "seen";

let sessionInfo = null;
async function session() {
  if (!sessionInfo) sessionInfo = await api("/api/session");
  return sessionInfo;
}

export async function renderRun(root, { scan = null, index = null, key = null, pos = null,
                                         step = null }) {
  // ---- data
  const runId = scan !== null ? `${scan}:${index}` : null;
  let row = null, labels = null;
  if (runId) {
    const info = await api(`/api/run/${encodeURIComponent(scan)}/${index}`);
    key = info.key; row = info.row; labels = info.labels;
  }
  if (!key) throw new Error("No trajectory given");
  const hashParam = runId ? `&run=${encodeURIComponent(runId)}` : "";
  const meta = await api(`/api/trajectory?key=${encodeURIComponent(key)}${hashParam}`);
  key = meta.key;     // canonical: the full recipe id
  if (!runId) labels = await api(`/api/marks?target=${encodeURIComponent(key)}`);
  let [field, aspects, me, vocabulary] = await Promise.all([
    apiBytes(`/api/trajectory/field?key=${encodeURIComponent(key)}`),
    api("/api/aspects"), session(), api("/api/tags").catch(() => [])]);
  const nav = JSON.parse(sessionStorage.getItem("nav") ?? "null");
  pos = pos === null ? null : +pos;
  if (nav && pos !== null) {   // the table highlights the last viewed run
    nav.lastPos = pos;
    nav.lastRun = runId ?? key;
    sessionStorage.setItem("nav", JSON.stringify(nav));
  }

  // ---- viewer
  const canvas = el("canvas");
  // a selection of cells (Shift + drag) to copy or edit (vibes/000009, milestone 3)
  const selBox = el("div", { class: "run-selection", hidden: true });
  const viewport = el("div", { class: "viewport" }, canvas, selBox);
  let selection = null, selDrag = null;
  const viewer = new Viewer(canvas);
  viewer.load(meta, field);
  let playing = false, zoom = 1, raf = null, frames = [], lastChartUpdate = 0, nextTick = 0;
  const spfInput = el("input", { type: "number", min: 1, max: 100000,
                                 value: localStorage.getItem("stepsPerFrame") ?? 1,
                                 title: "Steps per update ([ halves, ] doubles)" });
  // Highlighted when not 1, so that viewing every k-th step is not mistaken for every step.
  const spfLabel = el("label", { title: spfInput.title }, "steps/update ");
  const markSpf = () => {
    const on = +spfInput.value !== 1;
    spfLabel.classList.toggle("spf-on", on);
    spfInput.classList.toggle("spf-on", on);
  };
  markSpf();
  // Playback speed as in gc_visual: an interval between updates, in milliseconds (default
  // 40 ms = 25 updates/s); 0: every display frame (as fast as the display refreshes).
  const intervalInput = el("input", { type: "number", min: 0, max: 10000, step: 5,
                                      value: localStorage.getItem("intervalMs") ?? 40,
                                      title: "Interval between updates in ms; 0: every display frame (, slower, . faster)" });
  const gotoInput = el("input", { type: "number", min: 0, placeholder: "step",
                                  value: row?.steps ?? "" });
  const stats = el("div", { class: "viewer-stats" });
  const hover = el("span", { class: "dim" });
  // Icons in a fixed-width button, so that Step and Reset never move under the pointer.
  // SVG, not text symbols: those come from fallback fonts with other line heights. The
  // zero-width space keeps the button's line box that of the text buttons.
  const icon = shape => "\u200B" + `<svg viewBox="0 0 10 10" aria-hidden="true">${shape}</svg>`;
  const PLAY = icon('<path d="M2 1 L9.5 5 L2 9 Z"/>');
  const PAUSE = icon('<rect x="1.5" y="1" width="2.5" height="8"/><rect x="6" y="1" width="2.5" height="8"/>');
  const playButton = el("button", { class: "play", title: "Play / pause" + keyHint({ key: " " }),
                                    "aria-label": "Play" });
  playButton.innerHTML = PLAY;

  let onSteps = () => {};      // the marks panel follows the viewer's step (set below)
  function updateStats(rates) {
    onSteps();
    const z = zoom >= 1 ? `${zoom}×` : `${Math.round(zoom * 100)}%`;
    stats.replaceChildren(`step ${viewer.steps}`,
      rates ? `   ${rates.sps.toFixed(0)} steps/s   ${rates.fps.toFixed(0)} updates/s` : "",
      `   zoom ${z}   ${meta.width}×${meta.height}   `,
      selection ? `selection ${selection.w}×${selection.h} at ${selection.x}, ${selection.y}   ` : "",
      hover);
  }

  function frame(now) {
    raf = null;
    if (!playing) return;
    const interval = Math.max(0, +intervalInput.value || 0);
    if (interval > 0) {
      if (now < nextTick) { raf = requestAnimationFrame(frame); return; }
      // Keep the average rate even though display frames are coarser than the interval.
      nextTick = now - nextTick > interval ? now + interval : nextTick + interval;
    }
    const n = Math.max(1, +spfInput.value | 0);
    viewer.step(n);
    viewer.draw();
    frames.push([now, n]);
    while (frames.length > 1 && now - frames[0][0] > 1000) frames.shift();
    const span = (now - frames[0][0]) / 1000;
    updateStats(span > 0 ? { fps: (frames.length - 1) / span,
                             sps: frames.slice(1).reduce((a, f) => a + f[1], 0) / span } : null);
    if (now - lastChartUpdate > 200) { lastChartUpdate = now; redrawCharts(); }
    raf = requestAnimationFrame(frame);
  }
  function setPlaying(on) {
    playing = on;
    playButton.innerHTML = on ? PAUSE : PLAY;
    playButton.setAttribute("aria-label", on ? "Pause" : "Play");
    frames = [];
    nextTick = 0;
    if (on && raf === null) raf = requestAnimationFrame(frame);
    if (!on) { updateStats(); redrawCharts(); }
  }
  function stepOnce() { setPlaying(false); viewer.step(1); viewer.draw(); updateStats(); redrawCharts(); }
  function reset() { setPlaying(false); viewer.reset(); updateStats(); redrawCharts(); }
  async function goTo() {
    const target = +gotoInput.value;
    if (!Number.isFinite(target) || target < 0) return toast("Give a step number", true);
    setPlaying(false);
    await viewer.goTo(target, s => { stats.textContent = `stepping… ${s} / ${target}`; });
    updateStats(); redrawCharts();
  }
  function setSpf(v) {
    spfInput.value = Math.max(1, Math.min(100000, Math.round(v)));
    localStorage.setItem("stepsPerFrame", spfInput.value);
    markSpf();
  }
  spfInput.onchange = () => setSpf(+spfInput.value || 1);
  function setInterval_(v) {
    intervalInput.value = Math.max(0, Math.min(10000, Math.round(v)));
    localStorage.setItem("intervalMs", intervalInput.value);
    frames = [];
  }
  intervalInput.onchange = () => setInterval_(+intervalInput.value || 0);
  const slower = () => setInterval_(+intervalInput.value ? +intervalInput.value * 2 : 10);
  const faster = () => setInterval_(+intervalInput.value >= 10 ? +intervalInput.value / 2 : 0);

  // Zoom: the canvas has the field's size; CSS scales it (pixelated).
  function applyZoom(z, keepCenter = true) {
    const cx = (viewport.scrollLeft + viewport.clientWidth / 2) / (canvas.offsetWidth || 1);
    const cy = (viewport.scrollTop + viewport.clientHeight / 2) / (canvas.offsetHeight || 1);
    zoom = z;
    canvas.style.width = meta.width * zoom + "px";
    canvas.style.height = meta.height * zoom + "px";
    if (keepCenter) {
      viewport.scrollLeft = cx * canvas.offsetWidth - viewport.clientWidth / 2;
      viewport.scrollTop = cy * canvas.offsetHeight - viewport.clientHeight / 2;
    }
    placeSelection();
    updateStats();
  }

  // ---- selection, copy, edit frame
  function cellAt(e) {
    const r = canvas.getBoundingClientRect();
    const clamp = (v, m) => Math.min(Math.max(v, 0), m - 1);
    return { x: clamp(Math.floor((e.clientX - r.left) / zoom), meta.width),
             y: clamp(Math.floor((e.clientY - r.top) / zoom), meta.height) };
  }
  function placeSelection() {
    selBox.hidden = !selection;
    if (!selection) return;
    Object.assign(selBox.style, {
      left: canvas.offsetLeft + selection.x * zoom + "px", top: canvas.offsetTop + selection.y * zoom + "px",
      width: selection.w * zoom + "px", height: selection.h * zoom + "px" });
  }
  function setSelection(ax, ay, bx, by) {
    const x = Math.min(ax, bx), y = Math.min(ay, by);
    selection = { x, y, w: Math.abs(bx - ax) + 1, h: Math.abs(by - ay) + 1 };
    placeSelection();
    updateStats();
  }
  // The current frame, or its selection, as a block of cells.
  function frameBlock() {
    const all = viewer.readField(), W = meta.width, n = meta.state_count;
    const source = `${runId ?? "trajectory"} step ${viewer.steps}`;
    if (!selection) return { width: W, height: meta.height, n, data: all, source };
    const { x, y, w, h } = selection, data = new Uint8Array(w * h);
    for (let j = 0; j < h; ++j) data.set(all.subarray((y + j) * W + x, (y + j) * W + x + w), j * w);
    return { width: w, height: h, n, data, source };
  }
  async function copyFrame() {
    try {
      const b = frameBlock();
      await setClipboard(b);
      toast(`Copied ${b.width}×${b.height} at step ${viewer.steps}: paste it in the editor`);
    } catch (e) { toast("Not copied: " + e.message, true); }
  }
  async function editFrame() {
    try {
      const b = frameBlock();
      await sendToEditor({ ...b, rule: meta.rule });
      if (!window.open("#/edit", "_blank")) location.hash = "#/edit";
    } catch (e) { toast(e.message, true); }
  }
  // a crosshair while Shift is held over the field (Shift + drag selects); CSS can't see keys
  let overField = false;
  const showSelecting = on => viewport.classList.toggle("selecting", on || !!selDrag);
  viewport.addEventListener("mouseenter", e => { overField = true; showSelecting(e.shiftKey); });
  viewport.addEventListener("mouseleave", () => { overField = false; showSelecting(false); });
  function onShiftKey(e) { if (e.key === "Shift" && overField) showSelecting(e.type === "keydown"); }
  document.addEventListener("keyup", onShiftKey);
  function onSelectionKey(e) {
    onShiftKey(e);
    if (inTextField(e.target)) return;
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "c") {
      if (window.getSelection()?.toString()) return;      // page text: the browser copies it
      e.preventDefault();
      copyFrame();
    } else if (e.key === "Escape" && selection) {
      selection = null;
      placeSelection();
      updateStats();
    }
  }
  document.addEventListener("keydown", onSelectionKey);
  function fit() {
    const z = Math.min(viewport.clientWidth / meta.width, viewport.clientHeight / meta.height);
    applyZoom(z >= 1 ? Math.floor(z) : Math.max(1 / 16, z), false);
  }
  const zoomIn = () => applyZoom(zoom >= 1 ? Math.min(64, zoom + (zoom < 4 ? 1 : zoom / 2)) : Math.min(1, zoom * 2));
  const zoomOut = () => applyZoom(zoom > 1 ? Math.max(1, zoom - (zoom <= 4 ? 1 : zoom / 4)) : Math.max(1 / 16, zoom / 2));

  // Pan by dragging; the state under the cursor.
  let drag = null;
  viewport.addEventListener("mousedown", e => {
    if (e.shiftKey && e.button === 0) {
      e.preventDefault();
      const c = cellAt(e);
      selDrag = { ax: c.x, ay: c.y };
      setSelection(c.x, c.y, c.x, c.y);
      return;
    }
    drag = { x: e.clientX, y: e.clientY, left: viewport.scrollLeft, top: viewport.scrollTop };
    viewport.classList.add("dragging");
  });
  window.addEventListener("mouseup", onMouseUp);
  function onMouseUp() { drag = null; selDrag = null; viewport.classList.remove("dragging"); }
  viewport.addEventListener("mousemove", e => {
    showSelecting(e.shiftKey && !drag);
    if (selDrag) { const c = cellAt(e); setSelection(selDrag.ax, selDrag.ay, c.x, c.y); }
    if (drag) {
      viewport.scrollLeft = drag.left - (e.clientX - drag.x);
      viewport.scrollTop = drag.top - (e.clientY - drag.y);
    }
    const r = canvas.getBoundingClientRect();
    const x = Math.floor((e.clientX - r.left) / zoom), y = Math.floor((e.clientY - r.top) / zoom);
    if (x >= 0 && y >= 0 && x < meta.width && y < meta.height && !playing)
      hover.textContent = `(${x}, ${y}) = ${viewer.stateAt(x, y)}`;
    else hover.textContent = "";
  });
  viewport.addEventListener("wheel", e => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    e.deltaY < 0 ? zoomIn() : zoomOut();
  }, { passive: false });

  async function cppCheck() {
    setPlaying(false);
    try {
      const r = await api("/api/trajectory/check",
                          { key, steps: viewer.steps, field: base64(viewer.readField()) });
      toast(r.equal ? `Equal to C++ (ca::step) at step ${r.steps}`
                    : `DIFFERENT from C++ at step ${r.steps}: ${r.mismatches} cells, first at (row, col) ${r.first}`,
            !r.equal);
    } catch (e) { toast(e.message, true); }
  }
  async function openGcVisual() {
    try { toast("gc_visual: " + (await api("/api/show", { key })).path); }
    catch (e) { toast(e.message, true); }
  }
  const sizeInput = el("input", { type: "text", value: `${meta.width}x${meta.height}`, size: 9,
                                  title: "Show the same rule, recipe and seed at another size" });
  function showAtSize() {
    const size = sizeInput.value.trim();
    const [w, h] = size.split("x");
    location.hash = "#/view?key=" + encodeURIComponent(
      `${meta.rule}|${meta.init_recipe}|${w}x${h ?? w}|${meta.seed}`);
  }
  sizeInput.addEventListener("keydown", e => { if (e.key === "Enter") showAtSize(); });
  gotoInput.addEventListener("keydown", e => { if (e.key === "Enter") goTo(); });

  // ---- marks: per aspect a row of tag chips with an input and a revert button, for one
  // observation (the run as measured, or at a step); an aspect is dirty when its tags differ
  // from the saved ones. A comment per run and author, dirty the same way.
  const active = aspects.filter(a => a.status === "active");
  const measuredSteps = row?.steps ?? null;
  let obsStep = null;                       // the observation edited: null = as measured
  let saved = {}, tags = {}, savedComment = "";
  const sameTags = (x, y) => x.length === y.length && x.every((t, i) => t === y[i]);
  const normTag = t => t.trim().toLowerCase().replace(/[\s_]+/g, "-");
  const TAG_RE = /^[a-z0-9][a-z0-9.=+-]*$/;
  function loadSaved() {
    saved = {};
    for (const m of labels.marks)
      if (m.author === me.author && m.step === obsStep) saved[m.aspect] = [...m.tags];
    for (const a of active) tags[a.name] = [...(saved[a.name] ?? [])];
    savedComment = labels.comments.find(c => c.author === me.author)?.text ?? "";
    commentBox.value = savedComment;
  }
  const commentBox = el("textarea", { class: "comment", rows: 2, spellcheck: "true",
    placeholder: "comment (free text, about the whole trajectory)" });
  commentBox.addEventListener("input", () => renderMarks());
  commentBox.addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveMarks(); }
    if (e.key === "Escape") commentBox.blur();
  });
  const dirtyLabel = el("span");
  const othersBox = el("div", { class: "dim others" });
  const relatedBox = el("div", { class: "related" });
  const obsSelect = el("select", { title: "Which observation the tags are about" });
  const obsHint = el("div", { class: "obs-hint", hidden: true });
  const seenButton = el("button", { class: "seen", title: "Toggle the verdict tag seen in overall " +
    "(reviewed, nothing else to say)" + keyHint({ key: "0" }) }, "seen");
  seenButton.onclick = () => toggleSeen();
  // One aspect per tag: `owners` (from /api/tags: the glossary, else where the tag is used)
  // says which; each aspect suggests only its own tags. What each tag means
  // (labels/glossary.yaml) is shown as tooltips of the chips (not as labels of the
  // suggestions: browsers then list the docs instead of the tags).
  let owners = new Map(), tagDoc = new Map();
  const suggestions = name => [...new Set(vocabulary.filter(v => (v.owner ?? v.aspect) === name).map(v => v.tag))];
  function useVocabulary() {
    owners = new Map(vocabulary.map(v => [v.tag, v.owner ?? v.aspect]));
    tagDoc = new Map(vocabulary.filter(v => v.doc || v.see_also?.length).map(v => [v.tag,
      [v.doc, v.see_also?.length ? `See also: ${v.see_also.join(", ")}` : ""].filter(Boolean).join("\n")]));
    for (const [name, r] of Object.entries(markRows))
      r.list.replaceChildren(...suggestions(name).map(t => el("option", { value: t })));
  }
  async function refreshVocabulary() {
    vocabulary = await api("/api/tags").catch(() => vocabulary);
    useVocabulary();
  }
  // The aspect a tag entered in row `name` goes to: its owner, else (a new tag) a row that
  // has it unsaved, else this row.
  const destination = (t, name) => owners.get(t)
    ?? active.map(a => a.name).find(n => n !== name && tags[n]?.includes(t)) ?? name;
  const markRows = {};
  for (const a of active) {
    const list = el("datalist", { id: `tags-${a.name}` });
    const chips = el("span", { class: "tag-chips" });
    const input = el("input", { type: "text", class: "tag-input", list: list.id, spellcheck: "false",
                                placeholder: "add tags", title: "Enter or comma adds a tag; Backspace in an empty box removes the last one" });
    const revert = el("button", { class: "icon", title: "Revert to the saved tags" }, "↺");
    const name = el("span", { class: "name", title: a.doc }, a.name);
    const box = el("span", { class: "tag-box" }, chips, input, list);
    box.addEventListener("click", e => { if (e.target === box || e.target === chips) input.focus(); });
    const addTyped = () => {
      const typed = input.value.split(",").map(normTag).filter(Boolean);
      const bad = typed.filter(t => !TAG_RE.test(t));
      if (bad.length) { toast(`Invalid tag '${bad[0]}': lower case letters, digits and - . = +`, true); return false; }
      const moved = [];
      for (const t of typed) {
        const dest = destination(t, a.name);
        if (!markRows[dest]) { toast(`'${t}' belongs to aspect ${dest}, which takes no new marks`, true); return false; }
        if (!tags[dest].includes(t)) { tags[dest].push(t); tags[dest].sort(); }
        if (dest !== a.name) moved.push([t, dest]);
      }
      input.value = "";
      renderMarks();
      for (const [t, dest] of moved) fly(t, input, dest);
      return true;
    };
    input.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === ",") {
        e.preventDefault();
        const empty = !input.value.trim();
        if (addTyped() && empty && e.key === "Enter") saveMarks();
      } else if (e.key === "Backspace" && !input.value && tags[a.name].length) {
        tags[a.name].pop(); renderMarks();
      } else if (e.key === "Escape") { input.value = ""; input.blur(); }
    });
    input.addEventListener("input", () => { if (input.value.includes(",")) addTyped(); });
    input.addEventListener("blur", () => { if (input.value.trim()) addTyped(); });
    revert.addEventListener("click", () => { tags[a.name] = [...(saved[a.name] ?? [])]; renderMarks(); });
    markRows[a.name] = { cells: [name, box, revert], chips, input, revert, list };
  }
  useVocabulary();
  // A tag entered in another aspect's row flies (~0.5 s) from where it was typed to its chip
  // in its own row.
  function fly(t, from, dest) {
    const chip = [...markRows[dest].chips.querySelectorAll(".chip")]
      .find(c => c.firstChild?.textContent === t);
    if (!chip || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const a = from.getBoundingClientRect(), b = chip.getBoundingClientRect();
    const ghost = el("span", { class: "chip flying" }, t);
    Object.assign(ghost.style, { left: `${a.left}px`, top: `${a.top}px` });
    document.body.append(ghost);
    chip.style.visibility = "hidden";
    ghost.getBoundingClientRect();     // start the transition from here
    ghost.style.transform = `translate(${b.left - a.left}px, ${b.top - a.top}px)`;
    const done = () => { ghost.remove(); chip.style.visibility = ""; };
    ghost.addEventListener("transitionend", done, { once: true });
    setTimeout(done, 800);
  }
  loadSaved();
  onSteps = () => {
    const opt = obsSelect.querySelector("option[value=current]");
    if (opt) opt.textContent = `at the viewer's step (${viewer.steps})…`;
    updateObsHint();
  };
  const aspectDirty = name => !sameTags(tags[name], saved[name] ?? []);
  const commentDirty = () => commentBox.value.trim() !== savedComment;
  function isDirty() { return active.some(a => aspectDirty(a.name)) || commentDirty(); }
  function obsLabel(step) { return step === null ? `the run as measured${measuredSteps !== null ? ` (${measuredSteps} steps)` : ""}` : `at step ${step}`; }
  function renderObservations() {
    const steps = [...new Set(labels.marks.filter(m => m.step !== null).map(m => m.step))];
    if (obsStep !== null && !steps.includes(obsStep)) steps.push(obsStep);
    steps.sort((x, y) => x - y);
    obsSelect.replaceChildren(
      el("option", { value: "" }, obsLabel(null)),
      ...steps.map(s => el("option", { value: String(s) }, obsLabel(s))),
      el("option", { value: "current" }, `at the viewer's step (${viewer.steps})…`));
    obsSelect.value = obsStep === null ? "" : String(obsStep);
    relatedBox.replaceChildren(...(labels.related.length ? [
      el("div", { class: "dim" }, "Other sizes of this rule, recipe and seed:"),
      ...labels.related.map(m => {
        const size = m.target.split("|")[2];
        const href = `#/view?key=${encodeURIComponent(m.target)}` + (m.step !== null ? `&step=${m.step}` : "");
        return el("div", {}, el("a", { href, title: "Open that trajectory" + (m.step !== null ? " at that step" : "") },
          `${size}${m.step !== null ? `, step ${m.step}` : ""}`), ` ${m.aspect}: ${m.tags.join(", ")}`,
          m.author !== me.author ? el("span", { class: "dim" }, ` (${m.author})`) : null);
      })] : []));
  }
  function updateObsHint() {
    const past = measuredSteps !== null && obsStep === null && viewer.steps > measuredSteps;
    obsHint.hidden = !past;
    if (past) obsHint.replaceChildren(`Past the measured ${measuredSteps} steps: `,
      el("button", { onclick: () => selectObservation(viewer.steps) }, `tag at step ${viewer.steps}`));
  }
  async function selectObservation(step) {
    if (step === obsStep) return renderObservations();
    if (isDirty() && !(await saveMarks(true))) return renderObservations();
    obsStep = step;
    loadSaved();
    renderObservations();
    renderMarks();
    updateObsHint();
  }
  obsSelect.addEventListener("change", () => {
    const v = obsSelect.value;
    selectObservation(v === "" ? null : v === "current" ? viewer.steps : +v);
  });
  function renderMarks() {
    for (const [name, r] of Object.entries(markRows)) {
      const dirty = aspectDirty(name);
      r.chips.replaceChildren(...tags[name].map((t, i) => el("span", { class: "chip" + (t === SEEN ? " seen-chip" : "") },
        el("span", tagDoc.has(t) ? { title: tagDoc.get(t) } : {}, t),
        el("button", { title: "Remove the tag", onclick: () => { tags[name].splice(i, 1); renderMarks(); } }, "×"))));
      for (const c of r.cells) c.classList.toggle("dirty-cell", dirty);
      r.revert.disabled = !dirty;
    }
    commentBox.classList.toggle("dirty-cell", commentDirty());
    seenButton.classList.toggle("on", (tags.overall ?? []).includes(SEEN));
    seenButton.disabled = !markRows.overall;
    const dirtyNames = [...active.filter(a => aspectDirty(a.name)).map(a => a.name), ...(commentDirty() ? ["comment"] : [])];
    dirtyLabel.textContent = dirtyNames.length ? `unsaved: ${dirtyNames.join(", ")}`
      : (Object.keys(saved).length || savedComment ? "saved" : "");
    dirtyLabel.className = dirtyNames.length ? "dirty" : "dim";
    const others = labels.marks.filter(m => m.author !== me.author && m.step === obsStep)
      .map(m => `${m.author}: ${m.aspect} ${m.tags.join(", ")}`);
    const otherComments = labels.comments.filter(c => c.author !== me.author).map(c => `${c.author}: “${c.text}”`);
    othersBox.replaceChildren(...[...others, ...otherComments].map(t => el("div", {}, t)));
  }
  function toggleSeen() {
    if (!markRows.overall) return toast("No active aspect 'overall'", true);
    const list = tags.overall;
    const i = list.indexOf(SEEN);
    if (i >= 0) list.splice(i, 1); else { list.push(SEEN); list.sort(); }
    renderMarks();
  }
  async function saveMarks(quiet = false) {
    for (const r of Object.values(markRows)) if (r.input.value.trim()) r.input.dispatchEvent(new Event("blur"));
    const changed = {};
    for (const a of active) if (aspectDirty(a.name)) changed[a.name] = tags[a.name];
    const body = { target: key, run: runId ?? "", step: obsStep, tags: changed };
    if (commentDirty()) body.comment = commentBox.value.trim();
    if (!Object.keys(changed).length && body.comment === undefined) return true;
    try {
      labels = await api("/api/marks", body);
      await refreshVocabulary();       // new tags now belong to their aspects
      loadSaved();
      renderObservations();
      renderMarks();
      const navNow = JSON.parse(sessionStorage.getItem("nav") ?? "null");
      if (navNow) sessionStorage.setItem("nav", JSON.stringify({ ...navNow, marksChanged: true }));
      if (!quiet) toast("Saved");
      if (scratchNote && meta.scratch) {
        meta.scratch = false;
        scratchNote.textContent = "recipe saved to the store";
        scratchNote.className = "good";
      }
      return true;
    } catch (e) { toast("Not saved: " + e.message, true); return false; }
  }

  // ---- navigation through the last query result
  const total = nav?.total ?? null;
  async function go(delta) {
    if (pos === null || !nav) return toast("Open runs from a query result to step through it", true);
    const next = pos + delta;
    if (next < 0 || next >= total) return toast(delta > 0 ? "Last run of the result" : "First run of the result");
    if (isDirty() && !(await saveMarks(true))) return;
    leaving = true;
    try {
      const page = await api("/api/query", { sql: nav.sql, filters: nav.filters ?? [], sort: nav.sort,
                                             offset: next, limit: 1 });
      const names = page.columns.map(c => c.name), r = page.rows[0];
      const t = rowTarget(names, n => r[names.indexOf(n)], next);
      if (t) location.hash = t.hash;
      else { leaving = false; toast("Nothing to open in that row of the result", true); }
    } catch (e) { leaving = false; toast(e.message, true); }
  }
  let leaving = false;

  // ---- data panels
  const kv = pairs => el("div", { class: "kv" }, pairs.filter(p => p[1] !== undefined && p[1] !== null && p[1] !== "")
    .flatMap(([k, v]) => [el("span", { class: "k" }, k), el("span", { class: "v" }, v)]));
  const hashState = meta.init_hash_ok === null ? null : meta.init_hash_ok
    ? el("span", { class: "good" }, "ok") : el("span", { class: "bad" },
      "MISMATCH: the recipe now makes another initial field than in the run");
  // A dull run (in dull/): why, and for similar runs the representative.
  const dullText = !row?.dull_reason ? null : row.similar_to == null ? row.dull_reason
    : el("span", {}, "similar to ", el("a", { href: `#/run/${encodeURIComponent(scan)}/${row.similar_to}` },
                                       `${scan}:${row.similar_to}`));
  // The island's ships (island codes): the code to select or copy, and the ship alone in the
  // playground (a new tab) at this run's size.
  const shipsBox = !Array.isArray(row?.island_ships) ? null : el("div", { class: "ships" },
    ...row.island_ships.map(code => el("div", { class: "ship" },
      el("span", { class: "mono ship-code" }, code), " ",
      el("button", { title: "Copy the island code", onclick: async () => {
        try { await navigator.clipboard.writeText(code); toast("Copied " + code.split(":")[1] + " ship"); }
        catch (e) { toast("Copy: " + e.message, true); } } }, "Copy"), " ",
      el("a", { href: "/#/play?" + new URLSearchParams({ rule: meta.rule, recipe: code,
                                                        size: `${meta.width}x${meta.height}` }),
                target: "_blank", title: "The ship alone in the playground (a new tab)" }, "Play ↗"))));
  // The rule opens all runs of the rule (in the scan of this run, else in all scans) in a new tab.
  const ruleRuns = runsHash(scan !== null ? `SELECT * FROM runs_marked WHERE scan = ${sqlString(scan)}`
                                          : "SELECT * FROM runs_marked", [`rule = ${meta.rule}`]);
  const ruleLink = el("a", { href: "/" + ruleRuns, target: "_blank", class: "mono",
    title: `All runs of this rule${scan !== null ? " in " + scan : ""} (a new tab)` }, meta.rule);
  const infoPanel = el("div", { class: "panel" }, el("h2", {}, "Trajectory"), kv([
    ["run", runId], ["trajectory", key], ["rule", ruleLink],
    ["origin", row?.rule_origin], ["family", row?.rule_family ? `${row.rule_family} #${row.rule_index}` : null],
    ["states", `${meta.state_count}${meta.count_self ? " (cell counts itself)" : ""}`],
    ["recipe", `${meta.init_name ?? ""} ${meta.init_recipe.slice(0, 12)}`],
    ["size", `${meta.width}×${meta.height}`], ["seed", meta.seed],
    ["measured", row ? `${row.steps} steps, ${row.time_bins} time bins` : null],
    ["code", row?.code_version], ["init_hash", hashState],
    ["dull", dullText], ["ships", shipsBox],
  ]));

  const charts = [];
  const chartsBox = el("div", { class: "charts" });
  const scalars = [];
  if (row) {
    const bins = row.time_bins, steps = row.steps;
    for (const [name, v] of Object.entries(row)) {
      if (SPEC_COLUMNS.has(name) || active.some(a => a.name === name)) continue;
      if (Array.isArray(v) && v.length === bins && bins > 1 && v.every(x => x === null || typeof x === "number")) {
        const xs = v.map((_, i) => (i + 1) * steps / bins);
        const holder = el("div", { class: "chart" }, el("div", { class: "title" }, name));
        chartsBox.append(holder);
        charts.push(new uPlot({
          width: 250, height: 110, legend: { show: false }, cursor: { show: true, points: { show: false } },
          scales: { x: { time: false, range: [0, steps] } },
          axes: [{ stroke: "#8c939c", grid: { stroke: "#2b2f35" }, size: 24, font: "10px sans-serif", ticks: { show: false } },
                 { stroke: "#8c939c", grid: { stroke: "#2b2f35" }, size: 42, font: "10px sans-serif", ticks: { show: false } }],
          series: [{}, { stroke: "#5aa9e6", width: 1.5, points: { show: true, size: 3 } }],
          hooks: { draw: [u => {
            if (viewer.steps > steps) return;
            const x = u.valToPos(viewer.steps, "x", true);
            u.ctx.save(); u.ctx.strokeStyle = "#ffcb6b"; u.ctx.lineWidth = 1;
            u.ctx.beginPath(); u.ctx.moveTo(x, u.bbox.top); u.ctx.lineTo(x, u.bbox.top + u.bbox.height);
            u.ctx.stroke(); u.ctx.restore();
          }] },
        }, [xs, v], holder));
      } else if (name === "island_ships") continue;     // in the trajectory panel
      else scalars.push([name, v]);
    }
  }
  function redrawCharts() { for (const c of charts) c.redraw(false, false); }
  const metricsPanel = row ? el("div", { class: "panel" },
    el("h2", {}, "Metrics"),
    el("p", { class: "dim" }, "Time series per time bin (plotted at each bin's last step); the yellow line is the viewer's step."),
    chartsBox,
    el("table", { class: "metrics-table", style: "margin-top: 8px" },
       scalars.map(([k, v]) => el("tr", {}, el("td", {}, k),
                                  el("td", {}, v instanceof Node ? v : formatValue(v))))))
    : el("div", { class: "panel dim" }, "No metrics: this trajectory is not a written run of a scan.");

  // ---- layout
  let viewerColumn = null;
  // The viewer column reaches down to the window's bottom (CSS: 100vh - --viewer-top).
  function placeColumn() {
    const top = viewerColumn.getBoundingClientRect().top + window.scrollY;
    viewerColumn.style.setProperty("--viewer-top", `${Math.round(top) + 12}px`);
  }
  const posText = pos !== null && total !== null ? `${pos + 1} / ${total}` : "";
  const title = runId ? `Run ${runId}` : "Trajectory";
  // a recipe of a trial run (the editor) lives in the scratch store until marked or saved
  const scratchNote = meta.scratch ? el("span", {
    class: "dirty", title: "The initial state is a trial recipe of the editor (scratch store, " +
      "not under version control). Saving a mark or comment moves it into the store; so " +
      "does \"Save recipe\" in the editor." }, "unsaved recipe") : null;
  root.append(
    el("div", { class: "run-head" },
       el("h1", {}, title),
       el("button", { onclick: () => go(-1), title: "Previous run of the result" + keyHint({ key: "k" }), disabled: pos === null }, "◀ prev"),
       el("span", { class: "dim" }, posText),
       el("button", { onclick: () => go(1), title: "Next run of the result" + keyHint({ key: "j" }), disabled: pos === null }, "next ▶"),
       nav ? el("a", { href: runsHash(nav.sql, nav.filters ?? []) }, "back to the table") : null,
       el("span", { class: "dim mono" }, `${meta.rule}  ${meta.init_name ?? ""}  ${meta.width}×${meta.height}  seed ${meta.seed}`),
       scratchNote),
    el("div", { class: "run-layout" },
       viewerColumn = el("div", { class: "viewer-column" },
          el("div", { class: "controls" },
             playButton,
             el("button", { onclick: stepOnce, title: "One step" + keyHint({ key: "n" }) }, "Step"),
             el("button", { onclick: reset, title: "Back to step 0" + keyHint({ key: "r" }) }, "Reset"),
             el("span", { class: "sep" }),
             el("label", { title: intervalInput.title }, "interval ms "), intervalInput,
             spfLabel, spfInput,
             el("span", { class: "sep" }),
             gotoInput, el("button", { onclick: goTo, title: "Step to this step without drawing" + keyHint({ key: "g" }) }, "Go to step"),
             el("span", { class: "sep" }),
             el("button", { onclick: zoomOut, title: "Zoom out" + keyHint({ key: "-" }) }, "−"),
             el("button", { onclick: zoomIn, title: "Zoom in" + keyHint({ key: "=" }) }, "+"),
             el("button", { onclick: fit, title: "Fit the field into the view" + keyHint({ key: "f" }) }, "Fit")),
          stats,
          el("div", { class: "controls" },
             el("label", {}, "size "), sizeInput,
             el("button", { onclick: showAtSize, title: "The same rule, recipe and seed at another size (another trajectory)" }, "Show at size"),
             el("span", { class: "sep" }),
             el("button", { onclick: openGcVisual, title: "Open in gc_visual" + keyHint({ key: "o" }) }, "Open in gc_visual"),
             el("button", { onclick: cppCheck, title: "Compare the current field with C++ (ca::step)" + keyHint({ key: "c" }) }, "Check against C++"),
             el("span", { class: "sep" }),
             el("button", { onclick: copyFrame, title: "Copy the selection (Shift + drag) of the current frame, " +
                            "or the whole frame, for the editor (Ctrl+C)" }, "Copy"),
             el("button", { onclick: editFrame, title: "Open the selection, or the whole frame, at the current " +
                            "step in the editor (a new tab), with this rule" }, "Edit frame ↗")),
          viewport),
       el("div", {},
          el("div", { class: "panel" },
             el("h2", {}, "Marks ", el("span", { class: "dim", style: "font-weight: normal" }, `(${me.author})`)),
             el("div", { class: "obs-line" }, el("span", { class: "dim" }, "Tags about "), obsSelect),
             obsHint,
             el("div", { class: "marks-grid" }, Object.values(markRows).flatMap(r => r.cells)),
             commentBox,
             el("div", { class: "marks-actions" },
                el("button", { onclick: () => saveMarks(), title: "Save the changed aspects and the comment" + keyHint({ key: "s" }) }, "Save"),
                seenButton, dirtyLabel),
             el("p", { class: "dim", style: "margin: 6px 0 0" },
                "Tags: lower case letters, digits, - . = + (spaces and _ become -). Enter in an empty " +
                "tag box saves. Unsaved changes are saved when you leave the run."),
             othersBox, relatedBox),
          infoPanel,
          metricsPanel)));
  playButton.onclick = () => setPlaying(!playing);
  renderObservations();
  renderMarks();
  placeColumn();
  window.addEventListener("resize", placeColumn);
  fit();
  updateStats();
  // Opened at a step (#/view?key=...&step=N): go there, and edit the observation at that
  // step if there is one.
  if (step !== null && Number.isFinite(+step)) {
    gotoInput.value = +step;
    goTo().then(() => { if (labels.marks.some(m => m.step === +step)) selectObservation(+step); });
  }

  setPageKeys([
    { title: "Viewer", keys: [
      { key: " ", label: "play / pause", fn: () => setPlaying(!playing) },
      { key: "n", label: "one step", fn: stepOnce },
      { key: "r", label: "reset to step 0", fn: reset },
      { key: ",", label: "slower: double the interval", fn: slower },
      { key: ".", label: "faster: halve the interval (below 10 ms: every display frame)", fn: faster },
      { key: "[", label: "halve steps per update", fn: () => setSpf(+spfInput.value / 2) },
      { key: "]", label: "double steps per update", fn: () => setSpf(+spfInput.value * 2) },
      { key: "g", label: "go to step (edit the step box)", fn: () => { gotoInput.focus(); gotoInput.select(); } },
      { key: "=", label: "zoom in", fn: zoomIn }, { key: "+", display: "+", label: "zoom in", fn: zoomIn },
      { key: "-", label: "zoom out", fn: zoomOut },
      { key: "f", label: "fit the field into the view", fn: fit },
      { key: "o", label: "open in gc_visual", fn: openGcVisual },
      { key: "c", label: "check the field against C++", fn: cppCheck },
      { display: "Shift+drag", label: "select cells (to copy or edit)", docOnly: true },
      { display: "Ctrl+C", label: "copy the selection of the current frame (or the frame) for the editor", docOnly: true },
      { display: "Esc", label: "drop the selection", docOnly: true },
    ] },
    { title: "Result", keys: [
      { key: "j", label: "next run of the result (saves unsaved marks)", fn: () => go(1) },
      { key: "k", label: "previous run of the result (saves unsaved marks)", fn: () => go(-1) },
    ] },
    { title: "Marks", keys: [
      { key: "0", label: "toggle the tag seen in overall", fn: toggleSeen },
      { key: "s", label: "save tags and comment", fn: () => saveMarks() },
    ] },
  ]);

  return () => {
    setPlaying(false);
    if (raf !== null) cancelAnimationFrame(raf);
    window.removeEventListener("mouseup", onMouseUp);
    window.removeEventListener("resize", placeColumn);
    document.removeEventListener("keydown", onSelectionKey);
    document.removeEventListener("keyup", onShiftKey);
    for (const c of charts) c.destroy();
    // leaving by a link or the address bar: the router waits for the save
    if (!leaving && isDirty()) return saveMarks(true);
  };
}
