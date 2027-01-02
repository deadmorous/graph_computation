"""Query presets: a title, SQL and optionally filters, sort and hidden columns.

Built-in presets are below; the user's own are files `$CA_GOLD_PAN_DATA/queries/<name>.yaml`
(shared by sharing the files):

    title: Gliders, by texture
    sql: |
      SELECT * FROM runs_marked WHERE scan IN $scans
    filters: [moving_structures ~ glider, mean(activity) > 0.05]
    sort: [{field: texture, dir: asc}]
    hidden: [rule_canonical, init_hash]     # without it, the global choice of the UI

`$scans` in the SQL stands for the current scan set as an SQL list, e.g. `('a', 'b')`: the
scans chosen last in the web UI, the `--scan` options of `ca_gold_pan sql --preset`
(vibes/000010). `$scan` stands for one scan's name (an SQL string) and needs a set of exactly
one. See vibes/000003_scanner-plan.md, "M5.1".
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
SCANS_RE = re.compile(r"\$scans\b")


class PresetError(ValueError):
    pass


def sql_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def sql_list(names: list[str]) -> str:
    """Scan names as an SQL list, `('a', 'b')`."""
    return "(" + ", ".join(sql_string(n) for n in names) + ")"


def substitute_scans(sql: str, scans: list[str] | str | None, what: str = "The query") -> str:
    """`$scans` and `$scan` of `sql` replaced by the scan set (see the module's doc)."""
    if isinstance(scans, str):
        scans = [scans]
    scans = list(dict.fromkeys(scans or []))
    if SCANS_RE.search(sql):
        if not scans:
            raise PresetError(f"{what} needs scans (it uses $scans)")
        sql = SCANS_RE.sub(lambda m: sql_list(scans), sql)
    if SCAN_RE.search(sql):
        if len(scans) != 1:
            raise PresetError(f"{what} needs exactly one scan (it uses $scan), "
                              f"not {len(scans)}")
        sql = SCAN_RE.sub(lambda m: sql_string(scans[0]), sql)
    return sql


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
        """Whether the SQL uses `$scans` or `$scan`."""
        return bool(SCANS_RE.search(self.sql) or SCAN_RE.search(self.sql))

    @property
    def uses_one_scan(self) -> bool:
        return bool(SCAN_RE.search(self.sql))

    def sql_for(self, scans: list[str] | str | None) -> str:
        """The SQL with `$scans` and `$scan` replaced (a list of scan names, or one name)."""
        return substitute_scans(self.sql, scans, f"Preset '{self.name}'")

    def to_json(self) -> dict:
        return {"name": self.name, "title": self.title, "sql": self.sql,
                "filters": self.filters, "sort": self.sort, "hidden": self.hidden,
                "builtin": self.builtin, "uses_scan": self.uses_scan,
                "uses_one_scan": self.uses_one_scan}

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
    Preset("all", "All runs of the scans", "SELECT * FROM runs_marked WHERE scan IN $scans"),
    Preset("unmarked", "Unmarked runs, random order (stable)",
           "SELECT * FROM runs_marked WHERE scan IN $scans AND mark_count IS NULL\n"
           "ORDER BY hash(run_index, 'review')"),
    Preset("review", "Review: stratified (unmarked)",
           "-- A few unmarked runs of every stratum: rank 1 of each stratum first, then rank 2, ...\n"
           "SELECT * EXCLUDE (stratum_rank) FROM (\n"
           "  SELECT *, row_number() OVER (\n"
           "      PARTITION BY state_count, count_self, init_recipe, floor(nochange_share * 5),\n"
           "                   activity_band(tail_mean(activity, 0.25))\n"
           "      ORDER BY hash(run_index, 'review')) AS stratum_rank\n"
           "  FROM runs_marked WHERE scan IN $scans AND mark_count IS NULL)\n"
           "ORDER BY stratum_rank, hash(run_index, 'review')"),
    Preset("tagged", "Tagged runs",
           "SELECT * FROM runs_marked WHERE scan IN $scans AND mark_count IS NOT NULL\n"
           "ORDER BY scan, run_index"),
    Preset("commented", "Runs with comments",
           "SELECT * FROM runs_marked WHERE scan IN $scans AND comment IS NOT NULL"),
    Preset("unscanned", "Marked trajectories without a scan run (e.g. after Show at size)",
           "SELECT * FROM runs_marked WHERE scan IS NULL ORDER BY trajectory"),
    Preset("observed", "Runs with related observations (other sizes, steps)",
           "SELECT * FROM runs_marked WHERE scan IN $scans AND observations IS NOT NULL"),
    Preset("not-frozen-not-noise", "Not frozen, not noise",
           "SELECT * FROM runs_marked WHERE scan IN $scans\n"
           "  AND NOT is_frozen(activity) AND NOT is_noise(state_entropy, spatial_corr_d1)"),
    Preset("most-active", "Most active",
           "SELECT * FROM runs_marked WHERE scan IN $scans\nORDER BY activity_mean DESC"),
    Preset("rules", "Rules: run counts, tags, features (per-rule table; a row lists its runs)",
           "-- The per-rule table (view rules): what happened to each rule's runs, the tags of\n"
           "-- its runs, and some features from its table alone (all: SELECT * FROM rules;\n"
           "-- features appear after `ca_gold_pan scan rules <scan>`; see doc/rule-features.md)\n"
           "SELECT scan, rule,\n"
           "       COLUMNS(lambda c: c IN ('runs', 'runs_kept', 'runs_dull', 'runs_stopped')\n"
           "                         OR c LIKE 'dull\\_%' ESCAPE '\\'),\n"
           "       t.tags,\n"
           "       COLUMNS(lambda c: c IN ('analysis', 'rule_nochange', 'rule_monotone', 'uniform_fixed',\n"
           "                               'uniform_period_lcm', 'mf_memory_max', 'mf_activity_min',\n"
           "                               'mf_activity_norm_min', 'tiles_still_share',\n"
           "                               'tiles_periodic_share')),\n"
           "       state_count, count_self, rule_slot\n"
           "FROM rules r\n"
           "LEFT JOIN (SELECT rule AS tag_rule,\n"
           "                  nullif(list_sort(list_distinct(flatten(list(tags)))), []) AS tags\n"
           "           FROM runs_marked WHERE scan IN $scans OR scan IS NULL GROUP BY rule) t\n"
           "  ON t.tag_rule = r.rule\n"
           "WHERE scan IN $scans\n"
           "ORDER BY scan, rule_slot"),
    Preset("ships", "Ships of island stages: one row per rule and ship (ship opens the playground)",
           "-- Ships found by the pre-runs of island stages (vibe 000014, A4): one row per rule and ship\n"
           "-- (stage1_island_ships of the per-rule table: of all islands, kept or not), the ship as an\n"
           "-- island code (a link: the ship alone in the playground), its period and speed (from runs\n"
           "-- of islands with this ship alone), and the runs with it: how many, how many kept, how they\n"
           "-- ended. A row opens the first run with the ship, a kept one if there is one. (The island\n"
           "-- columns are read through JSON, so that scans without island stages give no rows.)\n"
           "WITH ships AS (\n"
           "  SELECT scan, rule, unnest(from_json(\n"
           "           to_json(struct_pack(*COLUMNS('^stage1_island_ships$|^scan$'))) -> '$.stage1_island_ships',\n"
           "           '[\"VARCHAR\"]')) AS ship\n"
           "  FROM rules WHERE scan IN $scans),\n"
           "island_runs AS (\n"
           "  SELECT scan, rule, run_index, dull_reason,\n"
           "         to_json(struct_pack(*COLUMNS('^island_(outcome|period|dx|dy|ships)$|^scan$'))) AS j\n"
           "  FROM runs_all WHERE scan IN $scans),\n"
           "with_ship AS (\n"
           "  SELECT scan, rule, run_index, dull_reason, j ->> '$.island_outcome' AS island_outcome,\n"
           "         (j ->> '$.island_period')::BIGINT AS island_period,\n"
           "         (j ->> '$.island_dx')::BIGINT AS island_dx, (j ->> '$.island_dy')::BIGINT AS island_dy,\n"
           "         len(list_distinct(from_json(j -> '$.island_ships', '[\"VARCHAR\"]'))) AS ships,\n"
           "         unnest(from_json(j -> '$.island_ships', '[\"VARCHAR\"]')) AS ship\n"
           "  FROM island_runs WHERE j ->> '$.island_ships' IS NOT NULL)\n"
           "SELECT s.scan,\n"
           "       coalesce(min(r.run_index) FILTER (WHERE r.dull_reason IS NULL), min(r.run_index))\n"
           "         AS run_index,\n"
           "       s.rule, s.ship, split_part(s.ship, ':', 2) AS box,\n"
           "       any_value(r.island_period) FILTER (WHERE r.ships = 1) AS period,\n"
           "       any_value(greatest(abs(r.island_dx), abs(r.island_dy)) / r.island_period)\n"
           "         FILTER (WHERE r.ships = 1) AS speed,\n"
           "       count(DISTINCT r.run_index) AS runs,\n"
           "       count(DISTINCT r.run_index) FILTER (WHERE r.dull_reason IS NULL) AS kept,\n"
           "       list_sort(list_distinct(list(coalesce(r.dull_reason, 'kept')))) AS ended,\n"
           "       list_sort(list_distinct(list(r.island_outcome))) AS outcomes\n"
           "FROM ships s LEFT JOIN with_ship r ON r.scan = s.scan AND r.rule = s.rule AND r.ship = s.ship\n"
           "GROUP BY s.scan, s.rule, s.ship\n"
           "ORDER BY s.scan, run_index"),
    Preset("rules-from-runs", "One row per rule, from its stored runs (a row lists its runs)",
           "SELECT rule, any_value(rule_origin) AS origin, count(*) AS runs,\n"
           "       max(activity_mean) AS max_activity,\n"
           "       list_sort(list_distinct(flatten(list(tags)))) AS tags\n"
           "FROM runs_marked WHERE scan IN $scans GROUP BY rule"),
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


class ScanSets:
    """Named sets of scans for the web UI (vibes/000010): `<data dir>/scan_sets.yaml`, a
    mapping `name: [scan, ...]`."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else data_dir()

    @property
    def path(self) -> Path:
        return self.root / "scan_sets.yaml"

    def all(self) -> dict[str, list[str]]:
        if not self.path.exists():
            return {}
        data = yaml.safe_load(self.path.read_text()) or {}
        if not isinstance(data, dict) or not all(
                isinstance(v, list) and all(isinstance(x, str) for x in v) for v in data.values()):
            raise PresetError(f"{self.path}: expected a mapping of names to lists of scans")
        return {str(k): list(v) for k, v in data.items()}

    def _write(self, sets: dict[str, list[str]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".scan_sets.", suffix=".tmp")
        with os.fdopen(fd, "w") as out:
            out.write("# Named sets of scans for the web UI (ca_gold_pan ui, the scans page)\n")
            if sets:
                out.write(yaml.safe_dump(dict(sorted(sets.items())), sort_keys=False,
                                         default_flow_style=None, width=100))
        os.replace(tmp, self.path)

    def save(self, name: str, scans: list[str]) -> None:
        if not NAME_RE.match(name):
            raise PresetError(f"Invalid set name '{name}': a-z, 0-9, '_' and '-', "
                              "starting with a letter or digit")
        scans = list(dict.fromkeys(s.strip() for s in scans if s.strip()))
        if not scans:
            raise PresetError("A scan set needs at least one scan")
        sets = self.all()
        sets[name] = scans
        self._write(sets)

    def delete(self, name: str) -> None:
        sets = self.all()
        if name not in sets:
            raise PresetError(f"No scan set '{name}'")
        del sets[name]
        self._write(sets)
