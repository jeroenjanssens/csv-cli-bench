"""Load results runs (and the messy-CSV check) into tidy frames for the figures and the site."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent

# Tools that were renamed: runs recorded before the rename use the old ID.
RENAMED = {"rush-run": "rush-run-dplyr"}


def renamed(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(pl.col("tool").replace(RENAMED)) if "tool" in df.columns else df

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
    return renamed(pl.DataFrame([{k: r[k] for k in ("quirk", "description", "tool", "task", "status", "detail", "command")}
                                 for r in rows]))


def task_titles(field: str = "title") -> dict[str, str]:
    with open(ROOT / "tasks" / "tasks.toml", "rb") as f:
        return {k: v.get(field, v["title"]) for k, v in tomllib.load(f).items()}


def load(run: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    env = json.loads((run / "env.json").read_text())
    titles = task_titles()
    cells = renamed(pl.read_csv(run / "summary.csv", infer_schema_length=None)).with_columns(
        pl.col("task").replace_strict(titles, default=pl.col("task")).alias("task_title")
    )
    runs = renamed(pl.read_parquet(run / "measurements.parquet"))
    env["tools"] = {RENAMED.get(k, k): v for k, v in env.get("tools", {}).items()}
    return cells, runs, env
