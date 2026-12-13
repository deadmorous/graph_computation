"""Labels: the aspect vocabulary and marks given to runs by people (and later AI raters).

Files (`$CA_GOLD_PAN_DATA/labels/`, kept apart from the recomputable scan data):

    aspects.yaml    the vocabulary: what can be marked (name, doc, zero, one, since, status)
    marks.csv       the marks: an append-only log, one mark per line

A mark is a value in [0, 1] of one aspect, given by an author to a **trajectory**
(`rule|init_recipe|WxH|seed`, `spec.Trajectory.key`): what is judged is the sequence of
frames, so a mark applies to every run of that trajectory in any scan. The run the mark was
given from (`scan:index`) is kept as provenance.

The log keeps history: the latest line per (target, aspect, author) is the current mark, and
a line with an empty value removes it. "Latest" is by `time` (microseconds); the writer keeps
times strictly increasing in file order, so SQL (catalog.sql) and Python agree. `compact()`
drops superseded and removed lines. See vibes/000003_scanner-plan.md, "M4 in detail".
"""

from __future__ import annotations

import contextlib
import csv
import datetime
import fcntl
import getpass
import io
import math
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterator

import yaml

from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore, data_dir

MARK_COLUMNS = ("target", "aspect", "value", "author", "time", "run", "note")
ASPECT_KEYS = ("name", "doc", "zero", "one", "since", "status")
ASPECT_STATUSES = ("active", "retired")
ASPECT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
AUTHOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]*$")
RUN_ID_RE = re.compile(r"^.+:\d+$")
# Names the catalog uses next to aspect columns (runs_marked, marks_wide).
RESERVED_NAMES = {"target", "trajectory", "state_count", "count_self", "mark_count",
                  "mark_authors", "mark_time", "mark_notes",
                  "nochange_share"}

DEFAULT_ASPECTS = """\
# The aspect vocabulary of marks (see ca_gold_pan/python/ca_gold_pan/labels.py).
# Each aspect: name (lower case, digits, _; it becomes a column), doc, zero and one (what
# the ends of the scale [0, 1] mean), since (date), status (active or retired; retired
# aspects keep old marks readable but take no new marks). Add aspects freely; never rename
# or delete one that has marks: retire it and add a new one.
- name: overall
  doc: How interesting the run is, all things considered.
  zero: Nothing to see (frozen, empty, uniform noise, a trivial cycle).
  one: Worth showing to someone.
  since: 2026-12-12
  status: active
- name: moving_structures
  doc: Localized structures that move (gliders, spaceships, travelling waves).
  zero: Nothing moves as a structure.
  one: Clear moving structures, many or long-lived.
  since: 2026-12-12
  status: active
- name: texture
  doc: Visual texture of the field (patterns, domains, fronts) beyond noise or uniformity.
  zero: Uniform, empty or plain noise.
  one: Rich, structured texture.
  since: 2026-12-12
  status: active
"""


class LabelsError(ValueError):
    pass


@dataclass(frozen=True)
class Aspect:
    name: str
    doc: str
    zero: str
    one: str
    since: str
    status: str

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in ASPECT_KEYS}


@dataclass(frozen=True)
class Mark:
    target: str
    aspect: str
    value: float | None     # None: the line removes the mark
    author: str
    time: str               # ISO 8601 with microseconds and offset
    run: str                # provenance: scan:index, or empty
    note: str

    @property
    def key(self) -> tuple[str, str, str]:
        return self.target, self.aspect, self.author

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in MARK_COLUMNS}


def default_author() -> str:
    author = os.environ.get("CA_GOLD_PAN_AUTHOR") or getpass.getuser()
    if not AUTHOR_RE.match(author):
        raise LabelsError(f"Invalid author name '{author}' (from $CA_GOLD_PAN_AUTHOR or the "
                          "login name): letters, digits, . _ @ -")
    return author


def parse_target(key: str) -> Trajectory:
    """A trajectory key `rule|init_recipe|WxH|seed` back to the trajectory."""
    parts = key.split("|")
    size = parts[2].split("x") if len(parts) == 4 else []
    try:
        if len(size) == 2 and all(p.isdigit() for p in size + [parts[3]]):
            return Trajectory.from_json({"rule": parts[0], "init_recipe": parts[1],
                                         "width": int(size[0]), "height": int(size[1]),
                                         "seed": int(parts[3])})
    except ValueError as e:
        raise LabelsError(f"Invalid target '{key}': {e}") from None
    raise LabelsError(f"Invalid target '{key}': expected rule|init_recipe|WxH|seed")


