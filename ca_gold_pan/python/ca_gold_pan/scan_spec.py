"""Scan descriptions, their resolution into a frozen spec, and run indices.

See vibes/000003_scanner-plan.md, "M3 in detail".

- A **description** is data (usually a YAML file) saying what to run. Its keys are declared
  once, in `DESCRIPTION` below: the strict parser and the annotated template
  (`ca_gold_pan scan template`, checked in as `ca_gold_pan/scans/TEMPLATE.yaml`) are both
  driven by that table, so the documentation can't drift from the parser.
- **Resolution** turns a description into a `ScanSpec` (`spec.json` in the scan directory):
  rule codes read from files, recipe ids after flip closure, which state counts each recipe
  applies to, explicit seeds and metrics. Later steps read only the spec.
- **Run index** (layout v1): rule slot r, recipe j, size k, seed l give
  `index = ((r * J + j) * K + k) * L + l`. A slot gives no run (a gap) for a non-canonical
  table of `sum9-enum/v1` (unless `flip_sym: off`) and for a recipe that doesn't apply to the
  rule's state count. Index -> run is arithmetic.
- **Run stages** (vibe 000011, milestone 4): the top-level recipes, sizes and seeds are run
  stage 1; `stages` adds later ones, each entered by run tests over the rule's earlier runs.
  A rule's S slots are the stages' slots in stage order, `index = r * S + s`, each stage's
  slots laid out as above; with one stage this is layout v1 unchanged. Every slot's run is
  defined by the spec, whether its stage was entered or not.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

import _ca_gold_pan as core

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import init_islands as islands_mod
from ca_gold_pan import similar as similar_mod
from ca_gold_pan import rule_table as rule_table_mod
from ca_gold_pan import run as run_mod
from ca_gold_pan import run_tests as run_tests_mod
from ca_gold_pan.run import Rule, RunSpec
from ca_gold_pan.spec import Protocol
from ca_gold_pan.store import RecipeStore

INDEX_VERSION = 1
DEFAULT_UNIT_SLOTS = 65536
MAX_SLOTS = 2**63
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
FAMILIES = {"enum": "sum9-enum/v1", "uniform": "sum9-uniform/v1"}
ISLAND_RECIPE = "islands"       # the preset recipe of island stages (ca_island_state)


class DescriptionError(ValueError):
    pass


class _Loader(yaml.SafeLoader):
    """YAML 1.2 booleans: only true/false (YAML 1.1 also reads yes/no/on/off as booleans, which
    would turn `flip_sym: off` into false)."""


_Loader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"),
                              list("tf"))


# ---------------------------------------------------------------------------------------------
# The description schema: one table drives parsing and the template.

@dataclass(frozen=True)
class Field:
    key: str
    type: str                      # for people: "string", "list of ..."
    doc: str
    example: Any                   # the value shown (and used) in the template
    parse: Callable[[Any, str, Path], Any]   # (value, where, base_dir) -> parsed value
    required: bool = True
    choices: tuple[str, ...] = ()
    fields: tuple["Field", ...] = ()          # for a mapping: its keys
    alternatives: tuple["Field", ...] = ()    # for a list of one-key items: the item kinds
    in_template: bool = True                  # alternatives, keys: active (or commented out)
    item_fields: tuple["Field", ...] = ()     # for a list of mappings: the items' keys


def _fail(where: str, message: str) -> DescriptionError:
    return DescriptionError(f"{where}: {message}")


def _str(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise _fail(where, f"expected a string, got {value!r}")
    return value


def _int(value: Any, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _fail(where, f"expected an integer in [{low}, {high}], got {value!r}")
    return value


def _list(value: Any, where: str) -> list:
    if not isinstance(value, list) or not value:
        raise _fail(where, f"expected a non-empty list, got {value!r}")
    return value


def _parse_name(value, where, base):
    name = _str(value, where)
    if not NAME_RE.match(name):
        raise _fail(where, f"'{name}' is not a scan name: lower-case letters, digits, '.' and "
                           f"'-', starting with a letter or digit")
    return name


def _parse_text(value, where, base):
    return _str(value, where)


def _parse_flip_sym(value, where, base):
    return _str(value, where)          # choices are checked generically


def _parse_inits(value, where, base):
    refs = []
    for k, item in enumerate(_list(value, where)):
        ref = _str(item, f"{where}[{k}]")
        if ref.endswith(".gc"):
            ref = os.path.normpath(base / ref)
        refs.append(ref)
    return refs


def _parse_sizes(value, where, base):
    sizes = []
    for k, item in enumerate(_list(value, where)):
        w = f"{where}[{k}]"
        if isinstance(item, int) and not isinstance(item, bool):
            item = str(item)
        try:
            width, height = run_mod.parse_size(_str(item, w))
        except ValueError as e:
            raise _fail(w, str(e)) from None
        _int(width, w + " width", 1, 2**15)
        _int(height, w + " height", 1, 2**15)
        sizes.append((width, height))
    return sizes


def _parse_seeds(value, where, base):
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    try:
        seeds = run_mod.parse_seeds(_str(value, where))
    except ValueError as e:
        raise _fail(where, str(e)) from None
    if len(set(seeds)) != len(seeds):
        raise _fail(where, "seeds repeat")
    return seeds


def _parse_steps(value, where, base):
    return _int(value, where, 1, 2**32 - 1)


def _parse_metrics(value, where, base):
    if value == "all":
        return list(core.metric_names())
    names = [_str(m, f"{where}[{k}]") for k, m in enumerate(_list(value, where))]
    unknown = sorted(set(names) - set(core.metric_names()))
    if unknown:
        raise _fail(where, f"unknown metrics {', '.join(unknown)}; known: "
                           f"{', '.join(core.metric_names())}")
    return names


def _parse_named(value, where, known, kind):
    """A list of names or one-key mappings {name: {parameter: number}}: a list of
    (name, {parameter: value}) in order, names known and not repeated."""
    result = []
    for k, item in enumerate(_list(value, where)):
        w = f"{where}[{k}]"
        if isinstance(item, dict):
            if len(item) != 1:
                raise _fail(w, f"expected a name or {{name: {{parameter: value}}}}, got {item!r}")
            (name, params), = item.items()
            name = _str(name, w)
            if params is None:
                params = {}
            if not isinstance(params, dict) or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool)
                    for v in params.values()):
                raise _fail(f"{w}.{name}", f"expected a mapping of parameters to numbers, "
                                           f"got {params!r}")
            params = {str(key): float(v) for key, v in params.items()}
        else:
            name, params = _str(item, w), {}
        if name not in known:
            raise _fail(w, f"unknown {kind} {name}; known: {', '.join(known)}")
        if name in (n for n, _ in result):
            raise _fail(where, f"{kind}s repeat")
        result.append((name, params))
    return result


def _parse_drop_runs(value, where, base):
    tests = _parse_named(value, where, core.dull_test_names(), "test")
    for k, (name, params) in enumerate(tests):
        try:
            core.check_dull_test(name, params)
        except ValueError as e:
            raise _fail(f"{where}[{k}]", str(e)) from None
    return tests


def _parse_dull_stops(value, where, base):
    return _parse_named(value, where, core.dull_stop_names(), "stop")


def _parse_skip_rules(value, where, base):
    tests = _parse_named(value, where, list(rule_table_mod.SKIP_TESTS), "skip test")
    for k, (name, params) in enumerate(tests):
        try:
            rule_table_mod.check_skip_test(name, params)
        except ValueError as e:
            raise _fail(f"{where}[{k}]", str(e)) from None
    return tests


def _parse_when(value, where, base):
    entries = _parse_named(value, where, list(run_tests_mod.RUN_TESTS), "run test")
    for k, (name, params) in enumerate(entries):
        try:
            run_tests_mod.check_entry(name, params)
        except ValueError as e:
            raise _fail(f"{where}[{k}]", str(e)) from None
    return entries


def _named_doc(names, defaults) -> str:
    def fmt(v):
        return f"{v:g}"
    return "; ".join(f"{n} ({', '.join(f'{k} {fmt(v)}' for k, v in defaults(n).items())})"
                     if defaults(n) else n for n in names)


def _parse_str_choice(value, where, base):
    return _str(value, where)


def _parse_count0(value, where, base):
    return _int(value, where, 0, 2**32 - 1)


def _float(value: Any, where: str, low: float, high: float, low_open: bool = False) -> float:
    ok = (not isinstance(value, bool) and isinstance(value, (int, float))
          and (low < value if low_open else low <= value) and value <= high)
    if not ok:
        raise _fail(where, f"expected a number in {'(' if low_open else '['}{low:g}, {high:g}], "
                           f"got {value!r}")
    return float(value)


def _parse_share(value, where, base):
    return _float(value, where, 0.0, 1.0)


def _parse_speed(value, where, base):
    return _float(value, where, 0.0, 1.0, low_open=True)


def _parse_box(value, where, base):
    text = _str(value, where)
    try:
        return islands_mod.parse_box(text)
    except ValueError as e:
        raise _fail(where, str(e)) from None


def _parse_profiles(value, where, base):
    names = [_str(x, f"{where}[{k}]") for k, x in enumerate(_list(value, where))]
    try:
        islands_mod.check_profiles(names)
    except ValueError as e:
        raise _fail(where, str(e)) from None
    return names


def _parse_bool(value, where, base):
    if not isinstance(value, bool):
        raise _fail(where, f"expected true or false, got {value!r}")
    return value


def _parse_code(value, where, base):
    code = _str(value, where)
    try:
        return ("list", [core.rule_code(*core.parse_rule_code(code))], ["inline"])
    except ValueError as e:
        raise _fail(where, str(e)) from None


def _parse_file(value, where, base):
    origin = _str(value, where)
    path = base / origin
    if not path.is_file():
        raise _fail(where, f"no rule file {path}")
    return ("list", [core.read_rule_file(str(path))], [origin])


def _parse_dir(value, where, base):
    origin = _str(value, where)
    path = base / origin
    if not path.is_dir():
        raise _fail(where, f"no directory {path}")
    files = sorted(path.rglob("*.rul"), key=lambda p: p.relative_to(path).as_posix())
    if not files:
        raise _fail(where, f"no .rul files in {path}")
    origins = [f"{origin.rstrip('/')}/{f.relative_to(path).as_posix()}" for f in files]
    return ("list", [core.read_rule_file(str(f)) for f in files], origins)


def _parse_family(kind: str):
    def parse(value, where, base):
        spec = _str(value, where)
        family = FAMILIES[kind]
        space, sep, rng = spec.partition(":")
        try:
            n, count_self = run_mod.parse_space(space)
            if sep:
                first, last = run_mod.parse_range(rng)
            elif kind == "enum":
                size = core.enum_space_size(n, count_self)
                if size is None:
                    raise ValueError(f"{space} has 2^64 rules or more: give a range")
                first, last = 0, size - 1
            else:
                raise ValueError(f"give an index range, e.g. {space}:0..999")
            if kind == "enum":
                size = core.enum_space_size(n, count_self)
                if size is None or last >= size:
                    raise ValueError(f"{space} has {size} rules; the range ends at {last}")
        except ValueError as e:
            raise _fail(where, str(e)) from None
        return ("family", family, f"{n}{'s' if count_self else 'n'}", first, last)
    return parse


def _parse_rules(value, where, base):
    blocks = []
    kinds = {a.key: a for a in RULE_SOURCES}
    for k, item in enumerate(_list(value, where)):
        w = f"{where}[{k}]"
        if not isinstance(item, dict) or len(item) != 1:
            raise _fail(w, f"expected a mapping with exactly one key, one of "
                           f"{', '.join(kinds)}; got {item!r}")
        (key, v), = item.items()
        if key not in kinds:
            raise _fail(w, f"unknown rule source '{key}'; expected one of {', '.join(kinds)}")
        blocks.append(kinds[key].parse(v, f"{w}.{key}", base))
    return blocks


def _parse_mapping(fields: tuple[Field, ...]):
    def parse(value, where, base):
        return parse_mapping(value, fields, where, base)
    return parse


RULE_SOURCES = (
    Field("code", "string", "A rule code, e.g. 2n:00-100000 (Life). Runs as given.",
          "2n:00-100000", _parse_code),
    Field("file", "string", "A .rul file, relative to this file. Runs as given.",
          "../../examples/cell_aut/rules/2-state/life.rul", _parse_file, in_template=False),
    Field("dir", "string",
          "All .rul files in a directory and its subdirectories, relative to this file, in "
          "order of their paths. Run as given.",
          "../../examples/cell_aut/rules", _parse_dir, in_template=False),
    Field("enum", "string",
          "Rules of sum9-enum/v1 (every table numbered): SPACE or SPACE:A..B, e.g. 2n (all "
          "3^9 rules of 2 states, count_self off) or 3s:0..9999. SPACE is the state count "
          "followed by n (count_self off) or s (on). Spaces of 2^64 rules or more need a "
          "range. Unless flip_sym is off, only canonical tables run (the others are gaps).",
          "2n:0..99", _parse_family("enum"), in_template=False),
    Field("uniform", "string",
          "Rules of sum9-uniform/v1 (independent random tables, every entry uniform over "
          "the N states and NoChange): SPACE:A..B, e.g. 3n:0..99999. Unless flip_sym is off, "
          "each draw runs as its canonical form.",
          "3n:0..9", _parse_family("uniform")),
)

PROTOCOL = (
    Field("steps", "integer >= 1", "Steps per run.", 1000, _parse_steps),
    Field("time_bins", "integer >= 1",
          "Time bins of the time-series columns: steps 1..steps are split into this many "
          "contiguous bins of nearly equal length.", 16, _parse_steps),
    Field("metrics", "all, or a list of metric names",
          "The metrics to measure (`ca_gold_pan metrics` lists them).", "all",
          _parse_metrics),
)

ISLANDS = (
    Field("budget", "integer >= 1",
          "Most islands per state count; mandatory, as it sets the cost (pre-runs: about 0.1 s "
          "per 1000 islands of 5 states on one thread). The slots are the islands of the "
          "complete boxes within it (1x1, 2x1, 3x1, 2x2, ...; at 5 states 1000 covers the boxes "
          "up to 2x2): such a set holds the flip of each island, so flip_sym cover needs no "
          "flipped recipe.", 1000, _parse_steps),
    Field("box", "WxH", "No island past this box in the enumeration order (by area, squarer "
          "first). Default: none, the budget decides.", "2x2", _parse_box, required=False),
    Field("profiles", "list of strings",
          "Which pre-run outcomes go on to runs: movers (spaceships, with debris too, bounded "
          "aperiodic, line growth, growth below max_speed with an active interior) and fillers "
          "(growth with a still interior; spaceships with keep_spaceships); an island is kept "
          "if any listed profile keeps it. Default: [movers].", ["movers", "fillers"],
          _parse_profiles,
          required=False),
    Field("max_speed", "number in (0, 1]", "movers: growth with an active interior is kept "
          "below this speed (1: the light speed). Default 0.75.", 0.75, _parse_speed,
          required=False),
    Field("keep_spaceships", "boolean", "fillers: keep spaceships too. Default false.", False,
          _parse_bool, required=False),
    Field("steps", "integer >= 1", "T, steps of each pre-run. Default 64.", 64, _parse_steps,
          required=False),
    Field("transient", "integer >= 1", "t0: growth is measured from this step to T. Default "
          "10.", 10, _parse_steps, required=False),
    Field("growth", "integer >= 1", "G: growth of the box's width or height that counts. "
          "Default 8.", 8, _parse_steps, required=False),
    Field("interior_depth", "integer >= 1", "d: interior cells are at least d cells from the "
          "box edge. Default 4.", 4, _parse_steps, required=False),
    Field("still_share", "number in [0, 1]", "The interior is still if at most this share of "
          "it changed over the background's period. Default 0.05.", 0.05, _parse_share,
          required=False),
    Field("merge_cells", "integer >= 0", "Merging is checked on frames whose box has at most "
          "this many cells. Default 1024.", 1024, _parse_count0, required=False),
    Field("early_step", "integer >= 0", "The early stop: at this step, growth in all directions "
          "at least at early_speed with more than early_share of the interior changed ends the "
          "pre-run (0: never). Default 24.", 24, _parse_count0, required=False),
    Field("early_speed", "number in (0, 1]", "Default: max_speed.", 0.75, _parse_speed,
          required=False),
    Field("early_share", "number in [0, 1]", "Default 0.25.", 0.25, _parse_share,
          required=False),
    Field("debris_steps", "integer >= 0", "Spaceships with debris (outcome spaceship_debris): "
          "an island ending as bounded_aperiodic or grows_line whose frame at T does not split "
          "into parts apart forever, each periodic alone, at least one a spaceship, is evolved "
          "again to this step and split there (0: no analysis). Default 256.", 256,
          _parse_count0, required=False),
    Field("part_steps", "integer >= 1", "The most steps the parts of a split run alone before "
          "each must have repeated. Default 256.", 256, _parse_steps, required=False),
)

SIMILAR = (
    Field("delta", "number in (0, 1]",
          "Two runs are similar if their distance is at most delta. The distance: the largest "
          "over feature groups (time series of activity, state entropy, occupied share, extent, "
          "context entropy, spatial correlation, shift match; final-frame values) of the mean "
          "absolute difference; global cycles are not compared; runs of spaceship islands "
          "(spaceship, spaceship_debris: of the fastest ship) are similar only to runs of "
          "spaceship islands of the same period and speed. Calibrated "
          "on tagged runs (vibe 000014, A3): at 0.1 the tagged pairs joined differ only in "
          "their start.", 0.1, _parse_speed),
    Field("keep", "integer >= 0",
          "With keep_dull, at most this many similar runs per representative are stored in "
          f"dull/ (the rest only counted). Default {similar_mod.DEFAULT_KEEP}.",
          similar_mod.DEFAULT_KEEP, _parse_count0, required=False),
)

ISLANDS_DOC = (
    "Islands as initial states (ca_gold_pan/doc/init-islands.md; vibe 000014, A2), in place of "
    "inits and seeds: the slots are the first islands of the rule's state count (seeds are "
    "their ordinals, recipe islands); each rule's islands are pre-run exactly, and only those "
    "a profile keeps get runs (on each of the sizes); the others are runs not made, counted "
    "per pre-run outcome in the per-rule table. Units then hold whole rules.")

STAGE = (
    Field("when", "list of run test names or {name: {parameter: value}}",
          "Entry: the rule enters this stage when, for any one entry, at least `runs` (default "
          "1) runs of its earlier stages pass the run test. Run tests with their parameters' "
          f"defaults: {run_tests_mod.entry_doc()}.",
          [{"moving_quiet": {"runs": 1}}, {"late_settle": {"from_step": 500}}], _parse_when),
    Field("inits", "list of strings",
          "The stage's initial-state recipes, as inits above. Exactly one of inits and islands.",
          ["fill-uniform"], _parse_inits, required=False),
    Field("islands", "mapping", "The stage's islands, as islands above (keys budget, box, "
          "profiles and the pre-run parameters). Exactly one of inits and islands.",
          {"budget": 1000, "profiles": ["movers", "fillers"]}, _parse_mapping(ISLANDS),
          required=False, in_template=False),
    Field("sizes", "list of N or WxH", "The stage's field sizes. Default: sizes above.",
          [256], _parse_sizes, required=False),
    Field("seeds", "string or integer", "The stage's seeds (with inits). Default: seeds above.",
          "1..2", _parse_seeds, required=False),
    Field("steps", "integer >= 1",
          "Steps per run of the stage. Default: the protocol's steps.", 4000, _parse_steps,
          required=False),
)


def _parse_stages(value, where, base):
    return [parse_mapping(item, STAGE, f"{where}[{k}]", base)
            for k, item in enumerate(_list(value, where))]


DESCRIPTION = (
    Field("name", "string",
          "The scan's name and id: lower-case letters, digits, '.' and '-'. Unique in the "
          "data directory ($CA_GOLD_PAN_DATA/scans/<name>).", "template", _parse_name),
    Field("description", "string", "What the scan is for.",
          "The annotated template: every key of a scan description.", _parse_text,
          required=False),
    Field("rules", "list of rule sources",
          "Where the rules come from, in order. Each item has exactly one key:",
          None, _parse_rules, alternatives=RULE_SOURCES),
    Field("flip_sym", "string",
          "Flip symmetry (states v -> N-1-v). cover: canonical family rules, and each "
          "initial state's flipped variant (<name>~flip) is added, so both twins of a rule "
          "are covered; canonical: canonical family rules, initial states as given; off: "
          "family rules as drawn. Rules from code, file and dir always run as given.",
          "cover", _parse_flip_sym, choices=run_mod.FLIP_SYM_MODES),
    Field("inits", "list of strings",
          "Initial-state recipes: preset names (ca_gold_pan/recipes), stored names or ids, or "
          ".gc files relative to this file. A recipe that doesn't apply to a rule's state "
          "count is skipped for it. Exactly one of inits and islands.",
          ["fill-uniform", "pixel-0-on-1"], _parse_inits, required=False),
    Field("sizes", "list of N or WxH", "Field sizes (torus).", [64, "96x64"], _parse_sizes),
    Field("seeds", "string or integer",
          "Seeds of the initial states: e.g. 1..3, 5, or 1..3,10. Needed with inits.", "1..2",
          _parse_seeds, required=False),
    Field("islands", "mapping", ISLANDS_DOC + " Exactly one of inits and islands.", None,
          _parse_mapping(ISLANDS), required=False, fields=ISLANDS, in_template=False),
    Field("protocol", "mapping", "How each run is measured.", None,
          _parse_mapping(PROTOCOL), fields=PROTOCOL),
    Field("drop_runs", "list of test names or {name: {parameter: value}}",
          "Named tests (ca::dull) applied in order to each finished run; a run that one of "
          "them calls dull is dropped from units/ (the runs view) and stored in dull/ (the "
          "runs_dull view) with the test's name in dull_reason. The tests' metrics must be "
          "measured. Tests with their parameters' defaults: "
          f"{_named_doc(core.dull_test_names(), core.dull_test_params)} (definitions in "
          "ca_gold_pan/doc/metrics.md, \"Dull tests\"). Default: none, every run is kept.",
          ["vanished", "chaotic"], _parse_drop_runs, required=False),
    Field("keep_dull", "boolean",
          "Whether dropped runs are stored in dull/ (true, the default) or only counted in "
          "the log. Needs drop_runs.", True, _parse_bool, required=False),
    Field("lookahead", "boolean",
          "Judge first (true, the default): each run is stepped with the metrics the drop "
          "tests read, and only runs they keep are stepped again with the other metrics. "
          "Faster when many runs are dull; false for scans with few dull runs or tests that "
          "read expensive metrics. The files are the same either way: in dull/, the columns "
          "of metrics no drop test reads are null. Needs drop_runs.", True, _parse_bool,
          required=False),
    Field("dull_stops", "list of stop names or {name: {parameter: value}}",
          "Stops (ca::dull) that end a run early as dull by the drop test of the same name, "
          "which must be in drop_runs; the run goes to dull/ with dull_step and no metric "
          "values. vanished is exact (when the frames are found in a cycle, the test's "
          "verdict is known); chaotic is a forecast at the end of time bin at_bin over the "
          "last `bins` bins, with thresholds no looser than the drop test's (calibrated on "
          "corpus1: vibe 000011, 3c-2). Stops with their parameters' defaults: "
          f"{_named_doc(core.dull_stop_names(), core.dull_stop_params)}. Default: none.",
          ["vanished", "chaotic"], _parse_dull_stops, required=False),
    Field("analysis", "string",
          "Stage 0: the features of each rule from its table alone (ca_gold_pan/doc/"
          "rule-features.md), written to the per-rule table (rules/, the rules view) with "
          "each unit. full: all features; cheap: without tilings and stability (their "
          "columns empty), about 8 times faster. Default: none (the table has only the "
          "counts; `ca_gold_pan scan rules` can add features later).", "cheap", _parse_str_choice,
          required=False, choices=rule_table_mod.ANALYSIS_MODES[:2]),
    Field("skip_rules", "list of test names or {name: {parameter: value}}",
          "Stage-0 tests over each rule's features, in order; a rule one of them holds for "
          "makes no runs (its index slots are gaps, the per-rule table names the test in "
          "skipped_by). Needs analysis. Tests with their parameters' defaults: "
          + "; ".join(f"{n} ({', '.join(f'{k} {v:g}' for k, v in d.items())}): {doc}"
                      for n, (d, doc, _) in rule_table_mod.SKIP_TESTS.items())
          + ". Default: none, every rule runs.",
          ["chaotic"], _parse_skip_rules, required=False),
    Field("similar", "mapping",
          "Reduction of similar runs (ca_gold_pan/doc/metrics.md, \"Similar runs\"; vibe "
          "000014, A3): among a rule's kept runs of one stage and size, in index order (for "
          "islands: simplest first), a run is a representative unless it is similar to an "
          "earlier representative; similar runs are dropped with dull_reason similar and "
          "similar_to (the representative's run_index), representatives count them in "
          "similar_runs. Applies after the drop tests, in every stage; entry tests of later "
          "stages count similar runs as dropped. Default: none.",
          {"delta": 0.1}, _parse_mapping(SIMILAR), required=False, fields=SIMILAR,
          in_template=False),
    Field("stages", "list of mappings",
          "Run stages after the first (inits, sizes and seeds, or islands and sizes, above are "
          "run stage 1): each "
          "stage's runs of a rule are made only if the rule passes the stage's entry `when` "
          "after the earlier stages. Drop tests, dull stops, time bins and metrics are the "
          "scan's. A rule's index slots are those of every stage, in stage order; slots of a "
          "stage the rule did not enter are runs not made (the per-rule table says which "
          "stages it entered). Units then hold whole rules. Default: none, one run stage.",
          None, _parse_stages, required=False, item_fields=STAGE, in_template=False),
)


def parse_mapping(value: Any, fields: tuple[Field, ...], where: str, base: Path) -> dict:
    """Strictly parsed mapping: every required key, no unknown keys."""
    expected = ", ".join(f"{f.key} ({f.type}{'' if f.required else ', optional'})"
                         for f in fields)
    if not isinstance(value, dict):
        raise _fail(where, f"expected a mapping with keys {expected}; got {value!r}")
    known = {f.key: f for f in fields}
    missing = [f.key for f in fields if f.required and f.key not in value]
    unknown = [k for k in value if k not in known]
    if missing or unknown:
        problems = []
        if missing:
            problems.append(f"missing {', '.join(missing)}")
        if unknown:
            problems.append(f"unknown {', '.join(map(str, unknown))}")
        raise _fail(where, f"{'; '.join(problems)}; expected keys: {expected}")
    result = {}
    for f in fields:
        if f.key not in value:
            continue
        w = f"{where}.{f.key}" if where else f.key
        v = value[f.key]
        if f.choices and v not in f.choices:
            raise _fail(w, f"expected one of {', '.join(f.choices)}, got {v!r}")
        result[f.key] = f.parse(v, w, base)
    return result


@dataclass(frozen=True)
class Description:
    name: str
    description: str
    rules: list[tuple]            # parsed rule sources (blocks)
    flip_sym: str
    inits: list[str]
    sizes: list[tuple[int, int]]
    seeds: list[int]
    protocol: Protocol
    source: str                   # the text it was parsed from
    drop_runs: tuple[str, ...] = ()
    keep_dull: bool = True
    lookahead: bool = True
    drop_params: dict = field(default_factory=dict)     # test -> {parameter: value} given
    dull_stops: tuple[str, ...] = ()
    stop_params: dict = field(default_factory=dict)     # stop -> {parameter: value} given
    analysis: str | None = None                         # stage 0: full, cheap or none
    skip_rules: tuple[str, ...] = ()
    skip_params: dict = field(default_factory=dict)     # test -> {parameter: value} given
    stages: tuple[StageDesc, ...] = ()                  # run stages after the first
    islands: dict | None = None                         # stage 1 of islands (no inits, seeds)
    similar: dict | None = None                         # reduction of similar runs


@dataclass(frozen=True)
class StageDesc:
    when: tuple[tuple[str, dict], ...]      # (run test, {parameter: value} given)
    inits: list[str]
    sizes: list[tuple[int, int]]
    seeds: list[int]
    steps: int | None                       # None: the protocol's steps
    islands: dict | None = None             # an island stage (inits, seeds empty)


def _check_inits(d: dict, where: str, seeds_default: list[int] | None) -> tuple[list, list]:
    """(inits, seeds) of a mapping with inits or islands: exactly one of them; seeds only
    with inits (default seeds_default, if any)."""
    at = f"{where}." if where else ""
    if ("inits" in d) == ("islands" in d):
        raise _fail(where or "description", "expected exactly one of inits and islands")
    if "islands" in d:
        if "seeds" in d:
            raise _fail(f"{at}seeds", "not with islands (the slots are island ordinals)")
        return [], []
    seeds = d.get("seeds", seeds_default)
    if seeds is None:
        raise _fail(f"{at}seeds", "needed with inits")
    return d["inits"], seeds


def parse_description(text: str, base_dir: Path) -> Description:
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as e:
        raise DescriptionError(f"Not valid YAML: {e}") from None
    d = parse_mapping(data, DESCRIPTION, "", base_dir)
    p = d["protocol"]
    drop = d.get("drop_runs", [])
    drop_runs = tuple(n for n, _ in drop)
    drop_params = {n: q for n, q in drop if q}
    for key in ("lookahead", "dull_stops"):
        if key in d and not drop_runs:
            raise DescriptionError(f"{key}: needs drop_runs")
    if "keep_dull" in d and not drop_runs and "similar" not in d:
        raise DescriptionError("keep_dull: needs drop_runs or similar")
    similar = None
    if "similar" in d:
        similar = {"delta": d["similar"]["delta"],
                   "keep": d["similar"].get("keep", similar_mod.DEFAULT_KEEP)}
        registry = columns_mod.load()
        missing = sorted({registry.by_name[c].metric for c in similar_mod.COLUMNS}
                         - set(p["metrics"]))
        if missing:
            raise _fail("similar", f"needs metrics {', '.join(missing)}, which the protocol "
                                   f"doesn't measure")
    check_drop_runs(drop_runs, p["metrics"], "drop_runs")
    stops = d.get("dull_stops", [])
    check_dull_stops(stops, drop, p, "dull_stops")
    skips = d.get("skip_rules", [])
    if skips and "analysis" not in d:
        raise DescriptionError("skip_rules: needs analysis")
    inits, seeds = _check_inits(d, "", None)
    stages = []
    for k, st in enumerate(d.get("stages", [])):
        where = f"stages[{k}]"
        for name, _ in st["when"]:
            missing = [m for m in run_tests_mod.RUN_TESTS[name].metrics
                       if m not in p["metrics"]]
            if missing:
                raise _fail(f"{where}.when", f"run test {name} needs metrics "
                                             f"{', '.join(missing)}, which the protocol "
                                             f"doesn't measure")
        if "steps" in st:
            check_dull_stops(stops, drop, {**p, "steps": st["steps"]}, f"{where}.steps")
        st_inits, st_seeds = _check_inits(st, where, seeds or None)
        stages.append(StageDesc(
            when=tuple(st["when"]), inits=st_inits, sizes=st.get("sizes", d["sizes"]),
            seeds=st_seeds, steps=st.get("steps"), islands=st.get("islands")))
    return Description(
        name=d["name"], description=d.get("description", ""), rules=d["rules"],
        flip_sym=d["flip_sym"], inits=inits, sizes=d["sizes"], seeds=seeds,
        protocol=Protocol(steps=p["steps"], time_bins=p["time_bins"],
                          metrics=tuple(p["metrics"])),
        source=text, drop_runs=drop_runs, keep_dull=d.get("keep_dull", True),
        lookahead=d.get("lookahead", True), drop_params=drop_params,
        dull_stops=tuple(n for n, _ in stops), stop_params={n: q for n, q in stops if q},
        analysis=d.get("analysis"), skip_rules=tuple(n for n, _ in skips),
        skip_params={n: q for n, q in skips if q}, stages=tuple(stages),
        islands=d.get("islands"), similar=similar)


def check_drop_runs(tests, metrics, where: str) -> None:
    """Raises DescriptionError unless every test's metrics are measured."""
    for test in tests:
        missing = [m for m in core.dull_test_metrics(test) if m not in metrics]
        if missing:
            raise _fail(where, f"test {test} needs metrics {', '.join(missing)}, which the "
                               f"protocol doesn't measure")


