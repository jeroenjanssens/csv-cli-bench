# To do

Open items after the full run on the Intel Core i9-14900K
(`results/jeroenjanssens/intel-core-i9-14900k-2ebbe6/20261207T214325Z`, completed 2026-12-15).

## Results

- **Rerun the rush tools** (rush run dplyr, rush run data.table, rush SQL).
  Their cells failed at 1M rows because ir's cached package resolutions had
  aged and the container has no network. Fixed in c5284cd
  (`IR_LATEST_RESOLUTION_MAX_AGE_SECONDS`), but not rerun yet. Needed: every
  size up to 1M for all tasks, then 10M and 100M. Merge each into the main
  run with `just merge`. Then remove them from `report/site-hidden-tools.txt`
  and rebuild with `just report`.

- **Rerun zsv and zsv sql with the portable build.** zsv's configure
  compiled it with `-march=native`, so the published run measured a zsv tuned
  for the i9-14900K, while the other tools are generic builds. The
  Dockerfile now builds it for x86-64-v3 (AVX2), which also fixes CI's
  "Illegal instruction" crashes (a cached zsv from one runner's CPU ran on
  another). Needed: a new image (`just build`, push, docker/image.ref), then
  zsv and zsv-sql at every size, merged with `just merge`.

## Harness

- **Faster validation above 1M rows.** `bench/compare_large.py` reads a
  tool's output into DuckDB with `threads = 1`, to keep the row order. With
  `preserve_insertion_order = true` DuckDB keeps it with more threads too.
  At 100M rows the comparison took 2 to 3 minutes per cell, about 16 of the
  25.5 hours of validation; the tools themselves took about 9. Check with
  the differential test in `tests/test_compare.py` that verdicts and the
  file-order check don't change.
- **Piped commands report the wrong reason when they fail.** A pipe's exit
  status is that of its last command, so when an earlier command is killed
  (out of memory) the cell looks like a successful run with incomplete
  output. Example: csvtk's large join at 100M rows (`csvtk join | csvtk cut`)
  gave "wrong: 0 rows" where `join` most likely ran out of memory (6.1 GB at
  10M rows). Options: `set -o pipefail` in the `sh -c` commands (check that
  the image's `sh` supports it), or let the harness look at every process
  of the pipe.

## Repository and CI

- **Make the container image public.** The package
  `ghcr.io/jeroenjanssens/csv-cli-bench` is still private, so `just pull`
  only works when logged in. GitHub, Packages, csv-cli-bench, Package
  settings, Change visibility.

## Decisions

- **The WSL2 results**
  (`results/jeroenjanssens/intel-core-i9-14900k-c6eaaf`, 8,710 files, the
  same machine under Windows): keep them in the repository or remove them.
  They are not published on the site.
