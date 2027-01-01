# csv-cli-bench: plan

Status: research done, nothing built yet (2026-12-02).
Goal: a fully reproducible benchmark of command-line tools working on CSV,
run with one command. It will be written up as a blog post plus an
interactive results site.

---

## 1. Principles (what protects us from "you did it wrong")

1. **Open and reproducible.** Pinned container image, deterministic data
   generator with published checksums, raw per-run measurements committed,
   and one command that rebuilds everything. Anyone can rerun it and get
   comparable numbers.
2. **Correct before fast.** Every (tool, task, size) result is checked
   against a reference answer before its timing counts. A fast wrong answer
   is reported as wrong and gets no time.
3. **Same contract for every tool.** It reads the CSV file from disk at run
   time and writes the full result as CSV with a header to stdout. It may not
   use a prebuilt index, a persistent database, a cache, or a preview or
   early-exit output mode.
4. **Idiomatic, then open to tool authors.** Each implementation is the
   documented, idiomatic way to do the task. We invite maintainers to
   review it and send PRs before publishing, as db-benchmark and ClickBench
   do. This is the single best defence against criticism.
5. **Report everything, rank carefully.** Wall time, CPU time, peak memory,
   startup overhead, thread scaling, and failures (wrong, OOM, timeout,
   unsupported) are all reported. Rankings use geometric means of ratios,
   not sums of seconds.
6. **Separate the machine from the tool.** Report an I/O and parsing floor
   ("speed of light": `cat file > /dev/null`, `wc -l`) and a startup
   baseline so readers can see what is the tool and what is the hardware.

---

## 2. Tools

Versions are the latest as of 2026-12-02 and get pinned in the image.

### Core (asked for)

| Tool | Version | Interface | Notes |
|---|---|---|---|
| Polars CLI (`polars`) | 0.10.0 (PyPI `polars-cli`, 2026-12-01) | SQL | Now lives in pola-rs/polars; the old pola-rs/polars-cli repo (0.9.0) is archived. **Default `--format preview` stops early, so use `--format csv`.** Flagged "unstable". |
| DuckDB CLI | 2.0.1 | SQL | `-c "COPY (…) TO '/dev/stdout' (FORMAT csv, HEADER)"`; set threads with `SET threads=…`. |
| csvkit | 2.2.0 | verbs + `csvsql` | Python; will hit time and memory limits at large sizes. |
| xsv | 0.13.0 (2018) | verbs | **Archived** (2025). Kept as a historical reference point next to its successors qsv and xan. |
| AWK | gawk (5.3+, `--csv`), BWK "one true awk" 2nd ed. (`--csv`), mawk (fastest, not CSV-aware), GoAWK 1.32 (`--csv`) | AWK | Variants differ a lot in speed. CSV mode matters for correctness. |
| Miller (`mlr`) | 6.23.1 | verbs/DSL | `--icsv --ocsv`. |
| rush run dplyr | 0.3.0 (+ pinned R and packages) | R / dplyr | Reads with readr; R startup shows in the baseline. (Was "rush run".) |
| rush run data.table | 0.3.0 (+ data.table) | R / data.table | `rush run -l data.table`, reads with `fread`. Added 2026-12-07. |
| rush sql | 0.3.0 | SQL (DuckDB via R) | Interesting to compare with the DuckDB CLI directly: the R layer's overhead. |

### Suggested additions

| Tool | Version | Why |
|---|---|---|
| **qsv** | 30.0.0 | xsv's most active descendant, 90+ commands, has `sqlp` (Polars SQL). |
| **xan** | 0.61.0 | médialab's xsv successor, very active, has an expression language. |
| **clickhouse-local** | 26.12 | Strong SQL-on-files engine. Users will ask for it. |
| **DataFusion CLI** | 56.1.0 | Arrow-native SQL engine, an obvious peer of Polars and DuckDB. |
| **sqlite3** | distro/pinned | Ubiquitous. Needs a `.import` or CSV vtab, so loading counts in the time. |
| **csvtk** | 0.39.0 | Popular Go toolkit (bioinformatics). |
| **zsv** | 1.4.4 | C, SIMD parser, claims to be the fastest. |
| **Nushell** | 0.117.0 | `open file.csv \| where …`, a structured-data shell. |
| **trdsql** | 1.2.3 | SQL over CSV (Go). |
| **sq** | 0.61.0 | SQL / jq-style over CSV. |
| **sqlite-utils** | 4.2.2 | `sqlite-utils memory file.csv "…"`: Simon Willison's tool, popular; next to the SQLite CLI it shows what a Python import step costs. |
| **GNU datamash** | pinned | Classic for aggregation and group-by on sorted input. |
| **coreutils** (`head`, `cut`, `sort`, `join`, `grep`/`rg`) | pinned | The Unix baseline from DSatCLI: valid only on "clean" CSV. A great story point. Ubuntu 26.04 ships uutils (the Rust rewrite). |
| **GNU coreutils** | 9.7 | The same pipelines with GNU's tools (Ubuntu's `gnu-coreutils`: `gnusort` and so on): uutils against the original. |
| **BusyBox awk** | 1.37.0 | The AWK of Alpine and many small containers. Not CSV-aware. |
| VisiData batch mode (`vd -b`) | 3.5 | Not built for this, but has many users. |
| **PowerShell** | 7.7.0 | `Import-Csv \| Where-Object …`: a structured-data shell like Nushell, with many more users. |
| **qsv sqlp** | 30.0.0 | Every task through qsv's Polars SQL: next to the Polars CLI it shows what qsv adds to the engine it embeds. |
| **q** | 3.1.6 (2021) | SQL over CSV (Python + SQLite). Dormant but widely installed. |
| **csvq** | 1.18.1 (2023) | SQL over CSV (Go). Dormant. |
| **frawk** | 0.4.7 (2023) | AWK in Rust, CSV-aware and parallel. Unmaintained; may need building from source with a pinned Rust toolchain. |

