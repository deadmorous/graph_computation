// The runs page: a SQL query shown as a table with server-side pages and sorting.
// Sorting by a column orders the whole result on the server (ORDER BY), then one page is
// fetched; the order of the result is the order of j / k in the run view.

import { api, el, formatValue, ISLAND_CODE, keyHint, playHash, scanSet, scanSetQuery, setPageKeys, sqlList, sqlString,
         substituteScans, toast } from "/static/util.js";
import { TabulatorFull as Tabulator } from "/static/vendor/tabulator/tabulator_esm.min.mjs";

const DEFAULT_HIDDEN = ["rule_canonical", "rule_flipped", "rule_family", "rule_index",
  "init_recipe", "steps", "time_bins", "code_version", "init_hash", "trajectory",
  "mark_authors", "mark_time"];

function hiddenColumns() {
  const stored = localStorage.getItem("hiddenColumns");
  return new Set(stored ? JSON.parse(stored) : DEFAULT_HIDDEN);
}

function sparkline(values) {
  const canvas = el("canvas", { class: "spark", width: 90, height: 18 });
  const nums = values.map(v => (typeof v === "number" && isFinite(v) ? v : null));
  const finite = nums.filter(v => v !== null);
  if (!finite.length) return canvas;
  const lo = Math.min(...finite), hi = Math.max(...finite), span = hi - lo || 1;
  const ctx = canvas.getContext("2d");
  ctx.strokeStyle = "#5aa9e6";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  let pen = false;
  nums.forEach((v, i) => {
    if (v === null) { pen = false; return; }
    const x = nums.length === 1 ? 45 : 1 + i * 88 / (nums.length - 1);
    const y = 16 - (v - lo) / span * 14;
    pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    pen = true;
  });
  ctx.stroke();
  return canvas;
}

// Island codes of a cell (a code or a list of codes), else null.
function islandCodes(v) {
  if (typeof v === "string") return ISLAND_CODE.test(v) ? [v] : null;
  return Array.isArray(v) && v.length && v.every(x => typeof x === "string" && ISLAND_CODE.test(x))
    ? v : null;
}

// Island codes (e.g. ships) in a row with a rule: links to the playground, the island alone
// under the row's rule (a new tab; at the row's width x height if it has them). A code alone
// is shown whole, codes of a list by their box (the code in the tooltip).
function islandLinks(codes, list, value) {
  const size = value("width") && value("height") ? `${value("width")}x${value("height")}` : null;
  return el("span", {}, ...codes.flatMap((code, k) => [k ? " " : "", el("a", {
    href: "/" + playHash(value("rule"), code, size), target: "_blank", class: "mono",
    title: `${code}\nThe island alone in the playground (a new tab)`,
    onclick: e => e.stopPropagation() }, list ? code.split(":")[1] : code)]));
}

function columnDef(name, type, i, hidden, names) {
  const isList = type.endsWith("[]");
  const rule = names.indexOf("rule");
  const numeric = /INT|DOUBLE|FLOAT|DECIMAL|HUGEINT/.test(type) && !isList;
  return {
    title: name, field: "c" + i, visible: !hidden.has(name), headerTooltip: `${name}: ${type}`,
    hozAlign: numeric ? "right" : "left", frozen: name === "scan" || name === "run_index",
    headerSortTristate: true, maxWidth: 420,
    formatter: cell => {
      const v = cell.getValue();
      if (isList && Array.isArray(v) && v.length > 1 && v.every(x => x === null || typeof x === "number"))
        return sparkline(v);
      const codes = rule >= 0 ? islandCodes(v) : null;
      if (codes) {
        const d = cell.getRow().getData();
        return islandLinks(codes, isList, n => names.includes(n) ? d["c" + names.indexOf(n)] : null);
      }
      return formatValue(v);
    },
    tooltip: (e, cell) => {
      const v = cell.getValue();
      return Array.isArray(v) || (typeof v === "string" && v.length > 40) ? formatValue(v) : false;
    },
  };
}

