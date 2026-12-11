"""Golden records: a guard against silent changes of metric values.

A fixed set of runs (rules x recipes x seeds, small fields, all metrics) is recomputed and
compared with the stored records: integers, strings and booleans exactly, floating-point
values with the absolute tolerance ABS_TOL (results are not bit-identical across compilers and
CPUs; the largest stored values are about 10^2, so 1e-9 is far above rounding noise and far
below any real change). If this test fails, the values of some columns have changed. Decide (vibes/000003_scanner-plan.md, M2, "Golden records"):
- a change of a column's meaning (e.g. a bug fix in a metric): give the column a new name and
  id in columns.yaml and retire the old one; then
- regenerate the golden file in the same commit:
  `pytest ca_gold_pan/python/tests/test_golden.py --update-golden`.

The recipes are copies in tests/golden/recipes, so their ids don't change with the presets.
`code_version` is not compared.
"""

import json
from pathlib import Path

import pytest

from ca_gold_pan.cli import main

GOLDEN = Path(__file__).parent / "golden"
RECORDS = GOLDEN / "records.jsonl"
IGNORED = {"code_version"}
ABS_TOL = 1e-9


def same(got, want) -> bool:
    """Equal values, floats within ABS_TOL (an int in JSON may stand for a whole float)."""
    if isinstance(got, list) and isinstance(want, list):
        return len(got) == len(want) and all(same(g, w) for g, w in zip(got, want))
    if isinstance(got, float) or isinstance(want, float):
        if isinstance(got, bool) or isinstance(want, bool):
            return False
        if not isinstance(got, (int, float)) or not isinstance(want, (int, float)):
            return False
        return abs(got - want) <= ABS_TOL
    return type(got) is type(want) and got == want


def compute(tmp_path) -> list[dict]:
    out = tmp_path / "golden.jsonl"
    recipes = [str(GOLDEN / "recipes" / f"{name}.gc")
               for name in ("pixel-1", "patch-5", "fill-uniform")]
    args = ["run", "--rule", "2n:00-100000", "--rule", "3n:0-21--01200120012",
            "--rules-uniform", "3s:0..1", "--rules-uniform", "5n:7..7",
            "--flip-sym", "canonical", "--seeds", "1..2", "--size", "24x20",
            "--steps", "60", "--time-bins", "4", "--metrics", "all", "-j", "2",
            "-o", str(out)]
    for recipe in recipes:
        args += ["--init", recipe]
    assert main(args) == 0
    return [json.loads(line) for line in out.read_text().splitlines()]


def strip(record: dict) -> dict:
    return {k: v for k, v in record.items() if k not in IGNORED}


def test_golden_records(tmp_path, monkeypatch, request):
    monkeypatch.setenv("CA_GOLD_PAN_DATA", str(tmp_path / "data"))
    records = compute(tmp_path)
    if request.config.getoption("--update-golden"):
        RECORDS.write_text("".join(json.dumps(strip(r)) + "\n" for r in records))
        pytest.skip(f"rewrote {RECORDS}")
    expected = [json.loads(line) for line in RECORDS.read_text().splitlines()]
    assert len(records) == len(expected)
    for k, (got, want) in enumerate(zip(records, expected)):
        got = strip(got)
        changed = sorted(c for c in got.keys() | want.keys()
                         if c not in got or c not in want or not same(got[c], want[c]))
        if changed:
            pytest.fail(f"Golden record {k + 1} ({want.get('rule')}, {want.get('init_name')}, "
                        f"seed {want.get('seed')}) differs in: {', '.join(changed)}. See this "
                        f"file's docstring for what to do.")
