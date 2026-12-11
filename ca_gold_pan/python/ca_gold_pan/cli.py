"""The `ca_gold_pan` command: one facade with subcommands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import _ca_gold_pan as core

import json
import os
import shutil
import subprocess

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import gc_export
from ca_gold_pan import run as run_mod
from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan.store import RecipeStore, data_dir, preset_names


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def cmd_version(args: argparse.Namespace) -> int:
    print(core.code_version())
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    for name in core.metric_names():
        print(name)
    return 0


def cmd_recipe_add(args: argparse.Namespace) -> int:
    store = RecipeStore()
    path = Path(args.file)
    stored = store.add(path, name=args.name if args.name is not None else path.stem)
    print(f"{stored.id}  {stored.name}  ({stored.path})")
    return 0


def cmd_recipe_list(args: argparse.Namespace) -> int:
    store = RecipeStore()
    for r in store.list():
        print(f"{r.id}  {r.name or ''}")
    print(f"presets: {', '.join(preset_names())}", file=sys.stderr)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    rules = run_mod.rules_from(args.rule, args.rule_file, args.rule_dir)
    canonical = args.flip_sym != "off"
    for spec in args.rules_enum:
        rules += run_mod.family_rules_from("sum9-enum/v1", spec, canonical)
    for spec in args.rules_uniform:
        rules += run_mod.family_rules_from("sum9-uniform/v1", spec, canonical)
    if not rules:
        raise ValueError("No rules: give --rule, --rule-file, --rule-dir, --rules-enum or "
                         "--rules-uniform")
    metrics = core.metric_names() if args.metrics == "all" else args.metrics.split(",")
    protocol = run_mod.Protocol(steps=args.steps, time_bins=args.time_bins,
                                metrics=tuple(metrics))
    sizes = [run_mod.parse_size(s) for s in (args.size or ["64"])]
    seeds = run_mod.parse_seeds(args.seeds)

    store = RecipeStore()
    recipes = args.init
    if args.flip_sym == "cover":
        recipes = run_mod.close_under_flip(recipes, store, warn)
    runs = run_mod.expand(rules, recipes, sizes, seeds, store, warn)
    print(f"{len(runs)} runs", file=sys.stderr)
    records = run_mod.run_all(runs, protocol, store, args.threads,
                              progress=run_mod.stderr_progress)
    if args.output == "-":
        run_mod.write_jsonl(records, sys.stdout)
    else:
        with open(args.output, "w") as out:
            run_mod.write_jsonl(records, out)
    return 0


def cmd_columns(args: argparse.Namespace) -> int:
    registry = columns_mod.load()
    for c in registry.columns:
        if c.status != "active" and not args.all:
            continue
        shape = c.shape if c.bins is None else f"{c.shape} ({c.bins})"
        line = f"{c.id:5}  {c.name:26} {c.type:4}  {str(shape):20} {c.status:7}"
        print(f"{line}  {c.doc}" if args.doc else line.rstrip())
    return 0


def cmd_scan_start(args: argparse.Namespace) -> int:
    scan_mod.start(Path(args.description), RecipeStore(), args.threads, dry_run=args.dry_run,
                   unit_slots=args.unit_slots, max_units=args.max_units, warn=warn)
    return 0


def cmd_scan_resume(args: argparse.Namespace) -> int:
    scan_mod.resume(args.name, RecipeStore(), args.threads, max_units=args.max_units)
    return 0


def cmd_scan_list(args: argparse.Namespace) -> int:
    for scan in scan_mod.list_scans():
        state, done, runs = scan_mod.status(scan)
        print(f"{scan.name:24} {state:18} units {done}/{scan.spec.units:<6} runs {runs}")
    return 0


def cmd_scan_info(args: argparse.Namespace) -> int:
    scan_mod.print_info(scan_mod.ScanDir(args.name), sys.stdout)
    return 0


def cmd_scan_template(args: argparse.Namespace) -> int:
    sys.stdout.write(scan_spec.template())
    return 0


def parse_run_id(text: str) -> tuple[str, int]:
    name, sep, index = text.rpartition(":")
    try:
        if sep and name and int(index) >= 0:
            return name, int(index)
    except ValueError:
        pass
    raise ValueError(f"Invalid run id '{text}': expected SCAN:INDEX, e.g. example-rules:42")


def replay_of_run(run_id: str, store: RecipeStore) -> gc_export.Replay:
    """The replay of a scan's run: the trajectory from the scan's spec by index arithmetic,
    init_hash from its row if written."""
    name, index = parse_run_id(run_id)
    scan = scan_mod.ScanDir(name)
    run = scan.spec.run_at(index)
    row = scan.find_row(index, ["init_hash"])
    if row is None:
        warn(f"run {run_id} is not written yet: replaying without the init_hash check")
    record = {"rule": run.rule.code, "init_recipe": run.recipe_id, "width": run.width,
              "height": run.height, "seed": run.seed,
              "init_hash": row["init_hash"] if row else None}
    return gc_export.replay_from_record(record, store)


def _replay(args: argparse.Namespace, store: RecipeStore) -> gc_export.Replay:
    given = [x for x in (args.records, args.spec, args.run) if x is not None]
    if len(given) > 1:
        raise ValueError("Give one of: a records file, --spec, --run")
    if args.run is not None:
        replay = replay_of_run(args.run, store)
    elif args.spec is not None:
        replay = gc_export.replay_from_record(json.loads(args.spec), store, strict_keys=True)
    else:
        if args.records is None:
            raise ValueError("Give a records file (JSON lines), - for stdin, --spec, or --run")
        replay = gc_export.replay_from_record(
            gc_export.read_record(args.records, args.line), store)
    if not args.ignore_hash:
        gc_export.check_init_hash(replay, store)
    if args.twin:
        replay = gc_export.twin_replay(replay, store)
    return replay


def cmd_gc(args: argparse.Namespace) -> int:
    store = RecipeStore()
    text = gc_export.make_gc(_replay(args, store), store)
    if args.output == "-":
        sys.stdout.write(text)
    else:
        Path(args.output).write_text(text)
    return 0


def find_gc_visual(explicit: str | None) -> str:
    candidate = explicit or os.environ.get("CA_GOLD_PAN_GC_VISUAL") or shutil.which("gc_visual")
    if not candidate or not Path(candidate).exists():
        raise ValueError("gc_visual not found: give --gc-visual, set CA_GOLD_PAN_GC_VISUAL, "
                         "or put gc_visual on PATH (build with GRAPH_COMPUTATION_BUILD_VISUAL)")
    return candidate


def cmd_show(args: argparse.Namespace) -> int:
    gc_visual = find_gc_visual(args.gc_visual)
    store = RecipeStore()
    replay = _replay(args, store)
    show_dir = data_dir() / "show"
    show_dir.mkdir(parents=True, exist_ok=True)
    safe_rule = replay.rule.replace(":", "_").replace(",", "-")
    path = show_dir / (f"{safe_rule}_{replay.recipe_id[:12]}_{replay.width}x{replay.height}"
                       f"_s{replay.seed}.gc")
    path.write_text(gc_export.make_gc(replay, store))
    print(f"{replay.description}\n{path}", file=sys.stderr)
    subprocess.Popen([gc_visual, str(path)], start_new_session=True)
    return 0


def add_replay_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("records", nargs="?",
                   help="JSON-lines file of run records (from `run`), or - for one record "
                        "on stdin")
    p.add_argument("--line", type=int, help="the record's line number in the file (1-based)")
    p.add_argument("--spec", metavar="JSON",
                   help="the run spec instead of a record: {rule, init_recipe, seed, width, "
                        "height}, optionally init_hash")
    p.add_argument("--run", metavar="SCAN:INDEX",
                   help="a run of a scan, by the scan's name and the run's index")
    p.add_argument("--twin", action="store_true",
                   help="replay the rule's flipped twin from the flipped initial state (the "
                        "same frames, states flipped); for a run (R, I~flip) of a "
                        "--flip-sym cover scan this is the twin of R from I")
    p.add_argument("--ignore-hash", action="store_true",
                   help="replay even if the recipe now makes a different initial field")


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ca_gold_pan",
        description="Searching for cellular automaton rules with interesting behavior.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    p = sub.add_parser("version", help="print the code version")
    p.set_defaults(func=cmd_version)

    p = sub.add_parser("metrics", help="list the available metrics")
    p.set_defaults(func=cmd_metrics)

    p = sub.add_parser(
        "recipe", help="manage initial-state recipes in the store",
        description="Initial-state recipes are gc graphs frozen in the store "
                    "($CA_GOLD_PAN_DATA/store, default ~/ca_gold_pan_local/store).")
    rsub = p.add_subparsers(dest="recipe_command", required=True, metavar="<recipe command>")
    q = rsub.add_parser("add", help="add a recipe file (and files it refers to)")
    q.add_argument("file", help="the recipe, a .gc file")
    q.add_argument("--name", help="name for the recipe (default: the file name without .gc)")
    q.set_defaults(func=cmd_recipe_add)
    q = rsub.add_parser("list", help="list stored recipes")
    q.set_defaults(func=cmd_recipe_list)

    p = sub.add_parser(
        "run", help="run rules x initial states x sizes x seeds, write JSON lines",
        description="Runs every rule from every initial-state recipe, with every size and "
                    "seed, and writes one JSON record per run (the run spec, then the "
                    "metrics).")
    p.add_argument("--rule", action="append", default=[], metavar="CODE",
                   help="a rule code, e.g. 2n:00-100000 (repeatable)")
    p.add_argument("--rule-file", action="append", default=[], metavar="FILE",
                   help="a .rul file (repeatable)")
    p.add_argument("--rule-dir", action="append", default=[], metavar="DIR",
                   help="all .rul files in a directory, recursively (repeatable)")
    p.add_argument("--rules-enum", action="append", default=[], metavar="SPACE[:A..B]",
                   help="rules of sum9-enum/v1 (all rules numbered), e.g. 2n (all) or "
                        "3n:0..9999 (repeatable)")
    p.add_argument("--rules-uniform", action="append", default=[], metavar="SPACE:A..B",
                   help="rules of sum9-uniform/v1 (random), e.g. 3n:0..999 (repeatable)")
    p.add_argument("--flip-sym", choices=run_mod.FLIP_SYM_MODES, default="cover",
                   help="flip symmetry (states v -> N-1-v): cover (default): canonical rules "
                        "from families, and each initial state's flipped variant is added, so "
                        "both twins are covered; canonical: canonical rules, initial states as "
                        "given; off: family rules as drawn, initial states as given. Rules "
                        "given by --rule/--rule-file/--rule-dir always run as given")
    p.add_argument("--init", action="append", required=True, metavar="RECIPE",
                   help="initial-state recipe: preset name (" + ", ".join(preset_names())
                        + "), stored name or id, or a .gc file (repeatable)")
    p.add_argument("--size", action="append", metavar="N|WxH",
                   help="field size (repeatable; default 64)")
    p.add_argument("--seeds", default="1", help="seeds, e.g. 1..3, 5, 1..3,10 (default 1)")
    p.add_argument("--steps", type=int, default=1000, help="steps per run (default 1000)")
    p.add_argument("--time-bins", type=int, default=16,
                   help="time bins of time series (default 16)")
    p.add_argument("--metrics", default="all",
                   help="comma-separated metric names, or all (default)")
    p.add_argument("-j", "--threads", type=int, default=0,
                   help="threads (default: all hardware threads)")
    p.add_argument("-o", "--output", required=True,
                   help="output file (JSON lines), or - for stdout")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser(
        "scan", help="run scans: descriptions in, Parquet out, resumable",
        description="A scan runs what a description file says (see `scan template`) into "
                    "$CA_GOLD_PAN_DATA/scans/<name>: one Parquet file per unit of run "
                    "indices; interrupted scans are resumed.")
    ssub = p.add_subparsers(dest="scan_command", required=True, metavar="<scan command>")
    q = ssub.add_parser("start", help="resolve a description and run the scan")
    q.add_argument("description", help="the scan description (YAML)")
    q.add_argument("--dry-run", action="store_true",
                   help="only show what would run (and a time estimate); writes no scan")
    q.add_argument("-j", "--threads", type=int, default=0,
                   help="threads (default: all hardware threads)")
    q.add_argument("--unit-slots", type=int, help=argparse.SUPPRESS)
    q.add_argument("--max-units", type=int, help=argparse.SUPPRESS)
    q.set_defaults(func=cmd_scan_start)
    q = ssub.add_parser("resume", help="run the missing units of a scan")
    q.add_argument("name", help="the scan's name")
    q.add_argument("-j", "--threads", type=int, default=0,
                   help="threads (default: all hardware threads)")
    q.add_argument("--max-units", type=int, help=argparse.SUPPRESS)
    q.set_defaults(func=cmd_scan_resume)
    q = ssub.add_parser("list", help="list scans")
    q.set_defaults(func=cmd_scan_list)
    q = ssub.add_parser("info", help="show a scan's spec, status and log")
    q.add_argument("name", help="the scan's name")
    q.set_defaults(func=cmd_scan_info)
    q = ssub.add_parser("template",
                        help="print the annotated template of a scan description")
    q.set_defaults(func=cmd_scan_template)

    p = sub.add_parser(
        "columns", help="list the column registry",
        description="Lists the registered record columns (ca_gold_pan/columns.yaml): id, "
                    "name, type, shape, status.")
    p.add_argument("--all", action="store_true", help="include retired columns")
    p.add_argument("--doc", action="store_true", help="also print each column's description")
    p.set_defaults(func=cmd_columns)

    p = sub.add_parser(
        "gc", help="write a gc_visual file replaying a run",
        description="Writes a .gc file for gc_visual that replays a run: the rule, the "
                    "initial-state recipe from the store, and the run's seed and size.")
    add_replay_arguments(p)
    p.add_argument("-o", "--output", required=True, help="the .gc file to write, or -")
    p.set_defaults(func=cmd_gc)

    p = sub.add_parser(
        "show", help="replay a run in gc_visual",
        description="Like gc, into $CA_GOLD_PAN_DATA/show, then starts gc_visual on it.")
    add_replay_arguments(p)
    p.add_argument("--gc-visual", metavar="PATH",
                   help="gc_visual executable (default: $CA_GOLD_PAN_GC_VISUAL, "
                        "else gc_visual on PATH)")
    p.set_defaults(func=cmd_show)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    except (ValueError, KeyError, FileNotFoundError, json.JSONDecodeError) as e:
        message = e.args[0] if isinstance(e, KeyError) and e.args else e
        print(f"error: {message}", file=sys.stderr)
        return 2
