"""The column registry: every record column with a stable 16-bit id, type and shape.

The registry is `ca_gold_pan/columns.yaml` (append-only; see its header and
vibes/000003_scanner-plan.md, M2). `run` checks its records against it, so a new or changed
column can't be written before it is registered.
"""

from __future__ import annotations

import datetime
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

REGISTRY_PATH = Path(__file__).resolve().parents[2] / "columns.yaml"

TYPES = ("str", "bool", "i64", "u64", "f64")
SHAPES = ("scalar", "time_bins", "state_count", "list")
BINS = ("pooled", "sampled")
STATUSES = ("active", "retired")
KEYS = {"id", "name", "type", "shape", "bins", "metric", "status", "since", "doc"}
REQUIRED = {"id", "name", "type", "shape", "status", "since", "doc"}


@dataclass(frozen=True)
class Column:
    id: int
    name: str
    type: str
    shape: str | int
    bins: str | None
    metric: str | None
    status: str
    since: str
    doc: str

    def length(self, time_bins: int, state_count: int) -> int | None:
        """The array length for a run; None for scalars, -1 for lists of any length."""
        if self.shape == "scalar":
            return None
        if self.shape == "list":
            return -1
        if self.shape == "time_bins":
            return time_bins
        if self.shape == "state_count":
            return state_count
        return int(self.shape)


class Registry:
    def __init__(self, columns: list[Column], source: str):
        self.columns = columns
        self.source = source
        self.by_name = {c.name: c for c in columns}

    def check_record(self, record: dict, time_bins: int, state_count: int) -> None:
        """Raises ValueError unless every column of the record is registered, active, and of
        the registered type and shape."""
        problems = []
        for name, value in record.items():
            column = self.by_name.get(name)
            if column is None:
                problems.append(f"{name}: not registered")
                continue
            if column.status != "active":
                problems.append(f"{name}: {column.status}")
                continue
            length = column.length(time_bins, state_count)
            if length is None:
                if not _type_ok(value, column.type):
                    problems.append(f"{name}: {value!r} is not {column.type}")
            elif length == -1 and value is None:
                pass
            elif not isinstance(value, list) or length not in (-1, len(value)):
                problems.append(f"{name}: expected a list of {length} ({column.shape})")
            elif not all(_type_ok(v, column.type) for v in value):
                problems.append(f"{name}: elements are not all {column.type}")
        if problems:
            raise ValueError(f"Record columns don't match the column registry {self.source} "
                             f"(register new columns there): " + "; ".join(problems))

    def check_columns(self, columns: dict, time_bins: int, state_count: int) -> None:
        """As check_record, for the numpy columns of a batch (core.run_batch): one row per
        run, of the registered dtype; arrays (B, length) for columns that aren't scalar."""
        problems = []
        for name, values in columns.items():
            column = self.by_name.get(name)
            if column is None:
                problems.append(f"{name}: not registered")
                continue
            if column.status != "active":
                problems.append(f"{name}: {column.status}")
                continue
            if values.dtype != NUMPY_TYPES.get(column.type):
                problems.append(f"{name}: {values.dtype} is not {column.type}")
            length = column.length(time_bins, state_count)
            if length is None and values.ndim != 1:
                problems.append(f"{name}: expected one value per run")
            elif length is not None and (values.ndim != 2 or values.shape[1] != length):
                problems.append(f"{name}: expected {length} values per run ({column.shape})")
        if problems:
            raise ValueError(f"Batch columns don't match the column registry {self.source} "
                             f"(register new columns there): " + "; ".join(problems))


# numpy dtypes of the columns core.run_batch returns, by registered type.
NUMPY_TYPES = {"i64": np.dtype(np.int64), "u64": np.dtype(np.uint64),
               "f64": np.dtype(np.float64)}


def _type_ok(value, typ: str) -> bool:
    if value is None:
        return True
    if typ == "str":
        return isinstance(value, str)
    if typ == "bool":
        return isinstance(value, bool)
    if typ == "f64":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and \
            math.isfinite(value)
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    if typ == "i64":
        return -2**63 <= value < 2**63
    return 0 <= value < 2**64


def load(path: Path = REGISTRY_PATH) -> Registry:
    """Reads and validates the registry file."""
    entries = yaml.safe_load(Path(path).read_text())
    if not isinstance(entries, list):
        raise ValueError(f"{path}: expected a list of columns")
    columns = []
    ids: set[int] = set()
    names: set[str] = set()
    for k, e in enumerate(entries):
        where = f"{path}, entry {k + 1}"
        if not isinstance(e, dict):
            raise ValueError(f"{where}: expected a mapping")
        if not REQUIRED <= e.keys() or not e.keys() <= KEYS:
            raise ValueError(f"{where}: keys must be {', '.join(sorted(REQUIRED))}, optionally "
                             f"bins and metric; got {', '.join(sorted(e))}")
        cid, name = e["id"], e["name"]
        if not isinstance(cid, int) or isinstance(cid, bool) or not 0 < cid < 2**16:
            raise ValueError(f"{where}: id must be an integer in [1, 65535]")
        if cid in ids or name in names:
            raise ValueError(f"{where}: id {cid} or name {name} is used twice")
        ids.add(cid)
        names.add(name)
        if e["type"] not in TYPES:
            raise ValueError(f"{where}: type must be one of {', '.join(TYPES)}")
        shape = e["shape"]
        if shape not in SHAPES and not (isinstance(shape, int) and shape > 0):
            raise ValueError(f"{where}: shape must be one of {', '.join(SHAPES)} or a length")
        bins = e.get("bins")
        if (shape == "time_bins") != (bins is not None) or (bins and bins not in BINS):
            raise ValueError(f"{where}: bins ({', '.join(BINS)}) is required for shape "
                             f"time_bins, and only there")
        if e["status"] not in STATUSES:
            raise ValueError(f"{where}: status must be one of {', '.join(STATUSES)}")
        since = e["since"]
        if not isinstance(since, datetime.date):
            raise ValueError(f"{where}: since must be a date (YYYY-MM-DD)")
        columns.append(Column(cid, name, e["type"], shape, bins, e.get("metric"), e["status"],
                              since.isoformat(), str(e["doc"])))
    return Registry(columns, str(path))
