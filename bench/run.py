"""Run the benchmark: validate every cell, then time the valid ones with hyperfine.

A *cell* is one (tool, task, size, thread mode). For each cell:

1. **Validate**: run the command once (with the timeout), compare its output
   with the reference. Status: ok, wrong, error, timeout, oom, unsupported,
   or skipped (the same cell failed or was projected over the timeout at a
   smaller size).
2. **Time**: hyperfine runs valid cells. The number of runs follows from how
   long validation took. Cells are shuffled and the whole schedule repeats
   for several rounds, so drift spreads over all tools.

Limits: every command runs in its own process group, and a timeout kills the
whole group (a pipeline too). Validation has --timeout per run. Timing has a
limit per hyperfine call: its planned runs times min(--timeout, max(60 s,
10x the validation time)); a cell over it is marked timeout. After each
size's validation, the script prints an estimate of the timing and of the
next size. --max-hours sets a budget for the whole run: a cell that would
end past it is skipped ("time budget"), and a cell timed in fewer rounds
than planned says so.

hyperfine does all timing. This script only schedules, validates and records.
Results go to results/<github user>/<machine>/<timestamp>/ (see bench/machine.py).

Usage: python -m bench.run --sizes 100 1000 [--tools duckdb polars] [--tasks t01_count]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bench import machine
from bench.compare import Table, check_scalar_one, compare, parse_csv
from bench.compare_large import SMALL_ROWS, References, compare_large, small_table
from bench.reference import lookups, reference

ROOT = Path(__file__).resolve().parent.parent
MODES = ("multi", "single")


@dataclass
class Cell:
    tool: str
    task: str
    size: int
    mode: str
    command: str
    env: dict[str, str] = field(default_factory=dict)
    status: str = "pending"
    detail: str = ""
    validation_seconds: float | None = None
    in_file_order: bool | None = None  # for tasks with note_file_order
    runs: list[str] = field(default_factory=list)  # hyperfine JSON files, one per round

    @property
    def id(self) -> str:
        return f"{self.tool}__{self.task}__{self.size}__{self.mode}"


def load_toml(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_tool(path: Path) -> dict:
    """A tool definition; `base = "x"` inherits the tasks in tools/_base/x.toml."""
    tool = load_toml(path)
    if "base" in tool:
        base = load_toml(ROOT / "tools" / "_base" / f"{tool['base']}.toml")
        tool["tasks"] = {**base.get("tasks", {}), **tool.get("tasks", {})}
        tool["vars"] = {**base.get("vars", {}), **tool.get("vars", {})}
    return tool


def load_tools(names: list[str] | None) -> dict[str, dict]:
    tools = {p.stem: load_tool(p) for p in sorted((ROOT / "tools").glob("*.toml"))}
    if names:
        missing = set(names) - set(tools)
        if missing:
            sys.exit(f"unknown tools: {', '.join(sorted(missing))}")
        tools = {k: v for k, v in tools.items() if k in names}
    return tools


def load_tasks(names: list[str] | None) -> dict[str, dict]:
    tasks = load_toml(ROOT / "tasks" / "tasks.toml")
    if names:
        missing = set(names) - set(tasks)
        if missing:
            sys.exit(f"unknown tasks: {', '.join(sorted(missing))}")
        tasks = {k: v for k, v in tasks.items() if k in names}
    return tasks


def render(template: str, variables: dict[str, str]) -> str:
    out = template
    for name, value in variables.items():
        out = out.replace("{{" + name + "}}", value)
    if "{{" in out:
        raise ValueError(f"unfilled placeholder in {out!r}")
    return out


def build_cell(tool: dict, task_id: str, size: int, mode: str, data: Path) -> Cell:
    variables = dict(tool.get("vars", {}))
    env: dict[str, str] = dict(tool.get("env", {}))
    if mode == "single":
        variables.update(tool.get("single", {}).get("vars", {}))
        env.update(tool.get("single", {}).get("env", {}))
    variables["data"] = str(data)
    variables["table"] = data.stem  # for tools that name a table after its file
    variables["data_dir"] = str(data.parent)
    for name, path in lookups(data).items():
        variables[name] = str(path)
        variables[f"{name}_table"] = path.stem
    variables["one"] = str(data.parent / "one.csv")  # a one-row file, for t00 in tools that need input
    template = tool.get("tasks", {}).get(task_id)
    cell = Cell(tool=tool["name"], task=task_id, size=size, mode=mode, command="", env=env)
    if template is None:
        cell.status, cell.detail = "unsupported", "no implementation"
        return cell
    cell.command = render(template, variables)
    return cell


def run_group(argv: list[str], timeout: float | None, **kw) -> subprocess.CompletedProcess:
    """subprocess.run in a process group of its own: a timeout (or Ctrl-C) kills the whole group.

    subprocess.run's timeout kills only the process it started, so the
    programs of `sh -c 'a | b'` would keep running, and use CPU while the
    next cells are measured.
    """
    with subprocess.Popen(argv, start_new_session=True, **kw) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        except BaseException:  # the timeout, KeyboardInterrupt, ...
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.communicate()
            raise
        return subprocess.CompletedProcess(argv, p.returncode, out, err)


def pinned(argv: list[str], mode: str, cpu: int) -> list[str]:
    return ["taskset", "-c", str(cpu), *argv] if mode == "single" else argv


LARGE = int(os.environ.get("BENCH_LARGE_ROWS", 1_000_000))  # above this many rows, validate on disk (bench.compare_large)


def validate(cell: Cell, task: dict, data: Path, refs: dict, args, cpu: int) -> None:
    argv = pinned(shlex.split(cell.command), cell.mode, cpu)
    env = {**os.environ, **cell.env}
    large = cell.size > LARGE and task.get("check") != "scalar_one"
    tmpdir = Path(tempfile.mkdtemp(prefix="bench-out-"))
    try:
        out_path = tmpdir / "out.csv"
        with out_path.open("w+b") as out:
            start = time.perf_counter()
            try:
                proc = run_group(argv, args.timeout, stdout=out, stderr=subprocess.PIPE, env=env)
            except subprocess.TimeoutExpired:
                cell.status, cell.detail = "timeout", f"over {args.timeout} s"
                return
            except OSError as e:  # not installed, not executable, ...
                cell.status, cell.detail = "error", f"could not run {argv[0]}: {e}"
                return
            cell.validation_seconds = time.perf_counter() - start
        if proc.returncode in (-9, 137):
            cell.status, cell.detail = "oom", "killed (SIGKILL), most likely the memory limit"
            return
        if proc.returncode != 0:
            cell.status = "error"
            cell.detail = f"exit {proc.returncode}: {proc.stderr.decode(errors='replace')[-500:]}"
            return
        in_order = None
        if large:
            problem, in_order = _check_large(cell, task, data, refs, out_path, tmpdir)
        else:
            text = out_path.read_text(encoding="utf-8", errors="replace")
            if task.get("check") == "scalar_one":
                problem = check_scalar_one(text)
            else:
                key = (cell.task, str(data))  # by file: messy files all have size 0
                if key not in refs:
                    refs[key] = reference(cell.task, task, data)
                problem = _compare_small(text, refs[key], task)
                if not problem and task.get("note_file_order"):
                    in_order = compare(parse_csv(text), refs[key], ordered=True,
                                       rel_tol=task.get("rel_tol", 1e-9)) is None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if problem:
        cell.status, cell.detail = "wrong", problem
    else:
        cell.status = "ok"
        if task.get("note_file_order"):
            cell.in_file_order = in_order


def _compare_small(text: str, ref: Table, task: dict) -> str | None:
    return compare(parse_csv(text), ref, ordered=task.get("ordered", False),
                   order_by=task.get("order_by"), rel_tol=task.get("rel_tol", 1e-9),
                   header_optional=task.get("header_optional", False),
                   check_header=task.get("check_header", False))


def _check_large(cell: Cell, task: dict, data: Path, refs: dict, out_path: Path, tmpdir: Path) -> tuple[str | None, bool | None]:
    """Above 1M rows: DuckDB-only references kept as Parquet, and large results compared in DuckDB."""
    if "large" not in refs:
        refs["large"] = References()
    ref = refs["large"].get(cell.task, task, data)
    path, header, n = ref
    if n > SMALL_ROWS:
        return compare_large(out_path, ref, task, tmpdir, want_file_order=task.get("note_file_order", False))
    # A small result (scalars, group-bys): the usual comparison, unless the output is far too large to be right.
    if out_path.stat().st_size > 512 * 1024 * 1024:
        return f"{out_path.stat().st_size / 1e6:,.0f} MB of output for a result of {n:,} rows", None
    text = out_path.read_text(encoding="utf-8", errors="replace")
    expected = small_table(path, header)
    problem = _compare_small(text, expected, task)
    in_order = None
    if not problem and task.get("note_file_order"):
        in_order = compare(parse_csv(text), expected, ordered=True, rel_tol=task.get("rel_tol", 1e-9)) is None
    return problem, in_order


def hyperfine_args(cell: Cell, args) -> list[str]:
    warmup, lo, hi = schedule(cell.validation_seconds or 0.0, args)
    out = ["--style", "none", "--output", "pipe", "--metrics", "time_wall_clock,time_cpu,time_user,time_system,memory_peak_resident"]
    if args.counters:
        out[-1] += ",instructions,cpu_cycles"
    out += ["--warmup", str(warmup)]
    out += ["--runs", str(lo)] if lo == hi else ["--min-runs", str(lo), "--max-runs", str(hi)]
    return out


def schedule(d: float, args) -> tuple[int, int, int]:
    """(warmup runs, min runs, max runs) for a command whose validation run took d seconds."""
    if d < 1:  # hyperfine picks the number of runs in between (it aims for about 3 s)
        return 3, max(10, args.min_runs), args.max_runs
    if d > args.slow:
        # A run this long varies little relative to its length, and the
        # validation run already read the file into the page cache.
        return 0, 1, 1
    runs = min(args.max_runs, max(args.min_runs, math.ceil(args.cell_budget / d)))
    return (0 if d > args.no_warmup else 1), runs, runs  # over 10 s: validation warmed the cache


def estimate(d: float, args) -> float:
    """Expected seconds for one round of timing a cell (hyperfine's own overhead aside)."""
    warmup, lo, hi = schedule(d, args)
    runs = lo if lo == hi else min(hi, max(lo, math.ceil(3 / max(d, 1e-6))))
    return (warmup + runs) * d


def timing_limit(d: float, args) -> float:
    """Seconds one hyperfine call may take: its planned runs, each up to min(timeout, max(60 s, 10x d))."""
    warmup, _, hi = schedule(d, args)
    return (warmup + hi) * min(args.timeout, max(60.0, 10 * d)) + 30


def time_cell(cell: Cell, round_: int, outdir: Path, args, cpu: int) -> None:
    path = outdir / "hyperfine" / cell.mode / str(cell.size) / f"{cell.tool}__{cell.task}__r{round_}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    argv = pinned(["hyperfine", *hyperfine_args(cell, args), "--export-json", str(path), cell.command], cell.mode, cpu)
    limit = timing_limit(cell.validation_seconds or 0.0, args)
    try:
        proc = run_group(argv, limit, env={**os.environ, **cell.env}, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    except subprocess.TimeoutExpired:
        path.unlink(missing_ok=True)
        cell.status = "timeout"
        cell.detail = (f"timing in round {round_} took over {limit:.0f} s "
                       f"(validation took {cell.validation_seconds:.1f} s)")
        return
    if proc.returncode != 0:
        cell.status = "error"
        cell.detail = f"hyperfine failed in round {round_}: {proc.stderr[-500:]}"
        return
    cell.runs.append(str(path.relative_to(outdir)))


def fmt_duration(s: float) -> str:
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


def print_plan(batches: dict[int, list[Cell]], args) -> None:
    total = sum(len(b) for b in batches.values())
    todo = {size: sum(c.status == "pending" for c in b) for size, b in batches.items()}
    print(f"plan: {total} cells, {sum(todo.values())} with a command, at {len(batches)} sizes "
          f"({', '.join(f'{s:,}: {n}' for s, n in todo.items())}); timeout {args.timeout:g} s per run"
          + (f"; time budget {args.max_hours:g} h" if args.max_hours else "; no time budget (--max-hours)"),
          file=sys.stderr)


def project(cells: list[Cell], n: int) -> float:
    """A cell's validation time at n rows: startup plus a cost per row, fitted to its last two sizes (else linear)."""
    known = [c for c in cells if c.validation_seconds]
    if not known:
        return 0.0
    n2, d2 = known[-1].size, known[-1].validation_seconds
    if len(known) < 2:
        return d2 * n / n2
    n1, d1 = known[-2].size, known[-2].validation_seconds
    per_row = max(0.0, (d2 - d1) / (n2 - n1))
    return max(0.0, d2 - per_row * n2) + per_row * n


def print_estimate(size: int, valid: list[Cell], batches: dict[int, list[Cell]], rounds: int, args,
                   history: dict | None = None) -> None:
    """After validating a size: how long its timing should take, and a guess for the next size."""
    timing = rounds * sum(estimate(c.validation_seconds or 0.0, args) for c in valid)
    done = datetime.now(timezone.utc) + timedelta(seconds=timing)
    line = f"estimate: timing {len(valid)} cells at {size:,} rows, {rounds} rounds: about {fmt_duration(timing)} (until {done:%H:%M} UTC)"
    later = [s for s in batches if s > size]
    if later:
        nxt = later[0]
        r = args.large_rounds if nxt >= args.large else args.rounds
        ds = [project((history or {}).get((c.tool, c.task, c.mode), [c]), nxt) for c in valid]
        guess = sum(d + r * estimate(d, args) for d in ds)
        how = "from the last two sizes" if any(len((history or {}).get((c.tool, c.task, c.mode), [])) > 1 for c in valid) \
            else "if time grows linearly"
        line += f"; then {nxt:,} rows: about {fmt_duration(guess)} ({how}; sorts and joins can grow faster)"
    print(line, file=sys.stderr)


def environment(tools: dict[str, dict], args) -> dict:
    def sh(cmd: str) -> str:
        try:  # some tools (q) print their version to stderr
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
            return (p.stdout.strip() or p.stderr.strip())
        except Exception as e:  # noqa: BLE001
            return f"error: {e}"

    return {
        "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "image": os.environ.get("BENCH_IMAGE", "unknown"),
        "git": os.environ.get("BENCH_GIT", "unknown"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "host_cpu": os.environ.get("BENCH_HOST_CPU", ""),  # what the host says; a VM may hide it
        "cpu_model": sh("lscpu | sed -n 's/^Model name: *//p' | head -n 1"),
        "cpus": os.cpu_count(),
        "cpus_available": len(os.sched_getaffinity(0)),
        "memory_total": sh("sed -n 's/^MemTotal: *//p' /proc/meminfo"),
        "cgroup_memory_max": sh("cat /sys/fs/cgroup/memory.max"),
        "cgroup_cpu_max": sh("cat /sys/fs/cgroup/cpu.max"),
        "scaling_governor": sh("cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null"),
        "kernel": sh("uname -r"),
        "hyperfine": sh("hyperfine --version"),
        "tools": {name: sh(t["version"]) for name, t in tools.items()},
        "data_manifest": sh("cat data/MANIFEST.sha256"),
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sizes", type=int, nargs="+", required=True)
    ap.add_argument("--tools", nargs="+")
    ap.add_argument("--tasks", nargs="+")
    ap.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=600, help="seconds per run (default: 600)")
    ap.add_argument("--cell-budget", type=float, default=30, help="target seconds of timed runs per cell per round")
    ap.add_argument("--min-runs", type=int, default=5)
    ap.add_argument("--max-runs", type=int, default=30)
    ap.add_argument("--no-warmup", type=float, default=10, help="no warmup run when a run takes longer (s)")
    ap.add_argument("--slow", type=float, default=60, help="one timed run when a run takes longer (s)")
    ap.add_argument("--large", type=int, default=10_000_000, help="sizes from here on are 'large'")
    ap.add_argument("--large-rounds", type=int, default=1, help="rounds for large sizes")
    ap.add_argument("--single-up-to", type=int, default=10_000_000, help="largest size timed with one thread")
    ap.add_argument("--cpu", type=int, default=0, help="CPU to pin single-threaded runs to")
    ap.add_argument("--continue-from", type=Path, default=None,
                    help="an earlier run of the same machine whose cells the skip rule and estimates start from")
    ap.add_argument("--max-hours", type=float, default=None,
                    help="time budget for the whole run: cells that would end past it are skipped (default: none)")
    ap.add_argument("--counters", action="store_true", help="also record instructions and cycles")
    ap.add_argument("--seed", type=int, default=None, help="shuffle seed (default: random, recorded)")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--out", type=Path, default=ROOT / "results")
    args = ap.parse_args(argv)
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(2**32)

    tools = load_tools(args.tools)
    tasks = load_tasks(args.tasks)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    spec = machine.collect(str(args.data))
    github, name = machine.github_user(), machine.name(spec)
    outdir = args.out / github / name / stamp
    outdir.mkdir(parents=True)
    (outdir / "machine.json").write_text(json.dumps(spec, indent=2) + "\n")
    env = environment(tools, args)
    env.update(github=github, machine_name=name, machine_id=spec["id"])
    (outdir / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    print(f"results: {outdir.relative_to(ROOT)}  (seed {args.seed})", file=sys.stderr)

    rng = random.Random(args.seed)
    refs: dict = {}
    cells: list[Cell] = []
    # Last finished cell per (tool, task, mode), for the skip rule.
    previous: dict[tuple[str, str, str], Cell] = {}
    history: dict[tuple[str, str, str], list[Cell]] = {}  # every size, for the estimates
    deadline = time.monotonic() + args.max_hours * 3600 if args.max_hours else None

    def over_budget(seconds: float) -> bool:
        return deadline is not None and time.monotonic() + seconds > deadline

    # Larger sizes as a run of their own: the skip rule and the estimates start from the earlier run's cells.
    if args.continue_from:
        earlier = [Cell(**json.loads(line)) for line in (args.continue_from / "cells.jsonl").read_text().splitlines()]
        for c in sorted(earlier, key=lambda c: c.size):
            if c.size < min(args.sizes):
                previous[(c.tool, c.task, c.mode)] = c
                history.setdefault((c.tool, c.task, c.mode), []).append(c)
        print(f"continuing from {args.continue_from}: {len(previous)} cells up to {max((c.size for c in earlier), default=0):,} rows",
              file=sys.stderr)

    # Every cell, per size, before anything runs: the plan.
    batches: dict[int, list[Cell]] = {}
    for size in sorted(args.sizes):
        data = args.data / f"rows_{size}.csv"
        if not data.exists():
            sys.exit(f"{data} is missing: run `just data {size}` first")
        batch = batches[size] = []
        for mode in args.modes:
            if mode == "single" and size > args.single_up_to:
                continue
            for tool in tools.values():
                if mode == "single" and not tool.get("multithreaded", False):
                    continue
                for task_id, task in tasks.items():
                    if not task.get("uses_data", True) and size != min(args.sizes):
                        continue  # t00 doesn't read data: run it once, at the smallest size
                    batch.append(build_cell(tool, task_id, size, mode, data))
    print_plan(batches, args)

    for size, batch in batches.items():
        data = args.data / f"rows_{size}.csv"
        rng.shuffle(batch)
        # References of one size only: at 10M rows and more they are large.
        if "large" in refs:
            refs["large"].clear()
        refs = {k: v for k, v in refs.items() if k == "large"}

        # Validate.
        for cell in batch:
            task = tasks[cell.task]
            prev = previous.get((cell.tool, cell.task, cell.mode))
            # Skip rule. Tasks without data (t00) are never skipped.
            if cell.status == "pending" and prev is not None and task.get("uses_data", True):
                if prev.status == "skipped" and prev.detail.startswith("time budget"):
                    cell.status, cell.detail = "skipped", prev.detail
                elif prev.status not in ("ok",):
                    cell.status, cell.detail = "skipped", f"{prev.status} at {prev.size} rows"
                elif prev.validation_seconds and prev.validation_seconds * size / prev.size > args.timeout:
                    cell.status = "skipped"
                    cell.detail = f"projected over {args.timeout:.0f} s from {prev.validation_seconds:.1f} s at {prev.size} rows"
            if cell.status == "pending":
                guess = prev.validation_seconds * size / prev.size if prev and prev.validation_seconds else 0.0
                if over_budget(guess):
                    cell.status, cell.detail = "skipped", f"time budget: --max-hours {args.max_hours:g} used up"
            if cell.status == "pending":
                validate(cell, task, data, refs, args, args.cpu)
            mark = "✓" if cell.status == "ok" else "✗"
            took = f"{cell.validation_seconds:.3f}s" if cell.validation_seconds is not None else ""
            print(f"validate {mark} {cell.id:<45} {cell.status:<11} {took:>9} {cell.detail[:100]}", file=sys.stderr)
            previous[(cell.tool, cell.task, cell.mode)] = cell
            history.setdefault((cell.tool, cell.task, cell.mode), []).append(cell)
        cells.extend(batch)

        # Time.
        valid = [c for c in batch if c.status == "ok"]
        rounds = args.large_rounds if size >= args.large else args.rounds
        print_estimate(size, valid, batches, rounds, args, history)
        for round_ in range(1, rounds + 1):
            rng.shuffle(valid)
            for i, cell in enumerate(valid, 1):
                if cell.status != "ok":
                    continue
                if over_budget(estimate(cell.validation_seconds or 0.0, args)):
                    if cell.runs:
                        cell.detail = f"timed in {len(cell.runs)} of {rounds} rounds: time budget (--max-hours {args.max_hours:g}) used up"
                    else:
                        cell.status, cell.detail = "skipped", f"time budget: --max-hours {args.max_hours:g} used up before timing"
                    continue
                print(f"time r{round_} {i:>3}/{len(valid)} {cell.id}", file=sys.stderr)
                time_cell(cell, round_, outdir, args, args.cpu)

        with open(outdir / "cells.jsonl", "w") as f:
            for cell in cells:
                f.write(json.dumps(asdict(cell)) + "\n")

    from bench.collect import collect

    collect(outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