def named_items(names, params: dict) -> list:
    """Names with parameters as for core.run_batch and spec.json's lists: a name, or
    (name, {parameter: value}) where parameters are given."""
    return [(n, dict(params[n])) if params.get(n) else n for n in names]


def check_dull_stops(stops, drop, protocol: dict, where: str) -> None:
    """Raises DescriptionError unless the stops are valid with the drop tests and protocol."""
    if not stops:
        return
    try:
        core.check_dull_stops([(n, q) for n, q in stops], [(n, q) for n, q in drop],
                              list(protocol["metrics"]), protocol["steps"],
                              protocol["time_bins"])
    except ValueError as e:
        raise _fail(where, str(e)) from None


def read_description(path: Path) -> Description:
    path = Path(path)
    try:
        return parse_description(path.read_text(), path.parent)
    except DescriptionError as e:
        raise DescriptionError(f"{path}: {e}") from None


# ---------------------------------------------------------------------------------------------
# The annotated template, generated from the schema.

TEMPLATE_HEADER = """\
# The annotated template of a ca_gold_pan scan description.
#
# Generated by `ca_gold_pan scan template` from the description schema in
# ca_gold_pan/python/ca_gold_pan/scan_spec.py; don't edit by hand (a test compares it with
# the generated text). Copy it, edit it, then run it:
#   ca_gold_pan scan start my-scan.yaml --dry-run    # check it, see what it would run
#   ca_gold_pan scan start my-scan.yaml
#
# Every key is required unless marked optional. Paths are relative to the description file.
# Each key's comment gives its type and meaning; alternatives are commented out.
"""


