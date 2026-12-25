"""Clean revisions for scans (vibes/000011, milestone 1).

A scan is its spec plus the revision of graph_computation that ran it. The built module knows
the revision it was built at (`core.code_version()`: `git describe --always --dirty
--abbrev=12` at build time); the Python package runs from the source tree. So the code that
runs is a commit only if the module was built from a clean tree and the tree is still clean
and at that commit. `check` says whether that holds; scans refuse to run otherwise, unless
told to allow it.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import _ca_gold_pan as core

from ca_gold_pan.store import REPO_ROOT

MAX_LISTED = 5      # changed files named in a message


@dataclass
class Revision:
    code_version: str       # the module's, at build time
    tree: str | None        # the tree's `git describe`, None without git
    problems: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.problems

    def log_fields(self) -> dict:
        return {"code_version": self.code_version, "tree": self.tree, "clean": self.clean}


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                         timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"git {' '.join(args)} failed")
    return out.stdout


def check(repo: Path = REPO_ROOT, code_version: str | None = None) -> Revision:
    """The state of the built module and of the tree at `repo`."""
    built = core.code_version() if code_version is None else code_version
    problems = []
    if built == "unknown":
        problems.append("the module doesn't know its revision (built without git)")
    elif built.endswith("-dirty"):
        problems.append(f"the module was built from a modified tree ({built})")
    try:
        tree = _git(repo, "describe", "--always", "--abbrev=12").strip()
        changed = _git(repo, "status", "--porcelain").splitlines()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        return Revision(built, None, problems + [f"can't read the state of {repo}: {e}"])
    if changed:
        names = [line[3:] for line in changed[:MAX_LISTED]]
        more = f" and {len(changed) - MAX_LISTED} more" if len(changed) > MAX_LISTED else ""
        problems.append(f"the tree has uncommitted changes: {', '.join(names)}{more}")
    if built != "unknown" and built.removesuffix("-dirty") != tree:
        problems.append(f"the module was built at {built.removesuffix('-dirty')}, the tree is "
                        f"at {tree}: rebuild")
    return Revision(built, tree, problems)


def require_clean(what: str, allow_dirty: bool, repo: Path = REPO_ROOT) -> Revision:
    """The revision; raises ValueError if it isn't clean and allow_dirty is false."""
    rev = check(repo)
    if not rev.clean and not allow_dirty:
        raise ValueError(f"Not running {what} from an unclean revision of graph_computation:\n"
                         + "".join(f"  - {p}\n" for p in rev.problems)
                         + "Commit and rebuild, or pass --allow-dirty (the session is then "
                         "logged as unclean).")
    return rev
