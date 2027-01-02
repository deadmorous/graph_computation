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

from ca_gold_pan import catalog as catalog_mod
from ca_gold_pan import columns as columns_mod
from ca_gold_pan import gc_export
from ca_gold_pan import run as run_mod
from ca_gold_pan import scan as scan_mod
from ca_gold_pan import scan_spec
from ca_gold_pan.labels import Labels, LabelsError, normalize_tag, parse_tags
from ca_gold_pan.spec import Trajectory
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


def cmd_recipe_island(args: argparse.Namespace) -> int:
    from ca_gold_pan import init_islands
    store = RecipeStore()
    stored = store.add_text(init_islands.island_recipe_text(args.code), name=args.name)
    print(f"{stored.id}  {stored.name or ''}  ({stored.path})")
    return 0


def cmd_recipe_list(args: argparse.Namespace) -> int:
    store = RecipeStore()
    for r in store.list():
        print(f"{r.id}  {r.name or ''}")
    print(f"presets: {', '.join(preset_names())}", file=sys.stderr)
    return 0


def recipe_references(data: Path) -> set[str]:
    """Recipe ids referred to by the scans (spec.json) and by every line of the labels files
    (marks, comments, old formats), current or not."""
    import csv
    from ca_gold_pan.labels import parse_target
    ids = set()
    for spec in (data / "scans").glob("*/spec.json"):
        ids |= {r["id"] for r in json.loads(spec.read_text()).get("recipes", [])}
    labels = Labels(data / "labels")
    for path in (labels.marks_path, labels.comments_path, labels.legacy_marks_path,
                 labels.archived_marks_path):
        if path.exists():
            with open(path, newline="") as f:
                for row in csv.DictReader(f):
                    try:
                        ids.add(parse_target(row["target"]).init_recipe)
                    except (KeyError, LabelsError):
                        pass
    return ids


def cmd_recipe_prune(args: argparse.Namespace) -> int:
    data = data_dir()
    store = RecipeStore.with_scratch(data)
    recipes, files = store.prune(recipe_references(data), apply=args.apply, named=args.named)
    verb = "removed" if args.apply else "would remove"
    for rid, names in recipes:
        print(f"{verb} recipe {rid}" + (f" (named {', '.join(names)})" if names else ""))
    for f in files:
        print(f"{verb} {f}")
    scratch = store.scratch.root
    scratch_count = len(list(store.scratch.recipes_dir.glob("*.gc"))) \
        if store.scratch.recipes_dir.exists() else 0
    if args.scratch:
        if args.apply and scratch.exists():
            shutil.rmtree(scratch)
        print(f"{verb} the scratch store {scratch} ({scratch_count} recipes)")
    elif scratch_count:
        print(f"the scratch store {scratch} holds {scratch_count} recipes of trial runs "
              "(--scratch empties it)", file=sys.stderr)
    print(f"{len(recipes)} recipes, {len(files)} files {verb} from {store.root}"
          + ("" if args.apply else " (a dry run: --apply removes them)"), file=sys.stderr)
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


def cmd_rule(args: argparse.Namespace) -> int:
    from ca_gold_pan import rule_features
    rows = rule_features.features(args.codes, steps=args.steps)
    if args.json:
        for code, row in zip(args.codes, rows):
            safe = {k: rule_features.json_safe(v) for k, v in row.items()}
            print(json.dumps({"rule": code, **safe}, allow_nan=False))
    else:
        print("\n\n".join(rule_features.format_features(code, row)
                           for code, row in zip(args.codes, rows)))
    return 0


def cmd_islands(args: argparse.Namespace) -> int:
    from ca_gold_pan import init_islands
    params = init_islands.PreRunParams(
        steps=args.steps, transient=args.transient, growth=args.growth,
        interior_depth=args.depth, still_share=args.still_share,
        merge_cells=args.merge_cells,
        profiles=tuple(x.strip() for x in args.profile.split(",") if x.strip()),
        max_speed=args.max_speed, keep_spaceships=args.keep_spaceships,
        early_step=args.early_step, early_speed=args.early_speed,
        early_share=args.early_share, debris_steps=args.debris_steps,
        part_steps=args.part_steps)
    box = init_islands.parse_box(args.box) if args.box else None
    report = init_islands.pre_run(args.code, args.budget, box, params)
    if args.json:
        for row in report.rows(kept_only=not args.all):
            print(json.dumps({"rule": report.rule, **init_islands.json_safe(row)},
                             allow_nan=False))
    else:
        print(init_islands.format_report(report))
        if args.all:
            for row in report.rows():
                print(json.dumps(init_islands.json_safe(row), allow_nan=False))
    return 0


def cmd_scan_start(args: argparse.Namespace) -> int:
    scan_mod.start(Path(args.description), RecipeStore(), args.threads, dry_run=args.dry_run,
                   unit_slots=args.unit_slots, max_units=args.max_units, warn=warn,
                   allow_dirty=args.allow_dirty)
    return 0


def cmd_scan_resume(args: argparse.Namespace) -> int:
    scan_mod.resume(args.name, RecipeStore(), args.threads, max_units=args.max_units,
                    allow_dirty=args.allow_dirty)
    return 0


