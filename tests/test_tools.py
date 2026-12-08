"""Every tool definition renders for every task, in both modes, to a command
that splits like a shell would split it."""

import shlex
from pathlib import Path

import pytest

from bench.run import MODES, build_cell, load_tasks, load_tools

TOOLS = load_tools(None)
TASKS = load_tasks(None)
DATA = Path("/bench/data/rows_1000.csv")


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_tool_renders(name):
    tool = TOOLS[name]
    assert tool.get("version"), "a version command is required"
    assert set(tool.get("tasks", {})) <= set(TASKS), "unknown task IDs"
    for mode in MODES:
        for task in TASKS:
            cell = build_cell(tool, task, 1000, mode, DATA)
            if cell.status == "unsupported":
                continue
            argv = shlex.split(cell.command)
            assert argv, f"{task}: empty command"
            assert "{{" not in cell.command


def test_single_mode_changes_something_for_multithreaded_tools():
    for name, tool in TOOLS.items():
        if tool.get("multithreaded"):
            single = tool.get("single", {})
            assert single.get("env") or single.get("vars"), f"{name}: no way to make it single-threaded"


def test_every_tool_says_how_it_is_used():
    """`interface` (and, for tools that mix, `sql`) label every cell on the site."""
    for name, tool in TOOLS.items():
        assert tool.get("interface"), f"{name}: no interface"
        if "sql" in tool:
            assert set(tool["sql"]) == {"command", "engine"}, f"{name}: sql needs command and engine"


def test_single_holds_only_env_and_vars():
    """A key written after [single] belongs to it: known_wrong there would be ignored."""
    for name, tool in TOOLS.items():
        assert set(tool.get("single", {})) <= {"env", "vars"}, f"{name}: {set(tool['single'])} in [single]"
