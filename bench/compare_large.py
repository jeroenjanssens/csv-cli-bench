"""Validation above 1M rows: compare a tool's output with the reference in DuckDB, not in Python memory.

Up to 1M rows, bench.compare compares Python lists of values (with a
relative tolerance and a Polars cross-check of every reference). From 10M
rows that needs several copies of the data in memory and would pass the
memory limit, so here:

- The reference is computed once per task and data file, in DuckDB only (the
  same queries are cross-checked with Polars at every size up to 1M), and
  kept as Parquet on disk for every tool.
- A reference of at most SMALL_ROWS rows (scalars, group-bys) is compared the
  old way, with bench.compare and its tolerances.
- A larger one is compared in DuckDB, which can spill to disk: the tool's
  output is read as text, every value normalized as bench.compare.cell does
  (missing values, numbers, true/false), numbers rounded to 6 decimals
  instead of a relative tolerance (the large outputs hold values with at
  most 2 decimals, or whole numbers, so 6 decimals absorbs float noise),
  then the rows are compared as multisets (EXCEPT ALL, both ways) and, for
  sorts, the sequence of the sort columns position by position.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

import duckdb

from bench.compare import MISSING, Table
from bench.reference import _to_str, add_views

SMALL_ROWS = int(os.environ.get("BENCH_SMALL_ROWS", 100_000))  # larger results: compared in DuckDB
MEMORY = "8GB"


def _q(s: str) -> str:
    return str(s).replace("'", "''")


class References:
    """Reference results as Parquet files, one per (task, data file), in a temporary directory."""

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="bench-ref-"))
        self.meta: dict[tuple[str, str], tuple[Path, list[str], int]] = {}
        atexit.register(lambda: shutil.rmtree(self.dir, ignore_errors=True))

    def get(self, task_id: str, task: dict, data: Path) -> tuple[Path, list[str], int]:
        key = (task_id, str(data))
        if key not in self.meta:
            path = self.dir / f"{task_id}__{data.stem}.parquet"
            con = _connect(self.dir)
            add_views(con, data)
            con.execute(f"COPY ({task['reference_sql']}) TO '{_q(path)}' (FORMAT parquet)")
            rel = con.sql(f"SELECT * FROM read_parquet('{_q(path)}')")
            header = list(rel.columns)
            n = con.execute(f"SELECT count(*) FROM read_parquet('{_q(path)}')").fetchone()[0]
            con.close()
            self.meta[key] = (path, header, n)
        return self.meta[key]

    def clear(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir = Path(tempfile.mkdtemp(prefix="bench-ref-"))
        self.meta.clear()


def _connect(tmp: Path, db: Path | None = None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db) if db else ":memory:")
    con.execute(f"SET memory_limit = '{MEMORY}'")
    con.execute(f"SET temp_directory = '{_q(tmp / 'spill')}'")
    con.execute("SET threads TO 4")
    con.execute("SET preserve_insertion_order = true")
    return con


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def small_table(path: Path, header: list[str]) -> Table:
    """A small reference as a bench.compare Table (the old comparison)."""
    con = duckdb.connect()
    cols = ", ".join(_ident(c) for c in header)
    rows = con.sql(f"SELECT {cols} FROM read_parquet('{_q(path)}')").fetchall()
    con.close()
    return Table(header=header, rows=[[_to_str(v) for v in r] for r in rows])


def _norm(expr: str) -> str:
    """SQL for bench.compare.cell on one text value: NULL, a rounded number, true/false, or the text."""
    missing = ", ".join(f"'{m}'" for m in sorted(MISSING) if m)
    return (f"CASE WHEN {expr} IS NULL OR {expr} = '' OR {expr} IN ({missing}) THEN NULL "
            f"WHEN regexp_full_match({expr}, '[+-]?(\\d+\\.?\\d*|\\.\\d+)([eE][+-]?\\d+)?') "
            f"THEN CAST(round(CAST({expr} AS DOUBLE), 6) AS VARCHAR) "
            f"WHEN lower({expr}) IN ('true', 'false') THEN lower({expr}) ELSE {expr} END")


def compare_large(output: Path, ref: tuple[Path, list[str], int], task: dict, tmp: Path,
                  want_file_order: bool = False) -> tuple[str | None, bool | None]:
    """(problem or None, in file order or None) for a large reference, compared in DuckDB."""
    path, header, n_ref = ref
    db = tmp / "compare.duckdb"  # on disk: the two tables can be as large as the data
    db.unlink(missing_ok=True)
    con = _connect(tmp, db)
    try:
        con.execute("SET threads TO 1")  # read in file order: table rowids follow it
        try:
            con.execute(f"CREATE TABLE raw AS SELECT * FROM read_csv('{_q(output)}', header = true, all_varchar = true, "
                        f"delim = ',', quote = '\"', escape = '\"', strict_mode = false, null_padding = true)")
        except duckdb.Error as e:
            return f"output is not CSV that DuckDB can read: {str(e).splitlines()[0][:200]}", None
        out_cols = [r[0] for r in con.sql("DESCRIBE raw").fetchall()]
        if task.get("check_header") and out_cols != header:
            return f"columns {out_cols}, expected {header}", None
        n_out = con.execute("SELECT count(*) FROM raw").fetchone()[0]
        if n_out != n_ref:
            return f"{n_out} rows, expected {n_ref}", None
        if len(out_cols) != len(header):
            return f"rows have [{len(out_cols)}] columns, expected {len(header)}", None
        k = len(header)
        out_exprs = [_norm(_ident(c)) for c in out_cols]
        ref_exprs = [_norm(f"CAST({_ident(c)} AS VARCHAR)") for c in header]
        con.execute("CREATE TABLE o AS SELECT " + ", ".join(f"{e} AS c{i}" for i, e in enumerate(out_exprs)) + " FROM raw")
        con.execute("DROP TABLE raw")
        con.execute("CREATE TABLE r AS SELECT " + ", ".join(f"{e} AS c{i}" for i, e in enumerate(ref_exprs))
                    + f" FROM read_parquet('{_q(path)}')")
        con.execute("SET threads TO 4")
        cols = ", ".join(f"c{i}" for i in range(k))
        for a, b, what in (("o", "r", "only in the output"), ("r", "o", "missing from the output")):
            row = con.execute(f"SELECT {cols} FROM {a} EXCEPT ALL SELECT {cols} FROM {b} LIMIT 1").fetchone()
            if row is not None:
                return f"a row {what}: {list(row)[:12]}", None

        def first_mismatch(columns: list[int]) -> int | None:
            cond = " OR ".join(f"o.c{i} IS DISTINCT FROM r.c{i}" for i in columns)
            hit = con.execute(f"SELECT min(o.rowid) FROM o JOIN r ON o.rowid = r.rowid WHERE {cond}").fetchone()[0]
            return None if hit is None else hit + 1

        if task.get("order_by"):
            idx = [header.index(c) for c in task["order_by"]]
            bad = first_mismatch(idx)
            if bad is not None:
                return f"row {bad} is out of order on {', '.join(task['order_by'])}", None
        elif task.get("ordered"):
            bad = first_mismatch(list(range(k)))
            if bad is not None:
                return f"row {bad} differs from the reference's order", None
        in_order = first_mismatch(list(range(k))) is None if want_file_order else None
        return None, in_order
    finally:
        con.close()
        db.unlink(missing_ok=True)
        Path(str(db) + ".wal").unlink(missing_ok=True)
