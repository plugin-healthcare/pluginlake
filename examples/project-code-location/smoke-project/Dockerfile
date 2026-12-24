# syntax=docker/dockerfile:1

# Minimal child project image built on top of the generic `project-code-location`
# base target. Builds a wheel and installs it into /opt/pluginlake/project-packages
# without requiring root, a shell, or package installers in the final runtime image.

ARG BASE_IMAGE=pluginlake-project-code-location:local

FROM dhi.io/python:3.13-debian13-dev AS wheel-builder

COPY --from=dhi.io/uv:0-debian13-dev /usr/local/bin/uv /usr/local/bin/

WORKDIR /src
COPY pyproject.toml ./
COPY src/ src/

RUN uv build --wheel --out-dir /dist \
    && uv pip install --python "$(command -v python3)" --target /project-packages --no-deps /dist/*.whl

FROM ${BASE_IMAGE}

COPY --from=wheel-builder --chmod=755 /project-packages /opt/pluginlake/project-packages

ENV PLUGINLAKE_PROJECT_ID=smoke-project
