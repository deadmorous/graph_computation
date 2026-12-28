# SPDX-FileCopyrightText: 2026 Stepan Orlov
# SPDX-License-Identifier: GPL-3.0-or-later
"""Features of rules from their tables alone (vibe 000013, rule pre-analysis): table
statistics, the map of uniform fields, one-step gates for seeds on cycling backgrounds, the
mean-field series and periodic patterns (tilings). Definitions: ca_gold_pan/doc/rule-features.md; computed by
`ca::analysis::rule_features` (C++)."""

from __future__ import annotations

import math

import _ca_gold_pan as core

KINDS = {0: "fixed", 1: "cycle", 2: "irregular"}
PER_STATE = ["uniform_next", "uniform_transient", "uniform_period", "seed_birth_min",
             "seed_birth_share", "defect_stays", "mf_growth", "still_share", "still_share_mf"]
PER_START = ["mf_kind", "mf_period", "mf_entropy", "mf_activity", "mf_memory",
             "mf_activity_norm", "mf_stable"]
STABILITY = {1: "stable", 0: "neutral", -1: "unstable"}


def features(codes: list[str], steps: int = 100, threads: int = 0, tiles: bool = True,
             stability: bool = True) -> list[dict]:
    """The features of each rule, as one dict per rule; without tiles or stability, those
    columns are empty (NaN), which saves most of the time."""
    kwargs = {} if tiles else {"tile_budget": 0}
    columns = core.rule_features(list(codes), steps=steps, threads=threads,
                                 stability=stability, **kwargs)
    return [{name: values[i] for name, values in columns.items()} for i in range(len(codes))]


def json_safe(value):
    """`value` with NaN replaced by None (null in JSON), also inside lists."""
    if isinstance(value, list):
        return [json_safe(x) for x in value]
    return None if isinstance(value, float) and math.isnan(value) else value


def start_labels(state_count: int, count: int) -> list[str]:
    """Names of the mean-field starts, in the order of the per-start lists."""
    n = state_count
    labels = ([f"vertex {v}" for v in range(n)] + [f"near {v}" for v in range(n)]
              + [f"far {v}" for v in range(n)] + ["centre"])
    return labels + [f"random {k + 1}" for k in range(count - len(labels))]


def _num(x, digits: int = 3) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return f"{x:.{digits}f}" if isinstance(x, float) else str(x)


def _stability(x) -> str:
    return "" if x is None or math.isnan(x) else STABILITY[int(x)]


def format_features(code: str, f: dict) -> str:
    """The features of one rule as readable text."""
    n = len(f["uniform_next"])
    lines = [code,
             f"  NoChange share {_num(f['rule_nochange'])}, monotone {_num(f['rule_monotone'])}, "
             f"fixed uniform states {f['uniform_fixed']}, lcm of uniform periods "
             f"{f['uniform_period_lcm']}",
             f"  in the background's frame: monotone {_num(f['frame_monotone'])}, flips "
             f"{_num(f['frame_flip'])}",
             f"  tilings: {f['tiles']} tested{'' if f['tiles_exhaustive'] else ' (sampled)'}, "
             f"{f['tiles_still']} still, {f['tiles_periodic']} periodic"
             + (f", e.g. still {f['tile_still_example']}" if f["tile_still_example"] else ""),
             f"  mean field over non-vertex starts: memory at most {_num(f['mf_memory_max'])}, "
             f"activity at least {_num(f['mf_activity_min'])} "
             f"(normalized {_num(f['mf_activity_norm_min'])}); "
             f"{f['mf_vertex_ends']} of them end on a vertex",
             "",
             "  state  next  transient  period  seed_birth_min  birth_share  defect_stays  "
             "mf_growth  still  still_mf"]
    for v in range(n):
        row = [f["uniform_next"][v], f["uniform_transient"][v], f["uniform_period"][v],
               f["seed_birth_min"][v], f["seed_birth_share"][v], f["defect_stays"][v],
               f["mf_growth"][v], f["still_share"][v], f["still_share_mf"][v]]
        widths = [4, 9, 6, 14, 11, 12, 9, 5, 8]
        lines.append(f"  {v:5}  " + "  ".join(f"{_num(x):>{w}}" for x, w in zip(row, widths)))
    lines += ["", "  mean field     end        period  entropy  activity  act_norm  memory  fixed point"]
    labels = start_labels(n, len(f["mf_kind"]))
    for i, label in enumerate(labels):
        lines.append(
            f"  {label:13}  {KINDS[int(f['mf_kind'][i])]:9}  {_num(f['mf_period'][i]):>6}  "
            f"{_num(f['mf_entropy'][i]):>7}  {_num(f['mf_activity'][i]):>8}  "
            f"{_num(f['mf_activity_norm'][i]):>8}  "
            f"{_num(f['mf_memory'][i]):>6}  {_stability(f['mf_stable'][i])}")
    return "\n".join(lines)
