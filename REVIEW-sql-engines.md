# Review of the SQL engines' commands

By another model (Claude Opus 5.5) on 2026-12-31, before the results of Quixote were published. What came of each proposal, measured on the i9-14900K at 10M rows, 3 runs, warm page cache, default threads, `powersave` governor; 252 of 252 cells of the changed commands are right at 1K and 1M rows:

| Proposal | Result | Decision |
|---|---|---|
| DuckDB: write with `COPY` instead of `-csv` | sort 5,925 → 871 ms, derive 6,815 → 621 ms, select 1,391 → 348 ms, count unchanged | adopted for all tasks |
| DataFusion: build with LTO and one codegen unit | 4 to 17% faster | adopted |
| DuckDB: `preserve_insertion_order = false` as well | select 348 → 290 ms, within 7% either way elsewhere | not adopted: a tuned setting, and tools run with their defaults |
| DataFusion: write with `COPY` to `/dev/stdout` | fails: "Error encountered while finalizing writes" | not possible |
| DataFusion: no file ranges for `t02_head` | not measured | not adopted: a setting for one task; `tools/datafusion.toml` says why the answer is wrong |
| Quixote without its 1 MiB pipe | derive 450 → 588 ms, select 165 → 187 ms, sort 863 → 910 ms, others within 5% | kept, and said here: the program asks Linux for a larger pipe when stdout is one, and the harness reads from a pipe |
| Quixote's memory limit in a container | it follows the container's limit (checked at 1, 2, 3 and 48 GB) | nothing to do |

To know when reading the results: Quixote's program is built from a branch of a fork that belongs to the author of this benchmark, not from a release.

The review as it was given:

## How the DuckDB, Polars CLI and DataFusion CLI commands are set up, and what Quixote gets that they don't

I read PLAN.md, tools/README.md, the Dockerfile, the four TOML files and tasks/tasks.toml, and checked the docs. I changed no files.

Two things I couldn't check, so take the related points as guesses:
- **Quixote's source:** without a shell I couldn't confirm that the local checkout matches the pinned commit `9eba54f`.
- **Polars CLI 0.10 flags:** I couldn't get the full `--help` text.

### DuckDB (2.0.1, the official release binary)

