import gzip
import json

import polars as pl
import pytest

from report.site import SITE, median_ci


def test_median_ci_matches_the_standard_order_statistics():
    # Classic 95% intervals for the median: n=10 -> [x(2), x(9)], n=20 -> [x(6), x(15)], n=30 -> [x(10), x(21)]
    assert median_ci(list(range(1, 11))) == (2, 9, True)
    assert median_ci(list(range(1, 21))) == (6, 15, True)
    assert median_ci(list(range(1, 31))) == (10, 21, True)


def test_median_ci_needs_six_runs():
    assert median_ci([1, 2, 3, 4, 5]) == (1, 5, False)   # [x(1), x(5)] covers only 93.75%
    assert median_ci([1, 2, 3, 4, 5, 6]) == (1, 6, True)  # 96.9%


def test_median_ci_unsorted_input():
    assert median_ci([9, 1, 5, 3, 7, 2, 8, 4, 10, 6]) == (2, 9, True)


def test_published_csv_files_match_the_json():
    index = json.loads((SITE / "data.json").read_text())
    for r in index["runs"]:
        cells = {(c["tool"], c["task"], c["size"], {"multi": "default", "single": "one"}[c["mode"]]): c
                 for c in json.loads((SITE / r["file"]).read_text())["cells"]}
        keys = ["tool", "task", "rows", "threads"]
        results = pl.read_csv(gzip.decompress((SITE / r["results_csv"]).read_bytes()), infer_schema_length=None)
        assert set(results.select(keys).iter_rows()) == set(cells) and len(results) == len(cells)
        for row in results.iter_rows(named=True):
            c = cells[tuple(row[k] for k in keys)]
            assert (row["status"], row["command"]) == (c["status"], c["command"])
            assert (row["wall_median_s"] is None) == (c.get("median") is None)
            if c.get("median") is not None:
                assert row["wall_median_s"] == pytest.approx(c["median"], abs=1e-7)
        runs = pl.read_csv(gzip.decompress((SITE / r["runs_csv"]).read_bytes()), infer_schema_length=None)
        per_cell = {k: sorted(v["wall_s"]) for k, v in runs.partition_by(keys, as_dict=True).items()}
        timed = {k: sorted(c["runs"]) for k, c in cells.items() if c.get("runs")}
        assert per_cell.keys() == timed.keys()
        # Both are rounded to 7 decimals, but not by the same library.
        assert all(len(per_cell[k]) == len(v) and max(abs(a - b) for a, b in zip(per_cell[k], v)) < 2e-7 for k, v in timed.items())
