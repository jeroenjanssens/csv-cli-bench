# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.

**Results: <https://csv-cli-bench.jeroenjanssens.com>** (preliminary).
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results so far

> **A run in progress.** 31 tools, 32 tasks, 3 rounds, on an Intel Core
> i9-14900K (Ubuntu 26.04.1, bare metal, rootless Podman). 100 to 10M rows
> are done for every tool and task. 100M rows are done for
> Polars CLI, DataFusion CLI, qsv sqlp, zsv, xan and DuckDB (3 rounds), and
> running for the other tools (1 round: 3 would take about 270 hours). The
> table and figures stay at 10M until every tool has reached 100M. The
> [Conclusions](https://csv-cli-bench.jeroenjanssens.com/#/conclusions)
> page follows the results.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<!-- results:start -->
Median wall-clock time with default threads, at 10M rows (Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. From `results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z` (in the repository once the run is complete).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| Polars CLI | 8.73 ms | **46.9 ms** | **291 ms** | **987 ms** | 179 ms | **172 ms** |
| qsv sqlp | 12.2 ms | 101 ms | 395 ms | 1.18 s | 246 ms | 245 ms |
| DataFusion CLI | 6.92 ms | 97 ms | 332 ms | 3.48 s | **123 ms** | 201 ms |
| clickhouse-local | 35.2 ms | 327 ms | 570 ms | 1.2 s | 470 ms | 481 ms |
| zsv | 0.577 ms | 584 ms | – | – | – | – |
| qsv | 13.2 ms | 363 ms | 399 ms | 6.98 s | 248 ms | 1.04 s |
| DuckDB | 23.1 ms | 183 ms | 592 ms | 5.91 s | 203 ms | 196 ms |
| xan | 4.33 ms | 165 ms | 982 ms | 12.2 s | 1.36 s | 4.41 s |
| Unix pipeline (uutils) | 1.43 ms | 98.9 ms | – | 4.27 s | – | 4.02 s |
| mawk | **0.477 ms** | 182 ms | 1.85 s | – | 2.02 s | 1.5 s |
| Unix pipeline (GNU) | 1.43 ms | 262 ms | – | 17.8 s | – | 4.64 s |
| xsv | 2.47 ms | 820 ms | – | 18.8 s | – | 1.32 s |
| frawk | 4.11 ms | 1.48 s | 1.78 s | – | 2.42 s | 1.66 s |
| GNU datamash | 1.03 ms | 1.07 s | – | – | 3.42 s | – |
| GoAWK | 1.09 ms | 2.02 s | 3.13 s | – | 3.67 s | 2.6 s |
| zsv sql | 0.64 ms | 693 ms | 1.23 s | 9.78 s | 2.97 s | 319 s |
| One True AWK | 0.566 ms | 1.43 s | 4.07 s | – | 5.26 s | 4.62 s |
| Miller | 11.5 ms | 2.36 s | 2.4 s | 15.7 s | 3.57 s | 2.29 s |
| csvtk | 4.24 ms | 3.08 s | 5.99 s | 12.7 s | 5.22 s | 3.81 s |
| GNU Awk | 0.8 ms | 1.13 s | 4.35 s | 16.6 s | 5 s | 2.79 s |
| BusyBox awk | 0.512 ms | 923 ms | 5.31 s | – | 6.76 s | 4.71 s |
| csvkit | 662 ms | 14.3 s | skipped | skipped | skipped | skipped |
| SQLite CLI | 0.886 ms | 8.13 s | 8.98 s | 22.1 s | 10.6 s | 9.22 s |
| Nushell | 6.91 ms | 6.95 s | 16 s | 77.5 s | 22 s | 17.6 s |
| csvq | 3.36 ms | 14.2 s | 14.2 s | 26 s | 19.4 s | 395 s |
| trdsql | 2.31 ms | 15.7 s | 16.7 s | 32.3 s | 18 s | 16.5 s |
| sq | 30.5 ms | 14.1 s | 15.5 s | 40.5 s | 16.4 s | skipped |
| q | 22.8 ms | 34 s | 37.7 s | 105 s | 37.5 s | 35.9 s |
| PowerShell | 83.4 ms | 15.4 s | 29.9 s | 128 s | 119 s | 26.1 s |
| VisiData | 367 ms | 44.2 s | 107 s | 121 s | 54.4 s | 57.4 s |
| sqlite-utils | 356 ms | 152 s | 152 s | 173 s | 153 s | 153 s |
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
