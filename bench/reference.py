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


def lookups(data: Path) -> dict[str, Path]:
    """The join targets that belong to a data file (rows_<n>.csv)."""
    n = data.stem.removeprefix("rows_")
    return {"lookup_small": data.parent / "lookup_small.csv", "keys": data.parent / f"keys_{n}.csv",
            "data_gz": data.parent / f"rows_{n}.csv.gz", "dups": data.parent / f"dups_{n}.csv"}


def _q(path: Path) -> str:
    return str(path).replace("'", "''")


def duckdb_reference(sql: str, data: Path) -> Table:
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    add_views(con, data)
    return _run(con, sql)


def add_views(con: duckdb.DuckDBPyConnection, data: Path) -> None:
    """The views a reference_sql reads: data (with the explicit schema), its join targets and variants."""
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in DUCKDB_COLUMNS.items())
    con.execute(
        f"CREATE VIEW data AS SELECT * FROM read_csv('{_q(data)}', header = true, "
        f"columns = {{{columns}}}, nullstr = '')"
    )
    lk = lookups(data)
    if not (lk["lookup_small"].exists() and lk["keys"].exists()):
        return  # the messy-CSV files have no join targets
    con.execute(f"CREATE VIEW lookup_small AS SELECT * FROM read_csv('{_q(lk['lookup_small'])}', "
                "columns = {'key': 'VARCHAR', 'label': 'VARCHAR'})")
    con.execute(f"CREATE VIEW keys AS SELECT * FROM read_csv('{_q(lk['keys'])}', "
                "columns = {'key': 'VARCHAR', 'weight': 'BIGINT'})")
    for name in ("data_gz", "dups"):  # the same columns as data
        if lk[name].exists():
            con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_csv('{_q(lk[name])}', header = true, "
                        f"columns = {{{columns}}}, nullstr = '')")


def _run(con: duckdb.DuckDBPyConnection, sql: str) -> Table:
    rel = con.sql(sql)
    rows = [[_to_str(v) for v in row] for row in rel.fetchall()]
    return Table(header=list(rel.columns), rows=rows)


