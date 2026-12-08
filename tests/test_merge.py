"""bench.merge replaces the cells of some tools (and optionally some tasks) with those of a rerun."""

import json

from bench import merge


def write_run(d, cells):
    d.mkdir(parents=True)
    (d / "env.json").write_text(json.dumps({"tools": {"gawk": "GNU Awk 5.3.2"}}))
    (d / "cells.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cells))


def cell(tool, task, status, detail=""):
    return {"tool": tool, "task": task, "size": 100, "mode": "multi", "status": status, "detail": detail,
            "command": "x", "runs": [], "in_file_order": None}


def test_merge_only_the_given_tasks(tmp_path):
    main, other = tmp_path / "main", tmp_path / "other"
    write_run(main, [cell("gawk", "t01_count", "ok"), cell("gawk", "t09_sort_num", "unsupported"),
                     cell("mawk", "t09_sort_num", "unsupported")])
    write_run(other, [cell("gawk", "t09_sort_num", "ok", "rerun"), cell("gawk", "t01_count", "ok", "rerun")])
    merge.main([str(main), str(other), "--tools", "gawk", "--tasks", "t09_sort_num"])
    got = {(c["tool"], c["task"]): c for c in map(json.loads, (main / "cells.jsonl").read_text().splitlines())}
    assert got[("gawk", "t09_sort_num")]["detail"] == "rerun"   # replaced
    assert got[("gawk", "t01_count")]["detail"] == ""           # kept: not one of the tasks
    assert got[("mawk", "t09_sort_num")]["status"] == "unsupported"  # kept: not one of the tools
    env = json.loads((main / "env.json").read_text())
    assert env["merged"][0]["tools"] == ["gawk"] and env["merged"][0]["tasks"] == ["t09_sort_num"]


def test_merge_by_size_adds_the_larger_sizes(tmp_path):
    main, big = tmp_path / "main", tmp_path / "big"
    c = lambda tool, size, detail="": {**cell(tool, "t01_count", "ok", detail), "size": size}  # noqa: E731
    write_run(main, [c("gawk", 1_000_000), c("mawk", 1_000_000)])
    write_run(big, [c("gawk", 10_000_000, "big"), c("mawk", 10_000_000, "big"), c("gawk", 1_000_000, "not this")])
    merge.main([str(main), str(big), "--sizes", "10000000"])
    got = {(x["tool"], x["size"]): x["detail"] for x in map(json.loads, (main / "cells.jsonl").read_text().splitlines())}
    assert got == {("gawk", 1_000_000): "", ("mawk", 1_000_000): "", ("gawk", 10_000_000): "big", ("mawk", 10_000_000): "big"}
    assert json.loads((main / "env.json").read_text())["merged"][0]["sizes"] == [10_000_000]


def test_merge_needs_tools_or_sizes(tmp_path):
    import pytest
    main, other = tmp_path / "main", tmp_path / "other"
    write_run(main, []); write_run(other, [])
    with pytest.raises(SystemExit):
        merge.main([str(main), str(other)])
