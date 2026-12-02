# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.
See [PLAN.md](PLAN.md) for the design and the methodology.

## Quick start

Requirements: Docker (or Podman with the docker CLI) and
[`just`](https://just.systems). Everything else is in the image.

```sh
just quick          # build, generate development data (≤100k rows), validate and time
just all            # everything, up to 100M rows
```

Steps on their own:

```sh
just build                                   # the image, every tool pinned (docker/tools.lock)
just data 100 1000                           # datasets, checked against datagen/expected.sha256
just bench --sizes 1000 --tools duckdb polars --tasks t01_count --rounds 1
just bench --help                            # all options
```

Results go to `results/<host>/<timestamp>/`:

| File | Content |
|---|---|
| `env.json` | machine, image, tool versions, data checksums, arguments |
| `cells.jsonl` | one line per cell (tool × task × size × thread mode): command, validation status |
| `hyperfine/…/*.json` | hyperfine's raw output, every run of every round |
| `measurements.parquet` | every timed run in one table |
| `summary.csv` | medians per cell and the ratio to the fastest tool |

## How it works

1. **Data:** `datagen/generate.py` writes `data/rows_<n>.csv`. The output
   is deterministic, given a seed, a generator version and pinned packages.
2. **Validation:** each cell runs once. Its CSV output is compared with a
   reference computed in DuckDB and cross-checked with Polars
   (`bench/reference.py`). Only cells that pass are timed.
3. **Timing:** hyperfine runs every valid cell, measuring wall time, CPU
   time and peak memory. Output goes through a pipe. The order is shuffled
   and repeated over several rounds. Single-threaded mode pins the process
   to one CPU with `taskset` and sets the tool's own thread setting.

## Adding a tool

Add it to `docker/tools.lock` (version, sha256, URL), write
`tools/<tool>.toml` (see [tools/README.md](tools/README.md)), and run
`just quick`.