def _comment(text: str, indent: str) -> list[str]:
    return [f"{indent}# {line}" if line else f"{indent}#"
            for line in textwrap.wrap(text, 92 - len(indent))]


def _flow(value: Any) -> str:
    return yaml.safe_dump(value, default_flow_style=True, width=1000).strip().removesuffix(
        "\n...").removesuffix("...").strip()


def _field_lines(f: Field, indent: str) -> list[str]:
    head = f"{f.key}: {f.type}"
    if not f.required:
        head += ", optional"
    if f.choices:
        head += f"; one of {' | '.join(f.choices)}"
    lines = _comment(f"{head}. {f.doc}", indent)
    if f.fields:
        lines.append(f"{indent}{f.key}:")
        for sub in f.fields:
            lines += _field_lines(sub, indent + "  ")
    elif f.item_fields:
        lines.append(f"{indent}{f.key}:")
        for k, sub in enumerate(f.item_fields):
            sub_lines = _field_lines(sub, indent + "    ")
            if not sub.in_template:     # an alternative key: its value commented out
                pad = indent + "    "
                sub_lines = [line if line.lstrip().startswith("#") else
                             f"{pad}# {line[len(pad):]}" for line in sub_lines]
            if k == 0:      # the item's dash on its first key (after that key's comment)
                last = sub_lines[-1]
                sub_lines[-1] = f"{indent}  - {last.lstrip()}"
            lines += sub_lines
    elif f.alternatives:
        lines.append(f"{indent}{f.key}:")
        for alt in f.alternatives:
            lines += _comment(f"{alt.key}: {alt.doc}", indent + "  ")
            item = f"{indent}  - {alt.key}: {_flow(alt.example)}"
            lines.append(item if alt.in_template else f"{indent}  # - {alt.key}: "
                                                      f"{_flow(alt.example)}")
    else:
        lines.append(f"{indent}{f.key}: {_flow(f.example)}")
    return lines


