"""Labels: the aspect vocabulary, tags given to runs by people (and later AI raters), and
comments.

Files (`$CA_GOLD_PAN_DATA/labels/`, kept apart from the recomputable scan data):

    aspects.yaml    the vocabulary: what can be tagged (name, doc, since, status)
    tags.csv        the marks: an append-only log, one mark per line
    comments.csv    free comments: an append-only log, one comment per line
    glossary.yaml   what each tag means (tag, doc, aspect, and optionally see_also,
                    renamed_from); hand-edited, read by the catalog and the web UI
    marks-v1.csv    the marks of the first format (values in [0, 1] and notes), kept as
                    history after `migrate()`; nothing reads it

A **mark** is the set of tags one author gives one aspect of a **trajectory**
(`rule|init_recipe|WxH|seed`, `spec.Trajectory.key`): what is judged is the sequence of
frames, so a mark applies to every run of that trajectory in any scan. A mark may be an
observation **at a step** (e.g. after the steps a scan measured); without a step it is about
the run as measured. Its key is (target, aspect, author, step). The run the mark was given
from (`scan:index`) is kept as provenance. The verdict tag `seen` says "reviewed, nothing
else to say".

A **comment** is one free text per (target, author).

Both logs keep history: the latest line per key is current, and a line with no tags (an
empty text) removes the mark (comment). "Latest" is by `time` (microseconds); the writer
keeps times strictly increasing in file order, so SQL (catalog.sql) and Python agree.
`compact()` drops superseded and removed lines. See vibes/000003_scanner-plan.md, "M4 in
detail" and "M6.1 in detail".
"""

from __future__ import annotations

import contextlib
import csv
import datetime
import fcntl
import getpass
import io
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterator

import yaml

from ca_gold_pan.spec import Trajectory
from ca_gold_pan.store import RecipeStore, data_dir

MARK_COLUMNS = ("target", "aspect", "tags", "author", "time", "run", "step")
COMMENT_COLUMNS = ("target", "author", "time", "run", "text")
LEGACY_MARK_COLUMNS = ("target", "aspect", "value", "author", "time", "run", "note")
ASPECT_KEYS = ("name", "doc", "since", "status")
LEGACY_ASPECT_KEYS = ("zero", "one")
ASPECT_STATUSES = ("active", "retired")
ASPECT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
AUTHOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]*$")
RUN_ID_RE = re.compile(r"^.+:\d+$")
# Lower case letters, digits and - . = + ; no spaces, commas or _ (which would be used
# interchangeably with -).
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9.=+-]*$")
SEEN = "seen"
# Names the catalog uses next to aspect columns (runs_marked, marks_wide).
RESERVED_NAMES = {"target", "trajectory", "state_count", "count_self", "mark_count",
                  "mark_authors", "mark_time", "tags", "comment", "observations",
                  "nochange_share"}
MIGRATE_HINT = "run `ca_gold_pan labels migrate` (marks of values and notes become tags)"

GLOSSARY_KEYS = ("tag", "doc", "aspect", "see_also", "renamed_from")
GLOSSARY_HEADER = """\
# The tag glossary: what each tag means (see ca_gold_pan/python/ca_gold_pan/labels.py).
# Each entry: tag, doc (its meaning), aspect (the one aspect it belongs to), and optionally
# see_also (related tags, e.g. [glider, hv-glider]) and renamed_from (old names; `labels
# rename-tag` adds them). Entries for tags in use but missing here are added by
# `ca_gold_pan labels glossary --add-missing`.
"""

DEFAULT_ASPECTS = """\
# The aspect vocabulary of marks (see ca_gold_pan/python/ca_gold_pan/labels.py).
# Each aspect: name (lower case, digits, _; it becomes a column), doc (what its tags
# describe), since (date), status (active or retired; retired aspects keep old marks
# readable but take no new marks). Add aspects freely; never rename or delete one that has
# marks: retire it and add a new one.
- name: overall
  doc: The run as a whole (e.g. seen, fireworks, rich-dynamics, partition).
  since: 2026-12-12
  status: active
- name: moving_structures
  doc: Localized structures that move (e.g. hv-glider, diagonal-spaceship, glider-train).
  since: 2026-12-12
  status: active
- name: texture
  doc: Visual texture of the field (e.g. labyrinth, maze, islands, fractal-filler).
  since: 2026-12-12
  status: active
- name: dynamics
  doc: How the run evolves in general (e.g. crystallization, settle-gradually, blow-up).
  since: 2026-12-15
  status: active
- name: periods
  doc: Steps per update that show the run best, as numbers (e.g. 2, 6); not interpreted yet.
  since: 2026-12-15
  status: active
"""


class LabelsError(ValueError):
    pass


@dataclass(frozen=True)
class Aspect:
    name: str
    doc: str
    since: str
    status: str

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in ASPECT_KEYS}


@dataclass(frozen=True)
class GlossaryEntry:
    tag: str
    doc: str = ""
    aspect: str = ""
    see_also: tuple[str, ...] = ()
    renamed_from: tuple[str, ...] = ()

    def to_json(self) -> dict:
        return {"tag": self.tag, "doc": self.doc, "aspect": self.aspect,
                "see_also": list(self.see_also), "renamed_from": list(self.renamed_from)}