// The hash of a table view: the query and its filters.
export function runsHash(sql, filters = []) {
  return "#/runs?sql=" + encodeURIComponent(sql) +
    filters.map(f => "&f=" + encodeURIComponent(f)).join("");
}

const sameList = (a, b) => JSON.stringify(a ?? []) === JSON.stringify(b ?? []);

// What a result row opens, from its columns (`value(name)`, `names` the column names):
// a scan's run (scan + run_index, or run = 'SCAN:INDEX' as in the marks views), else a
// trajectory (trajectory, or target as in the marks views). Gives {id, hash} or null; `id`
// identifies the row for the last viewed highlight, `hash` the run view at position `pos`.
export function rowTarget(names, value, pos) {
  const has = n => names.includes(n) && value(n) !== null && value(n) !== "";
  const run = (scan, index) => ({ id: `${scan}:${index}`,
    hash: `#/run/${encodeURIComponent(scan)}/${index}?pos=${pos}` });
  const view = key => ({ id: key, hash: `#/view?key=${encodeURIComponent(key)}&pos=${pos}` });
  if (has("scan") && has("run_index")) return run(value("scan"), value("run_index"));
  const m = has("run") && typeof value("run") === "string" && value("run").match(/^(.+):(\d+)$/);
  if (m) return run(m[1], m[2]);
  if (has("trajectory")) return view(value("trajectory"));
  if (has("target")) return view(value("target"));
  return null;
}
const OPEN_COLUMNS = "scan and run_index, run (SCAN:INDEX), trajectory or target";

// The query of a rule's runs, for a row with a `rule` column but no run (the per-rule table,
// the rules presets): its runs in the row's scan, or in every scan if the row has none;
// dropped runs too (runs_all: dull_reason says which test dropped one), with their marks.
export function ruleRunsSql(names, value) {
  const has = n => names.includes(n) && value(n) !== null && value(n) !== "";
  if (!has("rule")) return null;
  const q = v => "'" + String(v).replaceAll("'", "''") + "'";
  const where = (has("scan") ? `a.scan = ${q(value("scan"))} AND ` : "") + `a.rule = ${q(value("rule"))}`;
  return "SELECT a.scan, a.run_index, a.init_name, a.dull_reason, a.dull_step, w.* EXCLUDE (target),\n" +
    "       a.* EXCLUDE (scan, run_index, init_name, dull_reason, dull_step)\n" +
    "FROM runs_all a LEFT JOIN marks_wide w ON w.target = a.trajectory\n" +
    `WHERE ${where}\nORDER BY a.scan, a.run_index`;
}

