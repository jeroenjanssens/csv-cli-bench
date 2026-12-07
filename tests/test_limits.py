"""Time limits: a timeout kills the whole process group, and the timing schedule, limit and estimate agree."""

import subprocess
import time
from types import SimpleNamespace

import pytest

from bench.run import Cell, estimate, hyperfine_args, project, run_group, schedule, timing_limit

ARGS = SimpleNamespace(timeout=600, slow=60, no_warmup=10, cell_budget=30, min_runs=5, max_runs=30, counters=False)


def alive(marker: str) -> bool:
    return marker in subprocess.run(["ps", "-ax", "-o", "command"], capture_output=True, text=True).stdout


def test_timeout_kills_every_process_of_a_pipeline():
    marker = "sleep 31.4159"
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_group(["sh", "-c", f"{marker} | {marker}"], 0.5, stdout=subprocess.DEVNULL)
    assert time.monotonic() - start < 10
    for _ in range(30):  # killed processes take a moment to be reaped
        if not alive(marker):
            break
        time.sleep(0.1)
    assert not alive(marker), "the pipeline's processes survived the timeout"


def test_run_group_returns_output():
    p = run_group(["sh", "-c", "echo hi; exit 3"], 5, stdout=subprocess.PIPE, text=True)
    assert (p.returncode, p.stdout) == (3, "hi\n")


@pytest.mark.parametrize("d, expected", [
    (0.01, (3, 10, 30)),   # fast: hyperfine decides, between 10 and 30 runs
    (2.0, (1, 15, 15)),    # 30 s budget / 2 s
    (20.0, (0, 5, 5)),     # no warmup over 10 s, at least 5 runs
    (100.0, (0, 1, 1)),    # over --slow: one run
])
def test_schedule(d, expected):
    assert schedule(d, ARGS) == expected


def test_hyperfine_args_follow_the_schedule():
    cell = Cell("t", "t01_count", 100, "multi", "x", validation_seconds=2.0)
    a = hyperfine_args(cell, ARGS)
    assert a[a.index("--warmup") + 1] == "1" and a[a.index("--runs") + 1] == "15"
    cell.validation_seconds = 0.01
    a = hyperfine_args(cell, ARGS)
    assert a[a.index("--min-runs") + 1] == "10" and a[a.index("--max-runs") + 1] == "30"


def test_timing_limit_leaves_room_but_catches_a_hang():
    for d in (0.001, 0.5, 2.0, 20.0, 100.0, 550.0):
        warmup, _, hi = schedule(d, ARGS)
        # Room for a normal cell (2x its estimate), except that no run gets more than --timeout.
        assert timing_limit(d, ARGS) >= min(2 * estimate(d, ARGS), (warmup + hi) * ARGS.timeout)
        assert timing_limit(d, ARGS) <= (warmup + hi) * ARGS.timeout + 30  # a run never gets more than --timeout


def test_project_separates_startup_from_the_cost_per_row():
    c = lambda n, d: Cell("t", "t01_count", n, "multi", "x", validation_seconds=d)  # noqa: E731
    assert project([c(1000, 0.2)], 10_000) == pytest.approx(2.0)  # one size: linear
    # 0.1 s startup + 0.1 ms per row
    assert project([c(1000, 0.2), c(10_000, 1.1)], 100_000) == pytest.approx(10.1)
    assert project([c(1000, 0.5), c(10_000, 0.4)], 100_000) == pytest.approx(0.4)  # noise: never shrinks below startup
