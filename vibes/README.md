# vibes

Free-form design notes, brainstorm sessions, and ideas for the project.

This is a scratch space for thinking, not reference documentation. Notes here may be
incomplete, speculative, or outdated, and may contradict each other or the code.
The code is the source of truth for how things work now.

## Conventions

- One topic per Markdown file.
- Name files `<number>_<slug>.md`: a six-digit sequence number, an underscore, and a
  dash-separated slug, e.g. `000001_feedback-edges.md`. Take the next free number; the
  underscore separates name components, dashes are only used inside the slug.
- Put the creation date near the top of each note.
- Say at the top of a note what it is (brainstorm, design proposal, decision, open question)
  and, when it changes, what became of it (implemented, rejected, superseded by another note).

## Backlog

`backlog/` holds unscheduled work, one issue per file with grep-able fields (project, type,
priority, status); see `backlog/README.md`.

## Later

Once enough material accumulates, the stable parts may be distilled into a more organized
knowledge base (e.g. a `vibes/kb/` subdirectory), with the numbered notes kept as history.
