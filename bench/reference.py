"""Reference answers for each (task, dataset), computed twice.

The primary reference is the task's `reference_sql` in DuckDB (Python) over
the data read with an explicit schema. Every reference is cross-checked with
an independent Polars implementation, so a bug in one engine or in one of our
queries doesn't silently become "the truth".
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import duckdb
import polars as pl

from bench.compare import Table, compare
from bench.schema import DUCKDB_COLUMNS


def duckdb_reference(sql: str, data: Path) -> Table:
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in DUCKDB_COLUMNS.items())
    path = str(data).replace("'", "''")
    con.execute(
        f"CREATE VIEW data AS SELECT * FROM read_csv('{path}', header = true, "
        f"columns = {{{columns}}}, nullstr = '')"
    )
    rel = con.sql(sql)
    rows = [[_to_str(v) for v in row] for row in rel.fetchall()]
    return Table(header=list(rel.columns), rows=rows)


def _to_str(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _read(data: Path) -> pl.LazyFrame:
    schema = {
        "id": pl.Int64, "key": pl.String, "category": pl.String, "v_int": pl.Int64,
        "v_float": pl.Float64, "v_na": pl.Float64, "s_na": pl.String, "name": pl.String,
        "email": pl.String, "date": pl.Date, "flag": pl.Boolean,
    }
    return pl.scan_csv(data, schema=schema)


# Independent implementations, one per task that has a reference_sql.
POLARS: dict[str, Callable[[pl.LazyFrame], pl.LazyFrame]] = {
    "t01_count": lambda df: df.select(pl.len().alias("n")),
    "t05_filter_num": lambda df: df.filter((pl.col("v_float") > 50) & (pl.col("v_int") < 10)),
    "t13_groupby_low": lambda df: df.group_by("category").agg(
        pl.len().alias("n"),
        pl.col("v_int").sum().alias("sum_v_int"),
        pl.col("v_float").mean().alias("mean_v_float"),
    ),
}


def polars_reference(task_id: str, data: Path) -> Table:
    df = POLARS[task_id](_read(data)).collect()
    rows = [[_to_str(v) for v in row] for row in df.iter_rows()]
    return Table(header=df.columns, rows=rows)


def reference(task_id: str, task: dict, data: Path) -> Table:
    """The checked reference for one task on one dataset."""
    ref = duckdb_reference(task["reference_sql"], data)
    if task_id not in POLARS:
        raise KeyError(f"{task_id}: no Polars cross-check in bench/reference.py")
    problem = compare(polars_reference(task_id, data), ref, ordered=task.get("ordered", False))
    if problem:
        raise RuntimeError(f"{task_id} on {data.name}: DuckDB and Polars references disagree: {problem}")
    return ref
