# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.

**Results: <https://csv-cli-bench.jeroenjanssens.com>** (preliminary).
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results so far

> **A run in progress.** 31 tools, 32 tasks, 3 rounds, on an Intel Core
> i9-14900K (Ubuntu 26.04.1, bare metal, rootless Podman). 100 to 1M rows
> are done for every tool and task. 10M and 100M rows are done for Polars
> CLI, DataFusion CLI, qsv sqlp, zsv, xan and DuckDB, and still running for
> the other tools; the table and figures stay at 1M until every tool has
> reached 10M. The
> [Conclusions](https://csv-cli-bench.jeroenjanssens.com/#/conclusions)
> page follows the results.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<!-- results:start -->
Median wall-clock time with default threads, at 1M rows (Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. From `results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z` (in the repository once the run is complete).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| Polars CLI | 8.73 ms | **14.5 ms** | **60.5 ms** | **138 ms** | **38.2 ms** | **37.2 ms** |
| qsv sqlp | 12.2 ms | 29.2 ms | 88.5 ms | 173 ms | 69.6 ms | 68.4 ms |
| DataFusion CLI | 6.92 ms | 35.1 ms | 70.8 ms | 391 ms | 46 ms | 57.7 ms |
| zsv | 0.577 ms | 59.6 ms | – | – | – | – |
| xan | 4.33 ms | 22.1 ms | 101 ms | 1.11 s | 143 ms | 363 ms |
| qsv | 13.2 ms | 62.8 ms | 88.6 ms | 645 ms | 68.8 ms | 127 ms |
| Unix pipeline (uutils) | 1.43 ms | 14.6 ms | – | 371 ms | – | 407 ms |
| mawk | **0.477 ms** | 18.6 ms | 184 ms | – | 202 ms | 150 ms |
| Unix pipeline (GNU) | 1.43 ms | 30.8 ms | – | 1.42 s | – | 376 ms |
| xsv | 2.47 ms | 83.4 ms | – | 1.41 s | – | 147 ms |
| frawk | 4.11 ms | 151 ms | 180 ms | – | 244 ms | 172 ms |
| clickhouse-local | 35.2 ms | 129 ms | 208 ms | 312 ms | 186 ms | 195 ms |
| DuckDB | 23.1 ms | 94.4 ms | 133 ms | 681 ms | 99.6 ms | 99.2 ms |
| GNU datamash | 1.03 ms | 113 ms | – | – | 362 ms | – |
| GoAWK | 1.09 ms | 212 ms | 320 ms | – | 377 ms | 274 ms |
| zsv sql | 0.64 ms | 68.9 ms | 122 ms | 901 ms | 270 ms | 31.8 s |
| One True AWK | 0.566 ms | 140 ms | 403 ms | – | 524 ms | 463 ms |
| Miller | 11.5 ms | 280 ms | 302 ms | 1.4 s | 415 ms | 290 ms |
| csvtk | 4.24 ms | 320 ms | 606 ms | 1.1 s | 529 ms | 410 ms |
| GNU Awk | 0.8 ms | 110 ms | 431 ms | 1.45 s | 499 ms | 277 ms |
| BusyBox awk | 0.512 ms | 91.7 ms | 536 ms | – | 674 ms | 476 ms |
| SQLite CLI | 0.886 ms | 814 ms | 896 ms | 2.12 s | 1.02 s | 914 ms |
| csvq | 3.36 ms | 1.48 s | 1.47 s | 2.28 s | 2.08 s | 39.3 s |
| Nushell | 6.91 ms | 706 ms | 1.61 s | 5.88 s | 2.19 s | 1.67 s |
| trdsql | 2.31 ms | 1.56 s | 1.68 s | 3.18 s | 1.8 s | 1.67 s |
| sq | 30.5 ms | 1.46 s | 1.59 s | 4 s | 1.66 s | skipped |
| q | 22.8 ms | 3.39 s | 3.77 s | 10.5 s | 3.73 s | 3.61 s |
| VisiData | 367 ms | 4.47 s | 10.6 s | 12 s | 5.58 s | 5.43 s |
| PowerShell | 83.4 ms | 2.24 s | 4.31 s | 14 s | 11.7 s | 4.34 s |
| sqlite-utils | 356 ms | 15.3 s | 15.6 s | 17.5 s | 15.6 s | 15.5 s |
| csvkit | 662 ms | 1.34 s | 114 s | 115 s | 115 s | 115 s |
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

Requirements: Docker or Podman, and [`just`](https://just.systems).
Everything else is in the image.

```sh
just quick          # pull the image, generate development data (≤100k rows), validate and time
just all            # everything, up to 100M rows
```

The image is published at `ghcr.io/jeroenjanssens/csv-cli-bench`, and
`docker/image.ref` pins the exact one (by digest) that the published results
used: `just pull` gets it. `just build` makes it from `docker/Dockerfile`
instead. Everything in it is pinned by version, date or checksum, but a
rebuild is not byte for byte the same image; every run records the ID of the
image it used.

Steps on their own:

```sh
just pull                                    # the published image (docker/image.ref)
just build                                   # or build it, every tool pinned (docker/tools.lock)
just data 100 1000                           # datasets, checked against datagen/expected.sha256
just bench --sizes 1000 --tools duckdb polars --tasks t01_count --rounds 1
just bench --sizes 1000 10000 --max-hours 2  # stop timing (cleanly, with a reason) after 2 hours
just bench --help                            # all options
just machine                                 # this machine's hardware, OS and settings (machine.json)
```

Results go to `results/<github user>/<machine>/<timestamp>/`. The user is
`BENCH_GITHUB`, or whoever the GitHub CLI (`gh`) is logged in as, or
"anonymous"; the machine is `BENCH_MACHINE`, or a name from its CPU and its
ID (for example `intel-core-i9-14900k-c6eaaf`). No hostname, user name or
serial number is recorded. To stay anonymous, set `BENCH_GITHUB=anonymous`.

| File | Content |
|---|---|
| `machine.json` | the machine: system and firmware, CPU (core types, frequencies, caches, flags), memory, OS and kernel, virtualization, container runtime, frequency governor, turbo and SMT, the disk holding the data, CPU mitigations, and `lscpu`'s output; `id` identifies the machine across runs |
| `env.json` | image, tool versions, data checksums, arguments, the machine's `id` |
| `cells.jsonl` | one line per cell (tool × task × size × thread mode): command, validation status |
| `hyperfine/…/*.json` | hyperfine's raw output, every run of every round |
| `measurements.parquet` | every timed run in one table |
| `summary.csv` | medians per cell and the ratio to the fastest tool |

## Results site and figures

```sh
just report         # figures in report/figures (light and dark), the table above, the site's data
just serve          # the results site at http://localhost:8000
```

The site (`site/`) is static HTML with Observable Plot and d3 (vendored,
pinned in `site/vendor/`). It publishes one run per machine, the runs
listed in `report/site-runs.txt` (the first is the default), and the reader
chooses the machine in the bar at the top, which stays in view while
scrolling. `site/data.json` is the index; `site/runs/` holds one file per run.
Runs from before `machine.json` existed get a partial description from
`env.json`. It has five views:

- **Overview:** a ranking with coverage, startup and messy-CSV scores,
  and every tool on every task.
- **Tasks:** one page per task, with its spec, medians with 95% confidence
  intervals, every individual run, scaling, and every tool's command.
- **Tools:** one page per tool, with its version, notes, per-task results
  and threads.
- **Correctness:** validation and the messy-CSV check.
- **About:** the full setup and the machine, and how to reproduce it.

The URL holds the scenario (size, threads, metric), so every view can be
linked.

The figures use plotnine. Both need [`uv`](https://docs.astral.sh/uv/) on
the host, and only read the committed results.

## How it works

1. **Data:** `datagen/generate.py` writes `data/rows_<n>.csv`. The output
   is deterministic, given a seed, a generator version and pinned packages.
2. **Validation:** each cell runs once. Its CSV output is compared with a
   reference computed in DuckDB and cross-checked with Polars
   (`bench/reference.py`). Above 1M rows the reference comes from DuckDB
   alone and large outputs are compared in DuckDB, on disk
   (`bench/compare_large.py`). Only cells that pass are timed.
3. **Timing:** hyperfine runs every valid cell, measuring wall time, CPU
   time and peak memory. Output goes through a pipe. The order is shuffled
   and repeated over several rounds. Single-threaded mode pins the process
   to one CPU with `taskset` and sets the tool's own thread setting.

## Adding a tool

Add it to `docker/tools.lock` (version, sha256, URL), write
`tools/<tool>.toml` (see [tools/README.md](tools/README.md)), add its ID,
label and kind to `report/style.py` and `report/site.py`, and run
`just quick`. A tool that is not a single binary (PowerShell) uses
`@dir:<binary>` in the lock file: the whole archive is kept, and the binary
linked.
