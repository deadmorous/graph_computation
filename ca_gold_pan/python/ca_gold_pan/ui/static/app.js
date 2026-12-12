// The explorer: a hash router over the pages (scans, runs, run view, playground).
//   #/scans
//   #/runs?sql=...                     a query (the table)
//   #/run/<scan>/<index>[?pos=N]       a scan's run (pos: its place in the last query result)
//   #/view?key=<trajectory>[&pos=N]    any trajectory (another size, or typed by hand)
//   #/play                             the playground: a trajectory from a rule code

import { api, el, installKeys, setPageKeys, toast } from "/static/util.js";
import { renderRuns } from "/static/table.js";
import { renderRun } from "/static/run.js";
import { TabulatorFull as Tabulator } from "/static/vendor/tabulator/tabulator_esm.min.mjs";

const main = document.getElementById("main");
let cleanup = null;

function parseHash() {
  const hash = location.hash.replace(/^#\/?/, "") || "scans";
  const [path, query] = hash.split("?");
  return { parts: path.split("/").map(decodeURIComponent),
           params: new URLSearchParams(query ?? "") };
}

async function route() {
  if (cleanup) { try { cleanup(); } catch (e) { console.error(e); } cleanup = null; }
  setPageKeys([]);
  main.replaceChildren();
  const { parts, params } = parseHash();
  for (const a of document.querySelectorAll("header nav a"))
    a.classList.toggle("active", a.dataset.nav === parts[0] ||
                       (a.dataset.nav === "runs" && ["run", "view"].includes(parts[0])));
  try {
    if (parts[0] === "scans") cleanup = await renderScans(main);
    else if (parts[0] === "runs") cleanup = await renderRuns(main, params);
    else if (parts[0] === "run" && parts.length === 3)
      cleanup = await renderRun(main, { scan: parts[1], index: +parts[2], pos: params.get("pos") });
    else if (parts[0] === "view")
      cleanup = await renderRun(main, { key: params.get("key"), pos: params.get("pos") });
    else if (parts[0] === "play") cleanup = renderPlayground(main);
    else main.append(el("p", {}, "Unknown page. ", el("a", { href: "#/scans" }, "Scans")));
  } catch (e) {
    main.append(el("p", { class: "bad" }, e.message));
  }
}

// ---- scans

async function renderScans(root) {
  root.append(el("h1", {}, "Scans"),
              el("p", { class: "dim" }, "Click a scan to query its runs."));
  const holder = el("div");
  root.append(holder);
  const scans = await api("/api/scans");
  if (!scans.length) {
    holder.append(el("p", {}, "No scans yet: ", el("code", {}, "ca_gold_pan scan start DESC.yaml")));
    return null;
  }
  const table = new Tabulator(holder, {
    data: scans.map(s => ({ ...s, units_text: `${s.units_done} / ${s.units}`,
                            created: s.created?.slice(0, 19).replace("T", " ") })),
    layout: "fitDataStretch",
    columns: [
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
    const sql = `SELECT * FROM runs_marked WHERE scan = '${row.getData().name.replaceAll("'", "''")}'`;
    localStorage.setItem("lastScan", row.getData().name);
    location.hash = "#/runs?sql=" + encodeURIComponent(sql);
  });
  return () => table.destroy();
}

// ---- playground

function renderPlayground(root) {
  const rule = el("input", { type: "text", value: localStorage.getItem("playRule") ?? "2n:00-100000",
                             class: "mono", placeholder: "rule code, e.g. 2n:00-100000" });
  const recipe = el("input", { type: "text", value: localStorage.getItem("playRecipe") ?? "fill-uniform",
                               list: "recipes", placeholder: "recipe name or id" });
  const size = el("input", { type: "text", value: localStorage.getItem("playSize") ?? "256" });
  const seed = el("input", { type: "number", value: localStorage.getItem("playSeed") ?? "1", min: 0 });
  const recipes = el("datalist", { id: "recipes" });
  api("/api/recipes").then(list => {
    for (const r of list) if (r.name) recipes.append(el("option", { value: r.name }));
  }).catch(() => {});
  const go = () => {
    localStorage.setItem("playRule", rule.value.trim());
    localStorage.setItem("playRecipe", recipe.value.trim());
    localStorage.setItem("playSize", size.value.trim());
    localStorage.setItem("playSeed", seed.value);
    const [w, h] = size.value.trim().split("x");
    const key = `${rule.value.trim()}|${recipe.value.trim()}|${w}x${h ?? w}|${seed.value}`;
    location.hash = "#/view?key=" + encodeURIComponent(key);
  };
  root.append(
    el("h1", {}, "Playground"),
    el("p", { class: "dim" }, "Watch any rule from any stored recipe (not only scan runs). " +
       "Marks given here belong to this trajectory."),
    el("div", { class: "form" },
       el("label", {}, "Rule code"), rule,
       el("label", {}, "Recipe"), recipe,
       el("label", {}, "Size (N or WxH)"), size,
       el("label", {}, "Seed"), seed,
       el("span"), el("div", {}, el("button", { onclick: go }, "Show"))),
    recipes);
  for (const input of [rule, recipe, size, seed])
    input.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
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
