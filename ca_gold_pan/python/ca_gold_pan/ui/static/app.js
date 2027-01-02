// The explorer: a hash router over the pages (scans, runs, run view, playground, editor).
//   #/scans
//   #/runs?sql=...                     a query (the table)
//   #/run/<scan>/<index>[?pos=N]       a scan's run (pos: its place in the last query result)
//   #/view?key=<trajectory>[&pos=N][&step=S]  any trajectory (another size, or typed by
//                                      hand), optionally at step S
//   #/play[?rule=R&recipe=X[&size=S][&seed=N]]  the playground: a trajectory from a rule
//                                      code; with rule and recipe given, shown at once
//   #/edit                             the initial-state editor

import { api, el, installKeys, scanSet, scanSetQuery, setPageKeys, setScanSet, toast } from "/static/util.js";
import { renderRuns } from "/static/table.js";
import { renderRun } from "/static/run.js";
import { renderEditor } from "/static/editor.js";
import { TabulatorFull as Tabulator } from "/static/vendor/tabulator/tabulator_esm.min.mjs";

const main = document.getElementById("main");
// The runs page lives in its own holder and survives visits to runs (it is hidden then);
// every other page is rendered into `page` and destroyed when left.
const page = el("div");
main.append(page);
let cleanup = null;
let runsPage = null;     // {show, hide, shows, destroy} of renderRuns

