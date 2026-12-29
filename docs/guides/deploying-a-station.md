# Deploying a station

A pluginlake **station** runs PostgreSQL, Dagster, the API, the console, Marquez and Prometheus behind a shared sign-in.
The packaged production stack runs the core platform. Use the development stack to install and test **projects** that contribute domain-specific assets and API routes.

## Bring up a released station

On a Linux x86-64 host with Docker Compose, install a released package and create a directory for the station. The release images are built for `linux/amd64` only.
No source checkout is needed. Log in to the [image registries](security.md#registries) if required.

```bash
uv tool install pluginlake
mkdir station && cd station
install -d -m 700 .pluginlake
```

Create `pluginlake.toml` in this directory. Replace the example domain with one you control:

```toml
[node]
domain = "station.example.org"
admin_username = "admin"

[station]
lineage_namespace = "ds-001"

[monitoring]
station_id = "ds-001"
```

1. Point DNS for the domain and its application subdomains to the station.
2. Run `pluginlake setup` as the non-root user that will operate it. This generates `.pluginlake/compose.env`, the per-service secrets and the Traefik routes from `pluginlake.toml`.
3. Supply a trusted certificate covering the domain and its subdomains, its private key and Traefik's `tls.yaml` in `.pluginlake/tls/` as described under [Edge](docker.md#edge). The CLI does not issue certificates.
4. Start the stack with `pluginlake up -d`. Open `https://console.station.example.org` (using your domain) and sign in as `admin@zitadel.auth.station.example.org` with the initial password from `.pluginlake/secrets/zitadel_admin_password`. Change it when prompted.

`pluginlake up` and `pluginlake down` use the directory containing `pluginlake.toml` as the Compose project directory; pass `--config /path/to/pluginlake.toml` when invoking them elsewhere.
Run setup before the first start and again after changing node settings. Do not create or edit `compose.env` or invent passwords by hand.
The CLI starts the Compose definition bundled in `pluginlake/deploy/stack/`, using the installed release's digest-locked images (`stack/images.json`). A build without release digests cannot start a packaged station.

The console links to Dagster, lineage, monitoring and the API (`https://api.<domain>/docs`), according to your Zitadel roles.
The console, Marquez and Prometheus are **not optional profiles** in production.
Stop with `pluginlake down`. Production data and secrets in `.pluginlake/` are bind-mounted and survive shutdown; back them up together.

!!! warning "Migrating an existing station"
    The new production layout does not adopt old named volumes or manual secret files. **Do not use `down -v` when migrating:** it can delete the old volumes before you have restored their contents.
    Back up the old station, take database dumps and retain the original secrets. Prepare a fresh `.pluginlake/` with `pluginlake setup`, then restore the data into the databases provisioned for the new per-service roles. Verify the restored station before retiring the old volumes; copying the old PostgreSQL data directory is not a substitute for a restore.
    This change is production-only: dev PostgreSQL, Prometheus and the Marquez database still use named volumes.

### Running the same stack from a checkout

`just up -d` prepares the node with `just setup`, then uses the same production Compose file with `deploy/compose/docker-compose.build.yaml` to build the images locally.
`just down` stops that stack without removing its data.
For a `.localhost` domain, `just setup` also creates and trusts a local certificate with mkcert; see [Getting started](getting-started.md).

## Onboarding a project in development

Projects register a `ProjectManifest` with the `pluginlake.projects` entry-point group (ADR-009):

```toml
[project.entry-points."pluginlake.projects"]
ehds-demo = "ehds_demo.manifest:manifest"
```

![How projects relate to the data station](../assets/images/project-datastation.png)

The manifest declares the project's DuckLake catalog, asset namespace, Dagster code locations and API routers.
Scaffold a project with `uv run pluginlake init my-project`, or use `pluginlake-ehds-demo` as a worked example.
Add the project to a **development** `pluginlake.toml`, specifying exactly one local `path` (relative to that file) or pinned `source`:

```toml
[[projects]]
name = "ehds-demo"
path = "../pluginlake-ehds-demo"
# Alternatively, replace path with:
# source = "pluginlake-ehds-demo @ git+https://github.com/plugin-healthcare/pluginlake-ehds-demo@v0.1.0"
```

The dev stack installs projects at container start and discovers their contributions. The standard read-only production images do not install projects; packaged `pluginlake up` refuses a config with `[[projects]]`.
From a checkout, prepare the [dev Compose environment](docker.md#development-deploycomposeenv), then run:

```bash
uv run pluginlake up --dev -d
uv run pluginlake down --dev
```

In dev, `[station] dashboards` and `lineage`, and `[monitoring] enabled`, select the `ui`, `lineage` and `monitoring` profiles. `down --dev` stops all profiles; adding `-v` deletes dev volumes.
The dev console is at <http://localhost:8501> and Dagster at <http://localhost:3000>, without the production login.
Use `pluginlake verify` in an environment with the project installed to check its plugin contract.

## Lineage with Marquez

Every production station runs [Marquez](https://marquezproject.ai) as the receiver for OpenLineage events (ADR-007).
Core registers the `openlineage_sensor`, which sends one OpenLineage event per materialized asset: upstream assets as inputs, the DuckLake table as output, and the schema, row count and column lineage from the asset metadata.
Events contain no data values, projects do not need to register anything, and a failed send only logs a warning.
The Marquez UI is available at `https://lineage.<domain>` after login with the `marquez` role; it uses a dedicated role and database on the station's PostgreSQL.
In dev, `[station] lineage = true` starts the optional receiver and its own `marquez-db` container, with the UI on <http://127.0.0.1:3001>.
Both stacks send to `http://marquez:5000/api/v1/lineage` on the Compose network. Dataset names match DuckLake table names, such as `ducklake.omop.person`.

Give each node its own namespace, so jobs from different stations stay apart:

```toml
[station]
lineage_namespace = "ds-local-001"
```
