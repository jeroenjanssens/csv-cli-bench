"""Build the data for the results site from the published results runs.

Usage: uv run --group report python -m report.site [results/<user>/<machine>/<stamp> ...]

The runs are the arguments, or else the ones listed in report/site-runs.txt
(one per line, the first is the default), or else the latest run. One run
per machine: the site lets the reader choose the machine. site/data.json is
the index (the machines, their runs and the tasks); site/runs/<user>/<machine>/<stamp>.json
holds one run.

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

import gzip
import hashlib
import json
import math
import re
import sys
import tomllib
from pathlib import Path

import polars as pl

from report.data import RENAMED, ROOT, hidden_tools, latest_run, load_machine, load_messy, messy_for, renamed, run_in_repo
from bench.run import load_tool
from report.style import TOOL_LABEL, TOOL_ORDER
from report.text import texts

SITE = ROOT / "site"
RUNS_FILE = ROOT / "report" / "site-runs.txt"
# The number of rows that the site opens with, and that the ranking in the README shows (the largest size if a run lacks it).
DEFAULT_SIZE = 1_000_000

KIND = {
    # SQL engine: the tool runs the query itself. SQL front end: it hands the query to an embedded engine
    # (each cell's interface says which), so the two together show what the wrapping costs.
    "duckdb": "SQL engine", "polars": "SQL engine", "clickhouse": "SQL engine", "datafusion": "SQL engine",
    "sqlite3": "SQL engine", "csvq": "SQL engine",
    "q": "SQL front end", "trdsql": "SQL front end", "sqlite-utils": "SQL front end", "zsv-sql": "SQL front end",
    "sq": "SQL front end", "qsv-sqlp": "SQL front end", "rush-sql": "SQL front end",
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
        out["zsv"] = out["zsv-sql"] = m.group(1)
    if m := re.search(r"rush@v([\d.]+)", df):
        out["rush-run-dplyr"] = out["rush-run-datatable"] = out["rush-sql"] = m.group(1)
    if "qsv" in out:
        out["qsv-sqlp"] = out["qsv"]
    return out


def short_version(full: str) -> str:
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-.]\d+)?(?: \d{8})?|\d{8}", full or "")
    return m.group(0) if m else (full or "").split("\n")[0][:30]


def timed_version(pin: str | None, reported: str) -> str:
    """The version that was timed: as pinned, unless the tool reported another one (a newer pin than this run)."""
    found = short_version(reported)
    return pin if pin and (pin in (reported or "") or not re.search(r"\d", found)) else found


def interface_of(spec: dict, command: str | None) -> str | None:
    """How a cell talks to its tool: the tool's interface, or SQL when the command uses its SQL subcommand."""
    sql = spec.get("sql")
    if command and sql and sql["command"] in command:
        return f"SQL ({sql['engine']})"
    return spec.get("interface")


