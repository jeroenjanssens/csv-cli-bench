# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.

**Results: <https://csv-cli-bench.jeroenjanssens.com>** (preliminary).
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results so far

> **Development run.** All 25 tools, 100 to 100,000 rows, 2 rounds, on an
> Intel Core i9-14900K (Ubuntu 26.04 in WSL2, rootless Podman). The 1M,
> 10M and 100M sizes come next. At these sizes startup decides most
> rankings, so don't draw conclusions about large files from them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<!-- results:start -->
Median wall-clock time with default threads, at 100K rows (Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. From [`results/jeroenjanssens/intel-core-i9-14900k-c6eaaf/20261203T080327Z`](results/jeroenjanssens/intel-core-i9-14900k-c6eaaf/20261203T080327Z).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| xan | 2.85 ms | 4.28 ms | 14.6 ms | 91.6 ms | **18.2 ms** | 35.7 ms |
| zsv | 0.367 ms | 6.32 ms | **13.5 ms** | – | 28.1 ms | – |
| mawk | 0.354 ms | **1.64 ms** | 21.2 ms | – | 21.9 ms | **18 ms** |
| Polars CLI | 8.5 ms | 12.2 ms | 22.5 ms | **39.7 ms** | 19.7 ms | 20.4 ms |
| Unix pipeline (uutils) | 1.05 ms | 2.53 ms | – | 42.4 ms | – | 51.7 ms |
| xsv | 1.71 ms | 9.42 ms | – | 116 ms | – | 22 ms |
| frawk | 3.42 ms | 19.3 ms | 22.8 ms | – | 30.3 ms | 24.4 ms |
| DataFusion CLI | 7.45 ms | 21 ms | 28.4 ms | 78.1 ms | 25.8 ms | 30.3 ms |
| GoAWK | 0.911 ms | 22.2 ms | 33 ms | – | 38.7 ms | 29.7 ms |
| qsv | 15.8 ms | 21.9 ms | 39.4 ms | 69.5 ms | 37.6 ms | 27.6 ms |
| GNU datamash | 0.813 ms | 11.5 ms | – | – | 62.5 ms | – |
| One True AWK | **0.353 ms** | 14.6 ms | 44.3 ms | – | 56.2 ms | 51.8 ms |
| GNU Awk | 0.635 ms | 11.7 ms | 48.1 ms | – | 54.4 ms | 31.9 ms |
| csvtk | 3.7 ms | 39.3 ms | 81 ms | 90.1 ms | 62 ms | 55.6 ms |
| Miller | 10.8 ms | 44.5 ms | 45.5 ms | 175 ms | 54.9 ms | 55.5 ms |
| DuckDB | 24 ms | 62.5 ms | 77.6 ms | 170 ms | 67.6 ms | 68.2 ms |
| clickhouse-local | 38.2 ms | 127 ms | 163 ms | 191 ms | 146 ms | 158 ms |
| SQLite CLI | 0.624 ms | 86.5 ms | 115 ms | 476 ms | 110 ms | 138 ms |
| trdsql | 1.93 ms | 160 ms | 178 ms | 355 ms | 181 ms | 175 ms |
| csvq | 2.76 ms | 167 ms | 172 ms | 248 ms | 226 ms | 4.36 s |
| Nushell | 6.05 ms | 80.7 ms | 244 ms | 947 ms | 241 ms | 238 ms |
| q | 21.8 ms | 401 ms | 440 ms | 1.19 s | 436 ms | 446 ms |
| rush run dplyr | 519 ms | 851 ms | 1.09 s | 1.08 s | 890 ms | 1.05 s |
| rush sql | 802 ms | 916 ms | 1.11 s | 1.13 s | 907 ms | 1.06 s |
| csvkit | 748 ms | 365 ms | 13.1 s | 12.3 s | 13 s | 12.9 s |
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
   (`bench/reference.py`). Only cells that pass are timed.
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