def _to_str(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


SCHEMA = {
    "id": pl.Int64, "key": pl.String, "category": pl.String, "v_int": pl.Int64,
    "v_float": pl.Float64, "v_na": pl.Float64, "s_na": pl.String, "name": pl.String,
    "email": pl.String, "date": pl.Date, "flag": pl.Boolean,
}


def _read(data: Path) -> pl.LazyFrame:
    if data.suffix == ".gz":  # Polars decompresses only when reading eagerly
        return pl.read_csv(data, schema=SCHEMA).lazy()
    return pl.scan_csv(data, schema=SCHEMA)


REVERSED = ["flag", "date", "email", "name", "s_na", "v_na", "v_float", "v_int", "category", "key", "id"]

# Independent implementations, one per task that has a reference_sql.
# Each gets the data and its two join targets as lazy frames.
POLARS: dict[str, Callable[..., pl.LazyFrame]] = {
    "t01_count": lambda df, lk: df.select(pl.len().alias("n")),
    "t02_head": lambda df, lk: df.head(10),
    "t03_select": lambda df, lk: df.select("id", "email"),
    "t04_reorder": lambda df, lk: df.select(REVERSED),
    "t05_filter_num": lambda df, lk: df.filter((pl.col("v_float") > 50) & (pl.col("v_int") < 10)),
    "t06_filter_str": lambda df, lk: df.filter(pl.col("category") == "C07"),
    "t07_filter_regex": lambda df, lk: df.filter(pl.col("email").str.contains(r"^[a-z]+\.[a-z]+@example\.(org|net)$")),
    "t08_derive": lambda df, lk: df.with_columns((pl.col("v_int") * pl.col("v_float")).alias("product")),
    "t09_sort_num": lambda df, lk: df.sort("v_float", descending=True),
    "t10_sort_multi": lambda df, lk: df.sort(["category", "v_int"], descending=[False, True]),
    "t11_topn": lambda df, lk: df.sort("id", descending=True).head(10),
    "t12_agg": lambda df, lk: df.select(pl.col("v_int").sum().alias("sum_v_int"),
                                        pl.col("v_float").mean().alias("mean_v_float")),
    "t13_groupby_low": lambda df, lk: df.group_by("category").agg(
        pl.len().alias("n"),
        pl.col("v_int").sum().alias("sum_v_int"),
        pl.col("v_float").mean().alias("mean_v_float"),
    ),
    "t14_groupby_high": lambda df, lk: df.group_by("key").agg(pl.len().alias("n"), pl.col("v_int").sum().alias("sum_v_int")),
    "t15_distinct": lambda df, lk: df.select("name").unique(),
    "t16_join_small": lambda df, lk: df.join(lk["lookup_small"], on="key").select("id", "key", "label"),
    "t17_join_large": lambda df, lk: df.join(lk["keys"], on="key").select("id", "key", "weight"),
    "t18_na_count": lambda df, lk: df.select(pl.col("v_na").null_count().alias("na_v_na"),
                                             pl.col("s_na").null_count().alias("na_s_na")),
    "t19_na_filter": lambda df, lk: df.filter(pl.col("v_na").is_not_null()),
    "t20_na_fill": lambda df, lk: df.with_columns(pl.col("v_na").fill_null(0)),
    "t21_na_mean": lambda df, lk: df.select(pl.col("v_na").mean().alias("mean_v_na")),
    "t22_anti_join": lambda df, lk: df.join(lk["keys"], on="key", how="anti").select("id", "key"),
    "t23_case": lambda df, lk: df.with_columns(
        pl.when(pl.col("v_float") > 50).then(pl.lit("big")).otherwise(pl.lit("small")).alias("size")),
    "t24_domain": lambda df, lk: df.select("id", pl.col("email").str.split("@").list.get(1).alias("domain")),
    "t25_gz_count": lambda df, lk: lk["data_gz"].select(pl.len().alias("n")),
    "t26_median": lambda df, lk: df.select(pl.col("v_float").median().alias("median_v_float")),
    "t27_dedup": lambda df, lk: lk["dups"].unique(),
    "t28_rename": lambda df, lk: df.rename({"v_int": "value_int", "v_float": "value_float"}),
    "t29_freq": lambda df, lk: df.group_by("name").agg(pl.len().alias("n")).sort("n", descending=True),
    "t30_year": lambda df, lk: df.group_by(pl.col("date").dt.year().cast(pl.Int64).alias("year")).agg(pl.len().alias("n")),
    "t31_rank": lambda df, lk: df.select(
        "id", "category", "v_float",
        pl.col("v_float").rank("min", descending=True).over("category").cast(pl.Int64).alias("rank")),
}


def polars_reference(task_id: str, data: Path) -> Table:
    paths = lookups(data)
    lk = {} if not paths["keys"].exists() else {
        "lookup_small": pl.scan_csv(paths["lookup_small"], schema={"key": pl.String, "label": pl.String}),
        "keys": pl.scan_csv(paths["keys"], schema={"key": pl.String, "weight": pl.Int64}),
    }
    for name in ("data_gz", "dups"):
        if paths[name].exists():
            lk[name] = _read(paths[name])
    df = POLARS[task_id](_read(data), lk).collect()
    rows = [[_to_str(v) for v in row] for row in df.iter_rows()]
    return Table(header=df.columns, rows=rows)


def reference(task_id: str, task: dict, data: Path) -> Table:
    """The checked reference for one task on one dataset."""
    ref = duckdb_reference(task["reference_sql"], data)
    if task_id not in POLARS:
        raise KeyError(f"{task_id}: no Polars cross-check in bench/reference.py")
    problem = compare(polars_reference(task_id, data), ref, ordered=task.get("ordered", False),
                      order_by=task.get("order_by"), check_header=task.get("check_header", False))
    if problem:
        raise RuntimeError(f"{task_id} on {data.name}: DuckDB and Polars references disagree: {problem}")
    return ref
