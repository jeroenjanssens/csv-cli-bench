"""Flatten a results directory into tidy tables.

Writes, next to cells.jsonl:
  measurements.parquet: one row per timed run (all rounds)
  summary.csv:          one row per cell, with medians over all runs and
                        the ratio to the fastest tool for the same task, size and mode
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import polars as pl

METRICS = ["time_wall_clock", "time_cpu", "time_user", "time_system", "memory_peak_resident",
           "instructions", "cpu_cycles"]


def collect(outdir: Path) -> None:
    cells = [json.loads(line) for line in (outdir / "cells.jsonl").read_text().splitlines()]
    rows = []
    for c in cells:
        for rel in c["runs"]:
            doc = json.loads((outdir / rel).read_text())
            round_ = int(Path(rel).stem.rsplit("__r", 1)[1])
            for i, m in enumerate(doc["results"][0]["measurements"]):
                row = {"tool": c["tool"], "task": c["task"], "size": c["size"], "mode": c["mode"],
                       "round": round_, "run": i + 1}
                for k in METRICS:
                    row[k] = float(m[k]["value"]) if k in m else None
                rows.append(row)
    schema = {"tool": pl.String, "task": pl.String, "size": pl.Int64, "mode": pl.String,
              "round": pl.Int64, "run": pl.Int64, **{k: pl.Float64 for k in METRICS}}
    runs = pl.DataFrame(rows, schema=schema)
    runs.write_parquet(outdir / "measurements.parquet")

    status = pl.DataFrame(
        [{**{k: c[k] for k in ("tool", "task", "size", "mode", "status", "detail", "command")},
          "in_file_order": c.get("in_file_order")} for c in cells],
        schema_overrides={"in_file_order": pl.Boolean},
    )
    stats = runs.group_by("tool", "task", "size", "mode").agg(
        pl.len().alias("n_runs"),
        pl.col("round").n_unique().alias("n_rounds"),
        pl.col("time_wall_clock").median().alias("wall_median"),
        pl.col("time_wall_clock").min().alias("wall_min"),
        pl.col("time_wall_clock").quantile(0.25).alias("wall_q25"),
        pl.col("time_wall_clock").quantile(0.75).alias("wall_q75"),
        pl.col("time_cpu").median().alias("cpu_median"),
        pl.col("memory_peak_resident").median().alias("rss_median"),
    )
    summary = (
        status.join(stats, on=["tool", "task", "size", "mode"], how="left")
        .with_columns(
            (pl.col("wall_median") / pl.col("wall_median").min().over("task", "size", "mode")).alias("ratio_to_fastest")
        )
        .sort("mode", "task", "size", "wall_median", nulls_last=True)
    )
    summary.write_csv(outdir / "summary.csv")
    with pl.Config(tbl_rows=200, tbl_cols=20, tbl_width_chars=200, fmt_str_lengths=40):
        print(
            summary.select(
                "mode", "task", "size", "tool", "status", "n_runs",
                (pl.col("wall_median") * 1000).round(2).alias("median_ms"),
                pl.col("ratio_to_fastest").round(2).alias("x_fastest"),
                (pl.col("rss_median") / 2**20).round(1).alias("rss_mib"),
            ),
            file=sys.stderr,
        )


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
