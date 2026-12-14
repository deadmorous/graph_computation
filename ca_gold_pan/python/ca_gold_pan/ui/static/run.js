// The run view: the WebGL viewer, the run's data and charts, and marks.
// Opened for a scan's run (#/run/<scan>/<index>) or any trajectory (#/view?key=...);
// `pos` is the run's place in the last query result, for j / k.

import { Viewer, base64 } from "/static/viewer.js";
import { api, apiBytes, el, formatValue, keyHint, setPageKeys, sqlString, toast } from "/static/util.js";
import uPlot from "/static/vendor/uplot/uPlot.esm.js";
import { runsHash, rowTarget } from "/static/table.js";

// Columns shown in the info panel rather than among the metrics.
const SPEC_COLUMNS = new Set(["scan", "run_index", "rule", "rule_canonical", "rule_flipped",
  "rule_family", "rule_index", "rule_origin", "init_recipe", "init_name", "seed", "width",
  "height", "steps", "time_bins", "code_version", "init_hash", "trajectory", "state_count",
  "count_self", "overall",
  "moving_structures", "texture", "mark_count", "mark_authors", "mark_time"]);

let sessionInfo = null;
async function session() {
  if (!sessionInfo) sessionInfo = await api("/api/session");
  return sessionInfo;
}

