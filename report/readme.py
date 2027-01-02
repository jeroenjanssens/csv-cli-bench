"""The generated parts of README.md: everything that depends on the results.

Usage: uv run --group report python -m report.readme
Rewrites what is between <!-- NAME:start --> and <!-- NAME:end -->, from the
data of the site's default run. The sentences about the results come from
report/text.py, as on the site. tests/test_report.py fails when the README is
out of date; `just report` brings it up to date, together with the site's data
and the figures.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict

import polars as pl

from report.data import ROOT
from report.figures import NAMES, frame, largest_size, ranking_order
from report.site import default_run
from report.style import label
from report.text import fmt_rows, fmt_time, join, plural, sizes_of

README = ROOT / "README.md"
URL = "https://csv-cli-bench.jeroenjanssens.com"
TASKS = ("t00_one", "t01_count", "t05_filter_num", "t09_sort_num", "t13_groupby_low", "t16_join_small")
STATUS = {"unsupported": "–", "oom": "out of memory"}
ALT = {
    "ranking": "Ranking of the tools: times the fastest per task, with the geometric mean, and which tasks each tool solves",
    "relative": "Heat table: for every tool and task, how many times slower than the fastest tool",
    "startup": "Dot plot: startup time per tool",
    "messy": "Pass/fail matrix: which tools answer correctly on CSV files with quoted commas, embedded newlines and other quirks",
    "scaling": "Small multiples: time to count rows against the number of rows, one panel per tool",
    "threads": "Dot plot: default threads against one thread, per multi-threaded tool and task",
    "memory": "Small multiples: peak memory when sorting against the number of rows, one panel per tool",
}


def markdown(parts: list, data: dict) -> str:
    """A text of report/text.py, with its links to the site."""
    short = {t["id"]: t["short"] for t in data["tasks"]}
    out = ""
    for p in parts:
        if isinstance(p, str):
            out += p
        elif "tool" in p:
            out += f"[{label(p['tool'])}]({URL}/#/tool/{p['tool']})"
        elif "task" in p:
            out += f"[{short[p['task']]}]({URL}/#/task/{p['task']})"
        else:
            out += f"[{p['text']}]({URL}/#/{p['view']})"
    return out.strip()


def rounds(data: dict) -> str:
    """How often everything was timed: the usual number of rounds, and the sizes where tools had fewer."""
    per = defaultdict(dict)
    for c in data["cells"]:
        if c["status"] == "ok" and c.get("rounds"):
            per[c["size"]][c["tool"]] = max(c["rounds"], per[c["size"]].get(c["tool"], 0))
    usual = max((n for tools in per.values() for n in tools.values()), default=0)
    text = f"Every size was timed in {plural(usual, 'round')}"
    for size, tools in sorted(per.items()):
        fewer = [t for t, n in tools.items() if n < usual]
        if not fewer:
            continue
        full = sorted((t for t in tools if t not in fewer), key=lambda t: label(t).lower())
        n = " or ".join(str(x) for x in sorted({tools[t] for t in fewer}))
        names = "".join(join([[label(t)] for t in (full if len(full) < len(fewer) else sorted(fewer, key=lambda t: label(t).lower()))]))
        who = "" if not full else f" for all tools but {names}" if len(full) < len(fewer) else f" for {names}"
        text += f", except {fmt_rows(size)} rows: {n} round{'' if n == '1' else 's'} there{who}"
    return text + "."


def summary(data: dict) -> str:
    return (f"{markdown(data['text']['summary'], data)} Measured on an {data['machine']['label']}. {rounds(data)}\n\n"
            f"The [Conclusions]({URL}/#/conclusions) page follows the results, and [About]({URL}/#/about) has the full setup.")


def correctness(data: dict) -> str:
    text = data["text"]["correctness"]
    return f"**{text['title']}.** " + "\n\n".join(markdown(p, data) for p in text["paragraphs"])


def table(data: dict) -> str:
    cells = frame(data)
    size = largest_size(cells)
    short = {t["id"]: t["short"] for t in data["tasks"]}
    here = {(c["tool"], c["task"]): c for c in cells.filter(
        (pl.col("mode") == "multi") & ((pl.col("size") == size) | (pl.col("task") == "t00_one"))).iter_rows(named=True)}

    def cell(tool: str, task: str) -> str:
        c = here.get((tool, task))
        if c is None or c["status"] != "ok":
            return STATUS.get(c["status"], c["status"]) if c else "–"
        return f"**{fmt_time(c['median'])}**" if c["ratio"] == 1 else fmt_time(c["median"])

    rows = [f"| [{label(t)}]({URL}/#/tool/{t}) | " + " | ".join(cell(t, k) for k in TASKS) + " |" for t in ranking_order(cells, size)]
    run = data["meta"]["run"]
    return "\n".join([
        f"Median wall time with default threads, at {fmt_rows(size)} rows ({short['t00_one']} reads no data), in the order of the ranking. "
        f"The fastest is in bold. – = not supported, skipped = failed at a smaller size. From [`{run}`]({run}).", "",
        "| Tool | " + " | ".join(short[k] for k in TASKS) + " |", "|---|" + "---:|" * len(TASKS), *rows])


def picture(name: str) -> str:
    return (f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="report/figures/{name}-dark.png">\n'
            f'  <img alt="{ALT[name]}" src="report/figures/{name}-light.png">\n</picture>')


def blocks(data: dict) -> dict[str, str]:
    have = [n for n in NAMES if n not in ("scaling", "memory") or len(sizes_of(data)) > 1]
    have = [n for n in have if n != "messy" or data["messy"]]
    return {"summary": summary(data), "ranking": picture("ranking"), "correctness": correctness(data), "results": table(data),
            "figures": "\n\n".join(picture(n) for n in have if n != "ranking")}


def render(text: str, data: dict) -> str:
    """The README with its generated parts up to date."""
    for name, block in blocks(data).items():
        pattern = rf"<!-- {name}:start -->.*?<!-- {name}:end -->"
        new = f"<!-- {name}:start -->\n{block}\n<!-- {name}:end -->"
        text, n = re.subn(pattern, lambda _: new, text, flags=re.S)
        if n != 1:
            sys.exit(f"README.md needs exactly one <!-- {name}:start --> ... <!-- {name}:end -->, and has {n}")
    return text


def main() -> int:
    README.write_text(render(README.read_text(), default_run()))
    print("wrote README.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
