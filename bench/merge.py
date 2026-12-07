"""Replace some tools' cells in a results run with those from another run.

For a rerun of a few tools (a fixed build, a maintainer's better command)
without redoing everything. The hyperfine files are copied over, and the
run's env.json records what was replaced, from which run, and when.

Usage: python -m bench.merge results/<user>/<machine>/<main> results/<user>/<machine>/<other> --tools frawk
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
    ap.add_argument("--tools", nargs="+", required=True)
    args = ap.parse_args(argv)
    tools = set(args.tools)

    def read(run: Path) -> list[dict]:
        return [json.loads(line) for line in (run / "cells.jsonl").read_text().splitlines()]

    kept = [c for c in read(args.main) if c["tool"] not in tools]
    new = [c for c in read(args.other) if c["tool"] in tools]
    if not new:
        sys.exit(f"no cells for {', '.join(sorted(tools))} in {args.other}")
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
        "from": args.other.name,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "image": other_env.get("image"),
        "versions": {t: other_env.get("tools", {}).get(t) for t in sorted(tools)},
    })
    for t in tools:
        env.setdefault("tools", {})[t] = other_env.get("tools", {}).get(t)
    env_path.write_text(json.dumps(env, indent=2) + "\n")
    collect(args.main)
    print(f"replaced {len(new)} cells for {', '.join(sorted(tools))}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
