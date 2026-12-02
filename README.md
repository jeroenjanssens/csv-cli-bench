# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results so far

> **Development run.** Three tools, up to 100k rows, on a laptop (Apple M4
> Pro, colima VM with 4 CPUs). These numbers are for testing the harness, not
> for drawing conclusions.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/scaling-dark.png">
  <img alt="Line charts: wall-clock time against rows for each tool, one panel per task" src="report/figures/scaling-light.png">
</picture>

<!-- results:start -->
Median wall-clock time, default threads, fastest in bold. From [`results/jeroenjanssens-t4jw/20261202T100046Z`](results/jeroenjanssens-t4jw/20261202T100046Z).

| Task | DuckDB | Polars CLI | Miller |
|---|---:|---:|---:|
| Return the value 1 | 14.2 ms | **3.32 ms** | 9.01 ms |
| Count the rows (100K rows) | 57.1 ms | **9.88 ms** | 39.9 ms |
| Filter rows with a numeric condition (100K rows) | 79.7 ms | **20.9 ms** | 51.3 ms |
| Group by a low-cardinality column (100K rows) | 58.5 ms | **17.9 ms** | 54.9 ms |
<!-- results:end -->

<details><summary>More figures</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/startup-dark.png">
  <img alt="Bar chart: startup overhead per tool" src="report/figures/startup-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: times slower than the fastest tool per task" src="report/figures/relative-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/threads-dark.png">
  <img alt="Dot plot: default threads vs one thread per tool and task" src="report/figures/threads-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/memory-dark.png">
  <img alt="Line charts: peak memory against rows for each tool" src="report/figures/memory-light.png">
</picture>

</details>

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

## Figures and dashboard

```sh
just report         # figures in report/figures (light and dark), the table above, the dashboard data
just serve          # render the interactive dashboard and open it at http://localhost:8000/dashboard.html
```

The figures use plotnine and the dashboard uses Quarto with Observable JS.
Both need [`uv`](https://docs.astral.sh/uv/) and, for the dashboard,
[Quarto](https://quarto.org) on the host. They only read the committed
results, so they don't need the container.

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
