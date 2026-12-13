// The runs page: a SQL query shown as a table with server-side pages and sorting.
// Sorting by a column orders the whole result on the server (ORDER BY), then one page is
// fetched; the order of the result is the order of j / k in the run view.

import { api, el, formatValue, keyHint, setPageKeys, sqlString, toast } from "/static/util.js";
import { TabulatorFull as Tabulator } from "/static/vendor/tabulator/tabulator_esm.min.mjs";

const DEFAULT_HIDDEN = ["rule_canonical", "rule_flipped", "rule_family", "rule_index",
  "init_recipe", "steps", "time_bins", "code_version", "init_hash", "trajectory",
  "mark_authors", "mark_time"];

function presets(scan) {
  const s = sqlString(scan);
  return [
    ["All runs of the scan", `SELECT * FROM runs_marked WHERE scan = ${s}`],
    ["Unmarked runs, random order (stable)",
     `SELECT * FROM runs_marked WHERE scan = ${s} AND mark_count IS NULL\nORDER BY hash(run_index, 'review')`],
    ["Highest overall", `SELECT * FROM runs_marked WHERE scan = ${s} AND overall IS NOT NULL\nORDER BY overall DESC`],
    ["Not frozen, not noise",
     `SELECT * FROM runs_marked WHERE scan = ${s}\n  AND NOT is_frozen(activity) AND NOT is_noise(state_entropy, spatial_corr_d1)`],
    ["Most active", `SELECT * FROM runs_marked WHERE scan = ${s}\nORDER BY activity_mean DESC`],
    ["One row per rule (summary)",
     `SELECT rule, any_value(rule_origin) AS origin, count(*) AS runs,\n       max(activity_mean) AS max_activity, max(overall) AS max_overall\nFROM runs_marked WHERE scan = ${s} GROUP BY rule`],
    ["Scans", "SELECT * FROM scans"],
    ["Marks (current)", "SELECT * FROM marks ORDER BY time DESC"],
  ];
}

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

function columnDef(name, type, i, hidden) {
  const isList = type.endsWith("[]");
  const numeric = /INT|DOUBLE|FLOAT|DECIMAL|HUGEINT/.test(type) && !isList;
  return {
    title: name, field: "c" + i, visible: !hidden.has(name), headerTooltip: `${name}: ${type}`,
    hozAlign: numeric ? "right" : "left", frozen: name === "scan" || name === "run_index",
    headerSortTristate: true, maxWidth: 420,
    formatter: cell => {
      const v = cell.getValue();
      if (isList && Array.isArray(v) && v.length > 1 && v.every(x => x === null || typeof x === "number"))
        return sparkline(v);
      return formatValue(v);
    },
    tooltip: (e, cell) => {
      const v = cell.getValue();
      return Array.isArray(v) || (typeof v === "string" && v.length > 40) ? formatValue(v) : false;
    },
  };
}

