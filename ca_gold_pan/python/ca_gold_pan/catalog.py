"""The catalog: SQL views over the data directory, and paginated queries on them.

`ca_gold_pan/sql/catalog.sql` is a template; `render()` fills in the data directory's paths,
empty typed sources where files don't exist yet, and the aspect columns from the vocabulary,
then appends `$CA_GOLD_PAN_DATA/local.sql` (the user's own views and macros) if present.
Every connection runs it fresh, so new scans, units and marks are always seen.
`write_db()` writes the same views into a DuckDB database file for outside tools.

This module, with `labels`, is the backend of the `sql`, `catalog`, `mark` and `marks`
commands and of a future GUI: `query()` returns one page of a result with its total count.
See vibes/000003_scanner-plan.md, "M4 in detail".
"""

from __future__ import annotations

import datetime
import decimal
import math
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from ca_gold_pan import columns as columns_mod
from ca_gold_pan import filters as filters_mod
from ca_gold_pan.labels import ASPECT_KEYS, Labels
from ca_gold_pan.store import data_dir

TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "sql" / "catalog.sql"

SQL_TYPES = {"str": "VARCHAR", "bool": "BOOLEAN", "i64": "BIGINT", "u64": "UBIGINT",
             "f64": "DOUBLE"}
# The keys of spec.json the catalog reads (others are ignored).
SPEC_COLUMNS = {
    "name": "VARCHAR", "description": "VARCHAR", "flip_sym": "VARCHAR",
    "rule_blocks": 'STRUCT(kind VARCHAR, codes VARCHAR[], "first" HUGEINT, "last" HUGEINT)[]',
    "recipes": "JSON[]", "sizes": "BIGINT[][]", "seeds": "UBIGINT[]",
    "protocol": "STRUCT(steps BIGINT, time_bins BIGINT, metrics VARCHAR[])",
    "unit_slots": "BIGINT",
}
LOG_COLUMNS = {"time": "TIMESTAMPTZ", "event": "VARCHAR", "code_version": "VARCHAR",
               "unit": "BIGINT", "runs": "BIGINT", "dull": "BIGINT", "clean": "BOOLEAN",
               "expected_runs": "BIGINT", "expected_exact": "BOOLEAN"}
# As read from the CSV files; the views split `tags` into a list.
MARK_SQL_COLUMNS = {"target": "VARCHAR", "aspect": "VARCHAR", "tags": "VARCHAR",
                    "author": "VARCHAR", "time": "TIMESTAMPTZ", "run": "VARCHAR",
                    "step": "BIGINT"}
COMMENT_SQL_COLUMNS = {"target": "VARCHAR", "author": "VARCHAR", "time": "TIMESTAMPTZ",
                       "run": "VARCHAR", "text": "VARCHAR"}
DEFAULT_PAGE_SIZE = 50


def sql_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _struct(columns: dict[str, str]) -> str:
    return "{" + ", ".join(f"{sql_string(k)}: {sql_string(v)}" for k, v in columns.items()) + "}"


def _empty(columns: dict[str, str]) -> str:
    """A source with the given columns and no rows."""
    cols = ", ".join(f'NULL::{t} AS "{name}"' for name, t in columns.items())
    return f"(SELECT {cols} WHERE false)"


def run_columns(registry: columns_mod.Registry | None = None) -> dict[str, str]:
    """Columns of `runs` when no scan has written anything yet: every active column."""
    from ca_gold_pan.scan import RECORD_SPEC_COLUMNS, SCAN_COLUMNS
    registry = registry or columns_mod.load()
    names = list(SCAN_COLUMNS) + list(RECORD_SPEC_COLUMNS) + [
        c.name for c in registry.columns if c.status == "active" and c.metric is not None]
    result = {}
    for name in names:
        c = registry.by_name[name]
        t = SQL_TYPES[c.type]
        result[name] = t if c.shape == "scalar" else t + "[]"
    return result


