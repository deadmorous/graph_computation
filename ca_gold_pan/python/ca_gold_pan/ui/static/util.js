// Shared helpers: API calls, messages, the keyboard registry, small DOM helpers.

export async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, options);
  if (r.status === 403) throw new Error("Not authorized: open the URL printed by `ca_gold_pan ui` " +
                                        "(each server start has a new token)");
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : null;
  if (!r.ok) {
    const detail = data?.error ?? (data?.detail ? JSON.stringify(data.detail) : r.statusText);
    throw new Error(detail);
  }
  return data;
}

export async function apiBytes(path) {
  const r = await fetch(path);
  if (!r.ok) {
    let message = r.statusText;
    try { message = (await r.json()).error ?? message; } catch { /* not JSON */ }
    throw new Error(message);
  }
  return new Uint8Array(await r.arrayBuffer());
}

let toastTimer = null;
export function toast(message, bad = false) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = bad ? "bad" : "";
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, bad ? 6000 : 2500);
}

export function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}

export function formatValue(v) {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") {
    if (Number.isInteger(v)) return String(v);
    const a = Math.abs(v);
    return a !== 0 && (a < 1e-3 || a >= 1e6) ? v.toExponential(3) : String(+v.toPrecision(4));
  }
  if (Array.isArray(v)) return "[" + v.map(formatValue).join(", ") + "]";
  return String(v);
}

// An island code (as ca_gold_pan.init_islands.ISLAND_CODE_RE).
export const ISLAND_CODE = /^B[0-9]+:[1-9][0-9]*x[1-9][0-9]*:[0-9]+(\/[0-9]+)*$/;

// The playground link of an island (e.g. a ship) under a rule, at a size (WxH) if given.
export function playHash(rule, code, size = null) {
  return "#/play?" + new URLSearchParams({ rule, recipe: code, ...(size ? { size } : {}) });
}

export function sqlString(s) { return "'" + String(s).replaceAll("'", "''") + "'"; }

// ---- the current scan set (vibes/000010): the scans the runs page and presets work on
export function sqlList(names) { return "(" + names.map(sqlString).join(", ") + ")"; }
export function scanSet() {
  try {
    const v = JSON.parse(localStorage.getItem("scanSet") ?? "null");
    if (Array.isArray(v)) return v;
  } catch { /* fall through */ }
  const last = localStorage.getItem("lastScan");          // before scan sets: one scan
  return last ? [last] : [];
}
export function setScanSet(names) {
  localStorage.setItem("scanSet", JSON.stringify([...new Set(names)]));
  localStorage.removeItem("lastScan");
}
// The query of the runs of the scans.
export function scanSetQuery(names) {
  if (!names.length) return "SELECT * FROM runs_marked";
  return names.length === 1 ? `SELECT * FROM runs_marked WHERE scan = ${sqlString(names[0])}`
                            : `SELECT * FROM runs_marked WHERE scan IN ${sqlList(names)}`;
}
// $scans and $scan of a preset's SQL replaced by the scan set (as presets.substitute_scans).
export function substituteScans(sql, names) {
  if (/\$scans\b/.test(sql)) {
    if (!names.length) throw new Error("Choose scans first (on the Scans page): the preset uses $scans");
    sql = sql.replace(/\$scans\b/g, sqlList(names));
  }
  if (/\$scan\b/.test(sql)) {
    if (names.length !== 1)
      throw new Error(`The preset uses $scan: it needs exactly one scan, not ${names.length}`);
    sql = sql.replace(/\$scan\b/g, sqlString(names[0]));
  }
  return sql;
}

// ---- keyboard: pages register groups of keys; the help overlay lists them.
// A key: {key: "j" | " " | ..., or code: "Digit1" with shift: bool; label, fn, display;
// docOnly: listed in the help, handled elsewhere (e.g. Ctrl+Enter in the SQL box);
// hidden: handled, not listed (e.g. 1..9 when 0 stands for "0 … 9")}

const globalKeys = { title: "Everywhere", keys: [] };
let pageKeys = [];

export function setPageKeys(groups) { pageKeys = groups; renderHelp(); }

export function keyName(k) {
  if (k.display) return k.display;
  const base = { " ": "Space", "ArrowRight": "→", "ArrowLeft": "←" }[k.key] ?? k.key;
  return (k.shift ? "Shift+" : "") + base;
}

export function keyHint(k) { return ` (${keyName(k)})`; }

function renderHelp() {
  const box = document.getElementById("help-keys");
  box.replaceChildren();
  for (const g of [...pageKeys, globalKeys]) {
    if (!g.keys.length) continue;
    box.append(el("h3", {}, g.title));
    box.append(el("table", {}, g.keys.filter(k => !k.hidden).map(k =>
      el("tr", {}, el("td", {}, el("kbd", {}, keyName(k))), el("td", {}, k.label)))));
  }
}

export function toggleHelp(show) {
  const help = document.getElementById("help");
  help.hidden = show === undefined ? !help.hidden : !show;
}

function inTextField(target) {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement ||
    (target instanceof HTMLInputElement && !["range", "checkbox", "button"].includes(target.type));
}

export function installKeys() {
  globalKeys.keys = [
    { key: "?", label: "show / hide this help", fn: () => toggleHelp() },
    { key: "Escape", display: "Esc", label: "close the help; leave a text field", fn: () => toggleHelp(false) },
  ];
  renderHelp();
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.key === "Escape") {
      if (inTextField(e.target)) e.target.blur();
      toggleHelp(false);
      return;
    }
    if (inTextField(e.target)) return;
    for (const g of [...pageKeys, globalKeys]) {
      for (const k of g.keys) {
        if (k.docOnly) continue;
        const keyMatches = k.code ? e.code === k.code : e.key === k.key;
        if (keyMatches && (k.code ? !!k.shift === e.shiftKey : true)) {
          e.preventDefault();
          k.fn(e);
          return;
        }
      }
    }
  });
}
