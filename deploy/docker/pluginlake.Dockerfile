# syntax=docker/dockerfile:1

# Dockerfile for pluginlake (FastAPI + dagster code-server).
# Both services use the same image with different commands.

# --- Build stage ---
FROM dhi.io/python:3.13-debian13-dev AS builder

COPY --from=dhi.io/uv:0-debian13-dev /usr/local/bin/uv /usr/local/bin/uvx /usr/local/bin/

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
RUN uv sync --frozen --no-dev

# DuckDB extensions are installed at build time, so the read-only container never downloads them at runtime.
RUN mkdir -p /opt/duckdb /opt/pluginlake/project-packages \
    && echo "/opt/pluginlake/project-packages" > /opt/pluginlake/pluginlake_project.pth \
    && HOME=/opt/duckdb /app/.venv/bin/python -c "import duckdb; c = duckdb.connect(); c.execute('INSTALL ducklake'); c.execute('INSTALL postgres')"

# --- Shared runtime base ---
FROM dhi.io/python:3.13-debian13 AS runtime-base

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY --from=builder --chmod=755 /opt/duckdb /opt/duckdb

# The container runs as the host user and HOME holds the installed DuckDB extensions.
ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/opt/duckdb

# --- Named build target: generic project code-location base image ---
# Child project images install their wheel into /opt/pluginlake/project-packages
# and set PLUGINLAKE_PROJECT_ID (plus optional PLUGINLAKE_PROJECT_MODULE).
FROM runtime-base AS project-code-location

COPY --from=builder --chmod=755 /opt/pluginlake/project-packages /opt/pluginlake/project-packages
COPY --from=builder --chmod=644 /opt/pluginlake/pluginlake_project.pth /app/.venv/lib/python3.13/site-packages/pluginlake_project.pth

ENV PLUGINLAKE_PROJECT_WORKDIR=/var/lib/pluginlake/project \
    PLUGINLAKE_PROJECT_GRPC_HOST=0.0.0.0 \
    PLUGINLAKE_PROJECT_GRPC_PORT=4000

USER 65532:65532
EXPOSE 4000

ENTRYPOINT ["python", "-m", "pluginlake.deploy.project_runtime"]
CMD []

# --- Default runtime stage (core services: FastAPI, dagster-code-server, db-init, setup) ---
FROM runtime-base AS runtime
