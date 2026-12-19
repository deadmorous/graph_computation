"""Query presets: a title, SQL and optionally filters, sort and hidden columns.

Built-in presets are below; the user's own are files `$CA_GOLD_PAN_DATA/queries/<name>.yaml`
(shared by sharing the files):

    title: Gliders, by texture
    sql: |
      SELECT * FROM runs_marked WHERE scan = $scan
    filters: [moving_structures ~ glider, mean(activity) > 0.05]
    sort: [{field: texture, dir: asc}]
    hidden: [rule_canonical, init_hash]     # without it, the global choice of the UI

`$scan` in the SQL stands for a scan's name (as an SQL string): the scan opened last in the
web UI, `--scan` of `ca_gold_pan sql --preset`. See vibes/000003_scanner-plan.md, "M5.1".
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ca_gold_pan.filters import parse_filter
from ca_gold_pan.store import data_dir

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
KEYS = ("title", "sql", "filters", "sort", "hidden")
SCAN_RE = re.compile(r"\$scan\b")


class PresetError(ValueError):
    pass


def sql_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


@dataclass
class Preset:
    name: str
    title: str
    sql: str
    filters: list[str] = field(default_factory=list)
    sort: list[dict] = field(default_factory=list)    # [{field, dir: asc | desc}]
    hidden: list[str] | None = None
    builtin: bool = False

    @property
    def uses_scan(self) -> bool:
        return bool(SCAN_RE.search(self.sql))

    def sql_for(self, scan: str | None) -> str:
        """The SQL with `$scan` replaced."""
        if not self.uses_scan:
            return self.sql
        if not scan:
            raise PresetError(f"Preset '{self.name}' needs a scan (it uses $scan)")
        return SCAN_RE.sub(lambda m: sql_string(scan), self.sql)

    def to_json(self) -> dict:
        return {"name": self.name, "title": self.title, "sql": self.sql,
                "filters": self.filters, "sort": self.sort, "hidden": self.hidden,
                "builtin": self.builtin, "uses_scan": self.uses_scan}

    def to_yaml(self) -> str:
        data = {"title": self.title, "sql": self.sql.rstrip() + "\n"}
        if self.filters:
            data["filters"] = self.filters
        if self.sort:
            data["sort"] = self.sort
        if self.hidden is not None:
            data["hidden"] = self.hidden
        return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(str, lambda d, s: d.represent_scalar(
    "tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))


BUILTIN = [
    Preset("all", "All runs of the scan", "SELECT * FROM runs_marked WHERE scan = $scan"),
    Preset("unmarked", "Unmarked runs, random order (stable)",
           "SELECT * FROM runs_marked WHERE scan = $scan AND mark_count IS NULL\n"
           "ORDER BY hash(run_index, 'review')"),
    Preset("review", "Review: stratified (unmarked)",
           "-- A few unmarked runs of every stratum: rank 1 of each stratum first, then rank 2, ...\n"
           "SELECT * EXCLUDE (stratum_rank) FROM (\n"
           "  SELECT *, row_number() OVER (\n"
           "      PARTITION BY state_count, count_self, init_recipe, floor(nochange_share * 5),\n"
           "                   activity_band(tail_mean(activity, 0.25))\n"
           "      ORDER BY hash(run_index, 'review')) AS stratum_rank\n"
           "  FROM runs_marked WHERE scan = $scan AND mark_count IS NULL)\n"
           "ORDER BY stratum_rank, hash(run_index, 'review')"),
    Preset("tagged", "Tagged runs (latest first)",
           "SELECT * FROM runs_marked WHERE scan = $scan AND mark_count IS NOT NULL\n"
           "ORDER BY mark_time DESC"),
    Preset("commented", "Runs with comments",
           "SELECT * FROM runs_marked WHERE scan = $scan AND comment IS NOT NULL"),
    Preset("unscanned", "Marked trajectories without a scan run (e.g. after Show at size)",
           "SELECT * FROM runs_marked WHERE scan IS NULL ORDER BY mark_time DESC NULLS LAST"),
    Preset("observed", "Runs with related observations (other sizes, steps)",
           "SELECT * FROM runs_marked WHERE scan = $scan AND observations IS NOT NULL"),
    Preset("not-frozen-not-noise", "Not frozen, not noise",
           "SELECT * FROM runs_marked WHERE scan = $scan\n"
           "  AND NOT is_frozen(activity) AND NOT is_noise(state_entropy, spatial_corr_d1)"),
    Preset("most-active", "Most active",
           "SELECT * FROM runs_marked WHERE scan = $scan\nORDER BY activity_mean DESC"),
    Preset("rules", "One row per rule (summary)",
           "SELECT rule, any_value(rule_origin) AS origin, count(*) AS runs,\n"
           "       max(activity_mean) AS max_activity,\n"
           "       list_sort(list_distinct(flatten(list(tags)))) AS tags\n"
           "FROM runs_marked WHERE scan = $scan GROUP BY rule"),
    Preset("scans", "Scans", "SELECT * FROM scans"),
    Preset("marks", "Marks (current, one row per aspect, author and step)",
           "SELECT * FROM marks ORDER BY time DESC"),
    Preset("tags", "Tags in use (with the glossary; a row opens an example run)",
           "SELECT * FROM tag_vocabulary"),
    Preset("glossary", "Tag glossary", "SELECT * FROM glossary ORDER BY tag"),
]
for _p in BUILTIN:
    _p.builtin = True


def parse_preset(name: str, text: str, where: str) -> Preset:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise PresetError(f"{where}: {e}") from None
    if not isinstance(data, dict):
        raise PresetError(f"{where}: expected a mapping with keys {', '.join(KEYS)}")
    unknown = [k for k in data if k not in KEYS]
    if unknown:
        raise PresetError(f"{where}: unknown keys {', '.join(unknown)}; expected "
                          + ", ".join(KEYS))
    if not isinstance(data.get("sql"), str) or not data["sql"].strip():
        raise PresetError(f"{where}: 'sql' is required")
    return validated(Preset(name, str(data.get("title") or name), data["sql"],
                            data.get("filters") or [], data.get("sort") or [],
                            data.get("hidden")), where)


def validated(p: Preset, where: str) -> Preset:
    if not NAME_RE.match(p.name):
        raise PresetError(f"{where}: preset name '{p.name}': lower case letters, digits, "
                          "_ and -, at most 64")
    if not isinstance(p.filters, list) or not all(isinstance(f, str) for f in p.filters):
        raise PresetError(f"{where}: 'filters' is a list of texts")
    for f in p.filters:
        try:
            parse_filter(f)
        except ValueError as e:
            raise PresetError(f"{where}: {e}") from None
    if not isinstance(p.sort, list) or not all(
            isinstance(s, dict) and set(s) == {"field", "dir"} and isinstance(s["field"], str)
            and s["dir"] in ("asc", "desc") for s in p.sort):
        raise PresetError(f"{where}: 'sort' is a list of {{field: COLUMN, dir: asc | desc}}")
    if p.hidden is not None and (not isinstance(p.hidden, list)
                                 or not all(isinstance(h, str) for h in p.hidden)):
        raise PresetError(f"{where}: 'hidden' is a list of column names")
    return p


class Presets:
    """The built-in presets and those in `<data dir>/queries`."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else data_dir()

    @property
    def dir(self) -> Path:
        return self.root / "queries"

    def own(self) -> list[Preset]:
        if not self.dir.is_dir():
            return []
        return [parse_preset(f.stem, f.read_text(), str(f))
                for f in sorted(self.dir.glob("*.yaml"))]

    def all(self) -> list[Preset]:
        return BUILTIN + self.own()

    def get(self, name: str) -> Preset:
        path = self.dir / f"{name}.yaml"
        if NAME_RE.match(name) and path.is_file():
            return parse_preset(name, path.read_text(), str(path))
        for p in BUILTIN:
            if p.name == name:
                return p
        raise PresetError(f"No preset '{name}' (built-in: "
                          + ", ".join(p.name for p in BUILTIN) + f"; own: {self.dir})")

    def save(self, preset: Preset, overwrite: bool = False) -> Path:
        validated(preset, f"preset '{preset.name}'")
        path = self.dir / f"{preset.name}.yaml"
        if path.exists() and not overwrite:
            raise FileExistsError(f"Preset '{preset.name}' exists ({path})")
        self.dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=f".{preset.name}.", suffix=".tmp")
        with os.fdopen(fd, "w") as out:
            out.write(preset.to_yaml())
        os.replace(tmp, path)
        return path