// The page stays alive while runs are viewed (app.js hides it): coming back shows the same
// table at once, with the last viewed run highlighted. Returns {show, hide, destroy, shows}.
export async function renderRuns(root, params) {
  const fromUrl = params.has("sql");
  const initial = params.get("sql") ?? localStorage.getItem("lastSql") ?? scanSetQuery(scanSet());
  let filters = fromUrl ? params.getAll("f") : JSON.parse(localStorage.getItem("lastFilters") ?? "[]");
  const box = el("textarea", { spellcheck: "false", title: "SQL over the catalog's views (Ctrl+Enter queries)" }, initial);
  const status = el("div", { class: "status-line dim" });
  const tableDiv = el("div", { id: "runs-table" });
  const presetSelect = el("select", { title: "Built-in presets and yours ($CA_GOLD_PAN_DATA/queries)" });
  let table = null, columns = [], popup = null, presetList = [];
  let current = { sql: null, filters: [] };       // the query shown
  let lastViewed = null, scrollToLast = false;    // the last viewed run's row id
  let rowId = () => null, saved = { top: 0, left: 0 };
  const holder = () => tableDiv.querySelector(".tabulator-tableholder");
  const runKey = { key: "Enter", display: "Ctrl+Enter", label: "run the query (in the SQL box)",
                   docOnly: true };

  // ---- filters: chips over the table, each a text like `mean(activity) < 0.3`
  const chips = el("span", { class: "chips" });
  const suggestions = el("datalist", { id: "filter-columns" });
  const filterInput = el("input", { type: "text", list: "filter-columns", spellcheck: "false",
    placeholder: "filter: activity_mean > 0.1 · mean(activity) < 0.3 · tags ~ glider (Enter)",
    title: "A filter: [reduction(]column[)] operator value, or column[n] operator value; Enter adds it.\n" +
           "Numbers: = != < <= > >=\nText: ~ !~ (regular expression, any case) = !=\n" +
           "Booleans: = != true / false\nAny column: is null, not null\n" +
           "Lists of text (tags, texture, ...): ~ = any element matches, !~ != none does\n" +
           "Series need a reduction: min max mean std first last trend vn\n" +
           "(vn: von Neumann ratio, ~2 noise, ~0 smooth, ~4 alternating)\n" +
           "or an element: lag_activity[2], activity[-1] (1-based, negative from the end)\n" +
           "Click a filter to edit it." });
  // ---- the sort keys of the table (Shift+click on headers adds keys), and a button clearing them
  const sortText = el("span", { class: "sort-text" });
  const sortClear = el("button", { title: "Clear the sort (the query's own order)" }, "×");
  sortClear.onclick = () => table?.clearSort();
  const sortBox = el("span", { class: "sort-box",
    title: "Sort keys. Click a header to sort by it, Shift+click (or Ctrl+click) to add it as the first, most significant key, a third click removes it." },
    sortText, sortClear);
  function renderSort(sort) {
    sortText.textContent = sort.length ? "sort: " + sort.map(s => `${s.field} ${s.dir === "asc" ? "↑" : "↓"}`).join(", ")
                                       : "no sort";
    sortBox.classList.toggle("none", !sort.length);
    sortClear.hidden = !sort.length;
  }
  renderSort([]);
  const filterBar = el("div", { class: "filter-bar" }, chips, filterInput, sortBox, suggestions);
  function renderChips() {
    chips.replaceChildren(...filters.map((f, i) => el("span", { class: "chip" },
      el("span", { class: "chip-text", title: "Edit", onclick: () => {
        filters.splice(i, 1); filterInput.value = f; filterInput.focus(); renderChips(); run();
      } }, f),
      el("button", { title: "Remove the filter", onclick: () => {
        filters.splice(i, 1); renderChips(); run();
      } }, "×"))));
  }
  async function addFilter() {
    const text = filterInput.value.trim();
    if (!text) return;
    filters.push(text);
    filterInput.value = "";
    renderChips();
    if (!(await run())) { filters.pop(); renderChips(); filterInput.value = text; filterInput.focus(); }
  }
  filterInput.addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); addFilter(); }
    if (e.key === "Escape") filterInput.blur();
  });
  function suggest(cols, reductions) {
    suggestions.replaceChildren(...cols.flatMap(c => c.type.endsWith("]") && c.type !== "VARCHAR[]"
      ? [...reductions.map(r => `${r}(${c.name}) `), `${c.name}[1] `] : [c.name + " "])
      .map(v => el("option", { value: v })));
  }
  const filtersHelp = api("/api/filters/help").catch(() => ({ reductions: [] }));

  // Runs the query with the filters. `opts.sort` ([{field, dir}]) sorts the new table;
  // `opts.hidden` (column names) replaces the hidden columns of this result. False on errors.
  async function run(opts = {}) {
    const sql = box.value.trim().replace(/;\s*$/, "");
    if (!sql) return false;
    // A new filter or query keeps the sort (keys of columns that are gone are dropped).
    const prevSort = table ? table.getSorters().map(s => ({ field: columns[+s.field.slice(1)].name, dir: s.dir }))
      .reverse() : null;      // in ORDER BY order (see initialSort)
    status.textContent = "running…";
    status.className = "status-line dim";
    let probe;
    try {
      probe = await api("/api/query", { sql, filters, limit: 1 });
    } catch (e) {
      status.textContent = e.message;
      status.className = "status-line bad";
      return false;
    }
    localStorage.setItem("lastSql", sql);
    localStorage.setItem("lastFilters", JSON.stringify(filters));
    current = { sql, filters: [...filters] };
    history.replaceState(null, "", runsHash(sql, filters));
    if (table) { table.destroy(); table = null; }
    columns = probe.columns;
    const names = columns.map(c => c.name);
    if (opts.hidden) {
      const keep = [...hiddenColumns()].filter(n => !names.includes(n));
      localStorage.setItem("hiddenColumns", JSON.stringify([...keep, ...opts.hidden]));
    }
    const hidden = hiddenColumns();
    suggest(columns, (await filtersHelp).reductions);
    const canOpen = ["run_index", "run", "trajectory", "target"].some(n => names.includes(n));
    status.textContent = `${probe.total} rows` + (canOpen ? " · click a row to open the run"
      : names.includes("tag") ? " · click a row to see all runs with the tag (a new tab)"
      : names.includes("rule") ? " · click a row to see the rule's runs (a new tab)"
      : ` · to open runs, the result needs the columns ${OPEN_COLUMNS}`);
    status.className = "status-line dim";
    const pageSize = +(localStorage.getItem("pageSize") ?? 50);
    // Coming back from the run view to the same query: its sort, the page of the last viewed
    // run, that run highlighted and the horizontal scroll position.
    const back = JSON.parse(sessionStorage.getItem("nav") ?? "null");
    const restore = !opts.sort && back && back.sql === sql && sameList(back.filters, filters) ? back : null;
    // Tabulator appends a Shift/Ctrl-clicked column to its sort list; here the list is
    // reversed both ways, so the last clicked column is the most significant key (first in
    // ORDER BY, shown first) and the earlier ones only break its ties.
    const initialSort = [...(opts.sort ?? restore?.sort ?? prevSort ?? [])].reverse()
      .filter(s => names.includes(s.field))
      .map(s => ({ column: "c" + names.indexOf(s.field), dir: s.dir }));
    const initialPage = restore?.lastPos != null ? Math.floor(restore.lastPos / pageSize) + 1 : 1;
    const target = d => rowTarget(names, n => d["c" + names.indexOf(n)], d.__pos);
    rowId = d => target(d)?.id ?? null;
    lastViewed = restore?.lastRun ?? null;
    scrollToLast = lastViewed !== null;
    let keepScrollLeft = restore?.scrollLeft ?? 0, firstLoad = true;
    table = new Tabulator(tableDiv, {
      initialSort,
      paginationInitialPage: initialPage,
      rowFormatter: row => {
        row.getElement().classList.toggle("last-viewed",
                                          lastViewed !== null && rowId(row.getData()) === lastViewed);
      },
      columns: columns.map((c, i) => columnDef(c.name, c.type, i, hidden, names)),
      layout: "fitData",
      height: "calc(100vh - 262px)",
      placeholder: "No rows",
      pagination: true,
      paginationMode: "remote",
      paginationSize: pageSize,
      paginationSizeSelector: [25, 50, 100, 200, 500],
      paginationCounter: "rows",
      sortMode: "remote",
      ajaxURL: "/api/query",
      ajaxRequestFunc: async (url, config, p) => {
        // Tabulator resets the horizontal scroll when new data arrives; keep it.
        if (!firstLoad && holder()) keepScrollLeft = holder().scrollLeft;
        localStorage.setItem("pageSize", p.size);
        const sort = (p.sort ?? []).map(s => ({ field: columns[+s.field.slice(1)].name, dir: s.dir }))
          .reverse();
        renderSort(sort);
        const offset = (p.page - 1) * p.size;
        const page = await api("/api/query", { sql, filters, sort, offset, limit: p.size });
        status.textContent = status.textContent.replace(/^\d+ rows/, `${page.total} rows`);
        const old = JSON.parse(sessionStorage.getItem("nav") ?? "null");
        const sameQuery = old && old.sql === sql && sameList(old.filters, filters);
        const same = sameQuery && sameList(old.sort, sort);
        sessionStorage.setItem("nav", JSON.stringify({
          sql, filters, sort, total: page.total, lastPos: same ? old.lastPos : null,
          lastRun: sameQuery ? old.lastRun : null, scrollLeft: keepScrollLeft }));
        return {
          last_page: Math.max(1, Math.ceil(page.total / p.size)), last_row: page.total,
          data: page.rows.map((row, i) => {
            const d = { __pos: offset + i };
            row.forEach((v, j) => { d["c" + j] = v; });
            return d;
          }),
        };
      },
    });
    table.on("dataProcessed", () => requestAnimationFrame(() => {
      if (holder()) holder().scrollLeft = keepScrollLeft;
      if (scrollToLast) scrollToLastViewed(keepScrollLeft);
      scrollToLast = false;
      firstLoad = false;
    }));
    // show() moves to another page: keep the horizontal scroll of the shown table
    table.keepScrollLeft = v => { keepScrollLeft = v; };
    table.on("rowClick", (e, row) => {
      const d = row.getData();
      const t = target(d);
      // A row of tags without runs (the glossary): all runs with the tag, in a new tab.
      const tag = !t && names.includes("tag") ? d["c" + names.indexOf("tag")] : null;
      if (tag) {
        window.open("/" + runsHash("SELECT * FROM runs_marked", [`tags = ${tag}`]), "_blank");
        return;
      }
      // A row of a rule without a run (the per-rule table): the rule's runs, in a new tab.
      const ruleSql = !t ? ruleRunsSql(names, n => d["c" + names.indexOf(n)]) : null;
      if (ruleSql) {
        window.open("/" + runsHash(ruleSql), "_blank");
        return;
      }
      const nav = JSON.parse(sessionStorage.getItem("nav") ?? "{}");
      sessionStorage.setItem("nav", JSON.stringify({
        ...nav, lastPos: d.__pos, lastRun: rowId(d), scrollLeft: holder()?.scrollLeft ?? 0 }));
      if (t) location.hash = t.hash;
      else toast(`Nothing to open: the row needs the columns ${OPEN_COLUMNS}`, true);
    });
    table.on("dataLoadError", e => toast(e.message ?? String(e), true));
    return true;
  }

  // ---- presets
  async function loadPresets() {
    try { presetList = await api("/api/presets"); }
    catch (e) { toast("Presets: " + e.message, true); presetList = []; }
    const option = p => el("option", { value: p.name, title: p.sql }, p.title);
    const own = presetList.filter(p => !p.builtin);
    presetSelect.replaceChildren(el("option", { value: "" }, "Presets…"),
      el("optgroup", { label: "Built-in" }, presetList.filter(p => p.builtin).map(option)),
      own.length ? el("optgroup", { label: "Yours" }, own.map(option)) : null);
  }
  function applyPreset(name) {
    const p = presetList.find(x => x.name === name);
    if (!p) return;
    try { box.value = substituteScans(p.sql, scanSet()).trim(); }
    catch (e) { return toast(e.message, true); }
    filters = [...p.filters];
    renderChips();
    run({ sort: p.sort, hidden: p.hidden ?? undefined });
  }

  // Left-aligned with its button, kept inside the window.
  function placePopup(anchor) {
    const r = anchor.getBoundingClientRect();
    popup.style.top = r.bottom + 4 + "px";
    popup.style.visibility = "hidden";
    document.body.append(popup);
    const width = popup.offsetWidth;
    popup.style.left = Math.max(8, Math.min(r.left, window.innerWidth - width - 8)) + "px";
    popup.style.visibility = "";
  }

  function closePopup() {
    const kind = popup?.dataset.kind ?? null;
    if (popup) { popup.remove(); popup = null; }
    return kind;
  }

  function toggleSavePopup(anchor) {
    if (closePopup() === "save") return;
    if (!table) return toast("Run a query first", true);
    const sql = box.value.trim().replace(/;\s*$/, "");
    // the scan set's literal: one scan's name becomes $scan, a list of scans $scans
    const scans = scanSet();
    const scanLiteral = scans.length === 1 ? sqlString(scans[0]) : scans.length ? sqlList(scans) : null;
    const placeholder = scans.length === 1 ? "$scan" : "$scans";
    const name = el("input", { type: "text", placeholder: "name: a-z 0-9 _ -", pattern: "[a-z0-9][a-z0-9_-]*" });
    const title = el("input", { type: "text", placeholder: "title (shown in the list)" });
    const useScan = el("input", { type: "checkbox", checked: true });
    const withColumns = el("input", { type: "checkbox", checked: true });
    const hasScan = scanLiteral && sql.includes(scanLiteral);
    const save = async (overwrite = false) => {
      const names = columns.map(c => c.name);
      const hidden = hiddenColumns();
      const body = {
        name: name.value.trim(), title: title.value.trim(), overwrite,
        sql: hasScan && useScan.checked ? sql.replaceAll(scanLiteral, placeholder) : sql,
        filters, sort: table.getSorters().map(s => ({ field: names[+s.field.slice(1)], dir: s.dir })).reverse(),
        hidden: withColumns.checked ? names.filter(n => hidden.has(n)) : null,
      };
      const res = await fetch("/api/presets", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify(body) });
      const out = await res.json();
      if (res.status === 409) return confirm(`Preset '${body.name}' exists. Replace it?`) ? save(true) : undefined;
      if (!res.ok) return toast(out.error ?? res.statusText, true);
      toast(`Preset saved: ${out.path}`);
      popup.remove(); popup = null;
      await loadPresets();
    };
    popup = el("div", { class: "save-popup", "data-kind": "save" },
      el("label", {}, "Name ", name), el("label", {}, "Title ", title),
      hasScan ? el("label", { title: "The preset then works for any scans: those chosen last" },
                   useScan, ` ${scanLiteral} → ${placeholder}`) : null,
      el("label", { title: "Without: the global choice of shown columns applies" },
         withColumns, " with the shown columns"),
      el("div", { class: "dim" }, `${filters.length} filter(s), ${table.getSorters().length} sort key(s)`),
      el("div", {}, el("button", { onclick: () => save() }, "Save"), " ",
         el("button", { onclick: () => { popup.remove(); popup = null; } }, "Cancel")));
    for (const input of [name, title])
      input.addEventListener("keydown", e => { if (e.key === "Enter") save(); if (e.key === "Escape") { popup.remove(); popup = null; } });
    placePopup(anchor);
    name.focus();
  }

  function toggleColumnsPopup(anchor) {
    if (closePopup() === "columns") return;
    if (!table) return;
    const hidden = hiddenColumns();
    popup = el("div", { class: "columns-popup", "data-kind": "columns" },
      el("div", { style: "column-span: all; margin-bottom: 6px" },
         el("button", { onclick: () => setAll(true) }, "Show all"), " ",
         el("button", { onclick: () => setAll(false) }, "Hide all"), " ",
         el("button", { onclick: () => { localStorage.removeItem("hiddenColumns"); run(); popup.remove(); popup = null; } }, "Defaults")),
      columns.map((c, i) => {
        const box = el("input", { type: "checkbox", checked: !hidden.has(c.name) });
        box.addEventListener("change", () => setColumn(c.name, i, box.checked));
        return el("label", { title: c.type }, box, " ", c.name);
      }));
    placePopup(anchor);
  }

  function setColumn(name, i, visible) {
    const hidden = hiddenColumns();
    visible ? hidden.delete(name) : hidden.add(name);
    localStorage.setItem("hiddenColumns", JSON.stringify([...hidden]));
    const col = table.getColumn("c" + i);
    visible ? col.show() : col.hide();
  }

  function setAll(visible) {
    columns.forEach((c, i) => setColumn(c.name, i, visible));
    for (const b of popup.querySelectorAll("input[type=checkbox]")) b.checked = visible;
  }

  const columnsButton = el("button", { title: "Choose shown columns" + keyHint({ key: "c" }) }, "Columns");
  columnsButton.onclick = () => toggleColumnsPopup(columnsButton);
  presetSelect.onchange = () => {
    const name = presetSelect.value;
    presetSelect.value = "";
    if (name) applyPreset(name);
  };
  const saveButton = el("button", { title: "Save the query, filters, sort and shown columns as a preset" },
                        "Save as preset…");
  saveButton.onclick = () => toggleSavePopup(saveButton);
  box.addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
  });

  root.append(
    el("div", { class: "query-bar" }, box,
       el("div", { class: "buttons" },
          el("button", { onclick: () => run(), title: "Run the query (Ctrl+Enter)" }, "Query"))),
    el("div", { class: "toolbar" }, columnsButton, presetSelect, saveButton),
    filterBar, status, tableDiv,
    el("p", { class: "dim" }, "Views: runs, runs_marked, scans, aspects, marks, marks_log, marks_wide, tags_long, " +
       "tag_vocabulary, glossary, comments, comments_log, unscanned_trajectories; " +
       "macros: tail_mean, head_mean, series_trend, series_min/max/mean/std/first/last, von_neumann, " +
       "is_frozen, is_noise (`ca_gold_pan catalog` prints their SQL). Click a header to sort the whole result."));

  const pageKeys = () => setPageKeys([{ title: "Runs table", keys: [
    { key: "/", label: "edit the SQL query", fn: () => box.focus() },
    runKey,
    { key: "f", label: "add a filter", fn: () => filterInput.focus() },
    { key: "c", label: "choose columns", fn: () => toggleColumnsPopup(columnsButton) },
  ] }]);

  // The last viewed run's row: highlighted, and scrolled into view if it is not.
  function scrollToLastViewed(scrollLeft) {
    for (const r of table.getRows()) r.reformat();
    const row = table.getRows().find(r => rowId(r.getData()) === lastViewed);
    const h = holder();
    if (!row || !h) return;
    const top = row.getElement().offsetTop, bottom = top + row.getElement().offsetHeight;
    if (top >= h.scrollTop && bottom <= h.scrollTop + h.clientHeight) return;
    table.scrollToRow(row, "center", false).then(() => { h.scrollLeft = scrollLeft; }).catch(() => {});
  }

  // Back from the run view: the table as it was, moved to the page of the last viewed run
  // (j / k may have left the page) and reloaded if marks were saved meanwhile.
  function show() {
    root.hidden = false;
    pageKeys();
    if (!table) return;
    // no table.redraw(): rows kept their layout while hidden
    const h = holder();
    if (h) { h.scrollTop = saved.top; h.scrollLeft = saved.left; }
    const nav = JSON.parse(sessionStorage.getItem("nav") ?? "null");
    if (!nav || nav.sql !== current.sql || !sameList(nav.filters, current.filters)) return;
    const changed = nav.marksChanged;
    if (changed) sessionStorage.setItem("nav", JSON.stringify({ ...nav, marksChanged: false }));
    lastViewed = nav.lastRun ?? null;
    const page = nav.lastPos != null ? Math.floor(nav.lastPos / table.getPageSize()) + 1 : table.getPage();
    if (changed || page !== table.getPage()) {
      scrollToLast = lastViewed !== null;
      table.keepScrollLeft(saved.left);
      table.setPage(page);
    } else if (lastViewed !== null) scrollToLastViewed(saved.left);
  }

  function hide() {
    const h = holder();
    if (h) saved = { top: h.scrollTop, left: h.scrollLeft };
    closePopup();
    root.hidden = true;
  }

  // Whether a #/runs address shows this page's query (no query given: whatever is shown).
  function shows(params) {
    return !params.has("sql") ||
      (params.get("sql").trim().replace(/;\s*$/, "") === current.sql && sameList(params.getAll("f"), current.filters));
  }

  pageKeys();
  renderChips();
  await Promise.all([run(), loadPresets()]);
  return { show, hide, shows, destroy: () => { if (table) table.destroy(); if (popup) popup.remove(); root.remove(); } };
}
