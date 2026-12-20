"""The tag report: an analysis of metrics against tags (`tagstats`) as one HTML file.

Self-contained (inline CSS, SVG and a little JavaScript to sort tables); run lists link to the
run view of `ca_gold_pan ui`.
"""

from __future__ import annotations

import html
import json
import urllib.parse

import numpy as np

from ca_gold_pan.tagstats import Analysis, TagResult

STYLE = """
body { font: 14px/1.4 system-ui, sans-serif; margin: 1.5em 2em; color: #222; max-width: 1400px; }
h1 { font-size: 1.5em; } h2 { font-size: 1.25em; margin-top: 2em; border-bottom: 1px solid #ccc; }
h3 { font-size: 1.05em; margin: 1.4em 0 0.3em; }
table { border-collapse: collapse; margin: 0.5em 0; }
th, td { padding: 2px 8px; border-bottom: 1px solid #eee; text-align: left; vertical-align: top; }
th { background: #f4f4f4; position: sticky; top: 0; cursor: pointer; user-select: none; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.yes { color: #176b1a; font-weight: 600; } .no { color: #999; } .few { color: #b36b00; }
.muted { color: #777; } .small { font-size: 12px; }
.matrix td { padding: 1px 4px; font-size: 11px; text-align: center; border: 1px solid #fff; }
.matrix th { font-size: 11px; writing-mode: vertical-rl; transform: rotate(180deg); }
.matrix th.row { writing-mode: horizontal-tb; transform: none; text-align: left; }
details { margin: 0.3em 0; } summary { cursor: pointer; }
a { color: #1a55b0; text-decoration: none; } a:hover { text-decoration: underline; }
.note { background: #f8f8f0; border-left: 3px solid #cc9; padding: 0.5em 1em; }
"""

SORT_JS = """
document.querySelectorAll('table.sortable th').forEach((th, i) => th.addEventListener('click', () => {
  const tbody = th.closest('table').tBodies[0];
  const rows = Array.from(tbody.rows);
  const asc = th.dataset.dir !== 'asc'; th.dataset.dir = asc ? 'asc' : 'desc';
  const key = r => { const c = r.cells[i]; const v = c.dataset.v ?? c.textContent;
                     const n = parseFloat(v); return isNaN(n) ? v.toLowerCase() : n; };
  rows.sort((a, b) => { const x = key(a), y = key(b);
                        return (x < y ? -1 : x > y ? 1 : 0) * (asc ? 1 : -1); });
  rows.forEach(r => tbody.appendChild(r));
}));
"""


def esc(x) -> str:
    return html.escape(str(x))


def fmt(x: float, digits: int = 2) -> str:
    return "–" if x is None or not np.isfinite(x) else f"{x:.{digits}f}"


def run_link(ui: str, trajectory: str, text: str | None = None) -> str:
    url = f"{ui.rstrip('/')}/#/view?key={urllib.parse.quote(trajectory, safe='')}"
    return f'<a href="{esc(url)}" target="_blank">{esc(text or trajectory)}</a>'


def strip_plot(pos: np.ndarray, neg: np.ndarray, width: int = 220) -> str:
    """Ranks (0..1) of positives (top row) against negatives (bottom row)."""
    def dots(v, y, color):
        return "".join(f'<circle cx="{5 + x * (width - 10):.1f}" cy="{y}" r="3" '
                       f'fill="{color}" fill-opacity="0.6"/>' for x in v if np.isfinite(x))
    return (f'<svg width="{width}" height="26" class="strip">'
            f'<line x1="5" x2="{width - 5}" y1="13" y2="13" stroke="#ddd"/>'
            f'{dots(neg, 19, "#888")}{dots(pos, 7, "#d2401e")}</svg>')


def _verdict(r: TagResult) -> str:
    if r.separated:
        text, cls = "yes", "yes"
    else:
        text, cls = "no", "no"
    if r.few:
        return f'<span class="{cls}">{text}</span> <span class="few">(few)</span>'
    return f'<span class="{cls}">{text}</span>'


