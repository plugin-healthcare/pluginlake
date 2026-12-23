# Dashboard

pluginlake includes a Streamlit **datastation dashboard** for monitoring a single data station.

## Datastation dashboard

The datastation dashboard provides an operational view of one pluginlake instance.
It connects to the FastAPI API and displays pipeline status, data catalog contents, and ingestion tools.

### Pages

| Page | Description |
|------|-------------|
| **Introductie** | Dutch introduction explaining the platform concepts and architecture. |
| **Overview** | KPI cards (pipelines, runs, assets, datasets), asset table with layer and domain tags, recent runs, and data catalog grouped by medallion layer. |
| **Data Catalog** | Browse DuckLake schemas and tables, inspect column metadata and statistics. |
| **Pipelines** | Detailed view of Dagster asset groups and pipeline run history. |
| **OMOP** | OMOP CDM table statistics and row counts. |
| **FHIR** | FHIR resource statistics. |
| **Upload Data** | Upload OMOP CSV or FHIR NDJSON files through the API. |

### Running

In a node the dashboard is the console at `https://console.<domain>` (see the [Getting started](getting-started.md)).
For development:

```bash
just dev-up          # Starts all services including the dashboard
just dev-up-headless # Starts backend services only (no dashboard)
```

The dev dashboard is available at `http://localhost:8501`.

### Configuration

The dashboard loads `PLUGINLAKE_DASHBOARD_` settings once per Streamlit process. Restart the dashboard after changing its settings.

| Variable | Default | Description |
|----------|---------|-------------|
| `PLUGINLAKE_DASHBOARD_API_URL` | `http://pluginlake:8000` | Internal pluginlake API base URL |
| `PLUGINLAKE_DASHBOARD_API_TIMEOUT` | `30` | API request timeout in seconds |
| `PLUGINLAKE_DASHBOARD_API_KEY` | Unset | Optional API key; prefer mounting `/run/secrets/dashboard_api_key` |
| `PLUGINLAKE_DASHBOARD_DOMAIN` | `pluginlake.localhost` | Public base domain for sidebar links. A deployed node gets `[node] domain` through `just setup` |
| `PLUGINLAKE_DASHBOARD_DATASTATION_ID` | `ds-local-001` | Identifier shown in the sidebar |
| `PLUGINLAKE_DASHBOARD_DATASTATION_NAME` | `demo-1` | Display name shown in the sidebar |
| `PLUGINLAKE_DASHBOARD_ASSETS_DIR` | `/app/assets` | Directory containing the brand logo and introduction diagrams |
| `PLUGINLAKE_DASHBOARD_PAGE_TITLE` | `pluginlake` | Browser tab title |
| `PLUGINLAKE_DASHBOARD_PAGE_ICON` | `:hospital:` | Browser tab icon |

`DASHBOARD_HOST_PORT` is a development Compose port mapping, not an application setting; it keeps its name.
The dashboard image bundles the proxy's protected application registry at build time, without installing pluginlake core.
Rebuild the dashboard image when the registry changes. Links are filtered by the signed-in user's roles; there is no dashboard application-list override.

### Architecture

The dashboard code lives in `src/pluginlake-ui/datastation/`: `app.py` (entrypoint, navigation, sidebar), `client.py` (HTTP client), `config.py` (settings), `backend/` (data fetching), `components/` (reusable UI) and `pages/`.
All data flows through the FastAPI API.
The dashboard never accesses DuckLake or Dagster directly.
