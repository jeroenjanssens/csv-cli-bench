"""Build the data for the results site (site/data.json) from one results run.

Usage: uv run --group report python -m report.site [results/<host>/<stamp>]

Per cell (tool x task x size x thread mode): status, the exact command, the
median of all timed runs with a 95% confidence interval, quartiles, CPU time,
peak memory, and every individual run. Plus the machine, the image, tool
versions and notes, task specs, and the messy-CSV check.

The confidence interval of the median is the non-parametric one from order
statistics (no assumption about the distribution of run times, which is
usually skewed): the smallest interval [x(j), x(k)] with
P(j <= B < k) >= 0.95 for B ~ Binomial(n, 1/2). With fewer than 6 runs no
95% interval exists; the site then shows the range and says so.
"""

from __future__ import annotations

import json
import math
import re
import sys
import tomllib
from pathlib import Path

import polars as pl

from report.data import RENAMED, ROOT, latest_messy, latest_run, load_messy, renamed
from report.style import TOOL_LABEL, TOOL_ORDER

OUT = ROOT / "site" / "data.json"

KIND = {
    "duckdb": "SQL engine", "polars": "SQL engine", "clickhouse": "SQL engine", "datafusion": "SQL engine",
    "sqlite3": "SQL engine", "rush-sql": "SQL engine", "q": "SQL over CSV", "trdsql": "SQL over CSV",
    "csvq": "SQL over CSV", "sq": "SQL over CSV", "sqlite-utils": "SQL over CSV", "qsv-sqlp": "SQL engine",
    "csvkit": "CSV toolkit", "visidata": "CSV toolkit", "xsv": "CSV toolkit", "qsv": "CSV toolkit",
    "xan": "CSV toolkit", "zsv": "CSV toolkit", "csvtk": "CSV toolkit", "miller": "CSV toolkit",
    "gawk": "AWK", "mawk": "AWK", "bwk-awk": "AWK", "goawk": "AWK", "frawk": "AWK", "busybox-awk": "AWK",
    "rush-run-dplyr": "Language", "rush-run-datatable": "Language", "nushell": "Language", "powershell": "Language",
    "coreutils": "Unix tools", "gnu-coreutils": "Unix tools", "datamash": "Unix tools",
}


def median_ci(xs: list[float], level: float = 0.95) -> tuple[float, float, bool]:
    """(low, high, exact): the order-statistic CI of the median; the range if n is too small."""
    x = sorted(xs)
    n = len(x)
    if n == 0:
        return math.nan, math.nan, False
    cdf, acc = [], 0.0
    for i in range(n + 1):
        acc += math.comb(n, i) / 2**n
        cdf.append(acc)
    best = None
    # 0-based [x[j], x[k-1]] is 1-based [x(j+1), x(k)]: it covers the median
    # with probability P(j+1 <= B <= k-1) = cdf[k-1] - cdf[j].
    for j in range(n):
        for k in range(j + 1, n + 1):
            p = cdf[k - 1] - cdf[j]
            if p >= level and (best is None or (k - j) < (best[1] - best[0])):
                best = (j, k)
                break
    if best is None:
        return x[0], x[-1], False
    return x[best[0]], x[best[1] - 1], True


LOCK_NAMES = {"polars-cli": "polars"}


def pinned_versions() -> dict[str, str]:
    """Tool versions as pinned in the image: lock files, then the Dockerfile."""
    out = {}
    for lock in ("tools.lock", "r.lock"):
        for line in (ROOT / "docker" / lock).read_text().splitlines():
            if line and not line.startswith("#"):
                name, version = line.split("\t")[:2]
                out[LOCK_NAMES.get(name, name)] = version
    df = (ROOT / "docker" / "Dockerfile").read_text()
    for name, version in re.findall(r"cargo install (\S+) --version (\S+)", df):
        out[{"datafusion-cli": "datafusion"}.get(name, name)] = version
    for name, version in re.findall(r"uv tool install [^\n]*?([\w-]+)==([\w.]+)", df):
        out[name] = version
    if m := re.search(r"Tag v([\d.]+) = commit", df):
        out["zsv"] = m.group(1)
    if m := re.search(r"rush@v([\d.]+)", df):
        out["rush-run-dplyr"] = out["rush-run-datatable"] = out["rush-sql"] = m.group(1)
    if "qsv" in out:
        out["qsv-sqlp"] = out["qsv"]
    return out


def short_version(full: str) -> str:
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-.]\d+)?(?: \d{8})?|\d{8}", full or "")
    return m.group(0) if m else (full or "").split("\n")[0][:30]


def tool_notes(path: Path) -> str:
    """The comments at the top of a tool definition (before [tasks]): its caveats."""
    lines = []
    for line in path.read_text().splitlines():
        if line.startswith("[tasks]"):
            break
        if line.startswith("#"):
            lines.append(line.lstrip("#").strip())
        elif lines and line.strip() == "":
            lines.append("")
    text = " ".join(l if l else "\n\n" for l in lines)
    return "\n\n".join(p.strip().replace("  ", " ") for p in text.split("\n\n") if p.strip())


