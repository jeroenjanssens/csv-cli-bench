"""The messy-CSV check: which tools give the right answer on real-world CSV.

Runs a few tasks on each file in data/messy/ (one quirk per file, see
datagen/messy.py) and compares the output with the reference. Nothing is
timed. Writes messy.jsonl and messy.csv to results/<github user>/<machine>/<timestamp>-messy/.

Usage: python -m bench.messy [--tools gawk mawk]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from bench import machine
from bench.run import ROOT, build_cell, load_tasks, load_tools, validate

TASKS = ["t01_count", "t03_select", "t05_filter_num", "t06_filter_str", "t13_groupby_low", "t15_distinct"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tools", nargs="+")
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "messy")
    ap.add_argument("--out", type=Path, default=ROOT / "results")
    ap.add_argument("--timeout", type=float, default=60)
    args = ap.parse_args(argv)
    args.cpu = 0

    tools = load_tools(args.tools)
    tasks = load_tasks(TASKS)
    files = sorted(args.data.glob("*.csv"))
    if not files:
        sys.exit(f"no files in {args.data}: run `just data` first")
    descriptions = dict(line.split("\t", 1) for line in (args.data / "INDEX.tsv").read_text().splitlines())

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    spec = machine.collect(str(args.data))
    outdir = args.out / machine.github_user() / machine.name(spec) / f"{stamp}-messy"
    outdir.mkdir(parents=True)
    (outdir / "machine.json").write_text(json.dumps(spec, indent=2) + "\n")
    refs: dict = {}
    rows = []
    for path in files:
        for tool in tools.values():
            for task_id, task in tasks.items():
                cell = build_cell(tool, task_id, 0, "multi", path)
                if cell.status == "pending":
                    validate(cell, task, path, refs, args, args.cpu)
                row = {"quirk": path.stem, "description": descriptions.get(path.stem, ""), **asdict(cell)}
                rows.append(row)
                mark = {"ok": "✓", "unsupported": "·"}.get(cell.status, "✗")
                print(f"{mark} {path.stem:<17} {cell.tool:<10} {task_id:<17} {cell.status:<11} {cell.detail[:90]}",
                      file=sys.stderr)
    with open(outdir / "messy.jsonl", "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    print(f"results: {outdir.relative_to(ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