def render(a: Analysis, ui: str = "http://127.0.0.1:8765") -> str:
    t = a.table
    names = t.names
    traj = t.trajectories
    s = a.settings
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
           f"<title>Tags and metrics: {esc(a.scan)}</title><style>{STYLE}</style></head><body>"]
    out.append(f"<h1>Tags and metrics: scan {esc(a.scan)}</h1>")
    out.append(
        f"<p>{len(t)} runs, {a.tagged} tagged; {len(names)} features; {len(a.results)} tags "
        f"with at least {s['min_runs']} runs on each side. {s['shuffles']} shuffles per tag, "
        f"{s['draws']} bootstrap draws, seed {s['seed']}.</p>")
    out.append(
        "<div class='note small'><b>How to read.</b> For a tag T of aspect A, the positives are "
        "the runs with T, the negatives the runs with another tag of A; untagged runs and runs "
        "without tags in A take no part. <b>AUC</b>: the chance that a positive ranks above a "
        "negative <i>of the same start</i> (0.5: no separation; near 1 or 0: separation, high or "
        "low values). Features are ranked within start, state count and size. <b>Chance</b>: the "
        "95th percentile of the best AUC over all features when T is shuffled among the runs "
        "within each start; <b>p</b>: the share of shuffles that do as well as the real tags. "
        "With ~35 tags tested, one or two p &lt; 0.05 are expected by chance alone. "
        "<b>Interval</b>: 95% over draws of rules. <b>few</b>: under 5 runs or 3 rules. The "
        "runs are a selection of the user's, so results tell tagged behaviours apart; they "
        "don't separate interesting rules from random ones.</div>")

    # ---- summary
    out.append("<h2>Summary</h2><table class='sortable'><thead><tr>"
               "<th>aspect</th><th>tag</th><th class='num'>runs</th><th class='num'>rules</th>"
               "<th class='num'>others</th><th>starts</th><th>separated</th>"
               "<th class='num'>p</th><th>best feature</th><th class='num'>AUC</th>"
               "<th class='num'>chance</th></tr></thead><tbody>")
    for r in a.results:
        b = r.best[0] if r.best else None
        starts = ", ".join(f"{esc(k)} {v}" for k, v in r.starts.items())
        out.append(
            f"<tr><td>{esc(r.aspect)}</td><td><a href='#{esc(_anchor(r))}'>{esc(r.tag)}</a></td>"
            f"<td class='num'>{r.n_pos}</td><td class='num'>{r.rules_pos}</td>"
            f"<td class='num'>{r.n_neg}</td><td class='small'>{starts}</td>"
            f"<td data-v='{int(r.separated)}'>{_verdict(r)}</td>"
            f"<td class='num'>{fmt(r.p, 3)}</td><td>{esc(b.name) if b else '–'}</td>"
            f"<td class='num'>{fmt(b.auc) if b else '–'}</td>"
            f"<td class='num'>{fmt(r.chance95)}</td></tr>")
    out.append("</tbody></table>")

    # ---- per tag
    out.append("<h2>Tags</h2><p class='small muted'>Per tag the best features, leaving out "
               "ones that correlate (|r| &gt; 0.9) with a feature above them. The plot shows "
               "ranks of the runs with the tag (red, top) and of the others (grey).</p>")
    aspect = None
    for r in a.results:
        if r.aspect != aspect:
            aspect = r.aspect
            out.append(f"<h3>Aspect {esc(aspect)}</h3>")
        out.append(f"<details id='{esc(_anchor(r))}'><summary><b>{esc(r.tag)}</b>: "
                   f"{r.n_pos} runs ({r.rules_pos} rules) against {r.n_neg}; separated "
                   f"{_verdict(r)}, p {fmt(r.p, 3)}, chance {fmt(r.chance95)}</summary>")
        out.append("<table><thead><tr><th>feature</th><th class='num'>AUC</th>"
                   "<th class='num'>interval</th><th>ranks</th></tr></thead><tbody>")
        pos = np.array(r.rows_pos)
        neg = np.array(r.rows_neg)
        for f in r.best:
            j = names.index(f.name)
            cls = "yes" if abs(f.auc - 0.5) + 0.5 >= r.chance95 else ""
            out.append(f"<tr><td>{esc(f.name)}</td><td class='num {cls}'>{fmt(f.auc)}</td>"
                       f"<td class='num'>{fmt(f.low)}–{fmt(f.high)}</td>"
                       f"<td>{strip_plot(t.ranks[pos, j], t.ranks[neg, j])}</td></tr>")
        out.append("</tbody></table>")
        runs = ", ".join(run_link(ui, traj[i], f"{traj[i].split('|')[0]} "
                                               f"{t.ids['init_name'][i]}") for i in pos)
        out.append(f"<p class='small'>Runs: {runs}</p></details>")

    # ---- diagnostic
    sets = [k for k in ("features", "time bins", "thirds")
            if any(k in r.diagnostic for r in a.results)]
    if len(sets) > 1:
        out.append("<h2>Did the reductions lose anything?</h2><p class='small muted'>Per tag, "
                   "the best of the features (series reduced to mean, trend, von Neumann ratio "
                   "and a two-phase fit) against the best raw time bin and the best mean over a "
                   "third of the run, each with its own chance level. A tag where time bins or "
                   "thirds clearly win points to a missing reduction.</p>"
                   "<table class='sortable'><thead><tr><th>tag</th>")
        for k in sets:
            out.append(f"<th>{esc(k)}: best</th><th class='num'>AUC</th>"
                       f"<th class='num'>chance</th><th class='num'>p</th>")
        out.append("</tr></thead><tbody>")
        for r in a.results:
            out.append(f"<tr><td>{esc(r.aspect)}:{esc(r.tag)}</td>")
            for k in sets:
                d = r.diagnostic.get(k)
                if d is None:
                    out.append("<td>–</td><td></td><td></td><td></td>")
                    continue
                name, auc, ch, p = d
                cls = "yes" if p < 0.05 else ""
                out.append(f"<td class='small'>{esc(name)}</td><td class='num {cls}'>"
                           f"{fmt(auc)}</td><td class='num'>{fmt(ch)}</td>"
                           f"<td class='num'>{fmt(p, 3)}</td>")
            out.append("</tr>")
        out.append("</tbody></table>")

    # ---- feature x tag
    cols = [r for r in a.results if not r.few]
    if cols:
        dev = np.array([np.abs(r.auc - 0.5) for r in cols])  # (tags, features)
        level = np.array([[r.chance95 - 0.5] for r in cols])
        above = np.where(np.isfinite(dev), dev - level, -1).max(0)  # best margin over chance
        strongest = np.where(np.isfinite(dev), dev, -1).max(0)
        rows = [j for j in np.argsort(-strongest) if above[j] >= 0]
        out.append("<h2>Features and the tags they separate</h2><p class='small muted'>AUC "
                   "of each feature (rows) for each tag with at least 5 runs and 3 rules "
                   "(columns); red: higher for the tag, blue: lower. Only features that reach "
                   "the chance level of some tag. Help in reading the metrics, next to "
                   "<code>doc/metrics.md</code>.</p><details><summary>Show the table "
                   f"({len(rows)} features × {len(cols)} tags)</summary>"
                   "<table class='matrix'><thead><tr><th class='row'>feature</th>")
        out.extend(f"<th title='{esc(r.aspect)}'>{esc(r.tag)}</th>" for r in cols)
        out.append("</tr></thead><tbody>")
        for j in rows:
            out.append(f"<tr><th class='row'>{esc(names[j])}</th>")
            for r in cols:
                v = r.auc[j]
                if not np.isfinite(v):
                    out.append("<td></td>")
                    continue
                d = v - 0.5
                alpha = min(1.0, abs(d) * 2)
                color = f"rgba(210,64,30,{alpha:.2f})" if d > 0 else f"rgba(40,90,200,{alpha:.2f})"
                out.append(f"<td style='background:{color}' title='{esc(r.tag)}: "
                           f"{fmt(v)}'>{fmt(v, 2)[1:] if 0 <= v < 1 else fmt(v)}</td>")
            out.append("</tr>")
        out.append("</tbody></table></details>")

    # ---- similarity
    sim = a.similarity
    out.append("<h2>Tag similarity</h2><p class='small muted'>Input for the relations between "
               "tags (backlog 000007). <b>Together</b>: the Jaccard index of the runs two tags "
               "are on. <b>Profiles</b>: per tag, the mean rank of its runs per feature (ranks "
               "within start, so relative to a typical run of the same start); the correlation "
               "of two tags' profiles. Tags with at least 3 runs.</p>")
    out.append(_pairs("Most often together", ["tag", "tag", "Jaccard", "runs together"],
                      [(x, y, fmt(j), n) for x, y, j, n in sim.cooccurrence]))
    out.append(_pairs("Closest profiles", ["tag", "tag", "correlation"],
                      [(x, y, fmt(c)) for x, y, c in sim.profiles]))
    out.append(_pairs("Close profiles, never on the same run",
                      ["tag", "tag", "correlation"],
                      [(x, y, fmt(c)) for x, y, c in sim.close_apart]))
    out.append(_pairs("Often together, distant profiles",
                      ["tag", "tag", "Jaccard", "correlation"],
                      [(x, y, fmt(j), fmt(c)) for x, y, j, c in sim.together_far]))
    out.append(f"<script>{SORT_JS}</script></body></html>")
    return "\n".join(out)