@dataclass(frozen=True)
class Mark:
    target: str
    aspect: str
    tags: tuple[str, ...]   # empty: the line removes the mark
    author: str
    time: str               # ISO 8601 with microseconds and offset
    run: str                # provenance: scan:index, or empty
    step: int | None        # an observation at this step; None: the run as measured

    @property
    def key(self) -> tuple:
        return self.target, self.aspect, self.author, self.step

    def to_json(self) -> dict:
        return {**{k: getattr(self, k) for k in MARK_COLUMNS}, "tags": list(self.tags)}

    def row(self) -> list[str]:
        return [self.target, self.aspect, ",".join(self.tags), self.author, self.time,
                self.run, "" if self.step is None else str(self.step)]


@dataclass(frozen=True)
class Comment:
    target: str
    author: str
    time: str
    run: str
    text: str               # empty: the line removes the comment

    @property
    def key(self) -> tuple:
        return self.target, self.author

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in COMMENT_COLUMNS}

    def row(self) -> list[str]:
        return [self.target, self.author, self.time, self.run, self.text]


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


def normalize_tag(text: str) -> str:
    """A typed tag in the stored form: lower case, spaces and _ as -; raises if invalid."""
    tag = re.sub(r"[\s_]+", "-", text.strip().lower())
    if not TAG_RE.match(tag):
        raise LabelsError(f"Invalid tag '{text}': lower case letters, digits and - . = +, "
                          "starting with a letter or digit")
    return tag


def parse_tags(text: str | list[str]) -> tuple[str, ...]:
    """Tags from a comma-separated text (or a list), normalized, sorted and unique."""
    items = text.split(",") if isinstance(text, str) else list(text)
    return tuple(sorted({normalize_tag(t) for t in items if t.strip()}))


def parse_step(text: str) -> int | None:
    if text == "":
        return None
    if not text.isdigit():
        raise LabelsError(f"Invalid step '{text}': expected a non-negative integer")
    return int(text)


def _parse_time(text: str) -> datetime.datetime:
    t = datetime.datetime.fromisoformat(text)
    if t.tzinfo is None:
        raise ValueError("no UTC offset")
    return t