def cmd_scan_list(args: argparse.Namespace) -> int:
    for scan in scan_mod.list_scans():
        state, done, runs = scan_mod.status(scan)
        print(f"{scan.name:24} {state:18} units {done}/{scan.spec.units:<6} runs {runs}")
    return 0


def cmd_scan_info(args: argparse.Namespace) -> int:
    scan_mod.print_info(scan_mod.ScanDir(args.name), sys.stdout)
    return 0


def cmd_scan_rules(args: argparse.Namespace) -> int:
    scan = scan_mod.ScanDir(args.name)
    n = scan_mod.fill_rules(scan, analysis=args.analysis, threads=args.threads,
                            allow_dirty=args.allow_dirty)
    print(f"{scan.name}: per-rule table of {n} units written to {scan.rules_dir}")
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


def start_gc_visual(replay: gc_export.Replay, store: RecipeStore,
                    gc_visual: str | None = None) -> Path:
    """Writes the replay into $CA_GOLD_PAN_DATA/show and starts gc_visual on it."""
    executable = find_gc_visual(gc_visual)
    path = gc_export.write_show_file(replay, store, data_dir() / "show")
    subprocess.Popen([executable, str(path)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return path


def cmd_show(args: argparse.Namespace) -> int:
    store = RecipeStore()
    replay = _replay(args, store)
    path = start_gc_visual(replay, store, args.gc_visual)
    print(f"{replay.description}\n{path}", file=sys.stderr)
    return 0


# ---- marks and the catalog

def target_of(run_id: str | None, spec: str | None, store: RecipeStore) -> tuple[str, str]:
    """(trajectory key, run id or '') of a run given by id or by a trajectory spec."""
    if (run_id is None) == (spec is None):
        raise ValueError("Give the run: SCAN:INDEX or --spec JSON")
    if run_id is not None:
        name, index = parse_run_id(run_id)
        return scan_mod.ScanDir(name).spec.run_at(index).trajectory.key, run_id
    trajectory = Trajectory.from_json(json.loads(spec))
    recipe_id = store.resolve(trajectory.init_recipe).id
    return Trajectory(trajectory.rule, recipe_id, trajectory.width, trajectory.height,
                      trajectory.seed).key, ""


def cmd_mark(args: argparse.Namespace) -> int:
    run_ids = [x for x in args.items if "=" not in x]
    if len(run_ids) > 1:
        raise ValueError(f"More than one run given: {', '.join(run_ids)}")
    tags: dict[str, tuple[str, ...]] = {}
    for item in args.items:
        if "=" in item:
            aspect, _, text = item.partition("=")
            if aspect in tags:
                raise ValueError(f"Aspect '{aspect}' given twice")
            tags[aspect] = parse_tags(text)
            if not tags[aspect]:
                raise ValueError(f"No tags for '{aspect}': to remove its mark, use --remove")
    if not tags and not args.remove and args.comment is None:
        raise ValueError("Nothing to do: give ASPECT=TAG,TAG marks, --remove ASPECT or "
                         "--comment TEXT")
    if set(tags) & set(args.remove):
        raise ValueError("An aspect can't be set and removed at once")
    store = RecipeStore()
    labels = Labels(store=store)
    target, run = target_of(run_ids[0] if run_ids else None, args.spec, store)
    written = []
    if tags or args.remove:
        written += labels.set_marks(target, {**tags, **{a: () for a in args.remove}}, run=run,
                                    step=args.step, author=args.author)
    for m in written:
        what = "removed" if not m.tags else "= " + ",".join(m.tags)
        at = f", step {m.step}" if m.step is not None else ""
        print(f"{m.aspect} {what}  ({m.author}, {target}{at})", file=sys.stderr)
    if args.comment is not None:
        c = labels.set_comment(target, args.comment, run=run, author=args.author)
        print(f"comment {'removed' if not c.text else 'set'}  ({c.author}, {target})",
              file=sys.stderr)
    return 0


def cmd_marks(args: argparse.Namespace) -> int:
    where, params = [], []
    if args.run is not None or args.spec is not None:
        target, _ = target_of(args.run, args.spec, RecipeStore())
        where.append("target = ?")
        params.append(target)
    filters = (("author", args.author),) if args.comments else (
        ("aspect", args.aspect), ("author", args.author))
    for column, value in filters:
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)
    if args.tag is not None and not args.comments:
        where.append("list_contains(tags, ?)")
        params.append(args.tag)
    view = ("comments" if args.comments else "marks") + ("_log" if args.log else "")
    sql = f"SELECT * FROM {view}" + (f" WHERE {' AND '.join(where)}" if where else "")
    return _print_query(args, sql, params, order_by="time")


def cmd_tags(args: argparse.Namespace) -> int:
    sql = "SELECT * FROM tag_vocabulary" + (" WHERE aspect = ?" if args.aspect else "")
    return _print_query(args, sql, [args.aspect] if args.aspect else None)


def cmd_aspects(args: argparse.Namespace) -> int:
    labels = Labels()
    aspects = labels.aspects()
    if args.json:
        print(json.dumps([a.to_json() for a in aspects], indent=1))
        return 0
    if not labels.aspects_path.exists():
        print(f"(the default vocabulary; written to {labels.aspects_path} with the first "
              "mark)", file=sys.stderr)
    for a in aspects:
        status = "" if a.status == "active" else f"  [{a.status}]"
        print(f"{a.name}{status}  (since {a.since})\n  {a.doc}")
    return 0


def cmd_labels_check(args: argparse.Namespace) -> int:
    labels = Labels()
    problems = labels.check()
    for p in problems:
        print(p)
    if problems:
        return 1
    glossary = labels.glossary()
    print(f"ok: {len(labels.log())} mark lines, {len(labels.current())} current marks, "
          f"{len(labels.current_comments())} comments, {len(labels.aspects())} aspects, "
          f"{len(glossary)} glossary entries", file=sys.stderr)
    missing = labels.missing_glossary_tags()
    empty = [e.tag for e in glossary if not e.doc]
    if missing:
        print(f"note: {len(missing)} tags in use have no glossary entry "
              "(`labels glossary --add-missing`)", file=sys.stderr)
    if empty:
        print(f"note: {len(empty)} glossary entries have an empty doc", file=sys.stderr)
    return 0


def cmd_labels_compact(args: argparse.Namespace) -> int:
    before, after = Labels().compact()
    print(f"{before} lines -> {after} (current marks and comments)", file=sys.stderr)
    return 0


def cmd_labels_migrate(args: argparse.Namespace) -> int:
    labels = Labels()
    if not labels.needs_migration():
        print(f"Nothing to migrate: {labels.legacy_marks_path} does not exist",
              file=sys.stderr)
        return 0
    marks, report = labels.migration()
    for line in report:
        print(line)
    if not args.apply:
        print(f"\n{len(marks)} marks would be written to {labels.marks_path}; "
              f"{labels.legacy_marks_path.name} would become {labels.archived_marks_path.name}. "
              "Run with --apply to migrate.", file=sys.stderr)
        return 0
    labels.migrate()
    print(f"\n{len(marks)} marks written to {labels.marks_path}; the old log is "
          f"{labels.archived_marks_path}", file=sys.stderr)
    return 0


def cmd_labels_glossary(args: argparse.Namespace) -> int:
    labels = Labels()
    if args.sort:
        changed = labels.sort_glossary()
        print(f"{labels.glossary_path}: " + ("entries sorted by tag" if changed
                                              else "already sorted"), file=sys.stderr)
        if not args.add_missing:
            return 0
    if args.add_missing:
        added = labels.add_missing_glossary_entries()
        print(f"{len(added)} entries with an empty doc added to {labels.glossary_path}"
              + (f": {', '.join(added)}" if added else ""), file=sys.stderr)
        return 0
    entries = labels.glossary()
    used = {v["tag"] for v in labels.vocabulary()}
    if args.json:
        print(json.dumps([e.to_json() | {"in_use": e.tag in used} for e in entries], indent=1))
        return 0
    for e in entries:
        extra = "".join(f"  [{k}: {', '.join(v)}]" for k, v in
                        (("see also", e.see_also), ("renamed from", e.renamed_from))
                        if v)
        print(f"{e.tag}  ({e.aspect}){'' if e.tag in used else '  (not in use)'}{extra}\n"
              f"  {e.doc or '-'}")
    missing = labels.missing_glossary_tags()
    if missing:
        print(f"\n{len(missing)} tags in use have no entry (--add-missing adds them): "
              + ", ".join(missing), file=sys.stderr)
    return 0


def cmd_labels_rename_tag(args: argparse.Namespace) -> int:
    labels = Labels()
    lines = labels.tag_change(args.old, args.new, args.aspect, args.to_aspect)
    if not lines:
        raise LabelsError(f"No current mark has tag '{args.old}'"
                          + (f" in aspect '{args.aspect}'" if args.aspect else ""))
    current = {m.key: m for m in labels.current()}
    for m in lines:
        before = current.get(m.key)
        print(f"{m.run or m.target}  {m.aspect}{f' @{m.step}' if m.step is not None else ''}"
              f" ({m.author}): {','.join(before.tags) if before else '-'} -> "
              f"{','.join(m.tags) or '(removed)'}")
    old, new = normalize_tag(args.old), normalize_tag(args.new or args.old)
    entries = {e.tag: e for e in labels.glossary()}
    if old in entries:
        changes = ([f"renamed to {new}" + (" (merged into its entry)" if new in entries else "")]
                   if new != old else [])
        if args.to_aspect and args.to_aspect != entries[old].aspect:
            changes.append(f"aspect {entries[old].aspect} -> {args.to_aspect}")
        if changes:
            print(f"glossary: {old}: {', '.join(changes)}")
    if not args.apply:
        print(f"\n{len(lines)} mark lines would be written. Run with --apply to change them.",
              file=sys.stderr)
        return 0
    labels.change_tag(args.old, args.new, args.aspect, args.to_aspect)
    print(f"\n{len(lines)} mark lines written to {labels.marks_path}", file=sys.stderr)
    return 0


def cmd_catalog(args: argparse.Namespace) -> int:
    catalog = catalog_mod.Catalog()
    if args.db:
        catalog.write_db(Path(args.db), force=args.force)
        print(f"wrote {args.db} (generated: regenerate it after new aspects or code "
              "changes)", file=sys.stderr)
    if args.output or not args.db:
        text = catalog.render()
        if args.output in (None, "-"):
            sys.stdout.write(text)
        else:
            Path(args.output).write_text(text)
    return 0


def _page_window(args: argparse.Namespace) -> tuple[int, int | None]:
    if args.page < 1 or args.page_size < 0:
        raise ValueError("--page must be >= 1 and --page-size >= 0")
    limit = args.page_size or None
    return (args.page - 1) * (limit or 0), limit


def _print_page(page: catalog_mod.Page, fmt: str, out=None) -> None:
    out = out or sys.stdout
    if fmt == "json":
        out.write(json.dumps(page.to_json()) + "\n")
        return
    if not page.columns:
        return
    if fmt == "csv":
        import csv
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(page.columns)
        for row in page.rows:
            writer.writerow(
                [json.dumps(catalog_mod.json_value(v)) if isinstance(v, (list, dict)) else
                 ("" if v is None else v) for v in row])
    else:
        width = shutil.get_terminal_size().columns if out.isatty() else 100000
        page.relation.show(max_rows=len(page.rows) + 1, max_width=width)
    out.flush()
    print(f"rows {page.first}-{page.last} of {page.total}" if page.rows
          else f"no rows (of {page.total})", file=sys.stderr)


def _print_query(args: argparse.Namespace, sql: str, params: list | None = None,
                 order_by: str | None = None, con=None, filters: list | None = None) -> int:
    con = con or catalog_mod.Catalog().connect()
    offset, limit = _page_window(args)
    page = catalog_mod.query(con, sql, params, order_by=args.order_by or order_by,
                             offset=offset, limit=limit, filters=filters)
    _print_page(page, args.format)
    return 0


SQL_HELP = """\
Statements end with ';' (may span lines). Dot commands:
  .next / .prev       the next / previous page of the last result
  .page N             page N of the last result
  .page-size K        rows per page (0: all)
  .format F           table, csv or json
  .help, .quit (or Ctrl+D)
Views: runs, runs_marked, scans, aspects, marks, marks_log, marks_wide, tags_long,
tag_vocabulary, glossary, comments, comments_log, unscanned_trajectories,
recipe_names
(`ca_gold_pan catalog` prints their definitions)."""


def sql_prompt(con, args: argparse.Namespace) -> int:
    """An interactive prompt (the DuckDB CLI isn't required)."""
    try:
        import readline
        history = data_dir() / ".sql_history"
        if history.exists():
            readline.read_history_file(history)
    except (ImportError, OSError):
        readline = None
    print("ca_gold_pan sql: the catalog's views over " + str(data_dir()) + "; .help for help",
          file=sys.stderr)
    last_sql, page_no = None, 1
    page_size, fmt = args.page_size, args.format
    buffer = []

    def show() -> None:
        limit = page_size or None
        page = catalog_mod.query(con, last_sql, offset=(page_no - 1) * (limit or 0),
                                 limit=limit)
        _print_page(page, fmt)

    try:
        while True:
            try:
                line = input("... " if buffer else "sql> ")
            except EOFError:
                print(file=sys.stderr)
                break
            except KeyboardInterrupt:
                print(file=sys.stderr)
                buffer = []
                continue
            stripped = line.strip()
            try:
                if not buffer and stripped.startswith("."):
                    command, _, arg = stripped.partition(" ")
                    if command == ".quit":
                        break
                    if command == ".help":
                        print(SQL_HELP)
                    elif command in (".next", ".prev", ".page"):
                        if last_sql is None:
                            raise ValueError("No result yet")
                        page_no = (page_no + 1 if command == ".next" else
                                   max(1, page_no - 1) if command == ".prev" else int(arg))
                        if page_no < 1:
                            raise ValueError("Pages start at 1")
                        show()
                    elif command == ".page-size":
                        page_size = int(arg)
                        if page_size < 0:
                            raise ValueError("The page size must be >= 0")
                    elif command == ".format":
                        if arg not in ("table", "csv", "json"):
                            raise ValueError("Formats: table, csv, json")
                        fmt = arg
                    else:
                        raise ValueError(f"Unknown command {command} (.help)")
                    continue
                buffer.append(line)
                if not stripped.endswith(";"):
                    continue
                last_sql, page_no, buffer = "\n".join(buffer).strip().rstrip(";"), 1, []
                show()
            except ValueError as e:
                print(f"error: {e}", file=sys.stderr)
    finally:
        if readline is not None:
            try:
                history.parent.mkdir(parents=True, exist_ok=True)
                readline.write_history_file(history)
            except OSError:
                pass
    return 0


def cmd_sql(args: argparse.Namespace) -> int:
    from ca_gold_pan import presets as presets_mod
    if sum(x is not None for x in (args.query, args.file, args.preset)) > 1:
        raise ValueError("Give one of: a query, -f FILE, --preset NAME")
    con = catalog_mod.Catalog().connect()
    filters = list(args.filter or [])
    order_by = None
    if args.preset is not None:
        preset = presets_mod.Presets().get(args.preset)
        sql = preset.sql_for(args.scan)
        filters = preset.filters + filters
        order_by = ", ".join(f'"{k["field"]}" {k["dir"].upper()} NULLS LAST'
                             for k in preset.sort) or None
    elif args.query is None and args.file is None:
        if filters or args.scan:
            raise ValueError("--filter and --scan need a query, -f FILE or --preset")
        return sql_prompt(con, args)
    else:
        sql = args.query if args.query is not None else Path(args.file).read_text()
        if args.scan:
            sql = presets_mod.substitute_scans(sql, args.scan)
    return _print_query(args, sql, con=con, order_by=order_by, filters=filters)


def cmd_report_tags(args: argparse.Namespace) -> int:
    from ca_gold_pan import features, tag_report, tagstats
    con = catalog_mod.Catalog().connect()
    table = features.load(con, args.scan)

    def progress(done: int, total: int, label: str) -> None:
        if sys.stderr.isatty():
            print(f"\r{done}/{total} tags {label[:40]:40}", end="" if done < total else "\n",
                  file=sys.stderr, flush=True)
    analysis = tagstats.analyse(con, args.scan, table, shuffles=args.shuffles,
                                draws=args.draws, min_runs=args.min_runs, seed=args.seed,
                                diagnostic=not args.no_diagnostic, progress=progress)
    if not analysis.results:
        raise ValueError(f"No tag of scan {args.scan!r} has {args.min_runs} runs with it and "
                         f"{args.min_runs} with other tags of its aspect")
    if args.json:
        print(tag_report.dumps(analysis))
        return 0
    out = Path(args.output or f"tags-{args.scan}.html")
    out.write_text(tag_report.render(analysis, ui=args.ui))
    separated = sum(r.separated for r in analysis.results)
    print(f"{out}: {len(analysis.results)} tags, {separated} separated (p < 0.05)")
    return 0


def cmd_presets(args: argparse.Namespace) -> int:
    from ca_gold_pan import presets as presets_mod
    for p in presets_mod.Presets().all():
        print(f"{p.name:24} {'built-in' if p.builtin else 'own':9} {p.title}")
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    from ca_gold_pan.ui.server import serve
    return serve(args.port, open_browser=not args.no_browser)


def add_output_arguments(p: argparse.ArgumentParser, page_size: int) -> None:
    g = p.add_mutually_exclusive_group()
    g.add_argument("--csv", dest="format", action="store_const", const="csv",
                   help="print CSV (lists as JSON)")
    g.add_argument("--json", dest="format", action="store_const", const="json",
                   help="print JSON: {columns, rows, total, offset, limit}")
    p.set_defaults(format="table")
    p.add_argument("--page", type=int, default=1, help="page number, from 1 (default 1)")
    p.add_argument("--page-size", type=int, default=page_size,
                   help=f"rows per page, 0 for all (default {page_size})")
    p.add_argument("--order-by", metavar="SQL",
                   help="order the result, e.g. 'overall DESC NULLS LAST, run_index'")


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
                    "($CA_GOLD_PAN_DATA/store; the data directory defaults to ca_gold_pan_data "
                    "next to the graph_computation repository).")
    rsub = p.add_subparsers(dest="recipe_command", required=True, metavar="<recipe command>")
    q = rsub.add_parser("add", help="add a recipe file (and files it refers to)")
    q.add_argument("file", help="the recipe, a .gc file")
    q.add_argument("--name", help="name for the recipe (default: the file name without .gc)")
    q.set_defaults(func=cmd_recipe_add)
    q = rsub.add_parser(
        "island", help="store the recipe of one island (e.g. B0:2x2:10/21)",
        description="Stores the preset recipe islands with its input island set to the given "
                    "code, so that runs (ca_gold_pan run --init ID, the web UI) start from that "
                    "island whatever the seed, its box centred on the background. Unlike the "
                    "preset, it is not flip-symmetric: with flip_sym cover it gets a ~flip "
                    "variant. The code is checked against the rule's state count when it runs.")
    q.add_argument("code", help="the island code, B<background>:<w>x<h>:<rows>")
    q.add_argument("--name", help="name for the recipe (default: none; refer to it by its id)")
    q.set_defaults(func=cmd_recipe_island)
    q = rsub.add_parser("list", help="list stored recipes")
    q.set_defaults(func=cmd_recipe_list)
    q = rsub.add_parser(
        "prune", help="remove unnamed recipes nothing refers to (a dry run unless --apply)",
        description="Lists, and with --apply removes, the recipes of the store that have no "
                    "name and are referred to by no scan (spec.json), line of the marks or "
                    "comments files, or flipped variant, then the files no remaining recipe "
                    "refers to. With --named, named recipes count too (presets and their ~flip "
                    "twins are always kept); their names are removed with them. Recipes of "
                    "trial runs (the "
                    "web UI's editor) are in the scratch store $CA_GOLD_PAN_DATA/tmp/store "
                    "until saved or marked; --scratch empties it.")
    q.add_argument("--apply", action="store_true", help="remove (default: only list)")
    q.add_argument("--scratch", action="store_true", help="also empty the scratch store")
    q.add_argument("--named", action="store_true",
                   help="named recipes too, if nothing else refers to them (not presets)")
    q.set_defaults(func=cmd_recipe_prune)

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
    q.add_argument("--allow-dirty", action="store_true",
                   help="run even if graph_computation's tree has changes or differs from the "
                        "build (or, on resume, from the scan's revision); logged as unclean")
    q.set_defaults(func=cmd_scan_start)
    q = ssub.add_parser("resume", help="run the missing units of a scan")
    q.add_argument("name", help="the scan's name")
    q.add_argument("-j", "--threads", type=int, default=0,
                   help="threads (default: all hardware threads)")
    q.add_argument("--max-units", type=int, help=argparse.SUPPRESS)
    q.add_argument("--allow-dirty", action="store_true",
                   help="run even if graph_computation's tree has changes or differs from the "
                        "build (or, on resume, from the scan's revision); logged as unclean")
    q.set_defaults(func=cmd_scan_resume)
    q = ssub.add_parser("list", help="list scans")
    q.set_defaults(func=cmd_scan_list)
    q = ssub.add_parser("info", help="show a scan's spec, status and log")
    q.add_argument("name", help="the scan's name")
    q.set_defaults(func=cmd_scan_info)
    q = ssub.add_parser(
        "rules", help="write a scan's per-rule table from its files, with rule features",
        description="Writes the per-rule table (rules/u*.parquet, catalog view `rules`) of "
                    "every written unit of a scan from its files, without runs: per rule the "
                    "counts of its runs (made, kept, dropped per test, stopped) and its "
                    "features from the table alone (ca_gold_pan/doc/rule-features.md). "
                    "Replaces the files there. Scans write the counts themselves; use this "
                    "to add features, or for scans made before the table existed.")
    q.add_argument("name", help="the scan's name")
    q.add_argument("--analysis", choices=["full", "cheap", "none"], default="full",
                   help="features: full (default), cheap (no tilings, no stability: about "
                        "8 times faster), none (counts only)")
    q.add_argument("-j", "--threads", type=int, default=0,
                   help="threads (default: all hardware threads)")
    q.add_argument("--allow-dirty", action="store_true",
                   help="run even if graph_computation's tree has changes or differs from the "
                        "build; logged as unclean")
    q.set_defaults(func=cmd_scan_rules)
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
        "rule", help="show what a rule table tells before any run",
        description="Features of rules from their tables alone (vibe 000013): table "
                    "statistics, the map of uniform fields, one-step gates for seeds on fixed "
                    "backgrounds, the mean-field series from several starts. Definitions: "
                    "ca_gold_pan/doc/rule-features.md.")
    p.add_argument("codes", nargs="+", metavar="CODE", help="rule codes, e.g. 2n:00-100000")
    p.add_argument("--steps", type=int, default=100, help="length of each mean-field series")
    p.add_argument("--json", action="store_true", help="one JSON object per rule")
    p.set_defaults(func=cmd_rule)

    p = sub.add_parser(
        "islands", help="pre-run the first islands of a rule's state count",
        description="Islands as initial states (vibe 000014, A1): enumerates the first "
                    "islands of the rule's state count (small patterns on a uniform "
                    "background, up to the symmetries of the square, simplest first), "
                    "pre-runs each exactly for T steps, merges islands that reach a frame "
                    "of an earlier one, and says which outcomes the profiles keep. "
                    "Definitions: ca_gold_pan/doc/init-islands.md.")
    p.add_argument("code", metavar="CODE", help="rule code, e.g. 2n:00-100000")
    p.add_argument("--budget", type=int, required=True,
                   help="most islands to pre-run (mandatory: it sets the cost)")
    p.add_argument("--box", metavar="WxH",
                   help="stop after this box in the enumeration order (by area, squarer "
                        "first), e.g. 3x3")
    p.add_argument("--profile", default="movers", metavar="NAMES",
                   help="which outcomes are kept: movers, fillers, or both as "
                        "movers,fillers (kept if either keeps it; default movers)")
    p.add_argument("--max-speed", type=float, default=0.75,
                   help="movers: growth in all directions with an active interior is kept "
                        "below this growth speed (1 is the light speed; default 0.75)")
    p.add_argument("--keep-spaceships", action="store_true", help="fillers: keep spaceships")
    p.add_argument("--steps", type=int, default=64, help="T, steps of each pre-run (64)")
    p.add_argument("--transient", type=int, default=10,
                   help="t0: growth is measured from this step to T (10)")
    p.add_argument("--growth", type=int, default=8,
                   help="G: growth of the box's width or height that counts (8)")
    p.add_argument("--depth", type=int, default=4,
                   help="d: interior cells are at least d cells from the box edge (4)")
    p.add_argument("--still-share", type=float, default=0.05,
                   help="the interior is still if at most this share of it changed over "
                        "the background's period (0.05)")
    p.add_argument("--merge-cells", type=int, default=1024,
                   help="merging is checked on frames whose box has at most this many "
                        "cells (1024)")
    p.add_argument("--early-step", type=int, default=24,
                   help="the early stop: at this step, growth in all directions at least "
                        "at the early speed with more than the early share of the interior "
                        "changed ends the pre-run (0: never; 24)")
    p.add_argument("--early-speed", type=float, default=None,
                   help="the growth speed from which the early stop applies (default: "
                        "--max-speed)")
    p.add_argument("--early-share", type=float, default=0.25,
                   help="the share of changed interior cells above which the early stop "
                        "applies (0.25)")
    p.add_argument("--debris-steps", type=int, default=256,
                   help="spaceships with debris: an island ending as bounded_aperiodic or "
                        "grows_line whose frame at T does not split into parts apart "
                        "forever is evolved again to this step and split there (0: no "
                        "analysis; 256)")
    p.add_argument("--part-steps", type=int, default=256,
                   help="the most steps the parts of a split run alone before each must "
                        "have repeated (256)")
    p.add_argument("--all", action="store_true",
                   help="also list every island (JSON lines), not only the kept ones")
    p.add_argument("--json", action="store_true",
                   help="the kept islands (all with --all) as JSON lines")
    p.set_defaults(func=cmd_islands)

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

    p = sub.add_parser(
        "mark", help="set, change or remove marks (tags) and the comment of a run",
        description="A mark is the set of tags of one aspect (see `aspects`), given to the "
                    "run's trajectory (rule, initial-state recipe, size, seed), so it "
                    "applies to the same trajectory in every scan; with --step, an "
                    "observation at that step. Tags: lower case letters, digits, - . = + "
                    "(spaces and _ become -); `seen` says reviewed, nothing else to say. "
                    "Marks replace the aspect's tags; lines are appended to "
                    "$CA_GOLD_PAN_DATA/labels/tags.csv (comments to comments.csv), the "
                    "latest line wins. Example: ca_gold_pan mark example-rules:12 "
                    "texture=maze,islands overall=seen --comment 'chaotizes at 500x500'")
    p.add_argument("items", nargs="*", metavar="SCAN:INDEX | ASPECT=TAG,TAG",
                   help="the run, then marks, e.g. texture=maze,islands overall=seen")
    p.add_argument("--spec", metavar="JSON",
                   help="the run by its trajectory instead: {rule, init_recipe, seed, width, "
                        "height}")
    p.add_argument("--remove", action="append", default=[], metavar="ASPECT",
                   help="remove your current mark of an aspect (repeatable)")
    p.add_argument("--step", type=int, help="the marks are observations at this step")
    p.add_argument("--comment", help="set your comment on the run (empty: remove it)")
    p.add_argument("--author", help="author name (default: $CA_GOLD_PAN_AUTHOR, else the "
                                    "login name)")
    p.set_defaults(func=cmd_mark)

    p = sub.add_parser(
        "marks", help="list marks or comments",
        description="Lists the current marks (the latest line per target, aspect, author and "
                    "step), or with --log every line of the log; with --comments the "
                    "comments instead.")
    p.add_argument("--run", metavar="SCAN:INDEX", help="only marks of this run's trajectory")
    p.add_argument("--spec", metavar="JSON", help="only marks of this trajectory")
    p.add_argument("--aspect", help="only this aspect")
    p.add_argument("--tag", help="only marks with this tag")
    p.add_argument("--author", help="only this author")
    p.add_argument("--comments", action="store_true", help="comments instead of marks")
    p.add_argument("--log", action="store_true",
                   help="every line of the log (including changed and removed marks)")
    add_output_arguments(p, page_size=catalog_mod.DEFAULT_PAGE_SIZE)
    p.set_defaults(func=cmd_marks)

    p = sub.add_parser("tags", help="list the tags in use",
                       description="The tags of current marks, with the number of "
                                   "trajectories tagged, most used first.")
    p.add_argument("--aspect", help="only this aspect")
    add_output_arguments(p, page_size=0)
    p.set_defaults(func=cmd_tags)

    p = sub.add_parser("aspects", help="show the aspect vocabulary of marks",
                       description="Shows $CA_GOLD_PAN_DATA/labels/aspects.yaml (edit it to "
                                   "add aspects).")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.set_defaults(func=cmd_aspects)

    p = sub.add_parser("labels", help="check, compact or migrate the labels files; the tag "
                                      "glossary; rename tags")
    lsub = p.add_subparsers(dest="labels_command", required=True, metavar="<labels command>")
    q = lsub.add_parser("check", help="validate aspects.yaml, tags.csv and comments.csv")
    q.set_defaults(func=cmd_labels_check)
    q = lsub.add_parser("compact",
                        help="rewrite tags.csv and comments.csv with only the current lines "
                             "(drops the history of changed and removed ones)")
    q.set_defaults(func=cmd_labels_compact)
    q = lsub.add_parser("migrate",
                        help="convert marks of values and notes (marks.csv) to tags: a note "
                             "split at commas becomes the tags (no note: seen), values are "
                             "dropped; prints what it does, --apply does it")
    q.add_argument("--apply", action="store_true", help="migrate (default: only print)")
    q.set_defaults(func=cmd_labels_migrate)
    q = lsub.add_parser("glossary",
                        help="show the tag glossary (glossary.yaml: what each tag means) and "
                             "the tags in use without an entry")
    q.add_argument("--add-missing", action="store_true",
                   help="add an entry with an empty doc for each tag in use without one (in "
                        "sorted place if the entries are sorted, else at the end)")
    q.add_argument("--sort", action="store_true",
                   help="sort the entries by tag (numbers first, by value), each kept as "
                        "written with the comments just above it")
    q.add_argument("--json", action="store_true", help="print JSON")
    q.set_defaults(func=cmd_labels_glossary)
    q = lsub.add_parser("rename-tag",
                        help="rename a tag in all current marks (authors, runs, steps kept) "
                             "and in the glossary, or move it to another aspect; prints what "
                             "it does, --apply does it",
                        description="Examples: rename-tag fractal-filler-2 fractal-fill; "
                                    "rename-tag crystallization --aspect texture --to-aspect "
                                    "dynamics (a move).")
    q.add_argument("old", help="the tag to change")
    q.add_argument("new", nargs="?", help="its new name (default: the same, with --to-aspect)")
    q.add_argument("--aspect", help="check that every use of the tag is in this aspect (a "
                                    "tag is renamed or moved in all its uses)")
    q.add_argument("--to-aspect", help="move the tag, all its uses and its glossary entry, to "
                                       "this aspect (the same author's mark "
                                       "at the same step)")
    q.add_argument("--apply", action="store_true", help="change the marks (default: only print)")
    q.set_defaults(func=cmd_labels_rename_tag)

    p = sub.add_parser(
        "sql", help="query scans and marks with SQL (DuckDB)",
        description="Runs a query on the catalog's views (runs, runs_marked, scans, aspects, "
                    "marks, marks_log, marks_wide, tags_long, tag_vocabulary, glossary, comments, "
                    "unscanned_trajectories, rules, "
                    "comments_log) and macros (tail_mean, head_mean, "
                    "series_trend, series_min/max/mean/std/first/last, von_neumann, "
                    "is_frozen, is_noise, memory_series, ...). Without a query: an "
                    "interactive prompt. Pages need a stable order: add ORDER BY or "
                    "--order-by when paging.")
    p.add_argument("query", nargs="?", help="the SQL query")
    p.add_argument("-f", "--file", help="read the query from a file")
    p.add_argument("--preset", metavar="NAME",
                   help="run a preset (built-in or $CA_GOLD_PAN_DATA/queries/NAME.yaml) with "
                        "its filters and sort; see `presets`")
    p.add_argument("--scan", metavar="NAME", action="append",
                   help="a scan of the set $scans in the query stands for (repeatable; $scan: "
                        "the one scan)")
    p.add_argument("--filter", action="append", metavar="FILTER",
                   help="keep rows passing a filter, e.g. 'activity_mean > 0.1', "
                        "'tags ~ glider', 'vn(activity) > 3' (repeatable; "
                        "reductions of series: min max mean std first last trend vn)")
    add_output_arguments(p, page_size=catalog_mod.DEFAULT_PAGE_SIZE)
    p.set_defaults(func=cmd_sql)

    p = sub.add_parser("report", help="analyses written as reports")
    rsub = p.add_subparsers(dest="report_command", required=True, metavar="<report>")
    q = rsub.add_parser(
        "tags", help="which metrics separate each tag (an HTML file)",
        description="For each tag, the features (metrics and reductions of their series) that "
                    "separate its runs from runs with other tags of the same aspect, compared "
                    "within the same start, with a chance level from shuffles; plus a check "
                    "of the series reductions and tag similarity. Untagged runs take no part. "
                    "See vibe 000006 for the method.")
    q.add_argument("--scan", required=True, help="the scan whose tagged runs are analysed")
    q.add_argument("-o", "--output", help="the HTML file (default tags-SCAN.html)")
    q.add_argument("--json", action="store_true", help="print the results as JSON instead")
    q.add_argument("--shuffles", type=int, default=500,
                   help="shuffles per tag for the chance level (default 500)")
    q.add_argument("--draws", type=int, default=200,
                   help="bootstrap draws of rules for intervals (default 200)")
    q.add_argument("--min-runs", type=int, default=2,
                   help="runs needed with the tag and without it (default 2)")
    q.add_argument("--seed", type=int, default=0, help="random seed (default 0)")
    q.add_argument("--no-diagnostic", action="store_true",
                   help="skip comparing reductions with raw time bins and thirds")
    q.add_argument("--ui", default="http://127.0.0.1:8765",
                   help="base URL of `ca_gold_pan ui` for run links")
    q.set_defaults(func=cmd_report_tags)

    p = sub.add_parser("presets", help="list the query presets (built-in and own)",
                       description="Own presets are $CA_GOLD_PAN_DATA/queries/NAME.yaml with "
                                   "title, sql ($scan: a scan's name), and optionally "
                                   "filters, sort and hidden (columns); the web UI saves them.")
    p.set_defaults(func=cmd_presets)

    p = sub.add_parser(
        "catalog", help="print the catalog's SQL, or write it as a DuckDB database",
        description="The catalog (ca_gold_pan/sql/catalog.sql, rendered for "
                    "$CA_GOLD_PAN_DATA) defines the views and macros of `sql`. Use the "
                    "printed SQL with `duckdb -init FILE`, or --db for a database file with "
                    "the views (generated: regenerate it after new aspects or code changes).")
    p.add_argument("-o", "--output", help="write the SQL to a file (default: stdout)")
    p.add_argument("--db", metavar="FILE", help="write a DuckDB database file with the views")
    p.add_argument("--force", action="store_true", help="overwrite an existing --db file")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser(
        "ui", help="the web UI: browse scans and runs, watch runs, mark them",
        description="Starts a local web server (127.0.0.1 only) and opens the explorer in the "
                    "browser. The printed URL carries a session token; Ctrl+C stops it.")
    p.add_argument("--port", type=int, default=8765, help="port (default 8765)")
    p.add_argument("--no-browser", action="store_true", help="don't open a browser")
    p.set_defaults(func=cmd_ui)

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