def shown_merges(merged: list[dict], hidden: set[str]) -> list[dict]:
    """The reruns merged into a run, without the hidden tools (and without reruns of only those)."""
    out = []
    for m in merged:
        if m.get("tools") and set(m["tools"]) <= hidden:
            continue
        m = {**m}
        if m.get("tools"):
            m["tools"] = [t for t in m["tools"] if t not in hidden]
        if (m.get("args") or {}).get("tools"):
            m["args"] = {**m["args"], "tools": [t for t in m["args"]["tools"] if t not in hidden]}
        if m.get("versions"):
            m["versions"] = {t: v for t, v in m["versions"].items() if t not in hidden}
        out.append(m)
    return out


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
    hidden = hidden_tools()
    cells = [json.loads(line) for line in (run / "cells.jsonl").read_text().splitlines()]
    for c in cells:
        c["tool"] = RENAMED.get(c["tool"], c["tool"])
    cells = [c for c in cells if c["tool"] not in hidden]
    runs = renamed(pl.read_parquet(run / "measurements.parquet")).filter(~pl.col("tool").is_in(list(hidden)))
    tasks = tomllib.loads((ROOT / "tasks" / "tasks.toml").read_text())

    per = {}
    for key, df in runs.group_by("tool", "task", "size", "mode"):
        per[tuple(key)] = df.sort("round", "run")

    tool_dir = ROOT / "tools"
    specs = {t: tomllib.loads((tool_dir / f"{t}.toml").read_text()) for t in {c["tool"] for c in cells}}
    out_cells = []
    for c in cells:
        rec = {k: c.get(k) for k in ("tool", "task", "size", "mode", "status", "detail", "command", "in_file_order")}
        rec["interface"] = interface_of(specs[c["tool"]], c.get("command"))
        df = per.get((c["tool"], c["task"], c["size"], c["mode"]))
        if df is not None and len(df):
            wall = df["time_wall_clock"].to_list()
            lo, hi, exact = median_ci(wall)
            q = df.select(pl.col("time_wall_clock").quantile(q, interpolation="linear").alias(str(q)) for q in (0.25, 0.5, 0.75)).row(0)
            rec.update(
                n=len(wall), rounds=df["round"].n_unique(),
                median=q[1], q1=q[0], q3=q[2], ci_lo=lo, ci_hi=hi, ci_exact=exact,
                min=min(wall), max=max(wall),
                cpu=df["time_cpu"].median(), rss=df["memory_peak_resident"].median(),
                runs=[round(v, 7) for v in wall],
            )
        out_cells.append(rec)

    pins = pinned_versions()
    present = {c["tool"] for c in cells}
    tools = []
    for t in [t for t in TOOL_ORDER if t in present] + sorted(present - set(TOOL_ORDER)):
        spec = tomllib.loads((tool_dir / f"{t}.toml").read_text())
        tools.append({
            "id": t, "label": TOOL_LABEL.get(t, t), "kind": KIND.get(t, "Other"), "url": spec.get("url"),
            "interface": spec.get("interface"), "sql": spec.get("sql"),
            # Every task the tool has a command for (with its base): a missing cell is then "not measured yet".
            "tasks": sorted(load_tool(tool_dir / f"{t}.toml").get("tasks", {})),
            "version": timed_version(pins.get(t), env.get("tools", {}).get(t, "")),
            "version_output": env.get("tools", {}).get(t, ""), "multithreaded": spec.get("multithreaded", False),
            "notes": tool_notes(tool_dir / f"{t}.toml"), "known_wrong": spec.get("known_wrong", []),
        })

    for t in tools:  # a pin the tool doesn't confirm is worth knowing about
        if (pins.get(t["id"]) or "") not in (t["version_output"] or ""):
            print(f"warning: {t['id']} is pinned at {pins[t['id']]}, but reports {t['version_output']!r}", file=sys.stderr)

    spec = load_machine(run)
    messy_dir = messy_for(run, spec)
    messy = [m for m in (load_messy(messy_dir).to_dicts() if messy_dir else []) if m["tool"] not in hidden]
    quirks = {}
    if messy_dir and (ROOT / "data" / "messy" / "INDEX.tsv").exists():
        quirks = dict(line.split("\t", 1) for line in (ROOT / "data" / "messy" / "INDEX.tsv").read_text().splitlines())
    if not quirks:
        quirks = {r["quirk"]: r["description"] for r in messy}

    args = env.get("args", {})
    data = {
        "meta": {
            "run": str(run.relative_to(ROOT)),
            # Whether the run's files are in the repository: the site only links to them then.
            "run_in_repo": run_in_repo(run),
            "started": env.get("started"), "github": env.get("github"),
            "cpu": env.get("host_cpu") or env.get("cpu_model"), "cpus": env.get("cpus"),
            "memory_limit": env.get("cgroup_memory_max"), "kernel": env.get("kernel"),
            "platform": env.get("platform"), "image": env.get("image"), "git": env.get("git"),
            "hyperfine": env.get("hyperfine"), "rounds": args.get("rounds"), "timeout": args.get("timeout"),
            "seed": args.get("seed"), "pinned_cpu": args.get("cpu"), "merged": shown_merges(env.get("merged", []), hidden),
            # A run still in progress has fewer sizes than it planned.
            "sizes_planned": sorted(args.get("sizes") or []),
            # The timing schedule (bench/run.py), for the About page.
            "schedule": {k: args.get(k) for k in ("min_runs", "max_runs", "cell_budget", "slow", "no_warmup",
                                                  "large", "large_rounds", "single_up_to")},
            "messy_run": str(messy_dir.relative_to(ROOT)) if messy_dir else None,
            "repo": "https://github.com/jeroenjanssens/csv-cli-bench",
        },
        "machine": spec,
        "tasks": [{"id": k, "short": v.get("short", k), "title": v["title"], "group": v.get("group"),
                   "description": v.get("description", ""), "ordered": v.get("ordered", False),
                   "order_by": v.get("order_by"), "reference_sql": v.get("reference_sql", "").strip()}
                  for k, v in tasks.items()],
        "tools": tools,
        "cells": out_cells,
        "messy": messy,
        "quirks": quirks,
    }
    return {**data, "text": texts(data)}


THREADS = {"multi": "default", "single": "one"}


def results_csv(data: dict) -> pl.DataFrame:
    """One row per tool, task, size and thread setting: whether it was right, and the medians."""
    tools = {t["id"]: t for t in data["tools"]}
    titles = {t["id"]: t["title"] for t in data["tasks"]}
    rows = []
    for c in data["cells"]:
        t = tools[c["tool"]]
        rows.append({
            "tool": c["tool"], "tool_name": t["label"], "version": t["version"],
            "task": c["task"], "task_title": titles[c["task"]], "rows": c["size"], "threads": THREADS[c["mode"]],
            "status": c["status"], "detail": " ".join((c.get("detail") or "").split()) or None,
            "timed_runs": c.get("n"), "rounds": c.get("rounds"),
            "wall_median_s": c.get("median"), "wall_q1_s": c.get("q1"), "wall_q3_s": c.get("q3"),
            "wall_min_s": c.get("min"), "wall_max_s": c.get("max"),
            "wall_ci_low_s": c.get("ci_lo"), "wall_ci_high_s": c.get("ci_hi"),
            "cpu_median_s": c.get("cpu"), "peak_memory_median_bytes": None if c.get("rss") is None else round(c["rss"]),
            "interface": c.get("interface"), "command": c.get("command"),
        })
    df = pl.DataFrame(rows, infer_schema_length=None)
    return df.with_columns(pl.col("^.*_s$").round(7)).sort("task", "rows", "threads", "tool")


