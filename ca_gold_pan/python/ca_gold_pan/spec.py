"""The run spec: trajectory and protocol (vibes/000003_scanner-plan.md, M2).

- The **trajectory** (rule, initial-state recipe, size, seed) fully defines the sequence of
  frames: it is all a replay needs.
- The **protocol** (steps, time bins, metrics) says how much of it was measured, and how.

Both are read strictly from JSON: every key is required, unknown keys are errors, and errors
list the expected keys. Records hold more columns (provenance, metrics);
`Trajectory.from_record` reads only its own keys from them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import _ca_gold_pan as core


def _check_keys(data: dict, required: set[str], optional: set[str], what: str,
                strict: bool) -> None:
    if not isinstance(data, dict):
        raise ValueError(f"A {what} must be a JSON object")
    missing = required - data.keys()
    extra = data.keys() - required - optional if strict else set()
    if missing or extra:
        problems = []
        if missing:
            problems.append(f"missing {', '.join(sorted(missing))}")
        if extra:
            problems.append(f"unknown {', '.join(sorted(extra))}")
        expected = ", ".join(sorted(required)) + (
            f" (optional: {', '.join(sorted(optional))})" if optional else "")
        raise ValueError(f"Invalid {what}: {'; '.join(problems)}; expected keys: {expected}")


def _int(data: dict, key: str, low: int, high: int) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{key} must be an integer in [{low}, {high}], got {value!r}")
    return value


@dataclass(frozen=True)
class Trajectory:
    rule: str           # rule code
    init_recipe: str    # recipe id or another recipe reference (name, preset, id prefix)
    width: int
    height: int
    seed: int

    KEYS = ("rule", "init_recipe", "width", "height", "seed")

    def __post_init__(self):
        core.parse_rule_code(self.rule)   # raises ValueError for a bad code

    @property
    def key(self) -> str:
        """A readable string identifying the sequence of frames."""
        return f"{self.rule}|{self.init_recipe}|{self.width}x{self.height}|{self.seed}"

    @classmethod
    def from_json(cls, data: dict, optional: set[str] = frozenset()) -> Trajectory:
        """From a spec given by hand: exactly the trajectory keys (plus `optional` ones,
        which the caller reads itself)."""
        _check_keys(data, set(cls.KEYS), set(optional), "trajectory", strict=True)
        return cls._read(data)

    @classmethod
    def from_record(cls, record: dict) -> Trajectory:
        """From a run record: the trajectory keys; other columns are ignored."""
        _check_keys(record, set(cls.KEYS), set(), "run record", strict=False)
        return cls._read(record)

    @classmethod
    def _read(cls, data: dict) -> Trajectory:
        for key in ("rule", "init_recipe"):
            if not isinstance(data[key], str):
                raise ValueError(f"{key} must be a string, got {data[key]!r}")
        return cls(rule=data["rule"], init_recipe=data["init_recipe"],
                   width=_int(data, "width", 1, 2**31 - 1),
                   height=_int(data, "height", 1, 2**31 - 1),
                   seed=_int(data, "seed", 0, 2**64 - 1))

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Protocol:
    steps: int
    time_bins: int
    metrics: tuple[str, ...]

    KEYS = ("steps", "time_bins", "metrics")

    def __post_init__(self):
        if self.steps < 1 or self.time_bins < 1:
            raise ValueError("steps and time_bins must be positive")
        unknown = set(self.metrics) - set(core.metric_names())
        if unknown:
            raise ValueError(f"Unknown metrics: {', '.join(sorted(unknown))}; known: "
                             f"{', '.join(core.metric_names())}")

    @classmethod
    def from_json(cls, data: dict) -> Protocol:
        _check_keys(data, set(cls.KEYS), set(), "protocol", strict=True)
        metrics = data["metrics"]
        if not isinstance(metrics, list) or not all(isinstance(m, str) for m in metrics):
            raise ValueError("metrics must be a list of metric names")
        return cls(steps=_int(data, "steps", 1, 2**32 - 1),
                   time_bins=_int(data, "time_bins", 1, 2**32 - 1), metrics=tuple(metrics))

    def to_json(self) -> dict:
        return {"steps": self.steps, "time_bins": self.time_bins, "metrics": list(self.metrics)}