def template() -> str:
    lines = [TEMPLATE_HEADER]
    for f in DESCRIPTION:
        got = _field_lines(f, "")
        if not f.in_template and not f.alternatives:    # an optional key shown commented out
            got = [line if line.startswith("#") else "# " + line for line in got]
        lines += got
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------------------------
# The frozen spec.

@dataclass(frozen=True)
class RuleBlock:
    kind: str                                   # "list" or "family"
    codes: tuple[str, ...] = ()                 # list
    origins: tuple[str, ...] = ()               # list
    family: str | None = None                   # family
    space: str | None = None                    # family, e.g. "3n"
    first: int = 0                              # family
    last: int = -1                              # family

    @property
    def slots(self) -> int:
        return len(self.codes) if self.kind == "list" else self.last - self.first + 1

    def state_counts(self) -> set[int]:
        if self.kind == "list":
            return {core.parse_rule_code(c)[0] for c in self.codes}
        return {run_mod.parse_space(self.space)[0]}

    def rules(self, start: int, stop: int, canonical: bool) -> list[tuple[int, Rule]]:
        """(local slot, rule) for slots start..stop-1 that give a rule."""
        if self.kind == "list":
            return [(i, run_mod.given_rule(self.codes[i], self.origins[i]))
                    for i in range(start, stop)]
        n, count_self = run_mod.parse_space(self.space)
        got = run_mod.family_block_rules(self.family, n, count_self, self.first + start,
                                         self.first + stop - 1, canonical)
        return [(r.index - self.first, r) for r in got]

    def to_json(self) -> dict:
        if self.kind == "list":
            return {"kind": "list", "codes": list(self.codes), "origins": list(self.origins)}
        return {"kind": "family", "family": self.family, "space": self.space,
                "first": self.first, "last": self.last}

    @staticmethod
    def from_json(data: dict) -> RuleBlock:
        if data.get("kind") == "list":
            return RuleBlock("list", codes=tuple(data["codes"]), origins=tuple(data["origins"]))
        return RuleBlock("family", family=data["family"], space=data["space"],
                         first=int(data["first"]), last=int(data["last"]))