function parseHash() {
  const hash = location.hash.replace(/^#\/?/, "") || "scans";
  const [path, query] = hash.split("?");
  return { parts: path.split("/").map(decodeURIComponent),
           params: new URLSearchParams(query ?? "") };
}

let routing = Promise.resolve();
function route() { routing = routing.then(routeNow, routeNow); }

async function routeNow() {
  // A run view saves unsaved marks when left; wait, so that the table shows them.
  if (cleanup) { try { await cleanup(); } catch (e) { console.error(e); } cleanup = null; }
  setPageKeys([]);
  page.replaceChildren();
  const { parts, params } = parseHash();
  for (const a of document.querySelectorAll("header nav a"))
    a.classList.toggle("active", a.dataset.nav === parts[0] ||
                       (a.dataset.nav === "runs" && ["run", "view"].includes(parts[0])));
  try {
    if (parts[0] === "runs") {
      if (runsPage && runsPage.shows(params)) return runsPage.show();
      if (runsPage) { runsPage.destroy(); runsPage = null; }
      const holder = el("div");
      main.prepend(holder);
      runsPage = await renderRuns(holder, params);
      return;
    }
    runsPage?.hide();
    if (parts[0] === "scans") cleanup = await renderScans(page);
    else if (parts[0] === "run" && parts.length === 3)
      cleanup = await renderRun(page, { scan: parts[1], index: +parts[2], pos: params.get("pos"),
                                        step: params.get("step") });
    else if (parts[0] === "view")
      cleanup = await renderRun(page, { key: params.get("key"), pos: params.get("pos"),
                                        step: params.get("step") });
    else if (parts[0] === "play") cleanup = renderPlayground(page, params);
    else if (parts[0] === "edit") cleanup = await renderEditor(page);
    else page.append(el("p", {}, "Unknown page. ", el("a", { href: "#/scans" }, "Scans")));
  } catch (e) {
    page.append(el("p", { class: "bad" }, e.message));
  }
}

// ---- scans

async function renderScans(root) {
  root.append(el("h1", {}, "Scans"),
              el("p", { class: "dim" }, "Click a scan to query its runs, or tick scans and query them " +
                 "together: the scans then also stand for $scans in presets."));
  const holder = el("div");
  const scans = await api("/api/scans");
  if (!scans.length) {
    root.append(el("p", {}, "No scans yet: ", el("code", {}, "ca_gold_pan scan start DESC.yaml")));
    return null;
  }
  const names = new Set(scans.map(s => s.name));
  const ticked = new Set(scanSet().filter(n => names.has(n)));
  let sets = [];
  const queryButton = el("button", { onclick: () => openScans([...ticked]) });
  const setSelect = el("select", { title: "Named scan sets ($CA_GOLD_PAN_DATA/scan_sets.yaml): " +
                                          "choosing one ticks its scans" });
  const deleteButton = el("button", { title: "Delete the chosen named set" }, "Delete set");
  const toolbar = el("div", { class: "controls" }, queryButton,
    el("button", { onclick: () => setTicks([]), title: "Untick all" }, "Clear"),
    el("span", { class: "sep" }), setSelect,
    el("button", { onclick: saveSet, title: "Name the ticked scans as a set" }, "Save set…"),
    deleteButton);
  root.append(toolbar, holder);

  function openScans(list) {
    if (!list.length) return toast("Tick scans first", true);
    setScanSet(list);
    location.hash = "#/runs?sql=" + encodeURIComponent(scanSetQuery(list));
  }
  const table = new Tabulator(holder, {
    data: scans.map(s => ({ ...s, units_text: `${s.units_done} / ${s.units}`,
                            created: s.created?.slice(0, 19).replace("T", " ") })),
    layout: "fitDataStretch",
    index: "name",
    columns: [
      { title: "", field: "_tick", headerSort: false, hozAlign: "center", width: 36,
        formatter: cell => el("input", { type: "checkbox", checked: ticked.has(cell.getRow().getData().name),
                                         tabindex: -1 }),
        cellClick: (e, cell) => { e.stopPropagation(); toggle(cell.getRow().getData().name); } },
      { title: "name", field: "name" },
      { title: "status", field: "status" },
      { title: "runs", field: "runs", hozAlign: "right" },
      { title: "units", field: "units_text", hozAlign: "right" },
      { title: "flip_sym", field: "flip_sym" },
      { title: "steps", field: "steps", hozAlign: "right" },
      { title: "bins", field: "time_bins", hozAlign: "right" },
      { title: "created", field: "created" },
      { title: "description", field: "description", formatter: "textarea" },
    ],
  });
  table.on("rowClick", (e, row) => {
    if (e.target.closest?.(".tabulator-cell")?.getAttribute("tabulator-field") === "_tick") return;
    openScans([row.getData().name]);
  });
  function refreshTicks() {
    for (const row of table.getRows()) row.getCell("_tick").getElement()
      .querySelector("input").checked = ticked.has(row.getData().name);
    queryButton.textContent = `Query ticked (${ticked.size})`;
    queryButton.disabled = !ticked.size;
  }
  function toggle(name) { ticked.has(name) ? ticked.delete(name) : ticked.add(name); refreshTicks(); }
  function setTicks(list) { ticked.clear(); for (const n of list) ticked.add(n); refreshTicks(); }
  table.on("tableBuilt", refreshTicks);
  queryButton.textContent = `Query ticked (${ticked.size})`;

  function showSets(list, choose = "") {
    sets = list;
    setSelect.replaceChildren(el("option", { value: "" }, sets.length ? "Scan sets…" : "No scan sets"),
      ...sets.map(s => el("option", { value: s.name, title: s.scans.join(", ") },
                          `${s.name} (${s.scans.length})`)));
    setSelect.value = choose;
    deleteButton.disabled = !choose;
  }
  setSelect.addEventListener("change", () => {
    const set = sets.find(s => s.name === setSelect.value);
    deleteButton.disabled = !set;
    if (!set) return;
    setTicks(set.scans.filter(n => names.has(n)));
    if (set.missing.length) toast(`Set '${set.name}': no scan ${set.missing.join(", ")} (skipped)`, true);
  });
  async function postSet(body) {
    const res = await fetch("/api/scan_sets", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify(body) });
    const out = await res.json();
    if (!res.ok) throw new Error(out.error ?? res.statusText);
    return out;
  }
  async function saveSet() {
    if (!ticked.size) return toast("Tick scans first", true);
    const name = prompt(`Name the ${ticked.size} ticked scan(s) (a-z, 0-9, _ and -):`, setSelect.value)?.trim();
    if (!name) return;
    if (sets.some(s => s.name === name) && !confirm(`Scan set '${name}' exists. Replace it?`)) return;
    try { showSets(await postSet({ name, scans: [...ticked] }), name); toast(`Scan set '${name}' saved`); }
    catch (e) { toast(e.message, true); }
  }
  deleteButton.addEventListener("click", async () => {
    const name = setSelect.value;
    if (!name || !confirm(`Delete the scan set '${name}'? (the scans stay)`)) return;
    try { showSets(await postSet({ name })); toast(`Scan set '${name}' deleted`); }
    catch (e) { toast(e.message, true); }
  });
  try { showSets(await api("/api/scan_sets")); } catch (e) { toast("Scan sets: " + e.message, true); }
  return () => table.destroy();
}

