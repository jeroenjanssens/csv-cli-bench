# csv-cli-bench image: every tool under test, hyperfine, and the Python
# environment for the generator, validator and orchestrator. Build from the
# repo root:  docker build -f docker/Dockerfile -t csv-cli-bench .
#
# Pinning: base images by digest, downloads by sha256 (docker/*.lock), apt
# packages from a dated Ubuntu snapshot, Python packages by uv.lock or by
# date (--exclude-newer), R packages by date (IR_EXCLUDE_NEWER).

ARG UBUNTU=ubuntu:26.04@sha256:2431ef40ba297198424288808116592542a461063c4abe97e2bbe048582b8d49
# rust:slim = Rust 1.100.1
ARG RUST=rust:slim@sha256:391b75c3f92c9be38199a8c5b93a4e05394f1b33e288aac99f327706f918a578
# Ubuntu 22.04 still packages LLVM 12, which frawk's LLVM backend needs.
ARG JAMMY=ubuntu:22.04@sha256:b000e69a50ff940390233025e7a337fb8469b509e2334fa4d018ac30f3e18cdb
ARG SNAPSHOT=20261201T000000Z
ARG PACKAGES_DATE=2026-12-01

# ---- Downloads: pinned release binaries, verified -----------------------------
FROM ${UBUNTU} AS fetch
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl unzip \
 && rm -rf /var/lib/apt/lists/*
COPY docker/tools.lock docker/infra.lock docker/r.lock docker/fetch.sh /build/
RUN /build/fetch.sh /build/tools.lock /opt/tools/bin "${TARGETARCH}" \
 && /build/fetch.sh /build/infra.lock /opt/infra/bin "${TARGETARCH}" \
 && /build/fetch.sh /build/r.lock /opt/r "${TARGETARCH}"

# ---- Built from source: tools without (current) release binaries ------------
FROM ${RUST} AS rust
# make: frawk's jemalloc builds with it.
RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*
# xsv 0.13.0 (2018) with its own Cargo.lock; there is no arm64 release binary.
RUN cargo install xsv --version 0.13.0 --locked --root /opt/rust
# DataFusion's CLI is distributed through crates.io only. The published crate does not
# carry the release profile of DataFusion's workspace (LTO, one codegen unit), so set it.
RUN CARGO_PROFILE_RELEASE_LTO=true CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1 \
    cargo install datafusion-cli --version 56.1.0 --locked --root /opt/rust

# ---- frawk, with its LLVM backend ---------------------------------------------
# frawk 0.4.8 (2023) needs LLVM 12 (llvm-sys 120). Ubuntu 22.04 still has it,
# and has the same libffi (8) as the final image. LLVM is linked statically.
FROM ${JAMMY} AS frawk
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl build-essential llvm-12-dev libffi-dev zlib1g-dev libtinfo-dev libxml2-dev \
 && rm -rf /var/lib/apt/lists/*
# Rust 1.91.1: the newest Rust with which frawk's compiled backends work.
# From 1.92 on, Cranelift and LLVM both panic looking up frawk's intrinsics
# (tested 1.74 to 1.100, 2026-12-03). Newer Rust makes frawk's own runtime
# faster, so the newest working version is the fair one.
ARG FRAWK_RUST=1.91.1
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain "${FRAWK_RUST}"
ENV PATH=/root/.cargo/bin:$PATH LLVM_SYS_120_PREFIX=/usr/lib/llvm-12
# llvm-config's static link line names Polly, which Ubuntu 22.04 doesn't ship
# for LLVM 12, and which frawk doesn't use: empty archives satisfy the linker.
RUN for l in Polly PollyISL; do [ -e /usr/lib/llvm-12/lib/lib$l.a ] || ar rcs /usr/lib/llvm-12/lib/lib$l.a; done
# allow_avx2 is x86-64 only. No `unstable` (that needs a nightly compiler).
RUN features="use_jemalloc,llvm_backend"; [ "$TARGETARCH" = amd64 ] && features="$features,allow_avx2"; \
    cargo install frawk --version 0.4.8 --locked --no-default-features --features "$features" --root /opt/frawk \
 && ldd /opt/frawk/bin/frawk

# ---- zsv, from source (release binaries are amd64 only) -----------------------
FROM ${UBUNTU} AS zsv
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl build-essential \
 && rm -rf /var/lib/apt/lists/*
# Tag v1.4.4 = commit 4c746e799b252c206fc8972d7bff048f90c01ab6
# --arch: zsv's configure defaults to -march=native, which ties the binary to
# the CPU that built the image (a cached layer then crashes elsewhere with
# "Illegal instruction"). x86-64-v3 (AVX2) on amd64, as frawk's allow_avx2;
# no -march on arm64, as the release binaries of the other tools.
RUN arch=none; [ "$TARGETARCH" = amd64 ] && arch=x86-64-v3; \
    curl -fsSL https://github.com/liquidaty/zsv/archive/4c746e799b252c206fc8972d7bff048f90c01ab6.tar.gz | tar xz -C /tmp \
 && cd /tmp/zsv-* && ./configure --prefix=/opt/zsv --arch="$arch" \
 # zsv takes its version from git, and an archive has none: give it the tag's.
 && make install VERSION=1.4.4

# ---- Quixote, from source (no release has the quixote program yet) ------------
FROM ${UBUNTU} AS quixote
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl g++ cmake ninja-build \
 && rm -rf /var/lib/apt/lists/*
# Branch feature/csv-cli of jeroenjanssens/quixote; pin a release of kenn-io/quixote once one has the program.
# Release, as the wheels are built; CSV only, which is all the tasks read.
RUN curl -fsSL https://github.com/jeroenjanssens/quixote/archive/ff8428cc6dd6573dadcd5a0a8f29f6b5d3a7eef0.tar.gz | tar xz -C /tmp \
 && cmake -S /tmp/quixote-* -B /tmp/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
      -DQUIXOTE_BUILD_ADBC=OFF -DQUIXOTE_BUILD_PARQUET=OFF \
 && cmake --build /tmp/build --target quixote_cli \
 && install -D /tmp/build/quixote /opt/quixote/bin/quixote \
 && /opt/quixote/bin/quixote -c "SELECT 1 AS one"

# ---- Python: the harness environment (uv.lock) and Python tools --------------
FROM ${UBUNTU} AS python
ARG PACKAGES_DATE
COPY --from=fetch /opt/infra/bin/uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_TOOL_DIR=/opt/uv-tools \
    UV_TOOL_BIN_DIR=/opt/uv-tools/bin \
    UV_PYTHON=3.14.10 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock .python-version /build/
RUN cd /build && uv python install "${UV_PYTHON}" && uv sync --locked --no-install-project
RUN uv tool install --exclude-newer "${PACKAGES_DATE}" csvkit==2.2.0 \
 && uv tool install --exclude-newer "${PACKAGES_DATE}" visidata==3.5 \
 && uv tool install --exclude-newer "${PACKAGES_DATE}" sqlite-utils==4.2.2

# ---- Final image ------------------------------------------------------------
FROM ${UBUNTU}
# Links the published image (ghcr.io) to the repository.
LABEL org.opencontainers.image.source=https://github.com/jeroenjanssens/csv-cli-bench
ARG SNAPSHOT
ARG PACKAGES_DATE
# System packages from the Ubuntu snapshot of ${SNAPSHOT}: the AWKs and the
# Unix tools (GNU coreutils with a gnu prefix next to the default uutils, and
# BusyBox), ICU for PowerShell, plus what R and its package installs need.
# ca-certificates comes from the snapshot too: from the live archive it pulls
# in a newer libssl than the snapshot's libssl-dev accepts. The image has no
# CA certificates before that, so that one step skips TLS peer verification;
# apt still checks the signed Release files and every package's hash.
RUN apt-get update --snapshot "${SNAPSHOT}" -o Acquire::https::Verify-Peer=false \
 && apt-get install -y --no-install-recommends --snapshot "${SNAPSHOT}" -o Acquire::https::Verify-Peer=false ca-certificates \
 && apt-get install -y --no-install-recommends --snapshot "${SNAPSHOT}" \
      gawk mawk original-awk busybox gnu-coreutils curl sqlite3 datamash libwayland-client0 libicu78 \
      build-essential pkg-config libcurl4-openssl-dev libssl-dev \
 && rm -rf /var/lib/apt/lists/*
COPY --from=fetch /opt/r/*.deb /tmp/r/
RUN apt-get update --snapshot "${SNAPSHOT}" \
 && apt-get install -y --no-install-recommends --snapshot "${SNAPSHOT}" /tmp/r/*.deb \
 && rm -rf /var/lib/apt/lists/* /tmp/r \
 && ln -s /opt/R/4.6.2/bin/R /usr/local/bin/R \
 && ln -s /opt/R/4.6.2/bin/Rscript /usr/local/bin/Rscript
COPY --from=fetch /opt/tools/bin /opt/tools/bin
COPY --from=fetch /opt/tools/lib /opt/tools/lib
COPY --from=fetch /opt/infra/bin/hyperfine /opt/infra/bin/hyperfine
COPY --from=fetch /opt/r/ir /opt/r/rig /opt/infra/bin/
COPY --from=rust /opt/rust/bin/xsv /opt/rust/bin/datafusion-cli /opt/tools/bin/
COPY --from=frawk /opt/frawk/bin/frawk /opt/tools/bin/frawk
COPY --from=zsv /opt/zsv/bin/zsv /opt/tools/bin/zsv
COPY --from=quixote /opt/quixote/bin/quixote /opt/tools/bin/quixote
COPY --from=python /opt/python /opt/python
COPY --from=python /opt/venv /opt/venv
COPY --from=python /opt/uv-tools /opt/uv-tools
COPY docker/tools.lock docker/infra.lock docker/r.lock /opt/tools/

# rush, an ir tool, with the R packages it uses, as of ${PACKAGES_DATE}. The
# tool store and caches live in the image, so runs need no network.
# RENV_PATHS_ROOT: renv's package cache (the tool library links into it) must
# not be in /root, which other users can't read.
# IR_LATEST_RESOLUTION_MAX_AGE_SECONDS: ir resolves "the latest version" again once
# its cached resolution is older than this, which needs the network that runs don't
# have. IR_EXCLUDE_NEWER pins "latest" to a date, so the cached one stays correct.
ENV IR_LATEST_RESOLUTION_MAX_AGE_SECONDS=3153600000 \
    IR_EXCLUDE_NEWER=${PACKAGES_DATE} \
    IR_TOOL_STORE_DIR=/opt/ir/tools \
    IR_CACHE_DIR=/opt/ir/cache \
    RENV_PATHS_ROOT=/opt/ir/renv
# MAKEFLAGS: packages without a binary for this platform (all of them on
# arm64) compile from source. In parallel, but at most one compiler per 3 GB
# of memory: DuckDB's compiler needs a few GB each.
RUN j=$(awk '/MemTotal/ { print int($2 / 3145728) }' /proc/meminfo); n=$(nproc); \
    [ "$j" -gt "$n" ] && j=$n; [ "$j" -lt 1 ] && j=1; export MAKEFLAGS="-j$j" \
 && PATH=/opt/infra/bin:$PATH ir tool install --bin-dir /opt/tools/bin \
      --with dplyr --with readr --with data.table --with duckdb --with DBI \
      github::jeroenjanssens/rush@v0.3.0
# Run rush once per kind of command, so its script environments are cached.
# (ir selects R with rig, which finds the R in /opt/R.)
RUN export PATH=/opt/tools/bin:/opt/infra/bin:$PATH && rig list \
 && printf 'x,y\n1,a\n2,b\n' > /tmp/warm.csv && cd /tmp \
 && rush run '1' && rush run 'nrow(df)' warm.csv \
 && rush run 'dplyr::filter(df, x > 1)' warm.csv \
 && rush run -l data.table 'fread("warm.csv")[x > 1]' \
 && rush sql "SELECT 1 AS one" && rush sql "SELECT * FROM warm" warm.csv \
 && rm /tmp/warm.csv \
 && chmod -R a+rwX /opt/ir

ENV PATH=/opt/tools/bin:/opt/uv-tools/bin:/opt/infra/bin:/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LC_ALL=C.UTF-8 \
    HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /bench