def _latest(lines: list) -> list:
    """The latest line per key, in the order of those lines."""
    latest: dict = {}
    for line in lines:
        latest.pop(line.key, None)      # re-insert: keeps the order of the latest lines
        latest[line.key] = line
    return list(latest.values())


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
        return self.root / "tags.csv"

    @property
    def comments_path(self) -> Path:
        return self.root / "comments.csv"

    @property
    def glossary_path(self) -> Path:
        return self.root / "glossary.yaml"

    @property
    def legacy_marks_path(self) -> Path:
        """The marks log of the first format (values and notes), before migration."""
        return self.root / "marks.csv"

    @property
    def archived_marks_path(self) -> Path:
        return self.root / "marks-v1.csv"

    def needs_migration(self) -> bool:
        return self.legacy_marks_path.exists()

    def _check_migrated(self) -> None:
        if self.needs_migration():
            raise LabelsError(f"{self.legacy_marks_path} holds marks of the old format: "
                              + MIGRATE_HINT)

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

    # ---- glossary

    def glossary(self) -> list[GlossaryEntry]:
        """The glossary's entries, in file order (none if there is no file)."""
        if not self.glossary_path.exists():
            return []
        return parse_glossary(self.glossary_path.read_text(), str(self.glossary_path))

    def glossary_docs(self) -> dict[str, str]:
        return {e.tag: e.doc for e in self.glossary()}

    def missing_glossary_tags(self) -> list[str]:
        """Tags in use without a glossary entry, most used first."""
        known = {e.tag for e in self.glossary()}
        seen, result = set(), []
        for v in self.vocabulary():
            if v["tag"] not in known and v["tag"] not in seen:
                seen.add(v["tag"])
                result.append(v["tag"])
        return result

    def add_missing_glossary_entries(self) -> list[str]:
        """Adds an entry with an empty doc for every tag in use that has none (the file's
        text is kept as it is): in sorted place if the entries are sorted by tag (see
        `glossary_sort_key`), else at the end; returns the added tags."""
        with self.lock():
            missing = self.missing_glossary_tags()
            if missing:
                text = (self.glossary_path.read_text() if self.glossary_path.exists()
                        else GLOSSARY_HEADER)
                if text and not text.endswith("\n"):
                    text += "\n"
                tags = [e.tag for e in parse_glossary(text, str(self.glossary_path))]
                was_sorted = tags == sorted(tags, key=glossary_sort_key)
                used = self._usage_owners()
                text += "".join(f"- tag: {_yaml_str(t)}\n  doc: \"\"\n"
                                f"  aspect: {used[t]}\n" for t in missing)
                if was_sorted:
                    text = sort_glossary_text(text, str(self.glossary_path))
                parse_glossary(text, str(self.glossary_path))
                self._write_text(self.glossary_path, text)
            return missing

    # ---- one aspect per tag

    def _usage_owners(self, marks: list[Mark] | None = None) -> dict[str, str]:
        """The aspect each tag is used in (the most used one if, against the rule, several)."""
        counts: dict[str, dict[str, int]] = {}
        for m in self.current() if marks is None else marks:
            for t in m.tags:
                by = counts.setdefault(t, {})
                by[m.aspect] = by.get(m.aspect, 0) + 1
        return {t: max(sorted(by), key=lambda a: by[a]) for t, by in counts.items()}

    def tag_owners(self) -> dict[str, str]:
        """The aspect each known tag belongs to: its glossary entry's, else the aspect it is
        used in. A tag missing here is new: its first use decides its aspect."""
        return self._usage_owners() | {e.tag: e.aspect for e in self.glossary()}

    def _check_owners(self, marks: list[Mark], tags: set[str]) -> None:
        """Refuses a state (`marks`: the current marks after a write) in which one of `tags`
        is in an aspect other than its own."""
        glossary = {e.tag: e.aspect for e in self.glossary()}
        used: dict[str, set[str]] = {}
        for m in marks:
            for t in m.tags:
                if t in tags:
                    used.setdefault(t, set()).add(m.aspect)
        for t in sorted(tags):
            owner = glossary.get(t)
            aspects = used.get(t, set())
            wrong = sorted(aspects - {owner}) if owner else []
            if wrong:
                raise LabelsError(f"'{t}' is {_a(owner)} tag "
                                  f"(the glossary says so), not {wrong[0]}: one aspect per tag")
            if not owner and len(aspects) > 1:
                raise LabelsError(f"'{t}' would be in aspects {', '.join(sorted(aspects))}: "
                                  "one aspect per tag")

    def sort_glossary(self) -> bool:
        """Sorts the glossary's entries by tag, each moved with its text as written; returns
        whether the order changed."""
        with self.lock():
            if not self.glossary_path.exists():
                return False
            text = self.glossary_path.read_text()
            new = sort_glossary_text(text, str(self.glossary_path))
            if new != text:
                self._write_text(self.glossary_path, new)
            return new != text

    @staticmethod
    def _write_text(path: Path, text: str) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text)
        tmp.replace(path)

    def ensure_files(self) -> None:
        """Creates the labels directory, the default vocabulary and the log headers."""
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.aspects_path.exists():
            self.aspects_path.write_text(DEFAULT_ASPECTS)
        for path, columns in ((self.marks_path, MARK_COLUMNS),
                              (self.comments_path, COMMENT_COLUMNS)):
            if not path.exists():
                path.write_text(",".join(columns) + "\n")

    # ---- reading

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """Exclusive access for writers (appends, compaction, migration)."""
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    @staticmethod
    def _rows(path: Path, columns: tuple[str, ...]) -> tuple[list[tuple[int, dict]], list[str]]:
        if not path.exists():
            return [], []
        with path.open(newline="") as f:
            rows = list(csv.reader(f))
        if not rows or tuple(rows[0]) != columns:
            return [], [f"{path.name}, line 1: the header must be {','.join(columns)}"]
        result, problems = [], []
        for n, row in enumerate(rows[1:], start=2):
            if len(row) != len(columns):
                problems.append(f"{path.name}, line {n}: {len(row)} fields, expected "
                                f"{len(columns)}")
                continue
            result.append((n, dict(zip(columns, row))))
        return result, problems

    def _read_marks(self) -> tuple[list[Mark], list[str]]:
        rows, problems = self._rows(self.marks_path, MARK_COLUMNS)
        marks = []
        for n, d in rows:
            try:
                tags = parse_tags(d["tags"])
                if ",".join(tags) != d["tags"]:
                    raise LabelsError(f"tags '{d['tags']}' are not in the stored form "
                                      f"('{','.join(tags)}')")
                step = parse_step(d["step"])
            except LabelsError as e:
                problems.append(f"{self.marks_path.name}, line {n}: {e}")
                continue
            marks.append(Mark(d["target"], d["aspect"], tags, d["author"], d["time"],
                              d["run"], step))
        return marks, problems

    def _read_comments(self) -> tuple[list[Comment], list[str]]:
        rows, problems = self._rows(self.comments_path, COMMENT_COLUMNS)
        return [Comment(d["target"], d["author"], d["time"], d["run"], d["text"])
                for _, d in rows], problems

    def log(self) -> list[Mark]:
        """All lines of the marks log, in file order (strict: raises on a malformed line)."""
        self._check_migrated()
        marks, problems = self._read_marks()
        if problems:
            raise LabelsError(f"{problems[0]} (see `ca_gold_pan labels check`)")
        return marks

    def comments_log(self) -> list[Comment]:
        self._check_migrated()
        comments, problems = self._read_comments()
        if problems:
            raise LabelsError(f"{problems[0]} (see `ca_gold_pan labels check`)")
        return comments

    def current(self, marks: list[Mark] | None = None) -> list[Mark]:
        """The current marks: the latest line per (target, aspect, author, step), without
        removed ones, in the order of their lines."""
        return [m for m in _latest(self.log() if marks is None else marks) if m.tags]

    def current_comments(self, comments: list[Comment] | None = None) -> list[Comment]:
        return [c for c in _latest(self.comments_log() if comments is None else comments)
                if c.text]

    def marks_of(self, target: str) -> list[Mark]:
        """The current marks of a target, all steps."""
        return [m for m in self.current() if m.target == target]

    def comments_of(self, target: str) -> list[Comment]:
        return [c for c in self.current_comments() if c.target == target]

    def related_marks(self, target: str) -> list[Mark]:
        """Observations related to a target: its marks at a step, and the marks of the same
        rule, recipe and seed at other sizes (any step)."""
        t = parse_target(target)
        result = []
        for m in self.current():
            if m.target == target:
                if m.step is not None:
                    result.append(m)
                continue
            try:
                o = parse_target(m.target)
            except LabelsError:
                continue
            if (o.rule, o.init_recipe, o.seed) == (t.rule, t.init_recipe, t.seed):
                result.append(m)
        return result

    def vocabulary(self, docs: bool = False) -> list[dict]:
        """Tags in use: tag, aspect and the number of targets, most used first; with `docs`,
        also the tag's glossary doc ("" if none) and see_also."""
        counts: dict[tuple[str, str], set[str]] = {}
        for m in self.current():
            for tag in m.tags:
                counts.setdefault((tag, m.aspect), set()).add(m.target)
        result = sorted(({"tag": tag, "aspect": aspect, "targets": len(targets)}
                         for (tag, aspect), targets in counts.items()),
                        key=lambda d: (-d["targets"], d["tag"], d["aspect"]))
        if docs:
            glossary = {e.tag: e for e in self.glossary()}
            for d in result:
                e = glossary.get(d["tag"])
                d["doc"] = e.doc if e else ""
                d["see_also"] = list(e.see_also) if e else []
        return result

    # ---- writing

    def _check_target(self, target: str, author: str, run: str) -> None:
        trajectory = parse_target(target)
        if not AUTHOR_RE.match(author):
            raise LabelsError(f"Invalid author name '{author}'")
        if run and not RUN_ID_RE.match(run):
            raise LabelsError(f"Invalid run id '{run}'")
        if trajectory.init_recipe not in {r.id for r in self.store.list()}:
            raise LabelsError(f"Recipe {trajectory.init_recipe} of target '{target}' is not "
                              "in the store (a target needs the full id of a stored recipe)")

    @staticmethod
    def _stamp(lines: list, last: datetime.datetime | None) -> list:
        """Lines with times strictly after `last` and each other."""
        stamped = []
        for line in lines:
            t = datetime.datetime.now().astimezone()
            if last is not None and t <= last:
                t = last + datetime.timedelta(microseconds=1)
            last = t
            stamped.append(replace(line, time=t.isoformat(timespec="microseconds")))
        return stamped

    @staticmethod
    def _write_rows(path: Path, lines: list, header: tuple[str, ...] | None = None,
                    mode: str = "a") -> None:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        if header:
            writer.writerow(header)
        for line in lines:
            writer.writerow(line.row())
        if mode == "a":
            with path.open("a", newline="") as f:
                f.write(buffer.getvalue())
        else:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(buffer.getvalue())
            tmp.replace(path)

    def _append(self, marks: list[Mark] = (), comments: list[Comment] = ()) -> tuple[list, list]:
        """Appends lines (under the lock), giving them times after the last line of their log."""
        with self.lock():
            self._check_migrated()
            self.ensure_files()
            last = max((_parse_time(m.time) for m in self.log()), default=None)
            marks = self._stamp(list(marks), last)
            last = max((_parse_time(c.time) for c in self.comments_log()), default=None)
            comments = self._stamp(list(comments), last)
            if marks:
                self._write_rows(self.marks_path, marks)
            if comments:
                self._write_rows(self.comments_path, comments)
            return marks, comments

    def set_marks(self, target: str, tags: dict[str, str | list[str]], run: str = "",
                  step: int | None = None, author: str | None = None) -> list[Mark]:
        """Sets (replaces) the tags of aspects on a target, at a step or for the run as
        measured; an aspect with no tags removes its mark."""
        author = author or default_author()
        if not tags:
            raise LabelsError("No marks given: expected ASPECT=TAG,TAG")
        self._check_target(target, author, run)
        if step is not None and step < 0:
            raise LabelsError("The step must be >= 0")
        current = {m.key for m in self.current()}
        lines = []
        for aspect, given in tags.items():
            self.aspect(aspect, for_writing=bool(parse_tags(given)))
            parsed = parse_tags(given)
            if not parsed and (target, aspect, author, step) not in current:
                raise LabelsError(f"No mark of '{aspect}' by {author} on {target}"
                                  + (f" at step {step}" if step is not None else ""))
            lines.append(Mark(target, aspect, parsed, author, "", run, step))
        after = {m.key: m for m in self.current()} | {m.key: m for m in lines}
        self._check_owners([m for m in after.values() if m.tags],
                           {t for m in lines for t in m.tags})
        return self._append(marks=lines)[0]

    def remove_marks(self, target: str, aspects: list[str], run: str = "",
                     step: int | None = None, author: str | None = None) -> list[Mark]:
        """Removes the author's current marks of aspects on a target (at a step)."""
        return self.set_marks(target, {a: () for a in aspects}, run=run, step=step,
                              author=author)

    def set_comment(self, target: str, text: str, run: str = "",
                    author: str | None = None) -> Comment:
        """Sets (replaces) the author's comment on a target; an empty text removes it."""
        author = author or default_author()
        self._check_target(target, author, run)
        text = text.strip()
        if not text and not any(c.key == (target, author) for c in self.current_comments()):
            raise LabelsError(f"No comment by {author} on {target}")
        return self._append(comments=[Comment(target, author, "", run, text)])[1][0]

    def compact(self) -> tuple[int, int]:
        """Rewrites both logs with only the current lines; returns (lines before, after)."""
        with self.lock():
            self._check_migrated()
            marks, comments = self.log(), self.comments_log()
            kept_marks, kept_comments = self.current(marks), self.current_comments(comments)
            if self.marks_path.exists():
                self._write_rows(self.marks_path, kept_marks, MARK_COLUMNS, mode="w")
            if self.comments_path.exists():
                self._write_rows(self.comments_path, kept_comments, COMMENT_COLUMNS, mode="w")
            return len(marks) + len(comments), len(kept_marks) + len(kept_comments)

    # ---- renaming and moving tags

    def tag_change(self, old: str, new: str | None = None, aspect: str | None = None,
                   to_aspect: str | None = None) -> list[Mark]:
        """The mark lines `change_tag` would write: in every current mark (of `aspect`, if
        given) holding tag `old`, the tag becomes `new` and, with `to_aspect`, moves to that
        aspect (into the same author's mark at the same step). Authors, runs and steps are
        kept: this edits the vocabulary, not the judgments."""
        old_n, new_n = normalize_tag(old), normalize_tag(new if new is not None else old)
        for t in (old_n, new_n):
            if not TAG_RE.match(t):
                raise LabelsError(f"Invalid tag '{t}': lower case letters, digits, - . = +")
        if aspect is not None:
            self.aspect(aspect, for_writing=False)
        if to_aspect is not None:
            self.aspect(to_aspect)
        current = self.current()
        uses = sorted({m.aspect for m in current if old_n in m.tags})
        if aspect is not None and any(a != aspect for a in uses):
            raise LabelsError(f"'{old_n}' is used in {', '.join(uses)}, not only in {aspect}: "
                              "a tag moves or is renamed in all its uses (one aspect per tag)")
        owner = self.tag_owners().get(old_n)
        if new_n == old_n and (to_aspect is None or to_aspect == owner):
            raise LabelsError("Nothing to change: give a new name or --to-aspect")
        result_aspect = to_aspect or owner
        new_owner = self.tag_owners().get(new_n) if new_n != old_n else None
        if new_owner and result_aspect and new_owner != result_aspect:
            raise LabelsError(f"'{new_n}' is {_a(new_owner)} tag, '{old_n}' "
                              f"{_a(result_aspect)} one: add --to-aspect {new_owner} to merge "
                              "them there")
        by_key = {m.key: m for m in current}
        changed: dict[tuple, Mark] = {}

        def tags_of(key: tuple) -> set[str]:
            m = changed.get(key) or by_key.get(key)
            return set(m.tags) if m else set()

        for m in current:
            if old_n not in m.tags or (aspect is not None and m.aspect != aspect):
                continue
            dest = to_aspect or m.aspect
            src_tags = tags_of(m.key) - {old_n}
            if dest == m.aspect:
                src_tags.add(new_n)
                changed[m.key] = replace(m, tags=tuple(sorted(src_tags)), time="")
                continue
            changed[m.key] = replace(m, tags=tuple(sorted(src_tags)), time="")
            dkey = (m.target, dest, m.author, m.step)
            base = changed.get(dkey) or by_key.get(dkey) or replace(m, aspect=dest, tags=())
            changed[dkey] = replace(base, tags=tuple(sorted(tags_of(dkey) | {new_n})),
                                    run=base.run or m.run, time="")
        return [m for m in changed.values()
                if by_key.get(m.key) is None or set(by_key[m.key].tags) != set(m.tags)]

    def change_tag(self, old: str, new: str | None = None, aspect: str | None = None,
                   to_aspect: str | None = None) -> list[Mark]:
        """Renames (and / or moves) a tag in the current marks (see `tag_change`), and in
        the glossary: its entry gets the new name, the old one in renamed_from (merged into
        the new name's entry if both exist) and, with `to_aspect`, that aspect; a sorted
        glossary stays sorted."""
        with self.lock():
            lines = self.tag_change(old, new, aspect, to_aspect)
        if not lines:
            raise LabelsError(f"No current mark has tag '{normalize_tag(old)}'"
                              + (f" in aspect '{aspect}'" if aspect else ""))
        written = self._append(marks=lines)[0]
        old_n, new_n = normalize_tag(old), normalize_tag(new if new is not None else old)
        if self.glossary_path.exists():
            with self.lock():
                where = str(self.glossary_path)
                before = self.glossary_path.read_text()
                tags = [e.tag for e in parse_glossary(before, where)]
                text = rename_in_glossary(before, old_n, new_n) if new_n != old_n else before
                if to_aspect is not None:
                    text = set_glossary_aspect(text, new_n, to_aspect)
                if tags == sorted(tags, key=glossary_sort_key):   # keep a sorted file sorted
                    text = sort_glossary_text(text, where)
                parse_glossary(text, where)
                self._write_text(self.glossary_path, text)
        return written

    # ---- migration from marks of values and notes

    def migration(self) -> tuple[list[Mark], list[str]]:
        """What `migrate()` would write: the new marks (times, authors and runs kept), and
        a readable report, one line per old mark."""
        rows, problems = self._rows(self.legacy_marks_path, LEGACY_MARK_COLUMNS)
        if problems:
            raise LabelsError(problems[0])
        latest = _latest([_Legacy(d) for _, d in rows])
        marks, report = [], []
        for old in latest:
            d = old.d
            if d["value"] == "":
                continue                        # a removed mark
            try:
                tags = parse_tags(d["note"]) or (SEEN,)
            except LabelsError:
                tags = parse_tags(re.sub(r"[^a-z0-9.=+,\s_-]+", "-", d["note"].lower())) or (SEEN,)
            marks.append(Mark(d["target"], d["aspect"], tags, d["author"], d["time"],
                              d["run"], None))
            report.append(f"{d['run'] or d['target']}  {d['aspect']}: "
                          f"{d['value']} '{d['note']}' -> {','.join(tags)}")
        return marks, report

    def migrate(self) -> list[str]:
        """Converts marks of the first format (values in [0, 1] and notes) to tags: tags are
        the note split at commas (no note: `seen`), values are dropped. The old log is
        renamed marks-v1.csv; aspects.yaml loses its zero / one keys. Returns the report."""
        with self.lock():
            if not self.needs_migration():
                raise LabelsError("Nothing to migrate: no marks.csv of the old format")
            if self.marks_path.exists() and self._read_marks()[0]:
                raise LabelsError(f"{self.marks_path} already has marks: not migrating over "
                                  "them")
            marks, report = self.migration()
            self.root.mkdir(parents=True, exist_ok=True)
            self._write_rows(self.marks_path, sorted(marks, key=lambda m: m.time),
                             MARK_COLUMNS, mode="w")
            if self.aspects_path.exists():
                self.aspects_path.write_text(migrate_aspects_text(self.aspects_path.read_text()))
            self.legacy_marks_path.replace(self.archived_marks_path)
            self.ensure_files()
            return report

    def check(self) -> list[str]:
        """All problems of the labels files (empty: fine)."""
        if self.needs_migration():
            return [f"{self.legacy_marks_path}: marks of the old format; " + MIGRATE_HINT]
        try:
            aspects = {a.name: a for a in self.aspects()}
        except LabelsError as e:
            return [str(e)]
        recipes = {r.id for r in self.store.list()}
        marks, problems = self._read_marks()
        comments, comment_problems = self._read_comments()
        problems += comment_problems

        def common(where: str, line, last):
            try:
                if parse_target(line.target).init_recipe not in recipes:
                    problems.append(f"{where}: recipe not in the store")
            except LabelsError as e:
                problems.append(f"{where}: {e}")
            if not AUTHOR_RE.match(line.author):
                problems.append(f"{where}: invalid author '{line.author}'")
            if line.run and not RUN_ID_RE.match(line.run):
                problems.append(f"{where}: invalid run id '{line.run}'")
            try:
                t = _parse_time(line.time)
                if last is not None and t <= last:
                    problems.append(f"{where}: time {line.time} is not after the previous "
                                    "line's")
                return t
            except ValueError as e:
                problems.append(f"{where}: invalid time '{line.time}' ({e})")
                return last

        last = None
        for n, m in enumerate(marks, start=1):
            where = f"{self.marks_path.name}, mark {n} ({m.target}, {m.aspect})"
            if m.aspect not in aspects:
                problems.append(f"{where}: unknown aspect")
            last = common(where, m, last)
        last = None
        for n, c in enumerate(comments, start=1):
            last = common(f"{self.comments_path.name}, comment {n} ({c.target})", c, last)
        try:
            entries = self.glossary()
            current = self.current()
            known = {e.tag for e in entries} | {t for m in current for t in m.tags}
            used: dict[str, set[str]] = {}
            for m in current:
                for t in m.tags:
                    used.setdefault(t, set()).add(m.aspect)
            glossary = {e.tag: e.aspect for e in entries}
            for t, by in sorted(used.items()):
                if t in glossary and by - {glossary[t]}:
                    problems.append(f"tag {t} is used in {', '.join(sorted(by - {glossary[t]}))}"
                                    f", but the glossary puts it in {glossary[t]} (`labels "
                                    f"rename-tag {t} --to-aspect ...` moves it)")
                elif t not in glossary and len(by) > 1:
                    problems.append(f"tag {t} is used in several aspects: "
                                    f"{', '.join(sorted(by))} (one aspect per tag)")
            for e in entries:
                if e.aspect not in aspects:
                    problems.append(f"{self.glossary_path.name}, tag {e.tag}: unknown aspect "
                                    f"'{e.aspect}'")
                unknown = [t for t in e.see_also if t not in known or t == e.tag]
                if unknown:
                    problems.append(f"{self.glossary_path.name}, tag {e.tag}: see_also names "
                                    "tags neither in the glossary nor in use (or itself): "
                                    + ", ".join(unknown))
        except LabelsError as e:
            problems.append(str(e))
        return problems


