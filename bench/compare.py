"""Compare a tool's CSV output with a reference table."""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass

MISSING = {"", "NA", "NULL", "null", "<NA>"}
NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")
REL_TOL = 1e-9
ABS_TOL = 1e-12


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]


def parse_csv(text: str) -> Table:
    lines = [row for row in csv.reader(io.StringIO(text)) if row]
    if not lines:
        return Table(header=[], rows=[])
    return Table(header=lines[0], rows=lines[1:])


def cell(s: str) -> object:
    """Normalize one value: None for missing, float for numbers, else text."""
    if s in MISSING:
        return None
    if NUMBER.match(s):
        return float(s)
    low = s.lower()
    if low in ("true", "false"):
        return low == "true"
    return s


def normalize_rows(rows: list[list[str]]) -> list[list[object]]:
    return [[cell(v) for v in row] for row in rows]


def _same(a: object, b: object) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    return a == b


def _sort_key(row: list[object]) -> tuple:
    out = []
    for v in row:
        if v is None:
            out.append((0, ""))
        elif isinstance(v, bool):
            out.append((1, str(v)))
        elif isinstance(v, float):
            out.append((2, f"{v:.6e}" if v >= 0 else f"-{-v:.6e}", v))
        else:
            out.append((3, v))
    return tuple(out)


def compare(actual: Table, expected: Table, ordered: bool) -> str | None:
    """None if `actual` matches `expected`, else a short description of the first difference."""
    a = normalize_rows(actual.rows)
    e = normalize_rows(expected.rows)
    if len(a) != len(e):
        return f"{len(a)} rows, expected {len(e)}"
    widths = {len(r) for r in a}
    if a and widths != {len(expected.header)}:
        return f"rows have {sorted(widths)} columns, expected {len(expected.header)}"
    if not ordered:
        a = sorted(a, key=_sort_key)
        e = sorted(e, key=_sort_key)
    for i, (ra, re_) in enumerate(zip(a, e)):
        for j, (va, ve) in enumerate(zip(ra, re_)):
            if not _same(va, ve):
                where = "row" if ordered else "sorted row"
                return f"{where} {i + 1}, column {j + 1} ({expected.header[j]}): got {va!r}, expected {ve!r}"
    return None


def check_scalar_one(text: str) -> str | None:
    """For t00_one: the output is the value 1, optionally preceded by a header line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or len(lines) > 2 or cell(lines[-1].strip('"')) != 1.0:
        return f"expected 1, got {text[:80]!r}"
    return None