**Considered and left out** (listed in the post so nobody thinks we forgot):
textql, dsq (both dead), tsv-utils (TSV only, unmaintained; maybe a TSV
aside), OctoSQL, and pandas/R scripts (not CLI tools; `rush run` covers R).
Also yq and dasel (read CSV, but are built for YAML/JSON), hck (a faster
`cut`, also not CSV-aware), chDB and GlareDB (engines already covered by
clickhouse-local and DataFusion), Spark SQL and Apache Drill (JVM startup
would decide every result at these sizes), and the TUI viewers csvlens,
tabiew and tidy-viewer (no batch mode).

**Decision (2026-12-02):** every tool in both tables above is included,
with no tiers. The time budget and skip rule in section 5 keep the slow
ones in check.

---

## 3. Tasks

Every task has a short ID, a precise spec (including row-order rules), and a
reference answer. Tasks are grouped by what they stress: **startup**,
**scan** (read everything, small output), **write** (large output), and
**compute**.

| ID | Task | Stresses | Notes |
|---|---|---|---|
| `t00_one` | Return the value 1 (`SELECT 1`, `BEGIN{print 1}`, `rush run 1`, …) | startup | The overhead baseline the user asked for. |
| `t01_count` | Count rows | scan | The parse floor of each tool. Next to `cat`/`wc -l` it gives the hardware floor. |
| `t02_head` | First 10 rows | startup + lazy | Streaming tools may stop early. That is legitimate and worth showing. |
| `t03_select` | Two columns, all rows | write | |
| `t04_reorder` | All columns in a new order | write | |
| `t05_filter_num` | `v_float > 50 AND v_int < 10` | scan + type parsing | Exposes type inference cost. |
| `t06_filter_str` | `category = 'C07'` | scan | |
| `t07_filter_regex` | `email` matches `^[a-z]+\.[a-z]+@example\.(org\|net)$` | regex engine | |
| `t08_derive` | New column `v_int * v_float` | compute + write | "mutate", very common. |
| `t09_sort_num` | Sort by a float column (desc) | compute + memory | Stable-sort and NULL-ordering rules are specified. `LC_ALL=C`. |
| `t10_sort_multi` | Sort by string asc, then int desc | compute | |
| `t11_topn` | Top 10 by a column | compute | Sort + head; can be optimized well. |
| `t12_agg` | Sum and mean of one column | scan | |
| `t13_groupby_low` | Group by `category` (~20 groups): count, sum, mean | compute | |
| `t14_groupby_high` | Group by `key` (N/10 groups): sum | memory | Hash table pressure. |
| `t15_distinct` | Distinct values / count distinct | compute | |
| `t16_join_small` | Inner join with a 1,000-row lookup CSV | compute | |
| `t17_join_large` | Inner join with an N/10-row CSV | memory | |
| `t18_na_count` | Missing values per column | scan | |
| `t19_na_filter` | Rows where `v_na` is not missing | scan | |
| `t20_na_fill` | Replace missing `v_na` with 0 | write | |
| `t21_na_mean` | Mean of `v_na`, ignoring missing | scan | Tests NA semantics (an empty string is not 0). |

A tool that cannot do a task idiomatically is marked **unsupported**, and
the matrix shows that. For example, coreutils cannot compute a mean without
awk. Pipelines of several tools are allowed only in a clearly labelled
"Unix pipeline" entry. Per-tool implementations live in one file per tool,
so the full command matrix doubles as a **Rosetta Stone of CSV tools**,
which is valuable content for the post in its own right.

---

## 4. Data

### Generator

A deterministic, seeded generator (Python with Polars, run via `uv`). The
same seed and version give byte-identical files, and `data/MANIFEST.sha256`
is committed. We publish the generator, not 10 GB of files. It also writes
the small lookup table for joins.

Main schema (about 100 bytes per row, so 100M rows is about 10 GB):

| Column | Type | Content |
|---|---|---|
| `id` | int | 1..N, shuffled (so sorting does real work) |
| `key` | string | `k0000001`…, cardinality N/10 (high-cardinality group-by, join) |
| `category` | string | `C01`…`C20`, skewed (Zipf-like) |
| `v_int` | int | 0–99 uniform |
| `v_float` | float | 2 decimals, 0–100 normal-ish |
| `v_na` | float | like `v_float`, about 5% missing (empty field) |
| `s_na` | string | about 10% missing |
| `name` | string | first + last from fixed lists |
| `email` | string | derived from the name, mixed domains (regex target) |
| `date` | date | ISO 8601 |
| `flag` | bool | `true`/`false` |

**Sizes:** 100, 1k, 10k, 100k, 1M, 10M, 100M rows. I added 1k so the
log scale is even, and it costs nothing.

### Secondary datasets

- **db-benchmark compatibility set.** The group-by and join data from
  duckdblabs/db-benchmark (G1_1e7_1e2_0_0 style) at 1e7, to tie
  results to the most cited existing benchmark.