// ---- playground

// An island code (as ca_gold_pan.init_islands.ISLAND_CODE_RE).
const ISLAND_CODE = /^B[0-9]+:[1-9][0-9]*x[1-9][0-9]*:[0-9]+(\/[0-9]+)*$/;

function renderPlayground(root, params) {
  // Fields from the link (e.g. a ship of a run: rule, island code, the run's size), else as last time.
  const given = name => params?.get(name) ?? null;
  const rule = el("input", { type: "text", value: given("rule") ?? localStorage.getItem("playRule") ?? "2n:00-100000",
                             class: "mono", placeholder: "rule code, e.g. 2n:00-100000" });
  const recipe = el("input", { type: "text", value: given("recipe") ?? localStorage.getItem("playRecipe") ?? "fill-uniform",
                               list: "recipes", placeholder: "recipe name or id, or an island code",
                               title: "A stored recipe (name or id), or an island code such as " +
                                      "B1:3x2:021/211: the recipe of that island, centred on its background" });
  const size = el("input", { type: "text", value: given("size") ?? localStorage.getItem("playSize") ?? "256" });
  const seed = el("input", { type: "number", value: given("seed") ?? localStorage.getItem("playSeed") ?? "1", min: 0 });
  const recipes = el("datalist", { id: "recipes" });
  api("/api/recipes").then(list => {
    for (const r of list) if (r.name) recipes.append(el("option", { value: r.name }));
  }).catch(() => {});
  // replace: the view takes the link's place in the history (Back does not show it again).
  const go = async (replace = false) => {
    localStorage.setItem("playRule", rule.value.trim());
    localStorage.setItem("playRecipe", recipe.value.trim());
    localStorage.setItem("playSize", size.value.trim());
    localStorage.setItem("playSeed", seed.value);
    const [w, h] = size.value.trim().split("x");
    let init = recipe.value.trim();
    if (ISLAND_CODE.test(init)) {       // an island code: its recipe (scratch store if new)
      try {
        init = (await api("/api/recipes/island", { code: init })).id;
      } catch (e) { toast("Island: " + e.message, true); return; }
    }
    const key = `${rule.value.trim()}|${init}|${w}x${h ?? w}|${seed.value}`;
    const target = "#/view?key=" + encodeURIComponent(key);
    if (replace) location.replace(target); else location.hash = target;
  };
  root.append(
    el("h1", {}, "Playground"),
    el("p", { class: "dim" }, "Watch any rule from any stored recipe (not only scan runs), " +
       "or from one island: type its code (e.g. B1:3x2:021/211, as in the island column) as the recipe. " +
       "Marks given here belong to this trajectory."),
    el("div", { class: "form" },
       el("label", {}, "Rule code"), rule,
       el("label", {}, "Recipe"), recipe,
       el("label", {}, "Size (N or WxH)"), size,
       el("label", {}, "Seed"), seed,
       el("span"), el("div", {}, el("button", { onclick: () => go() }, "Show"))),
    recipes);
  for (const input of [rule, recipe, size, seed])
    input.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  if (given("rule") && given("recipe")) go(true);
  return null;
}

// ---- start

installKeys();
document.getElementById("help-button").onclick = () => document.getElementById("help").hidden = false;
document.getElementById("help-close").onclick = () => document.getElementById("help").hidden = true;
api("/api/session").then(s => {
  document.getElementById("session").textContent = `${s.author} · ${s.data_dir}`;
}).catch(e => toast(e.message, true));
window.addEventListener("hashchange", route);
route();