def _anchor(r: TagResult) -> str:
    return f"tag-{r.aspect}-{r.tag}"


def _pairs(title: str, header: list[str], rows: list[tuple]) -> str:
    if not rows:
        return f"<h3>{esc(title)}</h3><p class='muted'>None.</p>"
    head = "".join(f"<th>{esc(h)}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in row) + "</tr>"
                   for row in rows)
    return f"<h3>{esc(title)}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def to_json(a: Analysis) -> dict:
    """The analysis as JSON-ready data (for scripts)."""
    def num(x):
        return None if x is None or not np.isfinite(x) else round(float(x), 4)
    return {
        "scan": a.scan, "runs": len(a.table), "tagged": a.tagged, "settings": a.settings,
        "features": a.table.names,
        "tags": [{
            "aspect": r.aspect, "tag": r.tag, "runs": r.n_pos, "rules": r.rules_pos,
            "others": r.n_neg, "starts": r.starts, "separated": r.separated, "few": r.few,
            "p": num(r.p), "chance95": num(r.chance95),
            "best": [{"feature": f.name, "auc": num(f.auc), "low": num(f.low),
                      "high": num(f.high)} for f in r.best],
            "auc": {n: num(v) for n, v in zip(a.table.names, r.auc) if np.isfinite(v)},
            "diagnostic": {k: {"feature": d[0], "auc": num(d[1]), "chance95": num(d[2]),
                               "p": num(d[3])} for k, d in r.diagnostic.items()},
        } for r in a.results],
        "similarity": {
            "together": [[x, y, num(j), n] for x, y, j, n in a.similarity.cooccurrence],
            "profiles": [[x, y, num(c)] for x, y, c in a.similarity.profiles],
            "close_apart": [[x, y, num(c)] for x, y, c in a.similarity.close_apart],
            "together_far": [[x, y, num(j), num(c)] for x, y, j, c in a.similarity.together_far],
        },
    }


def dumps(a: Analysis) -> str:
    return json.dumps(to_json(a), indent=1)
