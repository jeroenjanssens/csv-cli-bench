# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.

**Results: <https://csv-cli-bench.jeroenjanssens.com>**.
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results

> 35 tools, 32 tasks, 100 to 100M rows, on an Intel Core i9-14900K
> (Ubuntu 26.04.1, bare metal, rootless Podman). 3 rounds per size, except
> at 100M rows for all but Polars CLI, DataFusion CLI, qsv sqlp, zsv, xan
> and DuckDB: 1 round there, as 3 would have taken about 270 hours. The
> [Conclusions](https://csv-cli-bench.jeroenjanssens.com/#/conclusions)
> page follows the results.

**Not a neutral party:** Jeroen Janssens, the author of this benchmark, also
works on one of the tools in it. The Quixote here is
[the author's fork](https://github.com/jeroenjanssens/quixote/tree/feature/csv-cli)
of [Quixote](https://github.com/kenn-io/quixote), a query engine. The engine,
with its joins, groupings and sorts, is from the original project. The fork
[adds](https://github.com/jeroenjanssens/quixote/pull/1) a CSV reader (also for
gzip and pipes), a CSV writer, the `quixote` command-line program and `SELECT *
RENAME`. None of that is in a release of Quixote yet. Every tool gets the same
checks, limits and timing, and every command is listed, so you can check them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<!-- results:start -->
Median wall-clock time with default threads, at 100M rows (Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. From [`results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z`](results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| Quixote | 1.05 ms | 506 ms | **1.12 s** | 9.16 s | **775 ms** | **831 ms** |
| DuckDB | 23.7 ms | 902 ms | 1.61 s | **7.82 s** | 1.05 s | 974 ms |
| Polars CLI | 8.73 ms | **373 ms** | 2.24 s | 9.3 s | 1.25 s | 1.16 s |
| qsv sqlp | 12.2 ms | 798 ms | 3.26 s | 11.5 s | 1.58 s | 1.49 s |
| clickhouse-local | 35.2 ms | 1.7 s | 3.44 s | 8.44 s | 2.39 s | 2.4 s |
| DataFusion CLI | 5.87 ms | 639 ms | 2.69 s | 35.7 s | 843 ms | 1.91 s |
| zsv | 0.577 ms | 5.86 s | – | – | – | – |
| qsv | 13.2 ms | 2.38 s | 3.16 s | 80.8 s | 1.54 s | 10.1 s |
| xan | 4.33 ms | 1.61 s | 9.79 s | 160 s | 13.4 s | 55.1 s |
| Unix pipeline (uutils) | 1.43 ms | 847 ms | – | 52.4 s | – | 44.8 s |
| mawk | **0.477 ms** | 1.64 s | 18.4 s | – | 20.3 s | 14.8 s |
| Unix pipeline (GNU) | 1.43 ms | 2.47 s | – | 216 s | – | 57.5 s |
| rush sql | 737 ms | 1.98 s | 30.3 s | 124 s | 2.19 s | 13.9 s |
| xsv | 2.47 ms | 8.07 s | – | 257 s | – | 13.1 s |
| frawk | 4.11 ms | 14.8 s | 17.8 s | – | 24 s | 16.5 s |
| GNU datamash | 1.03 ms | 10.7 s | – | – | 36.6 s | – |
| zsv sql | 0.64 ms | 6.84 s | 12.9 s | 104 s | 32.5 s | skipped |
| GoAWK | 1.09 ms | 20.1 s | 30.8 s | – | 36.2 s | 25.2 s |
| Miller | 11.5 ms | 20.3 s | 21.6 s | oom | 35.2 s | 23 s |
| One True AWK | 0.566 ms | 14.5 s | 40.8 s | – | 52.3 s | 46.8 s |
| csvtk | 4.24 ms | 30.4 s | 60 s | 153 s | 50.1 s | 36.8 s |
| BusyBox awk | 0.512 ms | 9.09 s | 53.6 s | – | 67.5 s | 46.6 s |
| GNU Awk | 0.8 ms | 11.2 s | 43.6 s | oom | 50.3 s | 27.6 s |
| csvkit | 662 ms | oom | skipped | skipped | skipped | skipped |
| rush run data.table | 528 ms | 70.2 s | 73.2 s | 133 s | 71 s | 75.7 s |
| rush run dplyr | 503 ms | 81.9 s | 90.4 s | 156 s | 86.5 s | 103 s |
| Nushell | 6.91 ms | 69 s | 159 s | skipped | oom | oom |
| SQLite CLI | 0.886 ms | 81.2 s | 89.5 s | 229 s | 109 s | 92.2 s |
| trdsql | 2.31 ms | 156 s | 167 s | 330 s | 184 s | 169 s |
| sq | 30.5 ms | 140 s | 156 s | 415 s | 165 s | skipped |
| PowerShell | 83.4 ms | 147 s | 285 s | skipped | skipped | 240 s |
| q | 22.8 ms | 342 s | 382 s | skipped | 381 s | 360 s |
| csvq | 3.36 ms | oom | oom | oom | oom | skipped |
| VisiData | 367 ms | oom | skipped | skipped | oom | oom |
| sqlite-utils | 356 ms | skipped | skipped | skipped | skipped | skipped |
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
`docker/image.ref` pins the exact one (by digest) that the latest published
results used (env.json has the image of every earlier part): `just pull` gets it. `just build` makes it from `docker/Dockerfile`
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
scrolling. `site/data.json` is the index; `site/runs/` holds three files per run: the JSON that
the site reads, `-results.csv.gz` (one row per cell) and `-runs.csv.gz` (one row per
timed run); the About page explains the columns.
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
