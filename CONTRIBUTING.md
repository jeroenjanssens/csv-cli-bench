# Running and extending csv-cli-bench

The design and the methodology are in [PLAN.md](PLAN.md).

## Running it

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
just report         # the site's data, the figures in report/figures (light and dark) and the README's summary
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

The site, the figures and the README stay in sync, because all three are
made from the same data. The README's summary is generated, and its sentences
are the site's (`report/text.py`). After a change to the results, the tools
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