@dataclass(frozen=True)
class _Legacy:
    d: dict

    @property
    def key(self) -> tuple:
        return self.d["target"], self.d["aspect"], self.d["author"]


def migrate_aspects_text(text: str) -> str:
    """aspects.yaml without the zero / one keys of the first format (comments and other keys
    kept as they are)."""
    lines = []
    skipping = False
    for line in text.splitlines(keepends=True):
        m = re.match(r"^(\s*-?\s*)(zero|one):", line)
        if m:
            skipping = True
            continue
        if skipping and re.match(r"^\s{4,}\S", line) and not re.match(r"^\s*-?\s*\w+:", line):
            continue                            # continuation of a skipped value
        skipping = False
        lines.append(line)
    text = "".join(lines)
    # The docs of the default aspects, as in DEFAULT_ASPECTS (other docs stay).
    for old, new in (
            ("How interesting the run is, all things considered.",
             "The run as a whole (e.g. seen, fireworks, rich-dynamics, partition)."),
            ("Localized structures that move (gliders, spaceships, travelling waves).",
             "Localized structures that move (e.g. hv-glider, diagonal-spaceship, glider-train)."),
            ("Visual texture of the field (patterns, domains, fronts) beyond noise or uniformity.",
             "Visual texture of the field (e.g. labyrinth, maze, islands, fractal-filler).")):
        text = text.replace(f"doc: {old}\n", f"doc: {new}\n")
    return text.replace(
        "# Each aspect: name (lower case, digits, _; it becomes a column), doc, zero and one (what\n"
        "# the ends of the scale [0, 1] mean), since (date),",
        "# Each aspect: name (lower case, digits, _; it becomes a column), doc (what its tags\n"
        "# describe), since (date),")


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
        if any(k in item for k in LEGACY_ASPECT_KEYS):
            raise LabelsError(f"{where}: aspect {n} has zero / one of the old marks: "
                              + MIGRATE_HINT)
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
        if name in column_names or name in RESERVED_NAMES:
            raise LabelsError(f"{where}: aspect name '{name}' is taken by a run column or "
                              "the catalog")
        if values["status"] not in ASPECT_STATUSES:
            raise LabelsError(f"{where}: aspect '{name}': status must be one of "
                              f"{', '.join(ASPECT_STATUSES)}")
        names.add(name)
        aspects.append(Aspect(**values))
    return aspects


