# pluginlake

Federated datalake for data stations.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) — package manager
- [just](https://github.com/casey/just) — task runner
- [Docker](https://www.docker.com/) — for containerized dev/prod setups

## Quickstart

```bash
git clone https://github.com/plugin-healthcare/pluginlake.git
cd pluginlake
just init
```

### Try the example

Run the Titanic example to verify everything works:

```bash
just dev-local
```

Open [http://localhost:3000](http://localhost:3000), find `titanic_raw` in the asset graph, and click **Materialize**.

See [docs/development/titanic-tutorial.md](docs/development/titanic-tutorial.md) for a full walkthrough.

## Development

### Setup

Install all dependencies and set up pre-commit hooks:

```bash
just init
```

This runs `uv sync --all-groups --all-extras` and installs pre-commit hooks.

### Local

Run Dagster with your code changes (no Docker):

```bash
uv run dagster dev -m pluginlake.definitions
```

### Docker

Start the full dev environment with Docker Compose (Dagster + Postgres + FastAPI):

```bash
just dev-up
```

This starts:

| Container  | Purpose                                        |
| ---------- | ---------------------------------------------- |
| postgres   | Dagster metadata storage                       |
| dagster    | All-in-one: webserver + daemon + code location |
| pluginlake | FastAPI service                                |

Source code is volume-mounted for hot reload. Stop with `just dev-down`.

### Lineage (Marquez)

Production includes [Marquez](https://marquezproject.ai) at `https://lineage.<domain>` behind the station login. To enable the optional `lineage` profile **in development**, set this in `pluginlake.toml`:

```toml
[station]
lineage = true
lineage_namespace = "ds-local-001"
```

Start the development stack with `uv run pluginlake up --dev -d`. Materialize assets in Dagster ([http://localhost:3000](http://localhost:3000)); after each successful run the `openlineage_sensor` sends events to Marquez.

| What                       | Where                                                      |
| -------------------------- | ---------------------------------------------------------- |
| Marquez web UI             | [http://127.0.0.1:3001](http://127.0.0.1:3001) (loopback only) |
| Marquez API (via UI proxy) | `http://127.0.0.1:3001/api/v1/namespaces`                  |

In the UI, select your namespace to browse jobs and datasets (named after DuckLake tables, e.g. `ducklake.omop.person`). See [docs/guides/deploying-a-station.md](docs/guides/deploying-a-station.md#lineage-with-marquez) for details.

### Quality checks

```bash
just test         # Run tests
just lint         # Run ruff + ty
just secure       # Security audit dependencies
just pre-commit   # Run all pre-commit hooks
just ci           # Run all checks (lint + test + secure)
```

## Production

A station runs the released, digest-locked images without a checkout. From the directory containing your `pluginlake.toml` with `[node] domain`:

```bash
uv tool install pluginlake
install -d -m 700 .pluginlake
pluginlake setup     # generates .pluginlake/compose.env, routes and secrets
# Supply the TLS certificate and key for your domain before starting.
pluginlake up -d
pluginlake down      # stops the station; bind-mounted data stays in .pluginlake/
```

Open `https://console.<domain>`. Traefik routes the console, API, Dagster, lineage and monitoring hosts through oauth2-proxy and Zitadel; no production profiles are needed.
See [Deploying a station](docs/guides/deploying-a-station.md) for DNS, TLS, registry access and first sign-in, and [SECURITY.md](SECURITY.md) for security measures and reporting.

From a checkout, `just up -d` runs `just setup` (including mkcert for `.localhost`) and starts the same packaged Compose file with a local build override. `just down` stops it.
For the default local node, see [Getting started](docs/guides/getting-started.md).

## Using pluginlake as a package

Data stations with custom assets can import pluginlake and extend it. See [docs/guides/using-as-package.md](docs/guides/using-as-package.md).

## Stack

- **API:** FastAPI
- **Data:** DuckLake, Polars
- **Orchestration:** Dagster
- **Infrastructure:** Docker, Kubernetes, Traefik, PostgreSQL
- **UI:** Streamlit (FastAPI backend)

## Documentation

- [Getting started](docs/guides/getting-started.md) — Run a node on your own machine
- [Titanic tutorial](docs/development/titanic-tutorial.md) — Build your first assets with the development tooling
- [Using as a package](docs/guides/using-as-package.md) — Extend pluginlake in your own repo
- [Docker guide](docs/guides/docker.md) — Images, builds, and secrets management
- [Development guidelines](docs/development/develop-guidelines.md) — Coding standards and workflow
- [Architecture decisions](docs/decisions/README.md) — ADRs
