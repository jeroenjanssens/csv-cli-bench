# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results so far

> **Development run.** 12 tools, up to 100,000 rows, 2 rounds, on Beast
> (Intel Core i9-14900K, Ubuntu 26.04 in WSL2, rootless Podman). Larger
> sizes and the other tools come next. These numbers test the harness;
> don't draw conclusions from them yet.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<!-- results:start -->
Median wall-clock time with default threads, at 100K rows (Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. From [`results/beast/20261202T121737Z`](results/beast/20261202T121737Z).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| mawk | 0.389 ms | **1.58 ms** | **21.1 ms** | – | 21.9 ms | **17.7 ms** |
| Polars CLI | 8.75 ms | 12.6 ms | 22.4 ms | **41.4 ms** | **19.6 ms** | 20.7 ms |
| Unix pipeline | 1.1 ms | 2.57 ms | – | 42.6 ms | – | 52.2 ms |
| xsv | 1.72 ms | 9.33 ms | – | 119 ms | – | 22.1 ms |
| GoAWK | 0.98 ms | 22 ms | 33.1 ms | – | 38 ms | 29.9 ms |
| One True AWK | **0.386 ms** | 14.7 ms | 44 ms | – | 55.6 ms | 52.4 ms |
| GNU Awk | 0.648 ms | 11.8 ms | 48.2 ms | – | 53.6 ms | 32.1 ms |
| Miller | 10.9 ms | 45.5 ms | 45.1 ms | 175 ms | 55.2 ms | 54.7 ms |
| DuckDB | 25.4 ms | 62.5 ms | 79.8 ms | 168 ms | 68.1 ms | 69.1 ms |
| rush run | 559 ms | 860 ms | 1.12 s | 1.11 s | 916 ms | 1.12 s |
| rush sql | 836 ms | 924 ms | 1.16 s | 1.16 s | 959 ms | 1.08 s |
| csvkit | 748 ms | 363 ms | 13.1 s | 12.3 s | 12.9 s | 12.9 s |
<!-- results:end -->

<details><summary>More figures</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/startup-dark.png">
  <img alt="Bar chart: startup overhead per tool" src="report/figures/startup-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/messy-dark.png">
  <img alt="Pass/fail matrix: which tools answer correctly on CSV files with quoted commas, embedded newlines and other quirks" src="report/figures/messy-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/scaling-dark.png">
  <img alt="Small multiples: time to count rows against the number of rows, one panel per tool" src="report/figures/scaling-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/threads-dark.png">
  <img alt="Dot plot: default threads against one thread, per multi-threaded tool and task" src="report/figures/threads-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/memory-dark.png">
  <img alt="Small multiples: peak memory when sorting against the number of rows, one panel per tool" src="report/figures/memory-light.png">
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
