# csv-cli-bench: one command per step, `just all` for everything.
# Every step runs in the pinned container image; only Docker (or Podman) and
# `just` are needed on the host.

set positional-arguments

image := env("BENCH_IMAGE", "csv-cli-bench:dev")
# Docker, or Podman where there is no docker command.
engine := env("BENCH_ENGINE", `command -v docker >/dev/null 2>&1 && echo docker || echo podman`)
memory := env("BENCH_MEMORY", "24g")
# Under rootless Podman the container's root is you on the host (0:0); otherwise your own IDs.
user := env("BENCH_USER", `[ "$(podman info --format '{{.Host.Security.Rootless}}' 2>/dev/null)" = true ] && ! command -v docker >/dev/null 2>&1 && echo 0:0 || echo "$(id -u):$(id -g)"`)
host_cpu := `(sysctl -n machdep.cpu.brand_string 2>/dev/null || lscpu | sed -n 's/^Model name: *//p' | head -n 1)`
# What only the host knows, for machine.json (bench/machine.py): its OS, model,
# memory (a VM on macOS has less) and the container runtime.
host_os := `if command -v sw_vers >/dev/null; then echo "$(sw_vers -productName) $(sw_vers -productVersion) ($(sw_vers -buildVersion))"; else . /etc/os-release && echo "$PRETTY_NAME"; fi`
host_model := `sysctl -n hw.model 2>/dev/null || cat /sys/class/dmi/id/product_name 2>/dev/null || true`
host_memory := `sysctl -n hw.memsize 2>/dev/null || awk '/^MemTotal/ { printf "%d", $2 * 1024 }' /proc/meminfo`
runtime := `(docker --version || podman --version) 2>/dev/null || true`
dev_sizes := "100 1000 10000 100000"
all_sizes := "100 1000 10000 100000 1000000 10000000 100000000"

# Results go to results/<github user>/<machine>/. The user is BENCH_GITHUB, or
# whoever the GitHub CLI (gh) is logged in as, or "anonymous"; the machine is
# BENCH_MACHINE, or a name from its hardware. No hostname is recorded.
# Container run: no network, a hard memory limit without swap, the repo at /bench.
run := engine + " run --rm --init --network none --memory " + memory + " --memory-swap " + memory + \
  " --user " + user + " -v " + justfile_directory() + ":/bench -w /bench" + \
  " -e BENCH_GITHUB=${BENCH_GITHUB:-$(gh config get -h github.com user 2>/dev/null)} -e BENCH_MACHINE" + \
  " -e 'BENCH_HOST_CPU=" + host_cpu + "' -e 'BENCH_HOST_OS=" + host_os + "'" + \
  " -e 'BENCH_HOST_MODEL=" + host_model + "' -e BENCH_HOST_MEMORY=" + host_memory + " -e 'BENCH_RUNTIME=" + runtime + "'" + \
  " -e BENCH_IMAGE=$(" + engine + " image inspect --format '{{.Id}}' " + image + ")" + \
  " -e BENCH_GIT=$(git -C " + justfile_directory() + " rev-parse --short HEAD 2>/dev/null || echo none)"

default:
    @just --list

# Get the published image (docker/image.ref, pinned by digest): exactly what the published results used
pull:
    {{engine}} pull "$(cat docker/image.ref)"
    {{engine}} tag "$(cat docker/image.ref)" {{image}}

# Build the image from docker/Dockerfile instead, with every tool pinned
build:
    {{engine}} build -f docker/Dockerfile -t {{image}} .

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

# The site's data, and from that the figures and the README, for the runs in report/site-runs.txt (or DIR); CI checks that they are current
report *dir:
    uv run --group report python -m report.site {{dir}}
    uv run --group report python -m report.figures
    uv run --group report python -m report.readme

# The results site (site/): build its data and serve it at http://localhost:8000
serve: report
    cd site && python3 -m http.server 8000

# The machine's hardware, OS and settings, as every run records them (machine.json)
machine:
    {{run}} {{image}} python -m bench.machine

# Unit tests (on the host, with uv)
test *args:
    uv run --group dev --group report pytest -q {{args}}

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
    {{engine}} run --rm -it --init --network none --memory {{memory}} --memory-swap {{memory}} -v {{justfile_directory()}}:/bench -w /bench {{image}} bash

# Small and fast: development sizes, one round
quick: pull data
    just bench --sizes {{dev_sizes}} --rounds 1 --cell-budget 5 --min-runs 3
    just messy

# Everything: pull, generate every size, validate and time every cell
all: pull
    just data {{all_sizes}}
    # Large sizes (10M+): 1 round, one thread only up to 10M, one timed run
    # when a run takes over a minute (the defaults of bench/run.py).
    just bench --sizes {{all_sizes}}
    just messy
