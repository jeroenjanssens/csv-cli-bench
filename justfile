# csv-cli-bench: one command per step, `just all` for everything.
# Every step runs in the pinned container image; only Docker (or Podman) and
# `just` are needed on the host.

set positional-arguments

image := env("BENCH_IMAGE", "csv-cli-bench:dev")
memory := env("BENCH_MEMORY", "24g")
# Rootless Podman (Beast): BENCH_USER=0:0, the container's root is you on the host.
user := env("BENCH_USER", "$(id -u):$(id -g)")
host := env("BENCH_HOST", `hostname -s | tr '[:upper:]' '[:lower:]'`)
host_cpu := `(sysctl -n machdep.cpu.brand_string 2>/dev/null || lscpu | sed -n 's/^Model name: *//p' | head -n 1)`
dev_sizes := "100 1000 10000 100000"
all_sizes := "100 1000 10000 100000 1000000 10000000 100000000"

# Container run: no network, a hard memory limit without swap, the repo at /bench.
run := "docker run --rm --init --network none --memory " + memory + " --memory-swap " + memory + \
  " --user " + user + " -v " + justfile_directory() + ":/bench -w /bench" + \
  " -e BENCH_HOST=" + host + " -e 'BENCH_HOST_CPU=" + host_cpu + "' -e BENCH_IMAGE=$(docker image inspect --format '{{.Id}}' " + image + ")" + \
  " -e BENCH_GIT=$(git -C " + justfile_directory() + " rev-parse --short HEAD 2>/dev/null || echo none)"

default:
    @just --list

# Build the image with every tool pinned
build:
    docker build -f docker/Dockerfile -t {{image}} .

# Generate datasets (default: development sizes) and check their checksums
data *sizes:
    {{run}} {{image}} python -m datagen.generate --sizes {{ if sizes == "" { dev_sizes } else { sizes } }}
    {{run}} {{image}} python -m datagen.messy

# The messy-CSV check: validate every tool on CSV quirks (not timed)
messy *args:
    {{run}} {{image}} python -m bench.messy "$@"

# Run the benchmark; arguments go to bench/run.py (see `just bench --help`)
bench *args:
    {{run}} {{image}} python -m bench.run "$@"

# Rebuild summary.csv and measurements.parquet for a results directory
collect dir:
    {{run}} {{image}} python -m bench.collect "$1"

# Figures (report/figures), dashboard data and the README table, from the latest run (or DIR)
report *dir:
    uv run --group report python -m report.figures {{dir}}

# Render the interactive dashboard to report/_site/dashboard.html
dashboard: report
    cd report && quarto render dashboard.qmd

# Serve the dashboard locally
serve: dashboard
    cd report/_site && python3 -m http.server 8000

# Unit tests (on the host, with uv)
test *args:
    uv run --group dev pytest -q {{args}}

# Validate every command on small data, without timing (what CI runs)
validate:
    just data 100 1000
    just bench --sizes 100 1000 --rounds 0
    just messy

# Replace some tools' cells in a run with a rerun: just merge MAIN OTHER --tools frawk
merge main other *args:
    {{run}} {{image}} python -m bench.merge "$@"

# A shell in the container
shell:
    docker run --rm -it --init --network none --memory {{memory}} --memory-swap {{memory}} -v {{justfile_directory()}}:/bench -w /bench {{image}} bash

# Small and fast: development sizes, one round
quick: build data
    just bench --sizes {{dev_sizes}} --rounds 1 --cell-budget 5 --min-runs 3
    just messy

# Everything: build, generate every size, validate and time every cell
all: build
    just data {{all_sizes}}
    # Large sizes (10M+): 1 round, one thread only up to 10M, one timed run
    # when a run takes over a minute (the defaults of bench/run.py).
    just bench --sizes {{all_sizes}}
    just messy
