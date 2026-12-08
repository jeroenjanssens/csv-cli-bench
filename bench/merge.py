"""Replace some tools' cells in a results run with those from another run.

For a rerun of a few tools (a fixed build, a maintainer's better command)
without redoing everything. The hyperfine files are copied over, and the
run's env.json records what was replaced, from which run, and when.

Usage: python -m bench.merge results/<user>/<machine>/<main> results/<user>/<machine>/<other> --tools frawk
       [--tasks t09_sort_num t10_sort_multi]   (only these tasks of those tools; default: all)
       [--sizes 10000000 100000000]           (only these sizes; with --sizes, --tools is optional)
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from bench.collect import collect


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("main", type=Path)
    ap.add_argument("other", type=Path)
    ap.add_argument("--tools", nargs="+", help="replace these tools (default with --sizes: every tool)")
    ap.add_argument("--tasks", nargs="+", help="replace only these tasks of the tools (default: every task)")
    ap.add_argument("--sizes", type=int, nargs="+", help="replace only these sizes (default: every size)")
    args = ap.parse_args(argv)
    if not args.tools and not args.sizes:
        ap.error("give --tools, --sizes or both")
    tools = set(args.tools) if args.tools else None
    tasks = set(args.tasks) if args.tasks else None
    sizes = set(args.sizes) if args.sizes else None

    def replaced(c: dict) -> bool:
        return ((tools is None or c["tool"] in tools) and (tasks is None or c["task"] in tasks)
                and (sizes is None or c["size"] in sizes))

    def read(run: Path) -> list[dict]:
        return [json.loads(line) for line in (run / "cells.jsonl").read_text().splitlines()]

    kept = [c for c in read(args.main) if not replaced(c)]
    new = [c for c in read(args.other) if replaced(c)]
    if not new:
        sys.exit(f"no cells to merge from {args.other}")
    if tools is None:
        tools = {c["tool"] for c in new}
    for c in new:
        moved = []
        for rel in c["runs"]:
            dst = Path("merged") / args.other.name / rel
            (args.main / dst).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(args.other / rel, args.main / dst)
            moved.append(str(dst))
        c["runs"] = moved
    with open(args.main / "cells.jsonl", "w") as f:
        for c in kept + new:
            f.write(json.dumps(c) + "\n")

    env_path = args.main / "env.json"
    env = json.loads(env_path.read_text())
    other_env = json.loads((args.other / "env.json").read_text())
    env.setdefault("merged", []).append({
        "tools": sorted(tools),
        **({"tasks": sorted(tasks)} if tasks else {}),
        **({"sizes": sorted(sizes)} if sizes else {}),
        "args": other_env.get("args"),
        "from": args.other.name,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "image": other_env.get("image"),
        "versions": {t: other_env.get("tools", {}).get(t) for t in sorted(tools)},
    })
    for t in tools:
        env.setdefault("tools", {})[t] = other_env.get("tools", {}).get(t)
    env_path.write_text(json.dumps(env, indent=2) + "\n")
    collect(args.main)
    print(f"replaced {len(new)} cells for {len(tools)} tools{' (' + ', '.join(sorted(tasks)) + ')' if tasks else ''}"
          f"{' at ' + ', '.join(f'{z:,}' for z in sorted(sizes)) + ' rows' if sizes else ''}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