- **"Nasty CSV" correctness set** (small): quoted fields with commas,
  embedded newlines and quotes, UTF-8, a BOM, CRLF line endings, a ragged
  row. It is not timed. The output is a **correctness matrix** showing which
  tools handle real-world CSV. AWK without `--csv`, `cut` and friends will
  fail here, which is exactly the point.
- Optional: one real dataset (NYC taxi trips converted to CSV) as a sanity
  check that the synthetic data does not mislead.

The main dataset is "clean" (no quoted delimiters) so naive tools can take
part. The nasty set shows what that costs.

---

## 5. Measurement

### Harness: hyperfine 2.0.0

hyperfine 2.0 (2026-10-07) is the de facto standard and is now even better
for this benchmark:

- It measures **peak RSS memory** by default, and hardware counters
  (instructions, cycles, cache misses) with `--metrics` when the kernel
  exposes them.
- It runs commands without a shell by default, so no shell-spawn noise.
  Commands that need pipes get a wrapper script or an explicit `-S`.
- Its JSON schema v2 has per-run measurements, so we keep raw data and do
  our own statistics.
- It has warmups, `--prepare`, `--min-runs`/`--max-runs`, timeouts, and
  `--output=<file>` (output goes to a file, not a TTY, so no isatty-related
  buffering differences).

**Considered:**

- **BenchExec** (cgroup-based resource limits and measurement, used by
  SV-COMP). It is more rigorous but heavy. We get the parts we need (memory
  limits, OOM detection) from container cgroup limits (`--memory`, swap off)
  and hyperfine's peak-RSS measurement.
- **poop** (Linux perf counters, dormant).
- **multitime** (simple, old).

The methodology section will say why we chose hyperfine.

### Protocol

- **Warm cache is primary.** Warmup runs load the file into the page
  cache. Cold cache is a secondary pass on native Linux only
  (`--prepare 'sync; echo 3 > /proc/sys/vm/drop_caches'`), at 1M+ rows.
- **Runs:** at least 5 and at most 30, with a time budget per cell. Each
  cell has a **timeout of 10 minutes**. If a tool's median at size N already
  implies it will exceed the budget at 10N, it is marked "skipped
  (projected > budget)", transparently.
- **Interleaving:** the (tool, task) order is randomized and the whole
  suite runs in **R rounds** (for example 3). Slow drift such as thermals or
  background jobs then spreads across tools instead of hitting one.
- **Threads:** two modes.
  - (a) default / all cores, which is what users get.
  - (b) **single-threaded** (`taskset -c <pcore>` plus each tool's knob:
    `POLARS_MAX_THREADS=1`, DuckDB `SET threads=1`, `--max_threads` for
    clickhouse, `-j 1` for qsv/xan, and so on).

  This answers "Polars is only faster because of 32 threads." A thread
  scaling sweep (1, 2, 4, 8, 16) for the multi-threaded engines on
  `t13_groupby_low` and `t09_sort_num` at 10M rows is an optional extra.
- **Memory:** the container has a fixed limit. OOM is recorded as OOM.
  Swap is off, so nothing thrashes.
- **Output:** timed runs send output through a pipe (`--output=pipe`).
  This avoids disk-write noise and tools that take shortcuts when writing
  to `/dev/null`. A separate validation pass captures and checks every
  output.
- **Timeout:** hyperfine 2.0 has no timeout. The validation run enforces
  the 10 minutes, and its duration sets the number of timed runs. Since
  2026-12-07 every hyperfine call also has a limit: its planned runs times
  min(10 min, max(60 s, 10x the validation time)), so a command that
  passed validation but hangs while timed is marked timeout instead of
  stopping the benchmark.
- **Environment metadata** is recorded with every run: CPU model,
  microcode, governor, kernel, image digest, tool versions (`--version`
  output), and the dataset checksum.

### Validation

Each output is normalized and compared to the reference answer, which comes
from DuckDB and is cross-checked with Polars. Normalizing means: parse as
CSV, sort rows when the task leaves order undefined, compare floats with a
relative tolerance of 1e-9, and treat an empty string and NA as one
consistent value. Results that fail are reported as ✗, not timed.

Above 1M rows (10M and 100M), holding the output and the reference in
Python lists would take several times the data size in memory, which
killed the harness. So there (`bench/compare_large.py`):

- The reference comes from DuckDB only, computed once per task and size and
  kept as Parquet on disk. The same queries are cross-checked with Polars
  at every size up to 1M.
- A result of at most 100K rows (scalars, group-bys) is compared as above.
- A larger one is compared in DuckDB, on a database file that can spill to
  disk. Values are normalized the same way (missing, numbers, true/false),
  but numbers are rounded to 6 decimals instead of compared with a relative
  tolerance. These outputs hold the input's values (at most 2 decimals) or
  products of them, so 6 decimals absorbs float noise. Rows are compared as
  multisets (EXCEPT ALL, both ways); for sorts, the sort columns are
  compared position by position.

A differential test (`tests/test_compare.py`) checks that both comparisons
give the same verdict on right, shuffled, truncated, mutated and
duplicated outputs.

### Statistics and presentation of numbers

- **Per cell:** median, with a bootstrap 95% CI (or IQR), min, CPU time
  (user+sys), and peak RSS.
- **Derived:** time relative to the fastest tool per cell, and "time minus
  that tool's `t00_one` startup".
- **Overall ranking:** geometric mean of relative times per size class,
  ClickBench-style, with a stated penalty for missing cells, plus the
  number of tasks each tool solved correctly.
- **Throughput** (MB/s) for the scan tasks at 100M rows.

---

## 6. Hardware and environment

