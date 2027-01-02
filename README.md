# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files.

**Results: <https://csv-cli-bench.jeroenjanssens.com>**.
See [PLAN.md](PLAN.md) for the design and the methodology.

## Results

<!-- summary:start -->
34 tools, 32 tasks, from 100 to 100M rows. Every answer is validated before it is timed. Measured on an Intel Core i9-14900K, Ubuntu 26.04.1 LTS. Every size was timed in 3 rounds, except 100M rows: 1 round there for all tools but DataFusion CLI, DuckDB, Polars CLI, qsv sqlp, xan and zsv.

The [Conclusions](https://csv-cli-bench.jeroenjanssens.com/#/conclusions) page follows the results, and [About](https://csv-cli-bench.jeroenjanssens.com/#/about) has the full setup.
<!-- summary:end -->

<!-- ranking:start -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/ranking-dark.png">
  <img alt="Ranking of the tools: times the fastest per task, with the geometric mean, and which tasks each tool solves" src="report/figures/ranking-light.png">
</picture>
<!-- ranking:end -->

<!-- correctness:start -->
**Wrong answers are rare.** Of 966 combinations of a tool and a task, 885 give the right answer at every size. Most of the others run out of memory (55) or time (20), nearly all of them at 1M rows or more. Only four give a wrong answer: [frawk](https://csv-cli-bench.jeroenjanssens.com/#/tool/frawk) ([Fill missing](https://csv-cli-bench.jeroenjanssens.com/#/task/t20_na_fill) and [Rename columns](https://csv-cli-bench.jeroenjanssens.com/#/task/t28_rename)), [DataFusion CLI](https://csv-cli-bench.jeroenjanssens.com/#/tool/datafusion) ([Head](https://csv-cli-bench.jeroenjanssens.com/#/task/t02_head)) and [csvtk](https://csv-cli-bench.jeroenjanssens.com/#/tool/csvtk) ([Join, large](https://csv-cli-bench.jeroenjanssens.com/#/task/t17_join_large)). In two more, the command itself fails: [sq](https://csv-cli-bench.jeroenjanssens.com/#/tool/sq) ([Join, large](https://csv-cli-bench.jeroenjanssens.com/#/task/t17_join_large) and [Join, small](https://csv-cli-bench.jeroenjanssens.com/#/task/t16_join_small)).

Messy files are harder: 14 of 34 tools trip over at least one quirk, most often a comma inside quotes (9 tools). [The Correctness page](https://csv-cli-bench.jeroenjanssens.com/#/correctness) shows which.
<!-- correctness:end -->

<details><summary>Times per tool</summary>

<!-- results:start -->
Median wall time with default threads, at 100M rows (Return 1 reads no data), in the order of the ranking. The fastest is in bold. – = not supported, skipped = failed at a smaller size. From [`results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z`](results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z).

| Tool | Return 1 | Count | Filter, numeric | Sort, numeric | Group by, 20 groups | Join, small |
|---|---:|---:|---:|---:|---:|---:|
| [DuckDB](https://csv-cli-bench.jeroenjanssens.com/#/tool/duckdb) | 23.7 ms | 902 ms | **1.61 s** | **7.82 s** | 1.05 s | **974 ms** |
| [Polars CLI](https://csv-cli-bench.jeroenjanssens.com/#/tool/polars) | 8.73 ms | **373 ms** | 2.24 s | 9.30 s | 1.25 s | 1.16 s |
| [qsv sqlp](https://csv-cli-bench.jeroenjanssens.com/#/tool/qsv-sqlp) | 12.2 ms | 798 ms | 3.26 s | 11.5 s | 1.58 s | 1.49 s |
| [clickhouse-local](https://csv-cli-bench.jeroenjanssens.com/#/tool/clickhouse) | 35.2 ms | 1.70 s | 3.44 s | 8.44 s | 2.39 s | 2.40 s |
| [DataFusion CLI](https://csv-cli-bench.jeroenjanssens.com/#/tool/datafusion) | 5.87 ms | 639 ms | 2.69 s | 35.7 s | **843 ms** | 1.91 s |
| [qsv](https://csv-cli-bench.jeroenjanssens.com/#/tool/qsv) | 13.2 ms | 2.38 s | 3.16 s | 1.35 min | 1.54 s | 10.1 s |
| [zsv](https://csv-cli-bench.jeroenjanssens.com/#/tool/zsv) | 577 µs | 5.86 s | – | – | – | – |
| [xan](https://csv-cli-bench.jeroenjanssens.com/#/tool/xan) | 4.33 ms | 1.61 s | 9.79 s | 2.67 min | 13.4 s | 55.1 s |
| [Unix pipeline (uutils)](https://csv-cli-bench.jeroenjanssens.com/#/tool/coreutils) | 1.43 ms | 847 ms | – | 52.4 s | – | 44.8 s |
| [mawk](https://csv-cli-bench.jeroenjanssens.com/#/tool/mawk) | **477 µs** | 1.64 s | 18.4 s | – | 20.3 s | 14.8 s |
| [Unix pipeline (GNU)](https://csv-cli-bench.jeroenjanssens.com/#/tool/gnu-coreutils) | 1.43 ms | 2.47 s | – | 3.61 min | – | 57.5 s |
| [rush sql](https://csv-cli-bench.jeroenjanssens.com/#/tool/rush-sql) | 737 ms | 1.98 s | 30.3 s | 2.06 min | 2.19 s | 13.9 s |
| [xsv](https://csv-cli-bench.jeroenjanssens.com/#/tool/xsv) | 2.47 ms | 8.07 s | – | 4.28 min | – | 13.1 s |
| [frawk](https://csv-cli-bench.jeroenjanssens.com/#/tool/frawk) | 4.11 ms | 14.8 s | 17.8 s | – | 24.0 s | 16.5 s |
| [GNU datamash](https://csv-cli-bench.jeroenjanssens.com/#/tool/datamash) | 1.03 ms | 10.7 s | – | – | 36.6 s | – |
| [zsv sql](https://csv-cli-bench.jeroenjanssens.com/#/tool/zsv-sql) | 640 µs | 6.84 s | 12.9 s | 1.73 min | 32.5 s | skipped |
| [GoAWK](https://csv-cli-bench.jeroenjanssens.com/#/tool/goawk) | 1.09 ms | 20.1 s | 30.8 s | – | 36.2 s | 25.2 s |
| [Miller](https://csv-cli-bench.jeroenjanssens.com/#/tool/miller) | 11.5 ms | 20.3 s | 21.6 s | out of memory | 35.2 s | 23.0 s |
| [One True AWK](https://csv-cli-bench.jeroenjanssens.com/#/tool/bwk-awk) | 566 µs | 14.5 s | 40.8 s | – | 52.3 s | 46.8 s |
| [csvtk](https://csv-cli-bench.jeroenjanssens.com/#/tool/csvtk) | 4.24 ms | 30.4 s | 1.00 min | 2.55 min | 50.1 s | 36.8 s |
| [BusyBox awk](https://csv-cli-bench.jeroenjanssens.com/#/tool/busybox-awk) | 512 µs | 9.09 s | 53.6 s | – | 1.12 min | 46.6 s |
| [GNU Awk](https://csv-cli-bench.jeroenjanssens.com/#/tool/gawk) | 800 µs | 11.2 s | 43.6 s | out of memory | 50.3 s | 27.6 s |
| [csvkit](https://csv-cli-bench.jeroenjanssens.com/#/tool/csvkit) | 662 ms | out of memory | skipped | skipped | skipped | skipped |
| [rush run data.table](https://csv-cli-bench.jeroenjanssens.com/#/tool/rush-run-datatable) | 528 ms | 1.17 min | 1.22 min | 2.22 min | 1.18 min | 1.26 min |
| [rush run dplyr](https://csv-cli-bench.jeroenjanssens.com/#/tool/rush-run-dplyr) | 503 ms | 1.37 min | 1.51 min | 2.61 min | 1.44 min | 1.72 min |
| [Nushell](https://csv-cli-bench.jeroenjanssens.com/#/tool/nushell) | 6.91 ms | 1.15 min | 2.66 min | skipped | out of memory | out of memory |
| [SQLite CLI](https://csv-cli-bench.jeroenjanssens.com/#/tool/sqlite3) | 886 µs | 1.35 min | 1.49 min | 3.81 min | 1.81 min | 1.54 min |
| [trdsql](https://csv-cli-bench.jeroenjanssens.com/#/tool/trdsql) | 2.31 ms | 2.61 min | 2.79 min | 5.50 min | 3.07 min | 2.82 min |
| [sq](https://csv-cli-bench.jeroenjanssens.com/#/tool/sq) | 30.5 ms | 2.34 min | 2.61 min | 6.92 min | 2.74 min | skipped |
| [PowerShell](https://csv-cli-bench.jeroenjanssens.com/#/tool/powershell) | 83.4 ms | 2.45 min | 4.74 min | skipped | skipped | 4.00 min |
| [q](https://csv-cli-bench.jeroenjanssens.com/#/tool/q) | 22.8 ms | 5.69 min | 6.37 min | skipped | 6.35 min | 6.00 min |
| [csvq](https://csv-cli-bench.jeroenjanssens.com/#/tool/csvq) | 3.36 ms | out of memory | out of memory | out of memory | out of memory | skipped |
| [VisiData](https://csv-cli-bench.jeroenjanssens.com/#/tool/visidata) | 367 ms | out of memory | skipped | skipped | out of memory | out of memory |
| [sqlite-utils](https://csv-cli-bench.jeroenjanssens.com/#/tool/sqlite-utils) | 356 ms | skipped | skipped | skipped | skipped | skipped |
<!-- results:end -->

</details>

<details><summary>More figures</summary>

<!-- figures:start -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/relative-dark.png">
  <img alt="Heat table: for every tool and task, how many times slower than the fastest tool" src="report/figures/relative-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/startup-dark.png">
  <img alt="Dot plot: startup time per tool" src="report/figures/startup-light.png">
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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/messy-dark.png">
  <img alt="Pass/fail matrix: which tools answer correctly on CSV files with quoted commas, embedded newlines and other quirks" src="report/figures/messy-light.png">
</picture>
<!-- figures:end -->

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
just report         # the site's data, the figures in report/figures (light and dark) and the results above
just serve          # the results site at http://localhost:8000
```

The site (`site/`) is static HTML with Observable Plot and d3 (vendored,
pinned in `site/vendor/`). It publishes one run per machine, the runs
listed in `report/site-runs.txt` (the first is the default), and the reader
chooses the machine at the top. The filters for the size, the threads, the
metric and the tools stay in view while scrolling. The site follows the
system's light or dark mode, and has a button to switch. `site/data.json` is the index; `site/runs/` holds three files per run: the JSON that
the site reads, `-results.csv.gz` (one row per cell) and `-runs.csv.gz` (one row per
timed run); the About page explains the columns.
Runs from before `machine.json` existed get a partial description from
`env.json`. It has six views:

- **Overview:** a ranking with the tasks each tool solves, startup and
  messy-CSV scores, and every tool on every task.
- **Tasks:** one page per task, with its spec, medians with 95% confidence
  intervals, every individual run, scaling, and every tool's command.
- **Tools:** one page per tool, with its version, notes, per-task results
  and threads.
- **Correctness:** validation and the messy-CSV check.
- **Conclusions:** what the results show, computed from them.
- **About:** the full setup and the machine, and how to reproduce it.

The URL holds the scenario (size, threads, metric), so every view can be
linked.

The figures use plotnine, with the colors and the font of the site (read from
`site/style.css` and `site/vendor/`). Both need
[`uv`](https://docs.astral.sh/uv/) on the host, and only read the committed
results.

The site, the figures and this README stay in sync, because all three are
made from the same data: what is between `<!-- ...:start -->` and
`<!-- ...:end -->` here is generated, and the sentences that the site and the
README share are in `report/text.py`. After a change to the results, the tools
or the style, run `just report` and commit what it changes. CI fails when that
was forgotten (`tests/test_report.py`).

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
