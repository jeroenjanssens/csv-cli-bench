"""Load results runs (and the messy-CSV check) into tidy frames for the figures and the site."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

import polars as pl

from bench import machine

ROOT = Path(__file__).resolve().parent.parent

# Tools that were renamed: runs recorded before the rename use the old ID.
RENAMED = {"rush-run": "rush-run-dplyr"}


def renamed(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(pl.col("tool").replace(RENAMED)) if "tool" in df.columns else df


HIDDEN_FILE = ROOT / "report" / "site-hidden-tools.txt"


def hidden_tools() -> set[str]:
    """Tools the site, the figures and the README table leave out for now (report/site-hidden-tools.txt)."""
    if not HIDDEN_FILE.exists():
        return set()
    return {l.split("#")[0].strip() for l in HIDDEN_FILE.read_text().splitlines()} - {""}


def run_in_repo(run: Path) -> bool:
    """Whether a run's files are committed: links to them only work then."""
    import subprocess
    p = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", str(run / "env.json")],
                       capture_output=True, text=True)
    return p.returncode == 0


def latest_run() -> Path:
    """The newest timed run, of any user and machine (results/<user>/<machine>/<stamp>)."""
    runs = sorted((ROOT / "results").glob("*/*/*Z/summary.csv"), key=lambda p: p.parent.name)
    if not runs:
        sys.exit("no results yet: run `just quick` first")
    return runs[-1].parent


def messy_for(run: Path, spec: dict | None = None) -> Path | None:
    """The latest messy-CSV check next to a run, on the same machine (same ID, or both from before machine.json)."""
    spec = spec or load_machine(run)
    for d in sorted(run.parent.glob("*-messy"), key=lambda p: p.name, reverse=True):
        if not (d / "messy.jsonl").exists():
            continue
        if (d / "machine.json").exists():
            if json.loads((d / "machine.json").read_text()).get("id") == spec["id"]:
                return d
        elif spec.get("partial"):
            return d
    return None


def load_machine(run: Path) -> dict:
    """The run's machine.json; for runs from before it existed, what env.json has (marked partial)."""
    if (run / "machine.json").exists():
        return json.loads((run / "machine.json").read_text())
    return machine.from_env(json.loads((run / "env.json").read_text()))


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