**The benchmark machine** (checked over SSH):

- Intel i9-14900K: 8 P-cores and 16 E-cores, 32 threads. This is a hybrid
  CPU.
- 64 GB RAM, but **WSL2 currently gets only 31 GB** (the default is half).
- NVMe 4 TB.
- Ubuntu 26.04 in WSL2.
- Containers: rootless podman 5.7 with the docker CLI.

**Problems with benchmarking in WSL2 that a careful reader will raise:**

1. **Hybrid cores.** Windows decides whether a vCPU runs on a P-core or an
   E-core, so single-thread timings jump between about 6 GHz and 4.4 GHz
   cores, and pinning in Linux does not control that.
2. **Windows background activity** and power plans.
3. **The disk** is a virtual ext4 disk (`.vhdx`) with host caching
   underneath, so dropping the cache is not really cold.
4. **Hardware counters** may not be exposed.

**Recommendation:**

- **Develop and smoke-test** on the Mac and in WSL2.
- **Do the published run on the benchmark machine booted into native Linux**: a second
  install or a USB/NVMe Ubuntu 26.04, with the performance governor, the
  same container image, and P-cores used for pinning (`taskset` to the
  P-core CPU IDs, found with `lscpu -e`).
- Also check that the BIOS has the current Intel microcode for the 13th/14th
  generation instability issue. Dell BIOS 1.29 most likely does.
- If native Linux is not an option: raise the WSL memory to about 56 GB in
  `.wslconfig`, use the "Ultimate/High performance" power plan, pause Windows
  Update, and document the setup as WSL2.

**Second platform:** also run on the Apple Silicon Mac (arm64 image,
without the 100M size if RAM is short). It shows whether conclusions hold
across architectures and is cheap because the image is multi-arch.

**100M rows and RAM:** a file of about 10 GB, plus tools that load
everything (csvkit, rush run, VisiData, Nushell, sort tasks), needs more
than 31 GB. The memory limit is a deliberate, published parameter (for
example 24 GB), and anything over it is OOM.

---

## 7. Reproducibility and packaging

- **One image** (`Dockerfile`), multi-arch (amd64 and arm64), pinned base
  `ubuntu:26.04@sha256:…`.
  - Every tool is installed from its **official release artifact**,
    pinned by version and **sha256**.
  - Prefer glibc builds over musl builds. musl's allocator can make Rust
    tools noticeably slower, a classic benchmark mistake.
  - Python tools via `uv` with a lockfile (`csvkit`, `polars-cli`,
    `visidata`).
  - R and packages for rush pinned with a P3M snapshot date (via `ir`).
  - The image is published to GHCR, and **the digest is cited in the
    post**.
- **Run inside the container:**
  - hyperfine runs inside the container, so container start-up is never
    timed.
  - Data is a bind mount, not the overlay filesystem.
  - `--network none`, plus `--memory`/`--memory-swap` limits.
  - On native Linux the container's CPU overhead is negligible. Say so and
    cite it.
- **One command:** `just all` (or `make all`) does build, then generate,
  then validate, then bench, then report. Each step is also available
  alone (`just bench --tools duckdb,polars --sizes 1e6`) for development
  and for maintainers checking their own tool. `just quick` runs sizes up
  to 100k in a few minutes as a CI smoke test.
- **Layout:**
  ```
  docker/Dockerfile, versions.lock        # tools + checksums
  datagen/                                # generator, manifest
  tasks/tasks.toml                        # task specs and reference queries
  tools/<tool>.toml                       # per tool: version cmd, thread knobs, one command per task
  bench/                                  # Python (uv) orchestrator → hyperfine → results/raw/*.json
  validate/                               # normalization and comparison
  results/<user>/<machine>/<timestamp>/   # raw JSON + env and machine metadata (committed)
  report/                                 # Quarto blog post + interactive site
  justfile
  ```
- **Orchestrator:** a small Python script run with `uv`. It reads the tool
  and task definitions, builds the hyperfine invocation for each cell, runs
  the rounds in randomized order, and writes everything to Parquet for
  analysis. hyperfine does all the timing; the orchestrator only schedules.
- **CI (GitHub Actions)** runs `just quick` and validation on every PR, so
  maintainer contributions are checked automatically. Timings from CI are
  never published.

---

## 8. Presentation

- **Blog post (Quarto):**
  - Static figures with **plotnine**, tables with **Great Tables**.
  - Narrative: overhead, then scaling with size, then task families, then
    threads, then memory, then correctness on nasty CSV.
  - Lessons, for example "for under 10k rows startup dominates, so pick by
    ergonomics".
- **Interactive site** (Quarto with Observable JS, plus DuckDB-WASM over the results Parquet). It lets readers:
  - Pick tools, tasks, sizes and thread mode.
  - See a ClickBench-style relative heat table.
  - See log-log scaling lines (time vs rows) per tool, which is probably the
    signature chart.
  - See memory and time scatter plots.
  - Click any cell to view **the exact command**, the version and the raw
    runs.
- **Rosetta Stone page:** every task in every tool, side by side. This is
  probably what readers will bookmark.
- **Methodology page:** everything in sections 1, 5, 6 and 7, plus "how to
  reproduce" and "how to contribute a tool".

---

## 9. Things not asked for, but closely related

1. **Correctness matrix on messy CSV** (see section 4). Speed means little
   if the tool splits `"Smith, John"`.