**1. Output goes through the shell's `-csv` display mode.** That path formats one row at a time. DuckDB's CLI docs show the other route: `COPY (…) TO '/dev/stdout' WITH (FORMAT csv, HEADER)` ([CLI overview](https://duckdb.org/docs/2.0/clients/cli/overview.html)). It uses DuckDB's CSV writer, which I believe writes in parallel. I haven't verified that for 2.0.1, so measure it.
- **Why it might matter:** at 100M rows DuckDB takes 61 s for the numeric sort, against 8.4 s for clickhouse-local. A gap that size points at output, not the sort.
- **Tasks it affects:** those with large output: t03, t04, t05, t06, t08, t09, t10, t19, t20, t23, t24, t27, t28, t31.
- **Is it idiomatic?** Yes, it's a documented pattern, though less common than `-csv`. It doesn't hand DuckDB the schema or tune it to the data.
- **Check before adopting:** COPY writes NULL as an empty field and quotes values the same way, but the validator should confirm that.

**2. `SET preserve_insertion_order = false`.** It's `true` by default. Turning it off lets DuckDB reorder results that have no ORDER BY ([order preservation](https://duckdb.org/docs/2.0/sql/dialect/order_preservation.html), [tuning guide](https://duckdb.org/docs/2.0/guides/performance/how_to_tune_workloads.html)).
- **Tasks it affects:** t03, t04, t05, t06, t08, t19, t20, t23, t24, t27, t28. Every one accepts any row order.
- **Why it might be faster:** the docs only promise lower memory, not speed. I'm unsure whether it changes the time.
- **Is it idiomatic?** The docs recommend it, but only for jobs larger than memory. Using it here would be a tuned setting, not a default, and should be labelled that way.

**Rejected for DuckDB:**
- **Startup file:** `~/.duckdbrc` is `/tmp/.duckdbrc` in the image (because `HOME=/tmp`), and it doesn't exist. `-no-init` would save nothing.
- **Extension autoloading:** every function used (`regexp_matches`, `year`, `split_part`, the gzip CSV reader) is built into the core.
- **Threads:** the tuning guide warns about too many threads with hyperthreading, but capping them would be tuning to this machine.
- **Memory limit:** the default is 80%, and nothing ran out of memory.

### Polars CLI (0.10.0, the PyPI wheel)

**1.** `--format csv` is right. The default preview format stops early, which breaks the contract ([PR #31115](https://github.com/pola-rs/polars/pull/31115)).

**2.** The 0.10.0 release notes say SQL now uses the streaming engine by default (#28973, [releases](https://github.com/pola-rs/polars/releases)). So there's no engine flag to add, and I found no `--engine` option. [PyPI](https://pypi.org/project/polars-cli/) lists only `-c`, `-f` and `--format`.

**3.** One-thread mode uses `POLARS_MAX_THREADS=1`, which is correct.

**4.** I couldn't confirm which allocator the wheel's binary uses, or which CPU level it targets. If it isn't jemalloc or mimalloc on Linux, a Polars author would raise that. It's a build question, not a command question.

I have nothing to propose for Polars: its commands are already what its docs show. Its long tail with default threads is a scheduling effect on the hybrid CPU, not a command problem.

### DataFusion CLI (56.0.0, `cargo install`)

*The review was done with 56.0.0. The benchmark uses 56.1.0 since 2026-12-31, with the same build settings.*

**1. Build flags: the strongest point for DataFusion.**
- DataFusion's workspace `Cargo.toml` sets `[profile.release] lto = true, codegen-units = 1` ([Cargo.toml](https://raw.githubusercontent.com/apache/datafusion/56.0.0/Cargo.toml)).
- `cargo install datafusion-cli` builds the published crate, which doesn't carry the workspace's profile. So the image's binary has no LTO and 16 codegen units.
- `cargo install` is the install the docs recommend ([installation](https://datafusion.apache.org/user-guide/cli/installation.html)), so this is what an ordinary user gets. The fair options are to measure both builds, or to build the way the project's own release profile intends:

```
CARGO_PROFILE_RELEASE_LTO=true CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1 cargo install datafusion-cli --version 56.0.0 --locked
```

- **Tasks it affects:** all of them.
- **Allocator:** mimalloc is a dependency of the CLI ([datafusion-cli Cargo.toml](https://raw.githubusercontent.com/apache/datafusion/56.0.0/datafusion-cli/Cargo.toml)), so that part is fine.

**2. t02 (head) is marked wrong with default threads.** DataFusion splits a file of 1 MiB or more into byte ranges and reads them in parallel (`repartition_file_scans` is `true` by default, [configs](https://datafusion.apache.org/user-guide/configs.html)), so `LIMIT 10` returns whichever rows come first. The documented switch turns that off:

```
env DATAFUSION_OPTIMIZER_REPARTITION_FILE_SCANS=false datafusion-cli --quiet --format csv --command "SELECT * FROM '{{data}}' LIMIT 10"
```

- **Does the variable work?** One-thread mode already works through `DATAFUSION_EXECUTION_TARGET_PARTITIONS`, so the CLI reads these variables.
- **Is it fair?** It's a setting for this task only, so it's tuning. A DataFusion author would ask for it; a neutral reviewer could say the wrong answer is DataFusion's real behaviour. If you adopt it, label it.

**3. `--maxrows`** (default 40) only applies to the table format, so CSV output isn't cut short ([usage](https://datafusion.apache.org/user-guide/cli/usage.html)). `~/.datafusionrc` doesn't exist in the image.

**4. Possible output bottleneck.** The 34.5 s numeric sort suggests a single-threaded CSV writer after the merge. `COPY (…) TO '/dev/stdout' STORED AS CSV` might write in parallel, but I don't know whether DataFusion supports writing to `/dev/stdout`. Treat it as a guess and measure.

**Rejected for DataFusion:**
- `--batch-size`, `-m`, `--mem-pool-type`: these would be tuning, and there is no memory limit by default anyway.
- Giving it the schema by hand: tuning to the data.

### Quixote: advantages the others don't have

1. **A bigger pipe.**
   - At startup Quixote calls `fcntl(1, F_SETPIPE_SZ, 1 << 20)`, which grows the stdout pipe from 64 KiB to 1 MiB (`src/cli/main.cc:396`).
   - Timed runs write into exactly such a pipe (`--output=pipe`), so on the large-output tasks Quixote blocks on a full pipe far less often. As far as I know, none of the other three tools does this.
   - It's a real engineering choice that helps real pipelines too, but it interacts directly with how this benchmark measures. Measure Quixote with and without it, or disclose it.
2. **No teardown.** It exits with `std::_Exit` without shutting down its runtime (`main.cc:262-291`), which saves time on every task, and most at small sizes. DuckDB tears down its database instance. Legitimate, but worth stating on the startup task (t00).
3. **Who built it, and from what.**
   - The binary comes from a branch on the benchmark author's own fork (`jeroenjanssens/quixote`, `feature/csv-cli`), built from source.
   - PLAN.md §7 asks for official release artifacts. DuckDB and Polars get release binaries; DataFusion gets the non-LTO build described above.
   - Quixote's per-file AVX2 kernels look like normal runtime dispatch, not `-march=native`, so there's no build-flag advantage.
   - The bigger issue is independence: the person who runs the benchmark wrote the CLI. Disclose that, and ask a Quixote maintainer to review the setup, as you plan for the other tools.
4. **Memory limit, possibly a disadvantage.** Quixote's default memory limit is "80% of the host's". If it reads host memory (62 GB) rather than the container's 48 GB limit, it could be killed for running out of memory instead of spilling to disk. I haven't verified which it reads.
5. **No unfair advantage:** CSV output is its default rather than a flag, its SQL dialect matches DuckDB's, and it has no extra environment variables.

### Ranked: worth measuring

1. **DuckDB:** write output with COPY, on the large-output tasks.
   `duckdb -c "COPY (SELECT * FROM '{{data}}' ORDER BY v_float DESC) TO '/dev/stdout' (FORMAT csv, HEADER)"`
2. **DataFusion:** build with LTO and one codegen unit; affects all tasks.
   `CARGO_PROFILE_RELEASE_LTO=true CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1 cargo install datafusion-cli --version 56.0.0 --locked`
3. **Quixote:** check how much the bigger pipe gives it, on the large-output tasks: rebuild without the `F_SETPIPE_SZ` call and compare.
4. **DuckDB:** stop preserving order, on the any-order tasks.
   `duckdb -csv -c "SET preserve_insertion_order = false; SELECT id, email FROM '{{data}}'"`
5. **DataFusion:** correct head with default threads, for t02 only.
   `env DATAFUSION_OPTIMIZER_REPARTITION_FILE_SCANS=false datafusion-cli --quiet --format csv --command "SELECT * FROM '{{data}}' LIMIT 10"`
6. **DataFusion:** write output with COPY; a guess, as noted above.
   `datafusion-cli --quiet --command "COPY (SELECT * FROM '{{data}}' ORDER BY v_float DESC) TO '/dev/stdout' STORED AS CSV"`

### Rejected

- **Polars engine or format changes:** streaming is already the default, `--format csv` is required by the contract, and I found no other flags.
- **Thread caps for the hybrid CPU:** tuning to this machine.
- **Explicit schemas or a larger inference sample:** tuning to the data, and inference already gets it right.
- **`-no-init`, startup files, extension autoloading:** nothing to gain in this image.
- **Memory-limit flags:** none of the three ran out of memory, and their defaults already allow most of memory.