@dataclass(frozen=True)
class SpecRecipe:
    id: str
    name: str | None
    state_counts: tuple[int, ...]   # the scan's state counts this recipe applies to


@dataclass(frozen=True)
class IslandStage:
    """The islands of an island stage: budget, box, pre-run parameters and profiles, and
    per state count of the scan the number of slots that are islands (the stage's seeds are
    the ordinals 0..slots-1; ordinals at or above a state count's number are gaps)."""
    budget: int
    box: tuple[int, int] | None
    params: islands_mod.PreRunParams
    counts: tuple[tuple[int, int], ...]     # (state count, islands)

    @property
    def slots(self) -> int:
        return max((c for _, c in self.counts), default=0)

    def count(self, state_count: int) -> int:
        return dict(self.counts).get(state_count, 0)

    def codes(self, state_count: int) -> tuple[str, ...]:
        return islands_mod.complete_box_codes(state_count, self.budget, self.box)

    def to_json(self) -> dict:
        params = dataclasses.asdict(self.params)
        params["profiles"] = list(params["profiles"])
        if not params["debris_steps"]:      # as scans before A4 (vibe 000014): same hash
            del params["debris_steps"], params["part_steps"]
        return {"budget": self.budget, "box": list(self.box) if self.box else None,
                "params": params, "counts": [list(x) for x in self.counts]}

    @staticmethod
    def from_json(data: dict) -> IslandStage:
        params = dict(data["params"])
        params["profiles"] = tuple(params["profiles"])
        params.setdefault("debris_steps", 0)    # scans before A4 had no debris analysis
        return IslandStage(budget=data["budget"],
                           box=tuple(data["box"]) if data["box"] else None,
                           params=islands_mod.PreRunParams(**params),
                           counts=tuple(tuple(x) for x in data["counts"]))

    @staticmethod
    def resolve(given: dict, state_counts: list[int], where: str) -> IslandStage:
        params = islands_mod.PreRunParams(
            profiles=tuple(given.get("profiles", ("movers",))),
            **{k: given[k] for k in islands_mod.PARAM_KEYS if k in given})
        if params.transient >= params.steps:
            raise DescriptionError(f"{where}.transient: {params.transient} is not below the "
                                   f"steps {params.steps}")
        budget, box = given["budget"], given.get("box")
        counts = []
        for n in state_counts:
            count = len(islands_mod.complete_box_codes(n, budget, box))
            if not count:
                raise DescriptionError(
                    f"{where}.budget: {budget} holds no complete box of islands at {n} states "
                    f"(the first box, 1x1, has {n * (n - 1)})")
            counts.append((n, count))
        return IslandStage(budget=budget, box=box, params=params, counts=tuple(counts))