def runs_csv(run: Path) -> pl.DataFrame:
    """One row per timed run, of the tools that the site shows."""
    df = renamed(pl.read_parquet(run / "measurements.parquet")).filter(~pl.col("tool").is_in(list(hidden_tools())))
    return df.select(
        "tool", "task", pl.col("size").alias("rows"), pl.col("mode").replace_strict(THREADS).alias("threads"), "round", "run",
        pl.col("time_wall_clock").round(7).alias("wall_s"), pl.col("time_user").round(7).alias("user_s"),
        pl.col("time_system").round(7).alias("system_s"), pl.col("time_cpu").round(7).alias("cpu_s"),
        pl.col("memory_peak_resident").cast(pl.Int64).alias("peak_memory_bytes"),
    ).sort("task", "rows", "threads", "tool", "round", "run")


def default_run() -> dict:
    """The data of the run that the site opens with, as published."""
    index = json.loads((SITE / "data.json").read_text())
    return {**json.loads((SITE / index["runs"][0]["file"]).read_text()), "tasks": index["tasks"], "default_size": index["default_size"]}


def index_html() -> str:
    """index.html with the numbers of the default run in its descriptions, and with a hash of the contents of style.css
    and app.js in their addresses, so browsers fetch them again when they change."""
    html = (SITE / "index.html").read_text()
    data = default_run()
    html = re.sub(r"\d+ command-line tools", f"{len(data['tools'])} command-line tools", html)
    html = re.sub(r"\d+ tasks", f"{len({c['task'] for c in data['cells']})} tasks", html)
    for name in ("style.css", "app.js"):
        digest = hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:10]
        html = re.sub(rf'"{re.escape(name)}(\?v=[0-9a-f]+)?"', f'"{name}?v={digest}"', html)
    return html


def update_index() -> None:
    (SITE / "index.html").write_text(index_html())


def published_runs(argv: list[str]) -> list[Path]:
    if argv:
        return [Path(a).resolve() for a in argv]
    if RUNS_FILE.exists():
        lines = [l.split("#")[0].strip() for l in RUNS_FILE.read_text().splitlines()]
        return [(ROOT / l).resolve() for l in lines if l]
    return [latest_run()]


def main(argv: list[str]) -> int:
    runs = published_runs(argv)
    tasks = None
    index = []
    for run in runs:
        data = build(run)
        results = results_csv(data)
        tasks = data.pop("tasks")
        spec = data["machine"]
        key = str(run.parent.relative_to(ROOT / "results"))  # <user>/<machine>
        if any(r["machine"] == key for r in index):
            sys.exit(f"{run.relative_to(ROOT)}: a second run on machine {key}; publish one per machine")
        out = SITE / "runs" / run.relative_to(ROOT / "results").with_suffix(".json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False, default=str))
        results_file, runs_file = out.with_name(f"{out.stem}-results.csv.gz"), out.with_name(f"{out.stem}-runs.csv.gz")
        for file, df in ((results_file, results), (runs_file, runs_csv(run))):
            # Without a timestamp, so the same data gives the same file.
            file.write_bytes(gzip.compress(df.write_csv(float_scientific=False).encode(), 9, mtime=0))
        sizes = sorted({c["size"] for c in data["cells"] if c["task"] != "t00_one"})
        index.append({"machine": key, "machine_id": spec["id"], "label": spec["label"], "github": data["meta"]["github"],
                      "partial": bool(spec.get("partial")),
                      "run": data["meta"]["run"], "file": str(out.relative_to(SITE)),
                      "results_csv": str(results_file.relative_to(SITE)), "runs_csv": str(runs_file.relative_to(SITE)), "started": data["meta"]["started"],
                      "tools": len(data["tools"]), "sizes": sizes, "rounds": data["meta"]["rounds"]})
        print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} MB, {len(data['cells'])} cells): {spec['label']}",
              file=sys.stderr)
    for r in index:  # the same hardware and OS twice: say whose
        if sum(o["label"] == r["label"] for o in index) > 1:
            r["label"] += f" ({r['github'] or 'anonymous'})"
    # Runs no longer published leave stale files behind.
    keep = {SITE / r[k] for r in index for k in ("file", "results_csv", "runs_csv")}
    for f in (SITE / "runs").rglob("*"):
        if f.is_file() and f not in keep:
            f.unlink()
    for d in sorted((SITE / "runs").rglob("*"), key=lambda p: -len(p.parts)):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    (SITE / "data.json").write_text(json.dumps({"runs": index, "tasks": tasks, "default_size": DEFAULT_SIZE}, separators=(",", ":"), allow_nan=False))
    update_index()
    print(f"wrote site/data.json ({len(index)} machines)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