2. **Reading a file vs reading stdin.** For a DSatCLI audience the
   question "does the tool slow down in a pipeline?" matters. Some tools
   can't use parallel parsing or mmap on a pipe. Add a variant of 3 or 4
   tasks with `cat file | tool`.
3. **Thread scaling** and **single-thread fairness** (section 5).
4. **Peak memory** as a first-class result, not an afterthought.
5. **Startup cost vs data size crossover.** At what row count does a
   heavyweight engine overtake awk? The baseline plus the log-log chart
   shows this directly.
6. **CSV vs Parquet aside.** The same SQL tasks on Parquet for the tools
   that support it, to show how much of the time is CSV parsing.
   Optional, one chart.
7. **Conciseness:** characters per command per tool. A light, fun metric
   from the Rosetta Stone.
8. **Type inference.** Tools that sniff types (DuckDB, Polars with its
   100-row default) vs tools that use strings. Worth a paragraph. Also a
   nasty case: a column that is numeric until row 1M.
9. **Maintainer review period** before publishing (open an issue or
   discussion per tool, about 2 weeks).
10. **Versioned reruns.** The design makes "rerun with new versions" one
    command, so the site can be updated over time with a results history.

---

## 10. Milestones

1. Skeleton: repo, justfile, Dockerfile with 3 tools (DuckDB, Polars CLI,
   mlr), generator, 3 tasks, end to end at ≤100k rows on the Mac.
2. All tasks for the core tools, validation, nasty-CSV matrix.
3. Remaining tools, thread modes, rounds, time budget and skip logic.
4. Benchmark machine setup (native Linux or a tuned WSL2), full run.
5. Analysis notebooks, figures, interactive site.
6. Maintainer review, rerun, publish the blog post and site, tag the
   release with the image digest.

## 11. Decisions made (2026-12-02)

- **Platform:** WSL2 on the benchmark machine for now. An AWS instance may come later.
  A fixed instance type such as a `.metal` instance has no hybrid cores,
  and others can rent the same machine, which helps reproducibility.
- **Tools:** all of them, including xsv and csvkit.
- **Limits:** 24 GB memory and 10 minutes per cell. This fits inside
  WSL2's 31 GB, so `.wslconfig` needs no change.
- **Data during development:** small sizes only (≤100k rows; 1M
  occasionally).
- **Added back:** q, csvq and frawk. The post marks them as unmaintained.
- **Thread modes:** both default (all cores) and single-threaded, for every
  cell. Only the multi-threaded tools need the second run, because
  single-threaded tools give the same number either way.
- **Site:** Quarto with Observable JS (`{ojs}` blocks, Observable Plot,
  DuckDB-WASM or Arquero over the results). It is part of the same Quarto
  project as the blog post.

No open decisions remain.

## 12. Progress and findings

**Milestone 1, done (2026-12-02):**

- Image: Ubuntu 26.04 pinned by digest; DuckDB 2.0.1, Polars CLI 0.10.0
  and Miller 6.23.1 under test, plus hyperfine 2.0.0 and uv 0.13.7, each
  pinned by sha256. Python 3.14.10 with `uv.lock`.
- A deterministic generator, checked against `datagen/expected.sha256`.
- 4 tasks (t00, t01, t05, t13), with a DuckDB reference cross-checked by
  Polars.
- Orchestrator, collector and justfile; `just quick` runs on the Mac
  (colima, arm64, 4 CPUs).
- Public repo: https://github.com/jeroenjanssens/csv-cli-bench

**Report, done (2026-12-02):**

- `just report`: plotnine figures in light and dark (`report/figures/`),
  the README results table, and the dashboard data (`report/data/`).
- `just dashboard` / `just serve`: a Quarto dashboard with Observable JS
  (`report/dashboard.qmd`). It has three pages: overview (scaling, heat
  table, startup), every run, and every command with its status.

**Milestone 2, in progress (2026-12-02):**

- All 22 tasks, with references in DuckDB and Polars. Ties in sorts are
  allowed (`order_by`); means need 5 significant digits (`rel_tol`); a
  scalar result may lack a header.
- Tools:
  - DuckDB, Polars CLI, Miller
  - csvkit 2.2.0 (uv tool, dated)
  - xsv 0.13.0 (built from source with Rust 1.100.1)
  - four AWKs: gawk 5.3.2, mawk 1.3.4-20260129 and One True AWK
    2025-08-04 (Ubuntu snapshot 2026-12-01), and GoAWK 1.32.0
  - rush 0.3.0 run and sql (R 4.6.2, ir 0.4.1, packages as of
    2026-12-01)
  - a Unix pipeline entry (coreutils, grep, sort, join)
- The AWKs share one set of programs (`tools/_base/awk.toml`).
- A task a tool can't do idiomatically is unsupported. For example, xsv
  has no numeric filter or group-by, and AWK has no sort.
- Pipelines run as `sh -c '…'`, so the shell startup counts.
- `t00` for tools that can't print 1 without input (xsv): count the rows of
  a one-row file.
- Messy-CSV check: 8 quirk files (`datagen/messy.py`) and 6 tasks,
  validated, not timed (`just messy`).
- Report reworked for many tools: a ranked heat table of every tool and
  task, per-tool small multiples (highlight against gray), and a pass/fail
  matrix for messy CSV. No per-tool hues past eight tools.

**Milestone 3, validated (2026-12-02):** 25 tools pass validation on the benchmark machine
(1,000 rows): every supported task is correct, except frawk's t20.