export async function renderRuns(root, params) {
  const lastScan = localStorage.getItem("lastScan") ?? "";
  const initial = params.get("sql") ?? localStorage.getItem("lastSql") ??
    (lastScan ? presets(lastScan)[0][1] : "SELECT * FROM runs_marked");
  const box = el("textarea", { spellcheck: "false", title: "SQL over the catalog's views (Ctrl+Enter runs)" }, initial);
  const status = el("div", { class: "status-line dim" });
  const tableDiv = el("div", { id: "runs-table" });
  const presetSelect = el("select", {},
    el("option", { value: "" }, "Presets…"),
    presets(lastScan || "SCAN").map(([label, sql]) => el("option", { value: sql }, label)));
  let table = null, columns = [], popup = null;
  const runKey = { key: "Enter", display: "Ctrl+Enter", label: "run the query (in the SQL box)",
                   docOnly: true };

  async function run() {
    const sql = box.value.trim().replace(/;\s*$/, "");
    if (!sql) return;
    localStorage.setItem("lastSql", sql);
    history.replaceState(null, "", "#/runs?sql=" + encodeURIComponent(sql));
    status.textContent = "running…";
    status.className = "status-line dim";
    let probe;
    try {
      probe = await api("/api/query", { sql, limit: 1 });
    } catch (e) {
      status.textContent = e.message;
      status.className = "status-line bad";
      return;
    }
    if (table) { table.destroy(); table = null; }
    columns = probe.columns;
    const hidden = hiddenColumns();
    const names = columns.map(c => c.name);
    const canOpen = (names.includes("scan") && names.includes("run_index")) || names.includes("trajectory");
    status.textContent = `${probe.total} rows` + (canOpen ? " · click a row to open the run"
      : " · to open runs, the result needs the columns scan and run_index (or trajectory)");
    status.className = "status-line dim";
    const pageSize = +(localStorage.getItem("pageSize") ?? 50);
    // Coming back from the run view to the same query: its sort, the page of the last viewed
    // run, that run highlighted and the horizontal scroll position.
    const back = JSON.parse(sessionStorage.getItem("nav") ?? "null");
    const restore = back && back.sql === sql ? back : null;
    const initialSort = (restore?.sort ?? []).filter(s => names.includes(s.field))
      .map(s => ({ column: "c" + names.indexOf(s.field), dir: s.dir }));
    const initialPage = restore?.lastPos != null ? Math.floor(restore.lastPos / pageSize) + 1 : 1;
    const rowId = d => names.includes("scan") && names.includes("run_index")
      ? `${d["c" + names.indexOf("scan")]}:${d["c" + names.indexOf("run_index")]}`
      : names.includes("trajectory") ? d["c" + names.indexOf("trajectory")] : null;
    const lastViewed = restore?.lastRun ?? null;
    let keepScrollLeft = restore?.scrollLeft ?? 0, firstLoad = true;
    const holder = () => tableDiv.querySelector(".tabulator-tableholder");
    table = new Tabulator(tableDiv, {
      initialSort,
      paginationInitialPage: initialPage,
      rowFormatter: row => {
        row.getElement().classList.toggle("last-viewed",
                                          lastViewed !== null && rowId(row.getData()) === lastViewed);
      },
      columns: columns.map((c, i) => columnDef(c.name, c.type, i, hidden)),
      layout: "fitData",
      height: "calc(100vh - 230px)",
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
        const sort = (p.sort ?? []).map(s => ({ field: columns[+s.field.slice(1)].name, dir: s.dir }));
        const offset = (p.page - 1) * p.size;
        const page = await api("/api/query", { sql, sort, offset, limit: p.size });
        status.textContent = status.textContent.replace(/^\d+ rows/, `${page.total} rows`);
        const old = JSON.parse(sessionStorage.getItem("nav") ?? "null");
        const same = old && old.sql === sql && JSON.stringify(old.sort) === JSON.stringify(sort);
        sessionStorage.setItem("nav", JSON.stringify({
          sql, sort, total: page.total, lastPos: same ? old.lastPos : null,
          lastRun: old && old.sql === sql ? old.lastRun : null, scrollLeft: keepScrollLeft }));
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
      if (firstLoad && lastViewed !== null) {
        const row = table.getRows().find(r => rowId(r.getData()) === lastViewed);
        if (row) table.scrollToRow(row, "center", false).then(() => {
          if (holder()) holder().scrollLeft = keepScrollLeft;
        }).catch(() => {});
      }
      firstLoad = false;
    }));
    table.on("rowClick", (e, row) => {
      const d = row.getData();
      const nav = JSON.parse(sessionStorage.getItem("nav") ?? "{}");
      sessionStorage.setItem("nav", JSON.stringify({
        ...nav, lastPos: d.__pos, lastRun: rowId(d), scrollLeft: holder()?.scrollLeft ?? 0 }));
      const value = name => d["c" + names.indexOf(name)];
      if (names.includes("scan") && names.includes("run_index") && value("scan") !== null)
        location.hash = `#/run/${encodeURIComponent(value("scan"))}/${value("run_index")}?pos=${d.__pos}`;
      else if (names.includes("trajectory"))
        location.hash = `#/view?key=${encodeURIComponent(value("trajectory"))}&pos=${d.__pos}`;
      else toast("This result has no scan / run_index (or trajectory) columns: nothing to open", true);
    });
    table.on("dataLoadError", e => toast(e.message ?? String(e), true));
  }

  function toggleColumnsPopup(anchor) {
    if (popup) { popup.remove(); popup = null; return; }
    if (!table) return;
    const hidden = hiddenColumns();
    popup = el("div", { class: "columns-popup" },
      el("div", { style: "column-span: all; margin-bottom: 6px" },
         el("button", { onclick: () => setAll(true) }, "Show all"), " ",
         el("button", { onclick: () => setAll(false) }, "Hide all"), " ",
         el("button", { onclick: () => { localStorage.removeItem("hiddenColumns"); run(); popup.remove(); popup = null; } }, "Defaults")),
      columns.map((c, i) => {
        const box = el("input", { type: "checkbox", checked: !hidden.has(c.name) });
        box.addEventListener("change", () => setColumn(c.name, i, box.checked));
        return el("label", { title: c.type }, box, " ", c.name);
      }));
    // Right-aligned with the button (it sits at the right edge), kept inside the window.
    const r = anchor.getBoundingClientRect();
    popup.style.top = r.bottom + 4 + "px";
    popup.style.visibility = "hidden";
    document.body.append(popup);
    const width = popup.offsetWidth;
    popup.style.left = Math.max(8, Math.min(r.right - width, window.innerWidth - width - 8)) + "px";
    popup.style.visibility = "";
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
    if (presetSelect.value) { box.value = presetSelect.value; presetSelect.value = ""; run(); }
  };
  box.addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
  });

  root.append(
    el("div", { class: "query-bar" }, box,
       el("div", { class: "buttons" },
          el("button", { onclick: run, title: "Run the query (Ctrl+Enter)" }, "Run"),
          presetSelect, columnsButton)),
    status, tableDiv,
    el("p", { class: "dim" }, "Views: runs, runs_marked, scans, aspects, marks, marks_log, marks_wide; " +
       "macros: tail_mean, head_mean, series_trend, is_frozen, is_noise (`ca_gold_pan catalog` " +
       "prints their SQL). Click a header to sort the whole result."));

  setPageKeys([{ title: "Runs table", keys: [
    { key: "/", label: "edit the SQL query", fn: () => box.focus() },
    runKey,
    { key: "c", label: "choose columns", fn: () => toggleColumnsPopup(columnsButton) },
  ] }]);
  await run();
  return () => { if (table) table.destroy(); if (popup) popup.remove(); };
}
