# syntax=docker/dockerfile:1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e

# Image `api`: gateway, Dagster code server, database init, identity bootstrap and groups hook.
# Base images are pinned by digest; Dependabot (docker ecosystem) proposes updates.
# The runtime runs as the non-root user 65532 on a read-only root filesystem
# (docs/guides/security.md), so everything it needs is put in place at build time.

# --- Build stage ---
FROM dhi.io/python:3.13-debian13-dev@sha256:cc070c5f483069c53e251a63d114f1f17af806f257a67c9106967247d3ee092a AS builder

COPY --from=dhi.io/uv:0-debian13-dev@sha256:e0f9b9c9bf4b95ddd229886777961a28ebbfd38fb00d96f2ae58eb2b843b1de6 /usr/local/bin/uv /usr/local/bin/uvx /usr/local/bin/

# Bytecode is compiled here: the read-only runtime cannot write .pyc files.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
RUN uv sync --frozen --no-dev --no-editable

# The runtime may use any host UID on a read-only filesystem. Preinstall DuckDB
# extensions under its HOME and make the cache readable for that UID.
RUN mkdir -p /opt/duckdb && HOME=/opt/duckdb /app/.venv/bin/python -c "import duckdb; c = duckdb.connect(); c.execute('INSTALL ducklake'); c.execute('INSTALL postgres')" \
    && chmod -R a+rX /opt/duckdb

# Mount point for the station's writable data directory.
RUN mkdir -p /app/.data

# --- Runtime stage ---
FROM dhi.io/python:3.13-debian13@sha256:953d20534e4db354421e84f2b83967031b0b224202c719ffbe7485851e9cef60

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /opt/duckdb /opt/duckdb
COPY --from=builder --chown=65532:65532 /app/.data /app/.data
COPY config/dagster/workspace.yaml /app/config/dagster/
COPY config/dagster/dagster.production.yaml /app/config/dagster/dagster.yaml

ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/opt/duckdb \
    DAGSTER_HOME=/app/config/dagster \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 65532:65532

EXPOSE 8000 4000

CMD ["python", "-m", "pluginlake"]
