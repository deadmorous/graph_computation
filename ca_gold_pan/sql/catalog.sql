-- The catalog of ca_gold_pan: views and macros over the data directory (scans, labels).
--
-- A template: ca_gold_pan/python/ca_gold_pan/catalog.py fills in the {{...}} parts (paths of
-- the data directory, sources that are empty when no files exist yet, the aspect columns
-- from labels/aspects.yaml) and runs it in every `ca_gold_pan sql` connection;
-- `ca_gold_pan catalog` prints it, `ca_gold_pan catalog --db FILE` writes a DuckDB database
-- file with the same views for outside tools. See vibes/000003_scanner-plan.md, "M4 in detail".
--
-- Derived quantities are macros, never stored columns: a changed idea changes a macro.

-- ---- macros on time series (lists of time bins)

-- The last (first) fraction of a series, at least one element.
CREATE OR REPLACE MACRO series_tail(xs, fraction) AS
    list_slice(xs, greatest(1, len(xs) - greatest(1, ceil(len(xs) * fraction))::BIGINT + 1),
               len(xs));
CREATE OR REPLACE MACRO series_head(xs, fraction) AS
    list_slice(xs, 1, greatest(1, ceil(len(xs) * fraction))::BIGINT);
-- Mean of the last (first) fraction of a series.
CREATE OR REPLACE MACRO tail_mean(xs, fraction) AS list_avg(series_tail(xs, fraction));
CREATE OR REPLACE MACRO head_mean(xs, fraction) AS list_avg(series_head(xs, fraction));
-- Mean of the last third minus mean of the first third.
CREATE OR REPLACE MACRO series_trend(xs) AS tail_mean(xs, 1 / 3) - head_mean(xs, 1 / 3);
-- Reductions of a series to one number (the web UI's filters use them too).
CREATE OR REPLACE MACRO series_min(xs) AS list_min(xs);
CREATE OR REPLACE MACRO series_max(xs) AS list_max(xs);
CREATE OR REPLACE MACRO series_mean(xs) AS list_avg(xs);
CREATE OR REPLACE MACRO series_std(xs) AS list_stddev_samp(xs);
CREATE OR REPLACE MACRO series_first(xs) AS xs[1];
CREATE OR REPLACE MACRO series_last(xs) AS xs[len(xs)];
-- The von Neumann ratio: the sum of squared successive differences over the sum of squared
-- deviations from the mean. About 2 for noise, near 0 for a smooth trend, near 4 for
-- alternating values; NULL for a constant series.
CREATE OR REPLACE MACRO von_neumann(xs) AS
    list_sum(list_transform(list_slice(xs, 2, len(xs)), lambda v, i: (v - xs[i]) ^ 2))
    / nullif(list_sum(list_transform(xs, lambda v: (v - list_avg(xs)) ^ 2)), 0);
-- The share of NoChange entries (`-`) in a rule code's table (vibe 000004).
CREATE OR REPLACE MACRO nochange_share(rule) AS
    (length(split_part(rule, ':', 2)) - length(replace(split_part(rule, ':', 2), '-', '')))
    / length(split_part(rule, ':', 2));
-- Bands of activity (e.g. of tail_mean(activity, 0.25)), for stratified review.
CREATE OR REPLACE MACRO activity_band(x) AS
    CASE WHEN x IS NULL THEN NULL WHEN x = 0 THEN '0' WHEN x < 0.01 THEN '<0.01'
         WHEN x < 0.05 THEN '<0.05' WHEN x < 0.2 THEN '<0.2' ELSE '>=0.2' END;
-- Memory per bin, as the chaotic dull test reads it: temporal_mi_lag1 / state_entropy, the
-- share of a cell's entropy its previous state predicts; 1 where the entropy is 0. NULL for
-- runs without these metrics (ended by a dull stop).
CREATE OR REPLACE MACRO memory_series(temporal_mi_lag1, state_entropy) AS
    list_transform(list_zip(temporal_mi_lag1, state_entropy),
                   lambda z: CASE WHEN z[2] > 0 THEN z[1] / z[2] ELSE 1 END);
-- First guesses, to be tuned against marks (M6):
-- nothing changes in the last quarter of the run.
CREATE OR REPLACE MACRO is_frozen(activity) AS list_max(series_tail(activity, 0.25)) = 0;
-- states nearly equally frequent and neighbours uncorrelated in the last quarter.
CREATE OR REPLACE MACRO is_noise(state_entropy, spatial_corr_d1) AS
    tail_mean(state_entropy, 0.25) > 0.9 AND abs(tail_mean(spatial_corr_d1, 0.25)) < 0.05;

-- ---- runs: every row of every scan, plus the trajectory key that marks refer to and,
-- from the rule code `<state count><n|s>:...`, the state count, whether the cell itself
-- counts in its neighbourhood sum (s) and the share of NoChange entries (`-`)

CREATE OR REPLACE VIEW runs AS
SELECT *,
       rule || '|' || init_recipe || '|' || width || 'x' || height || '|' || seed AS trajectory,
       CAST(regexp_extract(rule, '^(\d+)[ns]:', 1) AS INTEGER) AS state_count,
       regexp_extract(rule, '^\d+([ns]):', 1) = 's' AS count_self,
       nochange_share(rule) AS nochange_share
FROM {{runs_source}};

-- Runs a scan's drop tests dropped (scans/<name>/dull/, description key drop_runs): the
-- columns of `runs` plus dull_reason, the test that dropped the run, and dull_step, the last
-- step of a run a dull stop ended (NULL otherwise, and in files from before stops; metric
-- columns of stopped runs are NULL). runs_all: both, with dull_reason NULL for kept runs. `runs` reads only kept runs, so it stays small.
CREATE OR REPLACE VIEW runs_dull AS
SELECT *,
       rule || '|' || init_recipe || '|' || width || 'x' || height || '|' || seed AS trajectory,
       CAST(regexp_extract(rule, '^(\d+)[ns]:', 1) AS INTEGER) AS state_count,
       regexp_extract(rule, '^\d+([ns]):', 1) = 's' AS count_self,
       nochange_share(rule) AS nochange_share
FROM {{dull_source}};

CREATE OR REPLACE VIEW runs_all AS
SELECT * FROM runs UNION ALL BY NAME SELECT * FROM runs_dull;

-- ---- rules: the per-rule table (scans/<name>/rules/u*.parquet, rule_table.py), one row
-- per scan and rule slot. A rule whose slots span two units has a row in each unit's file;
-- here its counts (runs, runs_kept, runs_dull, runs_stopped, dull_<test>, stopped_<test>)
-- are summed and the other columns taken from one of them. Plus state_count, count_self
-- and nochange_share from the rule code, as in `runs`.

CREATE OR REPLACE VIEW rules AS
SELECT *,
       CAST(regexp_extract(rule, '^(\d+)[ns]:', 1) AS INTEGER) AS state_count,
       regexp_extract(rule, '^\d+([ns]):', 1) = 's' AS count_self,
       nochange_share(rule) AS nochange_share
FROM (
    SELECT scan, rule_slot,
           first(COLUMNS(lambda c: c NOT IN ('scan', 'rule_slot', 'unit')
                                   AND NOT regexp_matches(c, '^(runs|dull_|stopped_)'))
                 ORDER BY unit),
           CAST(sum(COLUMNS('^(runs|dull_|stopped_)')) AS BIGINT)
    FROM {{rules_source}}
    GROUP BY scan, rule_slot);

-- ---- scans: one row per scan, from spec.json, log.jsonl and the unit files

CREATE OR REPLACE VIEW scans AS
WITH spec AS (
    SELECT regexp_replace(filename, '/spec\.json$', '') AS dir, *
    FROM {{spec_source}}
),
log AS (
    SELECT regexp_replace(filename, '/log\.jsonl$', '') AS dir, *,
           CASE event WHEN 'unit' THEN 1 WHEN 'interrupted' THEN 2 WHEN 'finished' THEN 3
                      ELSE 0 END AS event_rank
    FROM {{log_source}}
),
log_summary AS (
    SELECT dir,
           min(time) FILTER (event = 'start') AS created,
           max(time) AS last_event_time,
           -- the last event; times have whole seconds, so ties go to the later kind
           arg_max(event, (time, event_rank)) FILTER (event <> 'rules') AS last_event,
           coalesce(sum(runs) FILTER (event = 'unit'), 0) AS runs,
           sum(dull) FILTER (event = 'unit') AS runs_dull,
           list(DISTINCT code_version ORDER BY code_version)
               FILTER (code_version IS NOT NULL) AS code_versions,
           -- false if any session ran from an unclean revision (before that was logged:
           -- a -dirty build); NULL if unknown
           coalesce(bool_and(clean) FILTER (event IN ('start', 'resume')),
                    CASE WHEN bool_or(code_version LIKE '%-dirty') THEN false END) AS clean,
           any_value(expected_runs) FILTER (event = 'start') AS expected_runs,
           any_value(expected_exact) FILTER (event = 'start') AS expected_exact
    FROM log GROUP BY dir
),
unit_files AS (
    SELECT regexp_replace(file, '/units/[^/]*$', '') AS dir, count(*) AS units_done
    FROM {{units_source}} GROUP BY dir
),
sized AS (
    SELECT *,
           list_sum(list_transform(rule_blocks, lambda b: CASE WHEN b.kind = 'list'
                                                         THEN len(b.codes)::HUGEINT
                                                         ELSE b."last" - b."first" + 1 END))
               * len(recipes) * len(sizes) * len(seeds) AS index_slots
    FROM spec
)
SELECT s.name, s.description, s.flip_sym, s.protocol.steps AS steps,
       s.protocol.time_bins AS time_bins, s.protocol.metrics AS metrics,
       len(s.recipes) AS recipes, len(s.sizes) AS sizes, len(s.seeds) AS seeds,
       s.index_slots, s.unit_slots,
       ((s.index_slots + s.unit_slots - 1) // s.unit_slots)::BIGINT AS units,
       coalesce(u.units_done, 0) AS units_done,
       l.expected_runs, l.expected_exact,
       coalesce(l.runs, 0) AS runs, l.runs_dull,
       CASE WHEN coalesce(u.units_done, 0) >= (s.index_slots + s.unit_slots - 1) // s.unit_slots
                THEN 'finished'
            WHEN l.last_event = 'interrupted' THEN 'interrupted'
            WHEN l.last_event IN ('start', 'resume', 'unit') THEN 'running or crashed'
            ELSE 'incomplete' END AS status,
       l.created, l.last_event_time, l.code_versions, l.clean, s.dir AS path
FROM sized s
LEFT JOIN log_summary l USING (dir)
LEFT JOIN unit_files u USING (dir);

-- ---- labels: the aspect vocabulary, marks (tags) and comments (labels/aspects.yaml,
-- labels/tags.csv, labels/comments.csv; see labels.py)

CREATE OR REPLACE VIEW aspects AS
SELECT * FROM {{aspects_source}};

-- Every line of the marks log. tags: a list; empty: the line removes a mark. step: an
-- observation at that step; NULL: the run as measured.
CREATE OR REPLACE VIEW marks_log AS
SELECT target, aspect,
       CASE WHEN coalesce(tags, '') = '' THEN []::VARCHAR[] ELSE string_split(tags, ',') END
           AS tags,
       author, time, coalesce(run, '') AS run, step
FROM {{marks_source}};

-- The current marks: the latest line per (target, aspect, author, step), removed ones dropped.
CREATE OR REPLACE VIEW marks AS
SELECT * EXCLUDE (latest)
FROM (SELECT *, row_number() OVER (PARTITION BY target, aspect, author, step
                                   ORDER BY time DESC) AS latest
      FROM marks_log)
WHERE latest = 1 AND len(tags) > 0;

-- One row per tag of a current mark, and the tags in use with the number of targets.
CREATE OR REPLACE VIEW tags_long AS
SELECT target, aspect, author, step, time, run, unnest(tags) AS tag FROM marks;

-- The tag glossary (labels/glossary.yaml): what each tag means.
CREATE OR REPLACE VIEW glossary AS
SELECT * FROM {{glossary_source}};

-- Tags in use per aspect, most used first, with the glossary's doc ('' if none) and an
-- example: the latest tagged run and its target (a table row opens it).
CREATE OR REPLACE VIEW tag_vocabulary AS
SELECT v.tag, v.aspect, v.targets, coalesce(g.doc, '') AS doc, v.run, v.target
FROM (SELECT tag, aspect, count(DISTINCT target) AS targets,
             arg_max(run, time) FILTER (run <> '') AS run, arg_max(target, time) AS target
      FROM tags_long GROUP BY tag, aspect) v
LEFT JOIN glossary g USING (tag)
ORDER BY v.targets DESC, v.tag, v.aspect;

-- Every line of the comments log (empty text: the line removes a comment), and the current
-- comments: the latest line per (target, author).
CREATE OR REPLACE VIEW comments_log AS
SELECT target, author, time, coalesce(run, '') AS run, coalesce(text, '') AS text
FROM {{comments_source}};

CREATE OR REPLACE VIEW comments AS
SELECT * EXCLUDE (latest)
FROM (SELECT *, row_number() OVER (PARTITION BY target, author ORDER BY time DESC) AS latest
      FROM comments_log)
WHERE latest = 1 AND text <> '';

-- One row per marked trajectory: one column per active aspect (its tags, all authors, from
-- marks of the run as measured), all those tags, and counts over all its marks (steps too).
CREATE OR REPLACE VIEW marks_wide AS
SELECT target,{{aspect_columns}}
       list_sort(list_distinct(flatten(list(tags) FILTER (step IS NULL)))) AS tags,
       count(*) AS mark_count,
       list(DISTINCT author ORDER BY author) AS mark_authors,
       max(time) AS mark_time
FROM marks GROUP BY target;

-- Marks by rule, recipe and seed (any size, any step): what a trajectory's related
-- observations are found in.
CREATE OR REPLACE MACRO trajectory_base(key) AS
    split_part(key, '|', 1) || '|' || split_part(key, '|', 2) || '|' || split_part(key, '|', 4);

CREATE OR REPLACE VIEW marks_by_base AS
SELECT trajectory_base(target) AS base,
       list({'target': target, 'size': split_part(target, '|', 3), 'step': step,
             'aspect': aspect, 'tags': tags}
            ORDER BY split_part(target, '|', 3), step NULLS FIRST, aspect, author) AS marks
FROM marks GROUP BY base;

-- The names the recipe store gives recipes now (one per recipe).
CREATE OR REPLACE VIEW recipe_names AS
SELECT * FROM {{recipe_names_source}};

-- Trajectories with marks or comments but no run in any scan (e.g. marked after "Show at
-- size" in the web UI): the spec columns of `runs`, from the trajectory key; init_name is a
-- name the recipe store gives the recipe now.
CREATE OR REPLACE VIEW unscanned_trajectories AS
WITH labelled AS (
    SELECT target FROM marks UNION SELECT target FROM comments
),
keys AS (
    SELECT target AS trajectory,
           split_part(target, '|', 1) AS rule,
           split_part(target, '|', 2) AS init_recipe,
           CAST(split_part(split_part(target, '|', 3), 'x', 1) AS BIGINT) AS width,
           CAST(split_part(split_part(target, '|', 3), 'x', 2) AS BIGINT) AS height,
           CAST(split_part(target, '|', 4) AS UBIGINT) AS seed
    FROM labelled
)
SELECT k.rule, k.init_recipe, n.name AS init_name, k.seed, k.width, k.height, k.trajectory,
       CAST(regexp_extract(k.rule, '^(\d+)[ns]:', 1) AS INTEGER) AS state_count,
       regexp_extract(k.rule, '^\d+([ns]):', 1) = 's' AS count_self,
       nochange_share(k.rule) AS nochange_share
FROM keys k
ANTI JOIN runs r ON r.rule = k.rule AND r.init_recipe = k.init_recipe AND r.width = k.width
                AND r.height = k.height AND r.seed = k.seed
LEFT JOIN recipe_names n ON n.id = k.init_recipe;

-- Runs with their marks and comments (NULL where a trajectory has none), and the labelled
-- trajectories without a scan run (unscanned_trajectories: scan, run_index and the metrics
-- NULL). observations: the marks at a step on the trajectory and the marks of the same rule,
-- recipe and seed at other sizes, as text: `aspect: tags (size[, step N])`.
CREATE OR REPLACE VIEW runs_marked AS
SELECT r.*, w.* EXCLUDE (target, mark_count, mark_authors, mark_time),
       c.comment,
       nullif(array_to_string(list_transform(
           list_filter(b.marks, lambda m: m.target <> r.trajectory OR m.step IS NOT NULL),
           lambda m: m.aspect || ': ' || array_to_string(m.tags, ',') || ' (' || m.size
                     || coalesce(', step ' || m.step, '') || ')'), ' | '), '') AS observations,
       w.mark_count, w.mark_authors, w.mark_time
FROM (SELECT * FROM runs UNION ALL BY NAME SELECT * FROM unscanned_trajectories) r
LEFT JOIN marks_wide w ON w.target = r.trajectory
LEFT JOIN (SELECT target, string_agg(author || ': ' || text, ' | ' ORDER BY author) AS comment
           FROM comments GROUP BY target) c ON c.target = r.trajectory
LEFT JOIN marks_by_base b ON b.base = trajectory_base(r.trajectory);