def _tag_list(value, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    items = value if isinstance(value, list) else [value]
    result = []
    for item in items:
        if not isinstance(item, str):
            raise LabelsError(f"{where}: tag {item!r} is not text: quote it ('...')")
        tag = item
        if not TAG_RE.match(tag):
            raise LabelsError(f"{where}: invalid tag '{tag}'")
        result.append(tag)
    return tuple(result)


def parse_glossary(text: str, where: str) -> list[GlossaryEntry]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise LabelsError(f"{where}: {e}") from None
    if data is None:
        return []
    if not isinstance(data, list):
        raise LabelsError(f"{where}: expected a list of entries (- tag: ..., doc: ...)")
    entries, tags = [], set()
    for n, item in enumerate(data, start=1):
        if not isinstance(item, dict) or "tag" not in item:
            raise LabelsError(f"{where}: entry {n} is not a mapping with a tag")
        if "aspects" in item:
            raise LabelsError(f"{where}: entry {n}: one aspect per tag: write aspect: NAME "
                              "instead of aspects")
        unknown = [k for k in item if k not in GLOSSARY_KEYS]
        if unknown:
            raise LabelsError(f"{where}: entry {n}: unknown {', '.join(unknown)}; expected "
                              f"keys: {', '.join(GLOSSARY_KEYS)}")
        if not isinstance(item["tag"], str):
            raise LabelsError(f"{where}: entry {n}: tag {item['tag']!r} is not text: quote it "
                              "('...'; YAML reads e.g. 012 as the number 10)")
        tag = item["tag"]
        if not TAG_RE.match(tag):
            raise LabelsError(f"{where}: entry {n}: invalid tag '{tag}'")
        if tag in tags:
            raise LabelsError(f"{where}: tag '{tag}' is listed twice")
        tags.add(tag)
        aspect = item.get("aspect")
        if not isinstance(aspect, str) or not aspect:
            raise LabelsError(f"{where}: tag {tag}: aspect (one aspect name) is required")
        entries.append(GlossaryEntry(
            tag, "" if item.get("doc") is None else str(item["doc"]).strip(),
            aspect, _tag_list(item.get("see_also"), f"{where}, tag {tag}"),
            _tag_list(item.get("renamed_from"), f"{where}, tag {tag}")))
    return entries


def _entry_spans(lines: list[str]) -> dict[str, tuple[int, int]]:
    """Line ranges [start, end) of the glossary's entries by tag (a `- tag: X` line up to the
    next entry or a top-level comment)."""
    spans, current, start = {}, None, 0
    for i, line in enumerate(lines + ["- tag: "]):
        m = re.match(r"^-\s+tag:\s*['\"]?([^'\"\s#]*)", line)
        if m or (current is not None and re.match(r"^\S", line) and not line.startswith("-")):
            if current is not None:
                spans[current] = (start, i)
                current = None
            if m:
                current, start = m.group(1), i
    return spans


def glossary_sort_key(tag: str) -> tuple:
    """Numbers first, by value (periods: 1, 2, 10), then the other tags alphabetically."""
    return (0, int(tag), tag) if tag.isdigit() else (1, 0, tag)


def sort_glossary_text(text: str, where: str) -> str:
    """The glossary's text with its entries sorted by tag (`glossary_sort_key`). Each entry
    moves with its lines as written, together with the comment and blank lines just above
    it; the lines before the first entry (the header) and after the last stay in place."""
    tags = [e.tag for e in parse_glossary(text, where)]
    lines = text.splitlines(keepends=True)
    spans = _entry_spans(lines)
    if sorted(spans) != sorted(tags):
        raise LabelsError(f"{where}: cannot sort: write each entry starting with '- tag: ...'")
    if not spans:
        return text
    order = sorted(spans.values())
    chunks = {}
    for n, (tag, (a, b)) in enumerate(sorted(spans.items(), key=lambda kv: kv[1][0])):
        start = a if n == 0 else order[n - 1][1]      # the lines since the previous entry
        chunks[tag] = lines[start:b]
        if chunks[tag] and not chunks[tag][-1].endswith("\n"):
            chunks[tag][-1] += "\n"
    head, tail = lines[:order[0][0]], lines[order[-1][1]:]
    body = [line for tag in sorted(chunks, key=glossary_sort_key) for line in chunks[tag]]
    result = "".join(head + body + tail)
    return result


def _a(word: str) -> str:
    """The word with its indefinite article."""
    return ("an " if word[:1] in "aeiou" else "a ") + word


def set_glossary_aspect(text: str, tag: str, aspect: str) -> str:
    """The glossary's text with the aspect of `tag`'s entry set (its other lines kept); the
    text as it is if the tag has no entry."""
    lines = text.splitlines(keepends=True)
    spans = _entry_spans(lines)
    if tag not in spans:
        return text
    a, b = spans[tag]
    for i in range(a, b):
        if re.match(r"^\s+aspect:", lines[i]):
            lines[i] = f"  aspect: {aspect}\n"
            return "".join(lines)
    lines.insert(a + 1, f"  aspect: {aspect}\n")
    return "".join(lines)


def rename_in_glossary(text: str, old: str, new: str) -> str:
    """The glossary's text with tag `old` renamed to `new`: its entry gets the new name and
    `old` in renamed_from; if `new` has an entry already, `old` is added to its renamed_from
    and the old entry dropped (its doc, if any, appended to the new entry's as a comment).
    Text outside the touched entries is kept."""
    entries = {e.tag: e for e in parse_glossary(text, "glossary")}
    if old not in entries:
        return text
    lines = text.splitlines(keepends=True)
    spans = _entry_spans(lines)

    def block(e: GlossaryEntry) -> list[str]:
        out = [f"- tag: {_yaml_str(e.tag)}\n", f"  doc: {_yaml_str(e.doc)}\n",
               f"  aspect: {e.aspect}\n"]
        for key in ("see_also", "renamed_from"):
            values = getattr(e, key)
            if values:
                out.append(f"  {key}: [{', '.join(_yaml_str(v) for v in values)}]\n")
        return out

    o = entries[old]
    renamed = tuple(dict.fromkeys(o.renamed_from + (old,)))
    if new in entries:
        n = entries[new]
        merged = replace(n, doc=n.doc or o.doc,
                         see_also=tuple(t for t in dict.fromkeys(n.see_also + o.see_also)
                                   if t not in (new, old)),
                         renamed_from=tuple(dict.fromkeys(n.renamed_from + renamed)))
        replacements = {new: block(merged), old: []}
        if o.doc and n.doc and o.doc != n.doc:
            replacements[new].append(f"  # doc of {old}: {o.doc}\n")
    else:
        replacements = {old: block(replace(o, tag=new, renamed_from=renamed))}
    # References in other entries' see_also follow the rename.
    for e in entries.values():
        if e.tag not in (old, new) and old in e.see_also:
            see = tuple(t for t in dict.fromkeys(new if t == old else t for t in e.see_also)
                        if t != e.tag)
            replacements[e.tag] = block(replace(e, see_also=see))
    for tag in sorted(replacements, key=lambda t: spans[t][0], reverse=True):
        a, b = spans[tag]
        lines[a:b] = replacements[tag]
    return "".join(lines)


def _yaml_str(text: str) -> str:
    if not text:
        return '""'
    dumped = yaml.safe_dump(text, default_style=None, width=10**6).strip()
    return dumped[:-4].rstrip() if dumped.endswith("\n...") else dumped.removesuffix("...").strip()