class Catalog:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else data_dir()
        self.labels = Labels(self.root / "labels")

    @property
    def scans_dir(self) -> Path:
        return self.root / "scans"

    @property
    def local_sql_path(self) -> Path:
        return self.root / "local.sql"

    def render(self) -> str:
        """The catalog's SQL for the current state of the data directory."""
        scans = self.scans_dir.resolve()
        if "*" in str(scans) or "?" in str(scans) or "[" in str(scans):
            raise ValueError(f"The data directory's path must not contain * ? [: {scans}")
        has_units = any(scans.glob("*/units/u*.parquet"))
        has_specs = any(scans.glob("*/spec.json"))
        has_logs = any(scans.glob("*/log.jsonl"))
        units_glob = sql_string(f"{scans}/*/units/u*.parquet")

        runs = (f"read_parquet({units_glob}, union_by_name = true)" if has_units
                else _empty(run_columns()))
        dull_glob = sql_string(f"{scans}/*/dull/u*.parquet")
        dull = (f"read_parquet({dull_glob}, union_by_name = true)"
                if any(scans.glob("*/dull/u*.parquet"))
                else _empty({**run_columns(), "dull_reason": "VARCHAR", "dull_step": "BIGINT"}))
        rules_glob = sql_string(f"{scans}/*/rules/u*.parquet")
        rules = (f"read_parquet({rules_glob}, union_by_name = true)"
                 if any(scans.glob("*/rules/u*.parquet"))
                 else _empty({"scan": "VARCHAR", "unit": "BIGINT", "rule_slot": "BIGINT",
                              "rule": "VARCHAR", "rule_canonical": "VARCHAR",
                              "rule_flipped": "BOOLEAN", "rule_family": "VARCHAR",
                              "rule_index": "UBIGINT", "rule_origin": "VARCHAR",
                              "runs": "BIGINT", "runs_kept": "BIGINT", "runs_dull": "BIGINT",
                              "runs_stopped": "BIGINT", "analysis": "VARCHAR",
                              "code_version": "VARCHAR"}))
        spec = (f"read_json({sql_string(f'{scans}/*/spec.json')}, filename = true, "
                f"columns = {_struct(SPEC_COLUMNS)})" if has_specs
                else _empty({"filename": "VARCHAR", **SPEC_COLUMNS}))
        log = (f"read_json({sql_string(f'{scans}/*/log.jsonl')}, filename = true, "
               f"format = 'newline_delimited', columns = {_struct(LOG_COLUMNS)})" if has_logs
               else _empty({"filename": "VARCHAR", **LOG_COLUMNS}))
        units = f"glob({units_glob})"

        aspects = self.labels.aspects()
        rows = ", ".join("(" + ", ".join(sql_string(str(v)) for v in a.to_json().values()) + ")"
                         for a in aspects)
        names = ", ".join(ASPECT_KEYS)
        aspects_source = f"(VALUES {rows}) AS t({names})"

        def csv_source(path: Path, columns: dict[str, str]) -> str:
            path = path.resolve()
            return (f"read_csv({sql_string(str(path))}, header = true, auto_detect = false, "
                    f"delim = ',', quote = '\"', escape = '\"', "
                    f"columns = {_struct(columns)})" if path.exists() else _empty(columns))

        def sql_list(values) -> str:
            return "[" + ", ".join(sql_string(v) for v in values) + "]::VARCHAR[]"

        glossary = self.labels.glossary()
        glossary_source = (
            "(VALUES " + ", ".join(
                f"({sql_string(e.tag)}, {sql_string(e.doc)}, {sql_string(e.aspect)}, "
                f"{sql_list(e.see_also)}, {sql_list(e.renamed_from)})" for e in glossary)
            + ") AS t(tag, doc, aspect, see_also, renamed_from)" if glossary
            else _empty({"tag": "VARCHAR", "doc": "VARCHAR", "aspect": "VARCHAR",
                         "see_also": "VARCHAR[]", "renamed_from": "VARCHAR[]"}))
        named = [(r.id, r.name) for r in self.labels.store.list() if r.name]
        recipe_names_source = (
            "(VALUES " + ", ".join(f"({sql_string(i)}, {sql_string(n)})" for i, n in named)
            + ") AS t(id, name)" if named else _empty({"id": "VARCHAR", "name": "VARCHAR"}))
        marks = csv_source(self.labels.marks_path, MARK_SQL_COLUMNS)
        comments = csv_source(self.labels.comments_path, COMMENT_SQL_COLUMNS)
        active = [a.name for a in aspects if a.status == "active"]
        aspect_columns = "".join(
            f"\n       list_sort(list_distinct(flatten(list(tags) FILTER "
            f"(aspect = {sql_string(a)} AND step IS NULL)))) AS \"{a}\"," for a in active)

        text = TEMPLATE_PATH.read_text()
        for key, value in {"runs_source": runs, "dull_source": dull, "rules_source": rules, "spec_source": spec, "log_source": log,
                           "units_source": units, "aspects_source": aspects_source,
                           "glossary_source": glossary_source,
                           "recipe_names_source": recipe_names_source,
                           "marks_source": marks, "comments_source": comments,
                           "aspect_columns": aspect_columns}.items():
            text = text.replace("{{" + key + "}}", value)
        if re.search(r"\{\{[a-z_]+\}\}", text):
            raise RuntimeError(f"Unfilled placeholder in {TEMPLATE_PATH}")
        if self.local_sql_path.exists():
            text += (f"\n-- ---- {self.local_sql_path}\n\n" + self.local_sql_path.read_text())
        return text

    def connect(self, database: str = ":memory:") -> duckdb.DuckDBPyConnection:
        """A connection with the catalog's views and macros."""
        con = duckdb.connect(database)
        try:
            con.execute(self.render())
        except duckdb.Error as e:
            con.close()
            raise ValueError(f"The catalog failed to load (check {self.local_sql_path} if "
                             f"you have one): {e}") from None
        return con

    def write_db(self, path: Path, force: bool = False) -> None:
        """Writes a DuckDB database file with the catalog (a generated file: regenerate it
        when the vocabulary or the code changes)."""
        path = Path(path)
        if path.exists() and not force:
            raise ValueError(f"{path} exists; give --force to overwrite it")
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            self.connect(str(tmp)).close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
            Path(str(tmp) + ".wal").unlink(missing_ok=True)