def parse_value(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not 0.0 <= value <= 1.0:
        raise LabelsError(f"Invalid mark value '{text}': expected a number in [0, 1]")
    return value


def format_value(value: float | None) -> str:
    return "" if value is None else repr(float(value))


def _parse_time(text: str) -> datetime.datetime:
    t = datetime.datetime.fromisoformat(text)
    if t.tzinfo is None:
        raise ValueError("no UTC offset")
    return t


class Labels:
    def __init__(self, root: Path | None = None, store: RecipeStore | None = None):
        self.root = Path(root) if root is not None else data_dir() / "labels"
        self._store = store

    @property
    def store(self) -> RecipeStore:
        if self._store is None:
            self._store = RecipeStore()
        return self._store

    @property
    def aspects_path(self) -> Path:
        return self.root / "aspects.yaml"

    @property
    def marks_path(self) -> Path:
        return self.root / "marks.csv"

    # ---- aspects

    def aspects_text(self) -> str:
        """The vocabulary's YAML: the file, or the default vocabulary if there is none yet."""
        return (self.aspects_path.read_text() if self.aspects_path.exists()
                else DEFAULT_ASPECTS)

    def aspects(self) -> list[Aspect]:
        return parse_aspects(self.aspects_text(), str(self.aspects_path))

    def aspect(self, name: str, for_writing: bool = True) -> Aspect:
        aspects = {a.name: a for a in self.aspects()}
        if name not in aspects:
            raise LabelsError(f"Unknown aspect '{name}'; known: {', '.join(aspects)} "
                              f"(the vocabulary is {self.aspects_path})")
        if for_writing and aspects[name].status != "active":
            raise LabelsError(f"Aspect '{name}' is retired: it takes no new marks")
        return aspects[name]

    def ensure_files(self) -> None:
        """Creates the labels directory, the default vocabulary and the marks header."""
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.aspects_path.exists():
            self.aspects_path.write_text(DEFAULT_ASPECTS)
        if not self.marks_path.exists():
            self.marks_path.write_text(",".join(MARK_COLUMNS) + "\n")

    # ---- marks

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """Exclusive access for writers (appends and compaction)."""
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def log(self) -> list[Mark]:
        """All lines of the log, in file order (strict: raises on a malformed line)."""
        marks, problems = self._read()
        if problems:
            raise LabelsError(f"{self.marks_path}: {problems[0]} (see `ca_gold_pan labels "
                              "check`)")
        return marks

    def _read(self) -> tuple[list[Mark], list[str]]:
        if not self.marks_path.exists():
            return [], []
        with self.marks_path.open(newline="") as f:
            rows = list(csv.reader(f))
        if not rows or tuple(rows[0]) != MARK_COLUMNS:
            return [], [f"line 1: the header must be {','.join(MARK_COLUMNS)}"]
        marks, problems = [], []
        for n, row in enumerate(rows[1:], start=2):
            if len(row) != len(MARK_COLUMNS):
                problems.append(f"line {n}: {len(row)} fields, expected {len(MARK_COLUMNS)}")
                continue
            d = dict(zip(MARK_COLUMNS, row))
            try:
                value = parse_value(d["value"]) if d["value"] != "" else None
            except LabelsError as e:
                problems.append(f"line {n}: {e}")
                continue
            marks.append(Mark(d["target"], d["aspect"], value, d["author"], d["time"],
                              d["run"], d["note"]))
        return marks, problems

    def current(self, marks: list[Mark] | None = None) -> list[Mark]:
        """The current marks: the latest line per (target, aspect, author), without removed
        ones, in the order of their lines."""
        marks = self.log() if marks is None else marks
        latest: dict[tuple[str, str, str], Mark] = {}
        for m in marks:
            latest.pop(m.key, None)     # re-insert: keeps the order of the latest lines
            latest[m.key] = m
        return [m for m in latest.values() if m.value is not None]

    def marks_of(self, target: str) -> list[Mark]:
        return [m for m in self.current() if m.target == target]

    def _check_new(self, target: str, aspect: str, author: str) -> None:
        trajectory = parse_target(target)
        self.aspect(aspect)
        if not AUTHOR_RE.match(author):
            raise LabelsError(f"Invalid author name '{author}'")
        if trajectory.init_recipe not in {r.id for r in self.store.list()}:
            raise LabelsError(f"Recipe {trajectory.init_recipe} of target '{target}' is not "
                              "in the store (a target needs the full id of a stored recipe)")

    def _append(self, marks: list[Mark]) -> list[Mark]:
        """Appends lines (under the lock), giving them times strictly after the last line."""
        with self.lock():
            self.ensure_files()
            log = self.log()
            last = max((_parse_time(m.time) for m in log), default=None)
            written = []
            for m in marks:
                t = datetime.datetime.now().astimezone()
                if last is not None and t <= last:
                    t = last + datetime.timedelta(microseconds=1)
                last = t
                written.append(replace(m, time=t.isoformat(timespec="microseconds")))
            buffer = io.StringIO()
            writer = csv.writer(buffer, lineterminator="\n")
            for m in written:
                writer.writerow([m.target, m.aspect, format_value(m.value), m.author, m.time,
                                 m.run, m.note])
            with self.marks_path.open("a", newline="") as f:
                f.write(buffer.getvalue())
            return written

    def set_marks(self, target: str, values: dict[str, float], run: str = "", note: str = "",
                  author: str | None = None,
                  notes: dict[str, str] | None = None) -> list[Mark]:
        """Sets (or changes) marks of aspects on a target; `notes` gives a note per aspect
        (instead of the same `note` for all)."""
        author = author or default_author()
        if not values:
            raise LabelsError("No marks given: expected ASPECT=VALUE")
        if run and not RUN_ID_RE.match(run):
            raise LabelsError(f"Invalid run id '{run}'")
        for aspect, value in values.items():
            self._check_new(target, aspect, author)
            parse_value(repr(value))
        if notes is not None:
            if note:
                raise LabelsError("Give either one note or a note per aspect")
            if set(notes) - set(values):
                raise LabelsError("A note needs a mark of its aspect: "
                                  + ", ".join(sorted(set(notes) - set(values))))
        return self._append([Mark(target, a, float(v), author, "", run,
                                  (notes or {}).get(a, "") if notes is not None else note)
                             for a, v in values.items()])

    def remove_marks(self, target: str, aspects: list[str], run: str = "", note: str = "",
                     author: str | None = None) -> list[Mark]:
        """Removes the author's current marks of aspects on a target."""
        author = author or default_author()
        current = {m.key for m in self.current()}
        for aspect in aspects:
            self.aspect(aspect, for_writing=False)
            if (target, aspect, author) not in current:
                raise LabelsError(f"No mark of '{aspect}' by {author} on {target}")
        return self._append([Mark(target, a, None, author, "", run, note) for a in aspects])

    def compact(self) -> tuple[int, int]:
        """Rewrites the log with only the current marks; returns (lines before, after)."""
        with self.lock():
            log = self.log()
            current = self.current(log)
            buffer = io.StringIO()
            writer = csv.writer(buffer, lineterminator="\n")
            writer.writerow(MARK_COLUMNS)
            for m in current:
                writer.writerow([m.target, m.aspect, format_value(m.value), m.author, m.time,
                                 m.run, m.note])
            if self.marks_path.exists():
                tmp = self.marks_path.with_suffix(".csv.tmp")
                tmp.write_text(buffer.getvalue())
                tmp.replace(self.marks_path)
            return len(log), len(current)

    def check(self) -> list[str]:
        """All problems of the labels files (empty: fine)."""
        try:
            aspects = {a.name: a for a in self.aspects()}
        except LabelsError as e:
            return [str(e)]
        marks, problems = self._read()
        recipes = {r.id for r in self.store.list()}
        last = None
        for n, m in enumerate(marks, start=2):
            where = f"{self.marks_path.name}, mark {n - 1} ({m.target}, {m.aspect})"
            if m.aspect not in aspects:
                problems.append(f"{where}: unknown aspect")
            try:
                if parse_target(m.target).init_recipe not in recipes:
                    problems.append(f"{where}: recipe not in the store")
            except LabelsError as e:
                problems.append(f"{where}: {e}")
            if not AUTHOR_RE.match(m.author):
                problems.append(f"{where}: invalid author '{m.author}'")
            if m.run and not RUN_ID_RE.match(m.run):
                problems.append(f"{where}: invalid run id '{m.run}'")
            try:
                t = _parse_time(m.time)
                if last is not None and t <= last:
                    problems.append(f"{where}: time {m.time} is not after the previous line's")
                last = t
            except ValueError as e:
                problems.append(f"{where}: invalid time '{m.time}' ({e})")
        return problems


def parse_aspects(text: str, where: str) -> list[Aspect]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise LabelsError(f"{where}: {e}") from None
    if not isinstance(data, list) or not data:
        raise LabelsError(f"{where}: expected a non-empty list of aspects")
    from ca_gold_pan import columns as columns_mod
    column_names = set(columns_mod.load().by_name)
    aspects, names = [], set()
    for n, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise LabelsError(f"{where}: aspect {n} is not a mapping")
        missing = [k for k in ASPECT_KEYS if k not in item]
        unknown = [k for k in item if k not in ASPECT_KEYS]
        if missing or unknown:
            raise LabelsError(f"{where}: aspect {n}: "
                              + "; ".join(([f"missing {', '.join(missing)}"] if missing else [])
                                          + ([f"unknown {', '.join(unknown)}"] if unknown else []))
                              + f"; expected keys: {', '.join(ASPECT_KEYS)}")
        values = {k: str(item[k]) for k in ASPECT_KEYS}
        name = values["name"]
        if not ASPECT_NAME_RE.match(name):
            raise LabelsError(f"{where}: aspect name '{name}': lower case letters, digits, _")
        if name in names:
            raise LabelsError(f"{where}: aspect '{name}' is listed twice")
        if name.endswith("_note"):
            raise LabelsError(f"{where}: aspect name '{name}': names ending in _note are "
                              "taken by the note columns of the catalog")
        if name in column_names or name in RESERVED_NAMES or f"{name}_note" in column_names:
            raise LabelsError(f"{where}: aspect name '{name}' is taken by a run column or "
                              "the catalog")
        if values["status"] not in ASPECT_STATUSES:
            raise LabelsError(f"{where}: aspect '{name}': status must be one of "
                              f"{', '.join(ASPECT_STATUSES)}")
        names.add(name)
        aspects.append(Aspect(**values))
    return aspects