- New tools: qsv 30.0.0, xan 0.61.0, clickhouse-local 26.9, DataFusion CLI
  56.0.0, SQLite CLI 3.46.1, zsv 1.4.4, csvtk 0.39.0, Nushell 0.117.0,
  trdsql 1.2.3, q 3.1.6, csvq 1.18.1, frawk 0.4.8, GNU datamash 1.9.
- Deferred: sq (keeps sources in a config file) and VisiData (batch mode
  replays command logs). Both added on 2026-12-07, see below.
- Notes per tool, kept in the tool files:
  - frawk: built without LLVM, runs with its interpreter, has a
    precedence bug and ignores field assignments.
  - clickhouse: needs `--format_csv_null_representation ''`, or it writes
    NULL as `\N`.
  - q: an x86-64-only binary; NULL in numeric columns but `''` in text
    columns.
  - trdsql: everything is text, and REGEXP needs the `sqlite3_ext` driver.
  - datamash: an empty field is an error even with `--narm`.
  - Nushell: an empty field is `""`.

**Decisions (2026-12-03):**

- **Row order:** select, reorder, derive and fill accept any row order.
  Validation records whether it was file order (`in_file_order`), for a
  note in the tables. DataFusion and ClickHouse read in parallel and don't
  keep it at 1M rows. Head must still return the first 10 rows.
- **Run budget, option D:**
  - 3 rounds up to 1M rows, 1 round from 10M.
  - One thread only up to 10M.
  - No warmup when a run takes over 10 s (validation already warmed the
    cache).
  - One timed run when a run takes over 60 s.
  - Projected from the 1M round: about 8 h at 10M and 24 h at 100M on
    the benchmark machine, plus about 6 h for the smaller sizes.
- The 1M round took 5.4 h. csvkit alone took 2.6 h (`csvsql` takes about
  2 min per call at 1M rows). csvq timed out on the large join.

**frawk, properly built (2026-12-03):**

- frawk 0.4.8 needs LLVM 12, so it's built on Ubuntu 22.04 with LLVM
  linked statically, with empty Polly archives to satisfy the static link.
- Rust 1.91.1 is the newest that works. From 1.92 on, both compiled
  backends panic looking up their intrinsics, and with 1.74 frawk's runtime
  is about 25% slower.
- It runs with its default backend, Cranelift. That compiles each program
  at startup (8-10 ms), so up to 100k rows the interpreter would be faster,
  and from 1M rows Cranelift wins.
- Two frawk bugs on every backend: concatenation binds tighter than
  division, and in CSV mode an assignment to a field doesn't change the
  record (t20).
- `bench.merge` replaces one tool's cells in a run, and records in
  env.json what it replaced and when.

**Changes from the plan:**

- **Output:** timed runs send output through a pipe (`--output=pipe`)
  instead of to a file. That avoids disk-write noise and tools that take
  shortcuts when writing to `/dev/null`. Validation captures and checks
  every output separately.
- **Timeout:** hyperfine 2.0 has no timeout. The validation run enforces
  the 10 minutes, and its duration sets the number of timed runs.
- `t01_noop_read` is now `t01_count`.

**Findings:**

- The static (musl) build of uv can't resolve DNS in colima's VM, so the
  image uses the glibc build.
- DuckDB's time is not monotonic in row count. On arm64/colima, counting
  2,000 rows takes about 59 ms and 4,000 rows about 30 ms. It reproduces
  with plain hyperfine, so it is not the harness. Probably the CSV
  sniffer. Check on amd64 and report upstream if it holds.
- Miller uses several cores (Go goroutines), so it counts as
  multi-threaded, and `GOMAXPROCS=1` makes it single-threaded.
- Polars CLI has a long tail with default threads. Counting 100k rows on
  the 4-CPU VM, 33% of the runs take more than twice the median (up to
  75 ms against 9.9 ms); with one thread, none do. Probably its thread
  pool competing for the VM's CPUs. Check on the benchmark machine. This is why we report
  medians and show every run.
- Polars CLI uses about 58 MiB of memory just to print 1, and DuckDB
  about 76 MiB; Miller uses 27 MiB.
- `ir` bootstraps pak from source on Linux (its tooling repo is PPM
  "latest" without the Linux binary path), so the image needs a compiler
  and libcurl headers. The R packages themselves come as binaries, except
  DuckDB on arm64, which compiles from source (long; `MAKEFLAGS=-j`).
- rig and uv's static (musl) builds can't resolve DNS in colima's VM. The
  image uses glibc builds, and R from Posit's .deb.
- Quarto dashboards can't run an OJS cell of the form `x = ({...})`. Use
  a block (`x = { return {...} }`) instead.

**More tools (2026-12-07):** sq 0.56.0, VisiData 3.5, GNU coreutils 9.7,
sqlite-utils 4.2.2, PowerShell 7.7.0, BusyBox awk 1.37.0, qsv sqlp (qsv
30.0.0) and rush run data.table. "rush run" is now "rush run dplyr"
(`rush-run-dplyr`); report/data.py maps the old ID in earlier runs. The
uutils pipeline is now labelled "Unix pipeline (uutils)", next to "Unix
pipeline (GNU)". Developed on the Mac (arm64, 100 to 10,000 rows).

- sq: SLQ where it can, `sq sql` where it can't. The CSV comes on stdin, so
  no source needs to be added to a config first; `--no-cache`, because sq
  caches ingested data between runs by default. SLQ has no regex, and the
  SQLite underneath no REGEXP: t07 is unsupported. Joining two CSV sources
  fails in sq 0.56 (both tables are named `data`, and the generated SQL
  refers to `data_2`): t16 and t17 are listed as known wrong.