@dataclass
class Page:
    """One page of a query result."""
    columns: list[str]
    types: list[str]
    rows: list[tuple]
    total: int          # rows of the whole result
    offset: int         # index of the page's first row in the whole result
    limit: int | None   # page size; None: all rows
    relation: duckdb.DuckDBPyRelation | None = field(default=None, repr=False)

    @property
    def first(self) -> int:
        """1-based number of the first row shown (0 if none)."""
        return self.offset + 1 if self.rows else 0

    @property
    def last(self) -> int:
        return self.offset + len(self.rows)

    def to_json(self) -> dict:
        return {"columns": [{"name": n, "type": t} for n, t in zip(self.columns, self.types)],
                "rows": [[json_value(v) for v in row] for row in self.rows],
                "total": self.total, "offset": self.offset, "limit": self.limit}


def json_value(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (bytes, uuid.UUID, datetime.timedelta)):
        return str(value)
    return value


# An ORDER BY anywhere in a query (its own order, or one of a window or an aggregate, which
# then leaves the order as it is).
_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)


def _tiebreak(rel: duckdb.DuckDBPyRelation) -> str:
    """Extra ORDER BY keys making an order total, so that pages and the run view's j / k
    agree however DuckDB sorts rows that tie on the user's keys (its sort is not stable):
    the run key (scan, run_index) if the result has it, otherwise every scalar column."""
    names = list(rel.columns)
    if "scan" in names and "run_index" in names:
        keys = ["scan", "run_index"]
    else:
        keys = [n for n, t in zip(names, rel.types)
                if not str(t).endswith("]") and not str(t).startswith(("STRUCT", "MAP", "UNION"))]
    quoted = ['"' + k.replace('"', '""') + '"' for k in keys]
    return ", ".join(f"{q} ASC NULLS LAST" for q in quoted) or "1"


def query(con: duckdb.DuckDBPyConnection, sql: str, params: list | dict | None = None,
          order_by: str | None = None, offset: int = 0,
          limit: int | None = DEFAULT_PAGE_SIZE, filters: list | None = None) -> Page:
    """One page of a query's result: rows [offset, offset + limit) (all from offset if limit
    is None), after applying `filters` (see `filters`) and ordering by `order_by` (a SQL
    ORDER BY list) if given, else, for a query without any ORDER BY, by the run key (scan,
    run_index) or every scalar column (a total order, so that pages agree), and the total
    row count. A statement without a result (CREATE,
    SET, ...) gives an empty page."""
    if offset < 0 or (limit is not None and limit < 1):
        raise ValueError("offset must be >= 0 and the page size positive")
    if filters:
        sql, params = filters_mod.apply(con, sql, filters, params)
    try:
        rel = con.sql(sql, params=params)
        if rel is None:
            return Page([], [], [], 0, 0, limit)
        if order_by:
            rel = rel.order(f"{order_by}, {_tiebreak(rel)}")
        elif not _ORDER_BY.search(sql):
            # No order at all: DuckDB returns rows in any order (parallel scans), so pages
            # and the run view's j / k would disagree; order by the tiebreak keys alone.
            rel = rel.order(_tiebreak(rel))
        total = rel.count("*").fetchall()[0][0]
        page = rel.limit(limit, offset) if limit is not None else rel.limit(2**62, offset)
        rows = page.fetchall()
    except duckdb.Error as e:
        raise ValueError(str(e)) from None
    return Page(list(page.columns), [str(t) for t in page.types], rows, total, offset, limit,
                page)