export async function renderRun(root, { scan = null, index = null, key = null, pos = null }) {
  // ---- data
  const runId = scan !== null ? `${scan}:${index}` : null;
  let row = null, marks = [];
  if (runId) {
    const info = await api(`/api/run/${encodeURIComponent(scan)}/${index}`);
    key = info.key; row = info.row; marks = info.marks;
  }
  if (!key) throw new Error("No trajectory given");
  const hashParam = runId ? `&run=${encodeURIComponent(runId)}` : "";
  const meta = await api(`/api/trajectory?key=${encodeURIComponent(key)}${hashParam}`);
  key = meta.key;     // canonical: the full recipe id
  if (!runId) marks = await api(`/api/marks?target=${encodeURIComponent(key)}`);
  const [field, aspects, me] = await Promise.all([
    apiBytes(`/api/trajectory/field?key=${encodeURIComponent(key)}`),
    api("/api/aspects"), session()]);
  const nav = JSON.parse(sessionStorage.getItem("nav") ?? "null");
  pos = pos === null ? null : +pos;
  if (nav && pos !== null) {   // the table highlights the last viewed run
    nav.lastPos = pos;
    nav.lastRun = runId ?? key;
    sessionStorage.setItem("nav", JSON.stringify(nav));
  }

  // ---- viewer
  const canvas = el("canvas");
  const viewport = el("div", { class: "viewport" }, canvas);
  const viewer = new Viewer(canvas);
  viewer.load(meta, field);
  let playing = false, zoom = 1, raf = null, frames = [], lastChartUpdate = 0, nextTick = 0;
  const spfInput = el("input", { type: "number", min: 1, max: 100000,
                                 value: localStorage.getItem("stepsPerFrame") ?? 1,
                                 title: "Steps per update ([ halves, ] doubles)" });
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

  function updateStats(rates) {
    const z = zoom >= 1 ? `${zoom}×` : `${Math.round(zoom * 100)}%`;
    stats.replaceChildren(`step ${viewer.steps}`,
      rates ? `   ${rates.sps.toFixed(0)} steps/s   ${rates.fps.toFixed(0)} updates/s` : "",
      `   zoom ${z}   ${meta.width}×${meta.height}   `, hover);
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
    updateStats();
  }
  function fit() {
    const z = Math.min(viewport.clientWidth / meta.width, viewport.clientHeight / meta.height);
    applyZoom(z >= 1 ? Math.floor(z) : Math.max(1 / 16, z), false);
  }
  const zoomIn = () => applyZoom(zoom >= 1 ? Math.min(64, zoom + (zoom < 4 ? 1 : zoom / 2)) : Math.min(1, zoom * 2));
  const zoomOut = () => applyZoom(zoom > 1 ? Math.max(1, zoom - (zoom <= 4 ? 1 : zoom / 4)) : Math.max(1 / 16, zoom / 2));

  // Pan by dragging; the state under the cursor.
  let drag = null;
  viewport.addEventListener("mousedown", e => {
    drag = { x: e.clientX, y: e.clientY, left: viewport.scrollLeft, top: viewport.scrollTop };
    viewport.classList.add("dragging");
  });
  window.addEventListener("mouseup", onMouseUp);
  function onMouseUp() { drag = null; viewport.classList.remove("dragging"); }
  viewport.addEventListener("mousemove", e => {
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

  // ---- marks: one grid row per aspect (name, slider, value, clear, note, revert); an aspect
  // is dirty when its value or its note differs from the saved mark
  const active = aspects.filter(a => a.status === "active");
  let saved = {};
  function loadSaved() {
    saved = Object.fromEntries(marks.filter(m => m.author === me.author)
                                    .map(m => [m.aspect, { value: m.value, note: m.note ?? "" }]));
  }
  loadSaved();
  const values = {}, notes = {};
  for (const a of active) { values[a.name] = saved[a.name]?.value ?? null; notes[a.name] = saved[a.name]?.note ?? ""; }
  const dirtyLabel = el("span");
  const othersBox = el("div", { class: "dim others" });
  const markRows = {};
  for (const a of active) {
    const range = el("input", { type: "range", min: 0, max: 1, step: 0.1, value: 0.5 });
    const value = el("span", { class: "value" });
    const clear = el("button", { class: "icon", title: "No mark (removes yours when saved)" }, "×");
    const note = el("input", { type: "text", class: "note", placeholder: "note", spellcheck: "false" });
    const revert = el("button", { class: "icon", title: "Revert to the saved mark and note" }, "↺");
    const name = el("span", { class: "name", title: `${a.doc}\n0: ${a.zero}\n1: ${a.one}` }, a.name);
    const cells = [name, range, value, clear, note, revert];
    range.addEventListener("input", () => setMark(a.name, +range.value));
    clear.addEventListener("click", () => setMark(a.name, null));
    note.addEventListener("input", () => { notes[a.name] = note.value; renderMarks(); });
    note.addEventListener("keydown", e => { if (e.key === "Enter") saveMarks(); if (e.key === "Escape") note.blur(); });
    revert.addEventListener("click", () => {
      values[a.name] = saved[a.name]?.value ?? null; notes[a.name] = saved[a.name]?.note ?? ""; renderMarks();
    });
    markRows[a.name] = { cells, range, value, note, revert };
  }
  const aspectDirty = name => (values[name] ?? null) !== (saved[name]?.value ?? null) ||
                              notes[name].trim() !== (saved[name]?.note ?? "");
  function renderMarks() {
    for (const [name, r] of Object.entries(markRows)) {
      const v = values[name], dirty = aspectDirty(name);
      for (const c of r.cells) {
        c.classList.toggle("unset", v === null);
        c.classList.toggle("dirty-cell", dirty);
      }
      if (v !== null) r.range.value = v;
      r.value.textContent = v === null ? "—" : v.toFixed(1);
      if (r.note.value !== notes[name]) r.note.value = notes[name];
      r.revert.disabled = !dirty;
    }
    const dirty = isDirty();
    dirtyLabel.textContent = dirty ? `unsaved: ${active.filter(a => aspectDirty(a.name)).map(a => a.name).join(", ")}`
      : (Object.keys(saved).length ? "saved" : "");
    dirtyLabel.className = dirty ? "dirty" : "dim";
    const byAuthor = {};
    for (const m of marks.filter(m => m.author !== me.author))
      (byAuthor[m.author] ??= []).push(`${m.aspect} ${m.value}` + (m.note ? ` (${m.note})` : ""));
    othersBox.replaceChildren(...Object.entries(byAuthor).map(([a, list]) =>
      el("div", {}, `${a}: ${list.join(", ")}`)));
  }
  function setMark(name, v) { values[name] = v === null ? null : Math.round(v * 10) / 10; renderMarks(); }
  function isDirty() { return active.some(a => aspectDirty(a.name)); }
  async function saveMarks(quiet = false) {
    const set = {}, setNotes = {}, remove = [];
    for (const a of active) {
      if (!aspectDirty(a.name)) continue;
      const v = values[a.name] ?? null, note = notes[a.name].trim();
      if (v !== null) { set[a.name] = v; if (note) setNotes[a.name] = note; }
      else if (note) { toast(`${a.name}: a note needs a mark (set a value)`, true); return false; }
      else if (saved[a.name]) remove.push(a.name);
    }
    if (!Object.keys(set).length && !remove.length) return true;
    try {
      await api("/api/marks", { target: key, values: set, notes: setNotes, remove, run: runId ?? "" });
      marks = await api(`/api/marks?target=${encodeURIComponent(key)}`);
      loadSaved();
      const navNow = JSON.parse(sessionStorage.getItem("nav") ?? "null");
      if (navNow) sessionStorage.setItem("nav", JSON.stringify({ ...navNow, marksChanged: true }));
      for (const a of active) { values[a.name] = saved[a.name]?.value ?? null; notes[a.name] = saved[a.name]?.note ?? ""; }
      renderMarks();
      if (!quiet) toast("Marks saved");
      return true;
    } catch (e) { toast("Marks not saved: " + e.message, true); return false; }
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
  ]));

  const charts = [];
  const chartsBox = el("div", { class: "charts" });
  const scalars = [];
  if (row) {
    const bins = row.time_bins, steps = row.steps;
    for (const [name, v] of Object.entries(row)) {
      if (SPEC_COLUMNS.has(name)) continue;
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
      } else scalars.push([name, v]);
    }
  }
  function redrawCharts() { for (const c of charts) c.redraw(false, false); }
  const metricsPanel = row ? el("div", { class: "panel" },
    el("h2", {}, "Metrics"),
    el("p", { class: "dim" }, "Time series per time bin (plotted at each bin's last step); the yellow line is the viewer's step."),
    chartsBox,
    el("table", { class: "metrics-table", style: "margin-top: 8px" },
       scalars.map(([k, v]) => el("tr", {}, el("td", {}, k), el("td", {}, formatValue(v))))))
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
  root.append(
    el("div", { class: "run-head" },
       el("h1", {}, title),
       el("button", { onclick: () => go(-1), title: "Previous run of the result" + keyHint({ key: "k" }), disabled: pos === null }, "◀ prev"),
       el("span", { class: "dim" }, posText),
       el("button", { onclick: () => go(1), title: "Next run of the result" + keyHint({ key: "j" }), disabled: pos === null }, "next ▶"),
       nav ? el("a", { href: runsHash(nav.sql, nav.filters ?? []) }, "back to the table") : null,
       el("span", { class: "dim mono" }, `${meta.rule}  ${meta.init_name ?? ""}  ${meta.width}×${meta.height}  seed ${meta.seed}`)),
    el("div", { class: "run-layout" },
       viewerColumn = el("div", { class: "viewer-column" },
          el("div", { class: "controls" },
             playButton,
             el("button", { onclick: stepOnce, title: "One step" + keyHint({ key: "n" }) }, "Step"),
             el("button", { onclick: reset, title: "Back to step 0" + keyHint({ key: "r" }) }, "Reset"),
             el("span", { class: "sep" }),
             el("label", { title: intervalInput.title }, "interval ms "), intervalInput,
             el("label", { title: spfInput.title }, "steps/update "), spfInput,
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
             el("button", { onclick: cppCheck, title: "Compare the current field with C++ (ca::step)" + keyHint({ key: "c" }) }, "Check against C++")),
          viewport),
       el("div", {},
          el("div", { class: "panel" },
             el("h2", {}, "Marks ", el("span", { class: "dim", style: "font-weight: normal" }, `(${me.author})`)),
             el("div", { class: "marks-grid" }, Object.values(markRows).flatMap(r => r.cells)),
             el("div", { class: "marks-actions" },
                el("button", { onclick: () => saveMarks(), title: "Save the changed aspects" + keyHint({ key: "s" }) }, "Save"),
                dirtyLabel),
             el("p", { class: "dim", style: "margin: 6px 0 0" },
                "Keys 0–9 set overall to 0.0–0.9, Shift+1 to 1.0, x clears it. A note needs a value. " +
                "Unsaved marks are saved when you leave the run."),
             othersBox),
          infoPanel,
          metricsPanel)));
  playButton.onclick = () => setPlaying(!playing);
  renderMarks();
  placeColumn();
  window.addEventListener("resize", placeColumn);
  fit();
  updateStats();

  const digitKeys = [...Array(10).keys()].map(d => ({
    key: String(d), display: "0 … 9", label: "set overall to 0.0 … 0.9", hidden: d > 0,
    fn: () => setMark("overall", d / 10) }));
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
    ] },
    { title: "Result", keys: [
      { key: "j", label: "next run of the result (saves unsaved marks)", fn: () => go(1) },
      { key: "k", label: "previous run of the result (saves unsaved marks)", fn: () => go(-1) },
    ] },
    { title: "Marks", keys: [
      ...digitKeys,
      { code: "Digit1", shift: true, display: "Shift+1", label: "set overall to 1.0", fn: () => setMark("overall", 1) },
      { key: "x", label: "clear overall", fn: () => setMark("overall", null) },
      { key: "s", label: "save marks", fn: () => saveMarks() },
    ] },
  ]);

  return () => {
    setPlaying(false);
    if (raf !== null) cancelAnimationFrame(raf);
    window.removeEventListener("mouseup", onMouseUp);
    window.removeEventListener("resize", placeColumn);
    for (const c of charts) c.destroy();
    // leaving by a link or the address bar: the router waits for the save
    if (!leaving && isDirty()) return saveMarks(true);
  };
}