class Gap(ValueError):
    """An index that gives no run."""


@dataclass(frozen=True)
class Stage:
    """A run stage after the first: entered by `when`, with its own slots."""
    when: tuple[tuple[str, dict], ...]      # (run test, {parameter: value} given)
    recipes: tuple[SpecRecipe, ...]
    sizes: tuple[tuple[int, int], ...]
    seeds: tuple[int, ...]
    steps: int | None = None                # None: the protocol's steps
    islands: IslandStage | None = None      # an island stage: seeds are island ordinals

    @property
    def slots(self) -> int:
        return len(self.recipes) * len(self.sizes) * len(self.seeds)

    def to_json(self) -> dict:
        return {"when": [{n: q} if q else n for n, q in self.when],
                "recipes": [_recipe_json(r) for r in self.recipes],
                "sizes": [list(x) for x in self.sizes], "seeds": list(self.seeds),
                **({"steps": self.steps} if self.steps is not None else {}),
                **({"islands": self.islands.to_json()} if self.islands else {})}

    @staticmethod
    def from_json(data: dict) -> Stage:
        when = tuple((n, dict(q)) for n, q in
                     (next(iter(x.items())) if isinstance(x, dict) else (x, {})
                      for x in data["when"]))
        return Stage(when=when, recipes=tuple(_recipe_from_json(r) for r in data["recipes"]),
                     sizes=tuple(tuple(x) for x in data["sizes"]),
                     seeds=tuple(data["seeds"]), steps=data.get("steps"),
                     islands=IslandStage.from_json(data["islands"]) if data.get("islands")
                     else None)


def _recipe_json(r: SpecRecipe) -> dict:
    return {"id": r.id, "name": r.name, "state_counts": list(r.state_counts)}


def _recipe_from_json(r: dict) -> SpecRecipe:
    return SpecRecipe(r["id"], r["name"], tuple(r["state_counts"]))


@dataclass(frozen=True)
class SlotPlace:
    """Where an index lies: rule slot, stage (1, 2, ...), and recipe, size and seed
    positions within the stage."""
    rule_slot: int
    stage: int
    recipe: int
    size: int
    seed: int


