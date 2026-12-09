"""The `ca_gold_pan` command: one facade with subcommands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import _ca_gold_pan as core

from ca_gold_pan import run as run_mod
from ca_gold_pan.store import RecipeStore, preset_names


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
    if not rules:
        raise ValueError("No rules: give --rule, --rule-file or --rule-dir")
    metrics = core.metric_names() if args.metrics == "all" else args.metrics.split(",")
    protocol = run_mod.Protocol(steps=args.steps, time_bins=args.time_bins,
                                metrics=tuple(metrics))
    sizes = [run_mod.parse_size(s) for s in (args.size or ["64"])]
    seeds = run_mod.parse_seeds(args.seeds)

    store = RecipeStore()
    runs = run_mod.expand(rules, args.init, sizes, seeds, store, warn)
    print(f"{len(runs)} runs", file=sys.stderr)
    records = run_mod.run_all(runs, protocol, store, args.threads,
                              progress=run_mod.stderr_progress)
    if args.output == "-":
        run_mod.write_jsonl(records, sys.stdout)
    else:
        with open(args.output, "w") as out:
            run_mod.write_jsonl(records, out)
    return 0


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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    except (ValueError, KeyError, FileNotFoundError) as e:
        message = e.args[0] if isinstance(e, KeyError) and e.args else e
        print(f"error: {message}", file=sys.stderr)
        return 2