def build(run: Path) -> dict:
    env = json.loads((run / "env.json").read_text())
    env["tools"] = {RENAMED.get(k, k): v for k, v in env.get("tools", {}).items()}
    cells = [json.loads(line) for line in (run / "cells.jsonl").read_text().splitlines()]
    for c in cells:
        c["tool"] = RENAMED.get(c["tool"], c["tool"])
    runs = renamed(pl.read_parquet(run / "measurements.parquet"))
    tasks = tomllib.loads((ROOT / "tasks" / "tasks.toml").read_text())

    per = {}
    for key, df in runs.group_by("tool", "task", "size", "mode"):
        per[tuple(key)] = df.sort("round", "run")

    out_cells = []
    for c in cells:
        rec = {k: c.get(k) for k in ("tool", "task", "size", "mode", "status", "detail", "command", "in_file_order")}
        df = per.get((c["tool"], c["task"], c["size"], c["mode"]))
        if df is not None and len(df):
            wall = df["time_wall_clock"].to_list()
            lo, hi, exact = median_ci(wall)
            q = df.select(pl.col("time_wall_clock").quantile(q).alias(str(q)) for q in (0.25, 0.5, 0.75)).row(0)
            rec.update(
                n=len(wall), rounds=df["round"].n_unique(),
                median=q[1], q1=q[0], q3=q[2], ci_lo=lo, ci_hi=hi, ci_exact=exact,
                min=min(wall), max=max(wall),
                cpu=df["time_cpu"].median(), rss=df["memory_peak_resident"].median(),
                runs=[round(v, 7) for v in wall],
            )
        out_cells.append(rec)

    tool_dir = ROOT / "tools"
    pins = pinned_versions()
    present = {c["tool"] for c in cells}
    tools = []
    for t in [t for t in TOOL_ORDER if t in present] + sorted(present - set(TOOL_ORDER)):
        spec = tomllib.loads((tool_dir / f"{t}.toml").read_text())
        tools.append({
            "id": t, "label": TOOL_LABEL.get(t, t), "kind": KIND.get(t, "Other"), "url": spec.get("url"),
            "version": pins.get(t) or short_version(env.get("tools", {}).get(t, "")),
            "version_output": env.get("tools", {}).get(t, ""), "multithreaded": spec.get("multithreaded", False),
            "notes": tool_notes(tool_dir / f"{t}.toml"), "known_wrong": spec.get("known_wrong", []),
        })

    for t in tools:  # a pin the tool doesn't confirm is worth knowing about
        if t["version"] not in (t["version_output"] or ""):
            print(f"warning: {t['id']} is pinned at {t['version']}, but reports {t['version_output']!r}", file=sys.stderr)

    messy_dir = latest_messy(env.get("host"))
    messy = load_messy(messy_dir).to_dicts() if messy_dir else []
    quirks = {}
    if messy_dir and (ROOT / "data" / "messy" / "INDEX.tsv").exists():
        quirks = dict(line.split("\t", 1) for line in (ROOT / "data" / "messy" / "INDEX.tsv").read_text().splitlines())
    if not quirks:
        quirks = {r["quirk"]: r["description"] for r in messy}

    args = env.get("args", {})
    return {
        "meta": {
            "run": str(run.relative_to(ROOT)), "started": env.get("started"), "host": env.get("host"),
            "cpu": env.get("host_cpu") or env.get("cpu_model"), "cpus": env.get("cpus"),
            "memory_limit": env.get("cgroup_memory_max"), "kernel": env.get("kernel"),
            "platform": env.get("platform"), "image": env.get("image"), "git": env.get("git"),
            "hyperfine": env.get("hyperfine"), "rounds": args.get("rounds"), "timeout": args.get("timeout"),
            "seed": args.get("seed"), "merged": env.get("merged", []),
            "messy_run": str(messy_dir.relative_to(ROOT)) if messy_dir else None,
            "repo": "https://github.com/jeroenjanssens/csv-cli-bench",
        },
        "tasks": [{"id": k, "short": v.get("short", k), "title": v["title"], "group": v.get("group"),
                   "description": v.get("description", ""), "ordered": v.get("ordered", False),
                   "order_by": v.get("order_by"), "reference_sql": v.get("reference_sql", "").strip()}
                  for k, v in tasks.items()],
        "tools": tools,
        "cells": out_cells,
        "messy": messy,
        "quirks": quirks,
    }


def main(argv: list[str]) -> int:
    run = Path(argv[0]).resolve() if argv else latest_run()
    data = build(run)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False, default=str))
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB, {len(data['cells'])} cells)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
