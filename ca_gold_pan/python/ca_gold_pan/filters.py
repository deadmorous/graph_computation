"""Filters on query results: short texts such as `activity_mean > 0.1`, `tags ~ glider`
or `mean(activity) < 0.3`, applied as `SELECT * FROM (<query>) WHERE ...`.

Syntax: `[reduction(]column[)] operator [value]` or `column[n] operator [value]`.
- numbers: `= != < <= > >=`;
- text: `~` and `!~` (regular expression, case-insensitive), `=`, `!=`;
- booleans: `=`, `!=` with `true` or `false`;
- any column: `is null`, `not null` (no value);
- lists of text (tags): `~` and `=` hold if any element matches, `!~` and `!=` if none
  does (`texture ~ maze`, `tags = seen`);
- series (lists of numbers) need a reduction to one number first: see `REDUCTIONS` (catalog
  macros, usable in `ca_gold_pan sql` too), or an element: `column[n]`, 1-based, negative
  from the end (`lag_activity[2]`, `activity[-1]`).

Columns are checked against the query's columns and values are passed as parameters, so a
filter can't change the query in other ways. Used by the web UI, presets and `sql --filter`.
See vibes/000003_scanner-plan.md, "M5.1 in detail".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import duckdb

REDUCTIONS = {
    "min": "series_min", "max": "series_max", "mean": "series_mean", "std": "series_std",
    "first": "series_first", "last": "series_last", "trend": "series_trend",
    "vn": "von_neumann",
}
NUMERIC_OPS = ("=", "!=", "<", "<=", ">", ">=")
TEXT_OPS = ("~", "!~", "=", "!=")
BOOL_OPS = ("=", "!=")
NULL_OPS = ("is null", "not null")

_FILTER_RE = re.compile(
    r"^\s*(?:(?P<reduce>[a-z]+)\s*\(\s*(?P<rcol>\w+)\s*\)|(?P<col>\w+)(?:\s*\[\s*(?P<index>[+-]?\d+)\s*\])?)\s*"
    r"(?P<op>is\s+not\s+null|is\s+null|not\s+null|!=|<=|>=|!~|=|<|>|~)\s*(?P<value>.*?)\s*$",
    re.IGNORECASE)
_NUMERIC_TYPE_RE = re.compile(r"^(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|UTINYINT|USMALLINT|"
                              r"UINTEGER|UBIGINT|UHUGEINT|FLOAT|DOUBLE|DECIMAL.*)$")


class FilterError(ValueError):
    pass


@dataclass(frozen=True)
class Filter:
    column: str
    op: str
    value: str = ""
    reduce: str | None = None
    index: int | None = None     # an element of a list: 1-based, negative from the end

    @property
    def subject(self) -> str:
        if self.index is not None:
            return f"{self.column}[{self.index}]"
        return f"{self.reduce}({self.column})" if self.reduce else self.column

    def __str__(self) -> str:
        return f"{self.subject} {self.op}" + (f" {self.value}" if self.value else "")


def parse_filter(text: str) -> Filter:
    m = _FILTER_RE.match(text)
    if not m:
        raise FilterError(f"Filter '{text}': expected [reduction(]column[)] operator value "
                          "or column[n] operator value, e.g. activity_mean > 0.1, "
                          "mean(activity) < 0.3, lag_activity[2] < 0.01, rule ~ ^3n")
    op = " ".join(m["op"].lower().split())
    op = "not null" if op == "is not null" else op
    value = m["value"]
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    reduce = m["reduce"].lower() if m["reduce"] else None
    if reduce is not None and reduce not in REDUCTIONS:
        raise FilterError(f"Filter '{text}': unknown reduction '{reduce}'; known: "
                          + ", ".join(REDUCTIONS))
    if op in NULL_OPS and value:
        raise FilterError(f"Filter '{text}': '{op}' takes no value")
    if op not in NULL_OPS and value == "":
        raise FilterError(f"Filter '{text}': a value is missing")
    index = int(m["index"]) if m["index"] is not None else None
    if index == 0:
        raise FilterError(f"Filter '{text}': elements count from 1 (or from -1 at the end)")
    return Filter(m["rcol"] or m["col"], op, value, reduce, index)


def _kind(sql_type: str) -> str:
    if sql_type.endswith("]"):
        return "list"
    if sql_type == "BOOLEAN":
        return "bool"
    if sql_type == "VARCHAR":
        return "text"
    if _NUMERIC_TYPE_RE.match(sql_type):
        return "number"
    return "other"


def where_clause(filters: list[Filter], columns: dict[str, str]) -> tuple[str, list]:
    """The WHERE condition (filters joined by AND) and its parameters, for a result with
    `columns` (name -> DuckDB type)."""
    conditions, params = [], []
    for f in filters:
        if f.column not in columns:
            raise FilterError(f"Filter '{f}': the result has no column '{f.column}'")
        col_type = columns[f.column]
        kind = _kind(col_type)
        subject = '"' + f.column.replace('"', '""') + '"'
        if f.reduce:
            if kind != "list":
                raise FilterError(f"Filter '{f}': {f.reduce}() reduces a series, and "
                                  f"{f.column} is {columns[f.column]}")
            subject, kind = f"{REDUCTIONS[f.reduce]}({subject})", "number"
        elif f.index is not None:
            if kind != "list":
                raise FilterError(f"Filter '{f}': [n] takes an element of a list, and "
                                  f"{f.column} is {columns[f.column]}")
            col_type = col_type[:-2]
            subject, kind = f"{subject}[{f.index}]", _kind(col_type)
        if f.op in NULL_OPS:
            conditions.append(f"{subject} IS {'NOT ' if f.op == 'not null' else ''}NULL")
            continue
        if kind == "list" and _kind(col_type[:-2]) == "text":
            if f.op not in TEXT_OPS:
                raise FilterError(f"Filter '{f}': lists of text take {' '.join(TEXT_OPS)} "
                                  "(any element; with ! none)")
            if f.op in ("~", "!~"):
                try:
                    re.compile(f.value)
                except re.error as e:
                    raise FilterError(f"Filter '{f}': bad regular expression: {e}") from None
                test = "lambda x: regexp_matches(x, ?, 'i')"
            else:
                test = "lambda x: x = ?"
            conditions.append(("NOT " if f.op.startswith("!") else "")
                              + f"coalesce(len(list_filter({subject}, {test})) > 0, false)")
            params.append(f.value)
            continue
        if kind == "list":
            raise FilterError(f"Filter '{f}': {f.column} is a series; reduce it first, e.g. "
                              f"mean({f.column}) {f.op} {f.value} (reductions: "
                              + ", ".join(REDUCTIONS) + f"), or take an element: {f.column}[1]")
        if kind == "number":
            if f.op not in NUMERIC_OPS:
                raise FilterError(f"Filter '{f}': numbers take {' '.join(NUMERIC_OPS)}")
            try:
                value = float(f.value)
            except ValueError:
                raise FilterError(f"Filter '{f}': '{f.value}' is not a number") from None
            conditions.append(f"{subject} {f.op} ?")
            params.append(value)
        elif kind == "text":
            if f.op not in TEXT_OPS:
                raise FilterError(f"Filter '{f}': text takes {' '.join(TEXT_OPS)}")
            if f.op in ("~", "!~"):
                try:
                    re.compile(f.value)
                except re.error as e:
                    raise FilterError(f"Filter '{f}': bad regular expression: {e}") from None
                conditions.append(("NOT " if f.op == "!~" else "")
                                  + f"coalesce(regexp_matches({subject}, ?, 'i'), false)")
            else:
                conditions.append(f"{subject} {f.op} ?")
            params.append(f.value)
        elif kind == "bool":
            if f.op not in BOOL_OPS or f.value.lower() not in ("true", "false"):
                raise FilterError(f"Filter '{f}': booleans take = or != with true or false")
            conditions.append(f"{subject} {f.op} ?")
            params.append(f.value.lower() == "true")
        else:
            if f.op not in NUMERIC_OPS:
                raise FilterError(f"Filter '{f}': {col_type} takes "
                                  + " ".join(NUMERIC_OPS))
            conditions.append(f"{subject} {f.op} CAST(? AS {col_type})")
            params.append(f.value)
    return " AND ".join(conditions), params


def apply(con: duckdb.DuckDBPyConnection, sql: str, filters: list[Filter | str],
          params: list | None = None) -> tuple[str, list | None]:
    """The query with the filters applied, and its parameters."""
    filters = [f if isinstance(f, Filter) else parse_filter(f) for f in filters]
    if not filters:
        return sql, params
    if isinstance(params, dict):
        raise FilterError("Filters can't be combined with named parameters")
    sql = sql.strip().rstrip(";").strip()
    try:
        rel = con.sql(sql, params=params)
    except duckdb.Error as e:
        raise FilterError(str(e)) from None
    if rel is None:
        raise FilterError("Filters need a query with a result (SELECT ...)")
    where, filter_params = where_clause(filters, dict(zip(rel.columns,
                                                          (str(t) for t in rel.types))))
    return f"SELECT * FROM (\n{sql}\n) AS filtered WHERE {where}", (params or []) + filter_params