- VisiData: one command log per task in tools/visidata/ (TSV `.vd`, not
  `.vdj`: the `{data}` substitution formats the whole file, and JSON's
  braces break it). It saves displayed values, and floats display with two
  decimals, hence `--disp-float-fmt '{}'`.
- sqlite-utils: an empty field is NULL in numeric columns but `''` in text
  columns; REGEXP comes from `--functions`.
- PowerShell: every field is a string, so numbers are cast; `-cmatch`,
  because `-match` ignores case. It needs the whole release directory (a
  .NET app), so fetch.sh got an `@dir:<binary>` mode, and the image libicu.
- qsv: the arm64 release binary of 30.0.0 has no `sqlp` (no Polars), so
  every sqlp task (qsv sqlp, and several of qsv's own) fails on arm64. The
  amd64 binary has it. Matters for the second-platform run.
- GNU coreutils fails the messy-CSV check on exactly the same quirks as
  uutils.

**Machines (2026-12-07):** every run (and every messy-CSV check) writes
machine.json: hardware, OS and settings, read in the container (the kernel,
CPUs, memory and /sys are the host's) plus what only the host knows, passed
in by the justfile (`BENCH_HOST_OS`, `_MODEL`, `_MEMORY`, `BENCH_RUNTIME`).
Its `id` fingerprints hardware and OS, not the kernel version or settings.
One file per run rather than per machine: a BIOS, kernel or governor change
between runs is then on record. The site publishes one run per machine
(report/site-runs.txt), with a machine selector in the sticky scenario bar.
The benchmark machine is moving from WSL2 to bare-metal Kubuntu: its WSL2
runs stay published as their own machine, and new runs are not comparable
with them.

**No hostnames (2026-12-07):** results go to
`results/<github user>/<machine>/<timestamp>/`. The user is `BENCH_GITHUB`,
or whoever the GitHub CLI is logged in as (`gh config get -h github.com
user`, no network), or "anonymous". The machine is `BENCH_MACHINE`, or its
CPU and the start of its ID (`intel-core-i9-14900k-c6eaaf`). machine.json
records no hostname, user name or serial number, and the site labels
machines by hardware and OS. The earlier runs were moved to
`results/jeroenjanssens/<machine>/`, and their env.json's `host` replaced by
`github` and `machine_name`; nothing else in them changed.

**Time limits (2026-12-07):**

- Every command runs in its own process group, and a timeout (or Ctrl-C)
  kills the whole group. Before, the timeout killed only the shell of a
  pipeline (`sh -c 'a | b'`), and `a` and `b` went on using CPU while the
  next cells were measured.
- Timing has a limit per hyperfine call (see Timeout above). Tested with a
  command that answers once and then hangs: marked timeout after its
  limit, nothing left running.
- The run prints its plan (cells per size) and, after each size's
  validation, an estimate of the timing and of the next size: startup plus
  a cost per row, fitted per cell to the last two sizes (linear after the
  first). Measured on the Mac: 24 s estimated against 19 s, and 17 s
  against 17 s.
- `--max-hours`: a time budget for the whole run. A cell that would end
  past it is skipped ("time budget"), at this and later sizes; a cell
  timed in fewer rounds than planned says so in its detail.

**First bare-metal run (2026-12-08):** the benchmark machine on Kubuntu
26.04.1 (kernel 7.0, rootless Podman 5.7 with native overlay storage, the
data on btrfs on LUKS2 on a WD PC SN820 NVMe). Memory limit 48 GB per
command (62 GB in the machine; WSL2 runs had 24 GB of 31 GB). During the
measurements: governor and energy preference `performance`, turbo on, SMT
on, automatic updates paused, the desktop stopped (`multi-user.target`).
machine.json now reads the data's mount from /proc/self/mountinfo (findmnt
can't resolve it in a container) and follows device-mapper (LUKS, LVM) to
the disk.

**Published image:** `just build` on the benchmark machine, pushed to
`ghcr.io/jeroenjanssens/csv-cli-bench`; docker/image.ref pins it by
digest, and `just pull` (now the first step of `just quick` and `just all`)
gets exactly that image. A rebuild of the same Dockerfile is close but not
identical (the openssl change of 2026-12-07 showed how), so the published
results point at the image they used.

**GNU Awk sorts (2026-12-08):** POSIX AWK has no sort, but GNU Awk does, so
it now has t09-t11 (PROCINFO["sorted_in"]). The full run on the benchmark
machine started before that and has them as unsupported. To do when it
ends: rerun only those cells with the same settings (`just bench --sizes
<all> --rounds 3 --large-rounds 3 --tools gawk --tasks t09_sort_num
t10_sort_multi t11_topn`, quiet machine, BENCH_MEMORY=48g) and merge them
in (`just merge MAIN RERUN --tools gawk --tasks t09_sort_num t10_sort_multi
t11_topn`; `--tasks` is new, so the other gawk cells stay).

**More tasks that were supported after all (2026-12-08):** every
unsupported task checked again. zsv does 12 more with `zsv sql` (all but
regex: derive, both sorts, top 10, group by key, distinct, both joins and
the four missing-value tasks); they had been left out without a recorded
reason. Nushell does the two-key sort with `sort-by --custom`. Both
checked against the references at 100 to 10,000 rows. They join the GNU
Awk rerun: one `just bench` and one `just merge` per tool, each with only
that tool's new tasks (merge replaces tools x tasks), then a new messy-CSV
check (zsv's distinct is one of its tasks). The two Unix pipelines (uutils
and GNU) also get Count missing (`cut | grep -c '^$'`) and Fill missing
(`sed`, which joins their tools); xan's two-key sort stays unsupported (two
stable sorts in a row work, but xan doesn't document that its sort is
stable).

**zsv split, and the interface of every cell (2026-12-08):** with `zsv sql`
the user writes SQL and SQLite runs it; zsv only loads the CSV. So zsv is
now its own commands only (count, head, select, reorder), and "zsv sql" a
separate entry that does every task it can through SQL, like "qsv sqlp".
Every tool also says how it is used (`interface`, and `sql` for tools that
mix: qsv's sqlp, csvkit's csvsql, sq's sql). The site labels every cell
with its interface, marks cells that run SQL through another engine than
the tool's own commands, and shows it in the leaderboard, on task pages
and on tool pages. The rerun therefore also covers zsv sql (every task)
and zsv's four former SQL tasks (now unsupported: `just merge MAIN RERUN
--tools zsv --tasks t05_filter_num t06_filter_str t12_agg
t13_groupby_low`).

**Kinds of SQL tools (2026-12-08):** "SQL over CSV" said nothing (they all
run SQL over CSV) and was applied inconsistently. Now: **SQL engine** runs
the query itself (DuckDB, Polars CLI, DataFusion CLI, clickhouse-local,
SQLite CLI, csvq); **SQL front end** hands it to an embedded engine (q,
trdsql, sqlite-utils, zsv sql and sq to SQLite, qsv sqlp to Polars, rush
sql to DuckDB). A front end next to its engine shows what the wrapping
costs.

**GNU datamash (2026-12-08):** checked against its manual. `cut` with a
list of fields (copied in the given order) does Select columns, and
`reverse` Reorder columns (the task's order is the columns reversed); both
checked against the references at 100 to 10,000 rows. Nothing else fits:
no row filter, sort order or join, distinct can't drop the result column,
and an empty field is an error. They join the rerun (`--tools datamash
--tasks t03_select t04_reorder`).

**10M and 100M rows (2026-12-08):** the full run (3 rounds everywhere) would
not fit its 72-hour budget: after 1M, 10M and 100M were projected at about
5 days. Decision: keep 3 rounds, but commands slower than 10 s get 1 timed
run per round (`--slow 10`, before 60), about 3.5 days. The running
process can't change its rules, so it is stopped once 1M is done (when 10M
validation starts), the reruns for the new tasks run up to 1M with the
main run's rules, and 10M and 100M become a run of their own: `just bench
--sizes 10000000 100000000 --rounds 3 --large-rounds 3 --slow 10
--continue-from MAIN --max-hours 120` (new: --continue-from, so the skip
rule and the estimates start from the 1M cells), merged into the main run
by size (new: `just merge MAIN OTHER --sizes ...`; every merge is recorded
in env.json with the other run's arguments).

**Ten more tasks (2026-12-08):** t22 anti-join (against the keys file, so the
rows with odd keys), t23 conditional column, t24 text extraction (the email
domain), t25 count of a gzip-compressed copy (rows_<n>.csv.gz; native or
through zcat), t26 exact median, t27 removing duplicates (dups_<n>.csv: every
10th row twice), t28 renaming columns (the first task whose column names are
checked: `check_header`), t29 frequency table (most frequent first, ties in
any order), t30 count per year, t31 rank within group (RANK, so ties share
a rank). Each with a DuckDB reference and a Polars cross-check. The new
files are generated next to rows_<n>.csv without changing it; a .gz is
checked by what it decompresses to (compressed bytes can differ between
zlib builds). 289 of the 340 new tool-task pairs have an idiomatic command,
all validated against the references at 100 and 1,000 rows in the
published image. Not supported, by design or by the tool: rank in xan (its
rank breaks ties in input order), VisiData, Nushell and the AWKs without
sort; anti-join in csvtk, sq (its cross-source join bug) and xsv; median
and frequency table in the AWKs without sort; and most of them in xsv,
datamash and zsv's own commands. frawk's rename is wrong (sub() on $0 is
ignored, like field assignments).


**Quixote, and DuckDB and DataFusion again (2027-01-01):** after the review in
REVIEW-sql-engines.md, DuckDB writes with `COPY` and DataFusion is built with
its project's release settings (and is 56.1.0 now), so both were timed again
next to the new tool, on the same machine and under the same conditions: run
20261231T223712Z, merged into the main run. Its commands slower than 10 s got
more timed runs than those of the other tools at 10M and 100M rows (`--slow 60`
instead of 10). The other tools keep their times from before, with the image
of then; env.json has the image of every merge.

An earlier run (20261231T102732Z) is not used. Stopping the desktop made KDE's
crash reporter crash in a loop, and the rounds differed by up to 10%. Before
stopping the desktop, mask `drkonqi-coredump-launcher.socket` (`systemctl
--user mask --runtime --now`) and stop `app-org.kde.krdpserver.service`.

In that run Quixote sorted 100M rows in 179 s: it went to disk at a quarter of
its memory limit, although the rows would fit
(https://github.com/kenn-io/quixote/issues/1297). Upstream 0.8.0 lets a query
use up to half. With that merged, only Quixote was timed again, on the same
machine and under the same conditions: run 20270101T143151Z, merged into the
main run. The image differs from the one of the other tools only in the
quixote program. That sort takes 9.2 s now. Removing duplicates at 100M rows
still takes 20 s, against 8.6 s for DuckDB.
