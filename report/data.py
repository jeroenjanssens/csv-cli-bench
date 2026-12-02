"""Load one results run into tidy frames for the figures and the dashboard.

Writes report/data/cells.csv (one row per cell) and report/data/runs.csv
(one row per timed run) for the dashboard. The figures read the same frames.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "report" / "data"


def latest_run(host: str | None = None) -> Path:
    runs = sorted((ROOT / "results").glob(f"{host or '*'}/*Z/summary.csv"), key=lambda p: p.parent.name)
    if not runs:
        sys.exit("no results yet: run `just quick` first")
    return runs[-1].parent


def latest_messy(host: str | None = None) -> Path | None:
    runs = sorted((ROOT / "results").glob(f"{host or '*'}/*-messy/messy.jsonl"), key=lambda p: p.parent.name)
    return runs[-1].parent if runs else None


def load_messy(run: Path) -> pl.DataFrame:
    rows = [json.loads(line) for line in (run / "messy.jsonl").read_text().splitlines()]
    return pl.DataFrame([{k: r[k] for k in ("quirk", "description", "tool", "task", "status", "detail", "command")}
                         for r in rows])


def task_titles(field: str = "title") -> dict[str, str]:
    with open(ROOT / "tasks" / "tasks.toml", "rb") as f:
        return {k: v.get(field, v["title"]) for k, v in tomllib.load(f).items()}


def load(run: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    env = json.loads((run / "env.json").read_text())
    titles = task_titles()
    cells = pl.read_csv(run / "summary.csv", infer_schema_length=None).with_columns(
        pl.col("task").replace_strict(titles, default=pl.col("task")).alias("task_title")
    )
    runs = pl.read_parquet(run / "measurements.parquet")
    return cells, runs, env


def export(run: Path, messy: Path | None = None) -> None:
    cells, runs, env = load(run)
    OUT.mkdir(parents=True, exist_ok=True)
    if messy is not None:
        load_messy(messy).write_csv(OUT / "messy.csv")
    else:  # the dashboard always reads the file
        (OUT / "messy.csv").write_text("quirk,description,tool,task,status,detail,command\n")
    cells.write_csv(OUT / "cells.csv")
    runs.select("tool", "task", "size", "mode", "round", "run", "time_wall_clock", "time_cpu",
                "memory_peak_resident").write_csv(OUT / "runs.csv")
    meta = {k: env.get(k) for k in ("started", "host", "host_cpu", "cpu_model", "cpus", "machine", "kernel", "hyperfine", "tools")}
    meta["run"] = str(run.relative_to(ROOT))
    meta["tasks"] = task_titles()
    meta["tasks_short"] = task_titles("short")
    meta["messy_run"] = str(messy.relative_to(ROOT)) if messy else None
    from report.style import TOOL_LABEL, TOOL_ORDER

    meta["tools_order"] = TOOL_ORDER
    meta["tools_label"] = TOOL_LABEL
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"exported {run.relative_to(ROOT)} -> {OUT.relative_to(ROOT)}", file=sys.stderr)
