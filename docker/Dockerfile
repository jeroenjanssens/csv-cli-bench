# csv-cli-bench image: every tool under test, hyperfine, and the Python
# environment for the generator, validator and orchestrator. Build from the
# repo root:  docker build -f docker/Dockerfile -t csv-cli-bench .

ARG UBUNTU=ubuntu:26.04@sha256:2431ef40ba297198424288808116592542a461063c4abe97e2bbe048582b8d49
# ---- Stage 1: download and verify the pinned release binaries -------------
FROM ${UBUNTU} AS fetch
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl unzip \
 && rm -rf /var/lib/apt/lists/*
COPY docker/tools.lock docker/infra.lock docker/fetch.sh /build/
RUN /build/fetch.sh /build/tools.lock /opt/tools/bin "${TARGETARCH}" \
 && /build/fetch.sh /build/infra.lock /opt/infra/bin "${TARGETARCH}"

# ---- Stage 2: Python environment (pinned interpreter + uv.lock) ------------
# uv is the glibc build: the static musl build can't resolve DNS in some VMs.
FROM ${UBUNTU} AS python
COPY --from=fetch /opt/infra/bin/uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=3.14.10 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock .python-version /build/
RUN cd /build && uv python install "${UV_PYTHON}" && uv sync --locked --no-install-project

# ---- Final image ------------------------------------------------------------
FROM ${UBUNTU}
COPY --from=fetch /opt/tools/bin /opt/tools/bin
COPY --from=fetch /opt/infra/bin/hyperfine /opt/infra/bin/hyperfine
COPY docker/infra.lock /opt/tools/infra.lock
COPY --from=python /opt/python /opt/python
COPY --from=python /opt/venv /opt/venv
COPY docker/tools.lock /opt/tools/tools.lock
ENV PATH=/opt/tools/bin:/opt/infra/bin:/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LC_ALL=C.UTF-8 \
    HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /bench
