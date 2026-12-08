"""The generator is deterministic and its references agree across engines."""

import tomllib
from pathlib import Path

import pytest

from bench.reference import POLARS, reference
from datagen.generate import data_path, generate, generate_lookups, generate_variants, sha256

ROOT = Path(__file__).resolve().parent.parent
TASKS = {k: v for k, v in tomllib.load(open(ROOT / "tasks" / "tasks.toml", "rb")).items() if "reference_sql" in v}


@pytest.fixture(scope="module")
def data(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("data")
    path = data_path(out, 1000)
    generate(1000, path)
    generate_lookups(1000, out)
    generate_variants(1000, out)
    return path


def test_matches_committed_checksum(data):
    expected = dict(reversed(line.split()) for line in (ROOT / "datagen" / "expected.sha256").read_text().splitlines())
    assert sha256(data) == expected[data.name]


def test_every_reference_task_has_a_polars_cross_check():
    assert set(TASKS) == set(POLARS)


@pytest.mark.parametrize("task", sorted(TASKS))
def test_references_agree(task, data):
    ref = reference(task, TASKS[task], data)  # raises if DuckDB and Polars disagree
    assert ref.header


def test_variants(data):
    """The gzip copy decompresses to the same bytes; the duplicates file has every 10th row twice."""
    gz, dups = data.with_name(data.name + ".gz"), data.with_name(data.name.replace("rows_", "dups_"))
    assert sha256(gz, gunzip=True) == sha256(data)
    rows, extra = data.read_text().splitlines(), dups.read_text().splitlines()
    assert extra[: len(rows)] == rows and extra[len(rows):] == rows[1::10]
