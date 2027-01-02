"""What is published must match the results: the site's data, its index page, the README and the figures.

When one of these fails, run `just report` and commit what it changes.
"""

import json
import math

import pytest

from report import figures, readme
from report.data import ROOT
from report.site import SITE, build, default_run, index_html
from report.text import correctness, fmt_date, measured

FIX = "is out of date: run `just report` and commit the result"


@pytest.fixture(scope="module")
def data():
    return default_run()


def same(a, b) -> bool:
    """Equal, but for the last digits of a number, which can differ between processors."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9)
    return a == b


def test_site_data_is_current():
    for r in json.loads((SITE / "data.json").read_text())["runs"]:
        built = json.loads(json.dumps(build(ROOT / r["run"]), default=str))
        built.pop("tasks")
        published = json.loads((SITE / r["file"]).read_text())
        assert [k for k in built if not same(built[k], published.get(k))] == [], f"site/{r['file']} {FIX}"


def test_index_page_is_current():
    assert (SITE / "index.html").read_text() == index_html(), f"site/index.html {FIX}"


def test_readme_is_current(data):
    text = readme.README.read_text()
    assert readme.render(text, data) == text, f"README.md {FIX}"


def test_figures_are_current(data):
    assert figures.INPUTS.read_text() == figures.inputs(data), f"report/figures {FIX}"
    for name in figures.NAMES:
        for mode in figures.MODES:
            assert (figures.FIG / f"{name}-{mode}.png").exists()


def cell(tool, task, size, status):
    return {"tool": tool, "task": task, "size": size, "status": status, "mode": "multi"}


def text_of(data) -> str:
    return " ".join("".join(p if isinstance(p, str) else p.get("text") or p.get("tool") or p["task"] for p in parts)
                    for parts in correctness(data)["paragraphs"])


def test_correctness_text_counts_every_pair_once():
    cells = [cell("a", "t", 100, "ok"), cell("a", "t", 10**6, "oom"), cell("a", "t", 10**7, "skipped"),
             cell("b", "t", 100, "wrong"), cell("b", "t", 1000, "wrong"), cell("c", "t", 100, "ok"), cell("c", "u", 100, "unsupported")]
    messy = [{"tool": t, "quirk": "bom", "status": s} for t, s in (("a", "ok"), ("b", "wrong"))]
    text = text_of({"cells": cells, "messy": messy})
    cells.append(cell("a", "t00_one", 100, "ok"))  # startup is not counted as a task
    text = text_of({"cells": cells, "messy": messy})
    assert text.startswith("Of 3 combinations of a tool and a task, 1 give the right answer at every size.")
    assert "memory (1), all of them at 1M rows or more." in text and "time" not in text
    assert "Only one gives a wrong answer: b (t)." in text and "the command itself" not in text
    assert "1 of 2 tools" in text and "a byte order mark (1 tool)" in text


def test_correctness_text_without_failures():
    text = text_of({"cells": [cell("a", "t", 100, "ok")], "messy": [{"tool": "a", "quirk": "bom", "status": "ok"}]})
    assert "None gives a wrong answer." in text and "run out of" not in text and "All 1 tools" in text


def test_date_is_that_of_the_newest_part():
    meta = {"started": "2026-12-07T21:43:25+00:00", "merged": [{"from": "20270102T025907Z"}, {"from": "20261209T032728Z"}]}
    assert [fmt_date(d) for d in measured(meta)] == ["7 December 2026", "2 January 2027"]


def test_no_placeholders_in_the_task_texts(data):
    for t in data["tasks"]:
        assert "{{" not in t["title"] + t["short"] + t["description"] + t["reference_sql"], t["id"]
