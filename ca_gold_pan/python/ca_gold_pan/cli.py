"""The `ca_gold_pan` command: one facade with subcommands."""

import argparse
import sys

import _ca_gold_pan as core


def cmd_version(args: argparse.Namespace) -> int:
    print(core.code_version())
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    for name in core.metric_names():
        print(name)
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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
