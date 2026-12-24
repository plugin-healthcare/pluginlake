# syntax=docker/dockerfile:1

# Dev Dockerfile for the pluginlake Streamlit datastation dashboard (hot reload).

FROM dhi.io/python:3.13-debian13-dev

COPY --from=dhi.io/uv:0-debian13-dev /usr/local/bin/uv /usr/local/bin/uvx /usr/local/bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --only-group dashboard

COPY src/pluginlake/deploy/applications.py /app/src/pluginlake/deploy/applications.py
COPY src/pluginlake/utils/settings_sources.py /app/src/pluginlake/utils/settings_sources.py
COPY src/pluginlake-ui/datastation/ /app/src/pluginlake-ui/datastation/
COPY assets/ /app/assets/
COPY .streamlit/ /app/.streamlit/

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/src \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_RUN_ON_SAVE=true

EXPOSE 8501

CMD ["streamlit", "run", "src/pluginlake-ui/datastation/app.py"]
