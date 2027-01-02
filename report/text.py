"""Text about the results, computed from the site's data.

report/site.py puts it in the data of each run, where site/app.js shows it.
report/readme.py writes the same summary into README.md, so its numbers can't
differ from the site's.

A text is a list of parts: strings, and links as {"tool": id}, {"task": id} or
{"view": name, "text": words}.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date

BAD = ("wrong", "error", "timeout", "oom")
WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
QUIRKS = {
    "quoted_comma": "a comma inside quotes", "embedded_newline": "a line break inside quotes", "escaped_quote": "an escaped quote",
    "all_quoted": "numbers in quotes", "crlf": "Windows line endings", "bom": "a byte order mark", "utf8": "non-ASCII text",
    "no_final_newline": "no line break at the end",
}


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def word(n: int) -> str:
    return WORDS[n] if n < len(WORDS) else str(n)


def fmt_rows(n: float) -> str:
    for div, suffix in ((1e6, "M"), (1e3, "K")):
        if n >= div:
            return f"{n / div:g}{suffix}"
    return f"{n:g}"


def fmt_units(v: float, units: list[tuple[str, float]]) -> str:
    """Three significant digits, in the largest unit that keeps the number under 1000 (fmtUnits in site/app.js)."""
    for unit, factor in units:
        t = f"{v / factor:#.3g}".rstrip(".")
        if "e" not in t and float(t) < 1000:
            return f"{t} {unit}"
    return f"{v / units[-1][1]:.0f} {units[-1][0]}"


def fmt_time(s: float) -> str:
    return fmt_units(s, [("min", 60)]) if s >= 60 else fmt_units(s, [("µs", 1e-6), ("ms", 1e-3), ("s", 1)])


def fmt_bytes(b: float) -> str:
    return fmt_units(b, [("KiB", 2**10), ("MiB", 2**20), ("GiB", 2**30), ("TiB", 2**40)])


def fmt_ratio(r: float) -> str:
    if r < 10:
        return f"{r:.1f}"
    if r < 1000:
        return f"{r:.0f}"
    digits = 1 - math.floor(math.log10(r))
    return f"{round(r, digits) / 1000:g}K"


def join(items: list[list]) -> list:
    """a, b and c; every item is a list of parts."""
    out = []
    for i, item in enumerate(items):
        out += ([" and " if i == len(items) - 1 else ", "] if i else []) + item
    return out


def sizes_of(data: dict) -> list[int]:
    return sorted({c["size"] for c in data["cells"] if c["task"] != "t00_one"})


def tasks_of(data: dict) -> set[str]:
    """The tasks that read data. Return 1 doesn't: it measures the startup time, which the site counts apart."""
    return {c["task"] for c in data["cells"]} - {"t00_one"}


def summary(data: dict) -> list:
    sizes = sizes_of(data)
    return [f"{len(data['tools'])} tools, {len(tasks_of(data))} tasks, from {fmt_rows(sizes[0])} to {fmt_rows(sizes[-1])} rows, "
            "plus every tool's startup time. "
            "Every answer is validated before it is timed."]


def correctness(data: dict) -> dict:
    """How often a command gives a wrong answer, and what happens in the other failures."""
    cells = [c for c in data["cells"] if c["task"] in tasks_of(data)]
    pairs = {(c["tool"], c["task"]) for c in cells if c["status"] != "unsupported"}
    first = {}  # per tool and task: the failure at the smallest size
    for c in sorted(cells, key=lambda c: c["size"]):
        if c["status"] in BAD:
            first.setdefault((c["tool"], c["task"]), c)
    by = defaultdict(list)
    for (tool, task), c in first.items():
        by[c["status"]].append((tool, task))
    wrong, errors, limits = by["wrong"], by["error"], by["oom"] + by["timeout"]

    def named(cells: list[tuple[str, str]]) -> list:
        tasks = defaultdict(list)
        for tool, task in cells:
            tasks[tool].append([{"task": task}])
        return join([[{"tool": tool}, " (", *join(ts), ")"] for tool, ts in tasks.items()])

    p = [f"Of {len(pairs)} combinations of a tool and a task, {len(pairs) - len(first)} give the right answer at every size. "]
    if limits:
        large = sum(first[x]["size"] >= 1_000_000 for x in limits) / len(limits)
        which = " or ".join(f"{what} ({len(by[s])})" for s, what in (("oom", "memory"), ("timeout", "time")) if by[s])
        p.append(f"{'Most of the others' if len(limits) > len(first) / 2 else 'Others'} run out of {which}"
                 + (", all of them at 1M rows or more" if large == 1 else ", nearly all of them at 1M rows or more" if large >= 0.9 else "") + ". ")
    if wrong:
        p += [f"Only {word(len(wrong))} {'gives' if len(wrong) == 1 else 'give'} a wrong answer: ", *named(wrong), ". "]
    else:
        p.append("None gives a wrong answer. ")
    if errors:
        p += [f"In {word(len(errors))} more, the command itself fails: ", *named(errors), "."]

    tools, fails, quirks = set(), set(), Counter()
    for tool, quirk in {(m["tool"], m["quirk"]) for m in data["messy"] if m["status"] in BAD}:
        fails.add(tool)
        quirks[quirk] += 1
    tools = {m["tool"] for m in data["messy"]}
    paragraphs = [p]
    if fails:
        quirk, n = min(quirks.items(), key=lambda kv: (-kv[1], kv[0]))
        paragraphs.append([f"Messy files are harder: {len(fails)} of {len(tools)} tools trip over at least one quirk, most often "
                           f"{QUIRKS.get(quirk, quirk.replace('_', ' '))} ({plural(n, 'tool')}). ",
                           {"view": "correctness", "text": "The Correctness page"}, " shows which."])
    elif tools:
        paragraphs.append([f"All {len(tools)} tools also handle the messy files correctly."])
    return {"title": "Wrong answers are rare" if len(wrong) <= len(pairs) / 50 else "Correctness", "paragraphs": paragraphs}


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def fmt_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def measured(meta: dict) -> tuple[date, date]:
    """The days (UTC) on which the first and the last part of the published measurements started."""
    first = date.fromisoformat(meta["started"][:10])
    days = [first] + [date.fromisoformat(m["from"][:8]) for m in meta["merged"]]
    return min(days), max(days)


def texts(data: dict) -> dict:
    first, last = measured(data["meta"])
    return {"summary": summary(data), "correctness": correctness(data), "date": fmt_date(last),
            "period": fmt_date(last) if first == last else f"{fmt_date(first)} to {fmt_date(last)}"}