@dataclass
class ScanSpec:
    name: str
    description: str
    blocks: list[RuleBlock]
    flip_sym: str
    recipes: list[SpecRecipe]
    sizes: list[tuple[int, int]]
    seeds: list[int]
    protocol: Protocol
    unit_slots: int
    source: str
    drop_runs: tuple[str, ...] = ()     # named tests (ca::dull); none: every run is kept
    keep_dull: bool = True              # dropped runs stored in dull/ (else only counted)
    lookahead: bool = True              # judge first, measure the rest for kept runs only
    drop_params: dict = field(default_factory=dict)     # test -> {parameter: value} given
    dull_stops: tuple[str, ...] = ()    # named stops (ca::dull), each of a drop test
    stop_params: dict = field(default_factory=dict)     # stop -> {parameter: value} given
    analysis: str | None = None         # stage 0 features in the per-rule table: full, cheap
    skip_rules: tuple[str, ...] = ()    # stage-0 skip tests (rule_table.SKIP_TESTS)
    skip_params: dict = field(default_factory=dict)     # test -> {parameter: value} given
    stages: list[Stage] = field(default_factory=list)   # run stages after the first
    islands: IslandStage | None = None  # run stage 1 of islands: seeds are island ordinals
    similar: dict | None = None         # reduction of similar runs: {delta, keep}
    index_version: int = INDEX_VERSION
    _offsets: list[int] = field(default_factory=list, repr=False)
    _skipped: dict = field(default_factory=dict, repr=False, compare=False)  # code -> test

    def __post_init__(self):
        self._offsets = []
        total = 0
        for b in self.blocks:
            self._offsets.append(total)
            total += b.slots
        self.rule_slots = total
        # Slots per rule of each run stage (stage 1 first), and where each begins.
        self.stage_slots = [len(self.recipes) * len(self.sizes) * len(self.seeds)] + [
            st.slots for st in self.stages]
        self.stage_offsets = [sum(self.stage_slots[:k]) for k in range(len(self.stage_slots))]
        self.per_rule = sum(self.stage_slots)
        self.total_slots = self.rule_slots * self.per_rule
        if self.total_slots >= MAX_SLOTS:
            raise ValueError(f"The scan has {self.total_slots} index slots; at most 2^63 - 1 "
                             f"(rules x recipes x sizes x seeds)")
        if self.unit_slots < 1:
            raise ValueError("unit_slots must be positive")
        if self.whole_rules and self.unit_slots % self.per_rule:
            raise ValueError(f"With run stages a unit holds whole rules: unit_slots "
                             f"({self.unit_slots}) must be a multiple of the slots per rule "
                             f"({self.per_rule})")

    @property
    def whole_rules(self) -> bool:
        """Whether units hold whole rules: with later run stages or an island stage."""
        return bool(self.stages) or self.islands is not None

    @property
    def dull_reasons(self) -> tuple[str, ...]:
        """Why a run is dropped: the drop tests, then `similar` if runs are reduced. Drop
        codes index this."""
        return self.drop_runs + (("similar",) if self.similar else ())

    def stage_islands(self, stage: int) -> IslandStage | None:
        """The islands of run stage 1, 2, ... if it is an island stage."""
        return self.islands if stage == 1 else self.stages[stage - 2].islands

    def island_stages(self) -> list[int]:
        return [k for k in range(1, len(self.stage_slots) + 1) if self.stage_islands(k)]

    @property
    def canonical(self) -> bool:
        return self.flip_sym != "off"

    @property
    def units(self) -> int:
        return -(-self.total_slots // self.unit_slots)

    def unit_range(self, unit: int) -> tuple[int, int]:
        return unit * self.unit_slots, min((unit + 1) * self.unit_slots, self.total_slots)

    def stage_layout(self, stage: int) -> tuple[tuple, tuple, tuple]:
        """(recipes, sizes, seeds) of run stage 1, 2, ..."""
        if stage == 1:
            return tuple(self.recipes), tuple(self.sizes), tuple(self.seeds)
        st = self.stages[stage - 2]
        return st.recipes, st.sizes, st.seeds

    def stage_steps(self, stage: int) -> int:
        """Steps per run of run stage 1, 2, ..."""
        steps = self.stages[stage - 2].steps if stage > 1 else None
        return self.protocol.steps if steps is None else steps

    def locate(self, index: int) -> SlotPlace:
        """Where an index lies (rule slot, stage, recipe, size, seed)."""
        r, s = divmod(index, self.per_rule)
        stage = next(k for k in range(len(self.stage_slots), 0, -1)
                     if self.stage_offsets[k - 1] <= s)
        recipes, sizes, seeds = self.stage_layout(stage)
        rest, l = divmod(s - self.stage_offsets[stage - 1], len(seeds))
        j, k = divmod(rest, len(sizes))
        return SlotPlace(r, stage, j, k, l)

    def rules(self, start: int, stop: int) -> list[tuple[int, Rule]]:
        """(rule slot, rule) for rule slots start..stop-1 that give a rule."""
        result = []
        for block, offset in zip(self.blocks, self._offsets):
            lo, hi = max(start, offset), min(stop, offset + block.slots)
            if lo < hi:
                result += [(offset + i, rule)
                           for i, rule in block.rules(lo - offset, hi - offset,
                                                      self.canonical)]
        return result

    def runs(self, start: int, stop: int, stage: int | None = None
             ) -> list[tuple[int, RunSpec]]:
        """(index, run) for the indices start..stop-1 that give a run, in index order; only
        those of run stage `stage` if given. Runs of every stage are listed whether the rule
        enters the stage or not (that is decided by the earlier stages' outcomes)."""
        if start >= stop:
            return []
        r0, r1 = start // self.per_rule, (stop - 1) // self.per_rule + 1
        result = []
        rules = self.rules(r0, r1)
        if self.skip_rules:
            reasons = self.skip_reasons([rule.code for _, rule in rules])
            rules = [x for x, reason in zip(rules, reasons) if reason is None]
        stages = range(1, len(self.stage_slots) + 1) if stage is None else [stage]
        for slot, rule in rules:
            n = core.parse_rule_code(rule.code)[0]
            for st in stages:
                recipes, sizes, seeds = self.stage_layout(st)
                islands = self.stage_islands(st)
                ordinals = islands.count(n) if islands else None
                base = slot * self.per_rule + self.stage_offsets[st - 1]
                for index in range(max(start, base), min(stop, base + self.stage_slots[st - 1])):
                    rest, l = divmod(index - base, len(seeds))
                    j, k = divmod(rest, len(sizes))
                    recipe = recipes[j]
                    if n not in recipe.state_counts:
                        continue
                    if ordinals is not None and seeds[l] >= ordinals:
                        continue        # no island of this ordinal at n states
                    width, height = sizes[k]
                    result.append((index, RunSpec(rule, recipe.id, recipe.name, width, height,
                                                  seeds[l])))
        return result

    def run_at(self, index: int) -> RunSpec:
        """The run of an index; raises Gap (with the reason) if the index gives no run."""
        if not 0 <= index < self.total_slots:
            raise Gap(f"Index {index} is out of range: scan {self.name} has indices "
                      f"0..{self.total_slots - 1}")
        got = self.runs(index, index + 1)
        if got:
            return got[0][1]
        place = self.locate(index)
        r = place.rule_slot
        rule = self.rules(r, r + 1)
        if rule and self.skip_rules and (reason := self.skip_reasons([rule[0][1].code])[0]):
            run = self._unfiltered_run(rule[0][1], place)
            key = f"; its run, not made: trajectory {run.trajectory.key}" if run else ""
            raise Gap(f"Index {index} is a gap: rule slot {r} ({rule[0][1].code}) is skipped "
                      f"by the stage-0 test {reason}{key}")
        if not rule:
            raise Gap(self._non_canonical_message(index, place))
        recipes, _, seeds = self.stage_layout(place.stage)
        recipe = recipes[place.recipe]
        islands = self.stage_islands(place.stage)
        n = core.parse_rule_code(rule[0][1].code)[0]
        if islands and n in recipe.state_counts:
            raise Gap(f"Index {index} is a gap: island ordinal {seeds[place.seed]} is beyond the "
                      f"{islands.count(n)} islands of stage {place.stage} at {n} states")
        raise Gap(f"Index {index} is a gap: recipe {recipe.name or recipe.id[:12]} doesn't "
                  f"apply to the rule's state count")

    def _unfiltered_run(self, rule: Rule, place: SlotPlace) -> RunSpec | None:
        """The run of a slot for a rule, ignoring stage-0 skips (None if the recipe doesn't
        apply to the rule)."""
        recipes, sizes, seeds = self.stage_layout(place.stage)
        recipe = recipes[place.recipe]
        if core.parse_rule_code(rule.code)[0] not in recipe.state_counts:
            return None
        width, height = sizes[place.size]
        return RunSpec(rule, recipe.id, recipe.name, width, height, seeds[place.seed])

    def _non_canonical_message(self, index: int, place: SlotPlace) -> str:
        """The gap message of a non-canonical enum table: its code, its twin's code, and the
        twin's run of the same slot in this scan if the twin's index is in the scan."""
        r = place.rule_slot
        block, offset = next((b, o) for b, o in zip(self.blocks, self._offsets)
                             if o <= r < o + b.slots)
        family_index = block.first + r - offset
        n, count_self = run_mod.parse_space(block.space)
        code = core.family_rules(block.family, n, count_self, family_index, family_index,
                                 False)["code"][0]
        twin = core.canonical_rule(code)[0]
        message = (f"Index {index} is a gap: rule slot {r} is {block.family} index "
                   f"{family_index} ({code}), a non-canonical table; its twin {twin} runs "
                   f"instead")
        twin_index = core.enum_index(twin)
        if block.first <= twin_index <= block.last:
            twin_slot = offset + twin_index - block.first
            twin_run = index + (twin_slot - r) * self.per_rule
            message += f", at index {twin_run} (rule slot {twin_slot})"
        else:
            message += " (not in this scan)"
        return message

    def skip_reasons(self, codes: list[str]) -> list[str | None]:
        """Per rule code, the stage-0 test that skips it, or None (cached)."""
        todo = [c for c in dict.fromkeys(codes) if c not in self._skipped]
        if todo:
            tests = named_items(self.skip_rules, self.skip_params)
            self._skipped.update(zip(todo, rule_table_mod.skip_reasons(todo, tests)))
        return [self._skipped[c] for c in codes]

    def expected_runs(self, exact_limit: int = 1_000_000) -> tuple[int, bool]:
        """(runs, exact): the number of runs; enum blocks under canonical are counted
        exactly up to exact_limit slots, estimated (half) beyond. With skip_rules or later
        run stages, the runs if no rule is skipped and every rule enters every stage (an
        upper bound, not exact)."""
        def per_rule(n: int) -> int:     # slots of a rule of n states that give a run
            total = 0
            for st in range(1, len(self.stage_slots) + 1):
                recipes, sizes, seeds = self.stage_layout(st)
                islands = self.stage_islands(st)
                total += (sum(1 for r in recipes if n in r.state_counts) * len(sizes)
                          * (islands.count(n) if islands else len(seeds)))
            return total
        total, exact = 0, True
        for b in self.blocks:
            if b.kind == "list":
                for code in b.codes:
                    total += per_rule(core.parse_rule_code(code)[0])
                continue
            n = run_mod.parse_space(b.space)[0]
            if b.family == FAMILIES["enum"] and self.canonical:
                if b.slots <= exact_limit:
                    count = len(b.rules(0, b.slots, True))
                else:
                    count, exact = b.slots // 2, False
            else:
                count = b.slots
            total += count * per_rule(n)
        return total, exact and not self.skip_rules and not self.whole_rules

    # ---- JSON

    def to_json(self) -> dict:
        return {
            "format": "ca_gold_pan scan spec",
            "index_version": self.index_version,
            "name": self.name,
            "description": self.description,
            "rule_blocks": [b.to_json() for b in self.blocks],
            "flip_sym": self.flip_sym,
            "recipes": [_recipe_json(r) for r in self.recipes],
            "sizes": [list(s) for s in self.sizes],
            "seeds": list(self.seeds),
            "protocol": self.protocol.to_json(),
            "unit_slots": self.unit_slots,
            "source": self.source,
            # Only with drop tests, so that specs without them keep their hashes; lookahead
            # only if false, for the same reason.
            **({"drop_runs": _json_items(self.drop_runs, self.drop_params)}
               if self.drop_runs else {}),
            **({"keep_dull": self.keep_dull} if self.drop_runs or self.similar else {}),
            **({"lookahead": False} if self.drop_runs and not self.lookahead else {}),
            **({"dull_stops": _json_items(self.dull_stops, self.stop_params)}
               if self.dull_stops else {}),
            # Stage 0, only if given (hashes of specs without it stay).
            **({"analysis": self.analysis} if self.analysis else {}),
            **({"skip_rules": _json_items(self.skip_rules, self.skip_params)}
               if self.skip_rules else {}),
            # Later run stages, only if any (hashes of one-stage specs stay).
            **({"stages": [st.to_json() for st in self.stages]} if self.stages else {}),
            **({"islands": self.islands.to_json()} if self.islands else {}),
            **({"similar": dict(self.similar)} if self.similar else {}),
        }

    @staticmethod
    def from_json(data: dict) -> ScanSpec:
        keys = {"format", "index_version", "name", "description", "rule_blocks", "flip_sym",
                "recipes", "sizes", "seeds", "protocol", "unit_slots", "source"}
        optional = {"drop_runs", "keep_dull", "lookahead", "dull_stops", "analysis",
                    "skip_rules", "stages", "islands", "similar"}
        if not isinstance(data, dict) or not keys <= data.keys() <= keys | optional:
            raise ValueError(f"Not a scan spec: expected keys {', '.join(sorted(keys))} "
                             f"(and optionally {', '.join(sorted(optional))})")
        if data["index_version"] != INDEX_VERSION:
            raise ValueError(f"Scan spec has index layout v{data['index_version']}; this code "
                             f"knows v{INDEX_VERSION}")
        return ScanSpec(
            name=data["name"], description=data["description"],
            blocks=[RuleBlock.from_json(b) for b in data["rule_blocks"]],
            flip_sym=data["flip_sym"],
            recipes=[_recipe_from_json(r) for r in data["recipes"]],
            sizes=[tuple(s) for s in data["sizes"]], seeds=list(data["seeds"]),
            protocol=Protocol.from_json(data["protocol"]), unit_slots=data["unit_slots"],
            source=data["source"], keep_dull=data.get("keep_dull", True),
            lookahead=data.get("lookahead", True),
            **_spec_items("drop_runs", "drop_params", data.get("drop_runs", [])),
            **_spec_items("dull_stops", "stop_params", data.get("dull_stops", [])),
            analysis=data.get("analysis"),
            **_spec_items("skip_rules", "skip_params", data.get("skip_rules", [])),
            stages=[Stage.from_json(st) for st in data.get("stages", [])],
            islands=IslandStage.from_json(data["islands"]) if data.get("islands") else None,
            similar=dict(data["similar"]) if data.get("similar") else None)

    def drop_tests(self) -> list:
        """The drop tests as for core.run_batch."""
        return named_items(self.drop_runs, self.drop_params)

    def stops(self) -> list:
        """The dull stops as for core.run_batch."""
        return named_items(self.dull_stops, self.stop_params)

    def hash(self) -> str:
        text = json.dumps(self.to_json(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()


def _json_items(names, params: dict) -> list:
    return [{n: params[n]} if params.get(n) else n for n in names]


def _spec_items(names_key: str, params_key: str, items: list) -> dict:
    names, params = [], {}
    for item in items:
        if isinstance(item, dict):
            (n, q), = item.items()
            names.append(n)
            params[n] = dict(q)
        else:
            names.append(item)
    return {names_key: tuple(names), params_key: params}


def resolve(desc: Description, store: RecipeStore, unit_slots: int = DEFAULT_UNIT_SLOTS,
            warn: Callable[[str], None] = lambda m: None) -> ScanSpec:
    blocks = []
    for item in desc.rules:
        if item[0] == "list":
            blocks.append(RuleBlock("list", codes=tuple(item[1]), origins=tuple(item[2])))
        else:
            _, family, space, first, last = item
            blocks.append(RuleBlock("family", family=family, space=space, first=first,
                                    last=last))
    state_counts = sorted(set().union(*(b.state_counts() for b in blocks)))
    def layout(inits, seeds, islands, where):
        """(recipes, seeds, IslandStage or None) of a stage."""
        if islands is None:
            return _resolve_recipes(inits, desc.flip_sym, state_counts, store, warn), \
                list(seeds), None
        isl = IslandStage.resolve(islands, state_counts, where)
        recipes = _resolve_recipes([ISLAND_RECIPE], desc.flip_sym, state_counts, store, warn)
        return recipes, list(range(isl.slots)), isl

    recipes, seeds, islands = layout(desc.inits, desc.seeds, desc.islands, "islands")
    stages = []
    for k, st in enumerate(desc.stages):
        st_recipes, st_seeds, st_islands = layout(st.inits, st.seeds, st.islands,
                                                  f"stages[{k}].islands")
        stages.append(Stage(when=st.when, recipes=tuple(st_recipes), sizes=tuple(st.sizes),
                            seeds=tuple(st_seeds), steps=st.steps, islands=st_islands))
    if stages or islands:      # units hold whole rules
        per_rule = len(recipes) * len(desc.sizes) * len(seeds) + sum(
            st.slots for st in stages)
        unit_slots = max(1, unit_slots // per_rule) * per_rule
    return ScanSpec(name=desc.name, description=desc.description, blocks=blocks,
                    flip_sym=desc.flip_sym, recipes=recipes, sizes=list(desc.sizes),
                    seeds=seeds, protocol=desc.protocol, unit_slots=unit_slots,
                    source=desc.source, drop_runs=desc.drop_runs, keep_dull=desc.keep_dull,
                    lookahead=desc.lookahead, drop_params=desc.drop_params,
                    dull_stops=desc.dull_stops, stop_params=desc.stop_params,
                    analysis=desc.analysis, skip_rules=desc.skip_rules,
                    skip_params=desc.skip_params, stages=stages, islands=islands,
                    similar=desc.similar)


def _resolve_recipes(refs: list[str], flip_sym: str, state_counts: list[int],
                     store: RecipeStore, warn: Callable[[str], None]) -> list[SpecRecipe]:
    """Recipe ids of references (closed under the flip for cover), with the state counts
    each applies to."""
    if flip_sym == "cover":
        ids = run_mod.close_under_flip(refs, store, warn)
    else:
        ids = []
        for ref in refs:
            rid = store.resolve(ref).id
            if rid not in ids:
                ids.append(rid)
    recipes = []
    for rid in ids:
        name = store.name_of(rid)
        ok = []
        for n in state_counts:
            problem = run_mod.recipe_problem(store, rid, n)
            if problem is None:
                ok.append(n)
            else:
                warn(f"Recipe {name or rid[:12]} doesn't apply to {n} states (skipped for "
                     f"them): {problem}")
        recipes.append(SpecRecipe(rid, name, tuple(ok)))
    return recipes
