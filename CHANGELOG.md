# Changelog

All notable changes to this project are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- ADR-008: Dataspace Protocol, authentication, and authorization architecture (EHDS/Health-RI compliant, VC-native ODRL).
- ADR-009: Core platform and project plugin architecture (split platform from projects; entry-point plugins for code locations, routers, and UI; CLI + templates for project conformance).
- Plugin architecture Phase 1: `pluginlake.projects` entry-point discovery and a declarative `ProjectManifest`; core mounts project routers and Dagster code locations without importing project code. OMOP/FHIR registered in-tree via the `ehds-demo` manifest (non-breaking).
- Plugin architecture Phase 2: the `pluginlake` CLI (`init` scaffolds a conformant project package, `verify` runs the conformance suite), a project template, shared base classes (`ProjectSettings`, framework-agnostic `Connector`, catalog/namespace helpers), and the conformance suite (manifest validation, core-version compatibility, catalog/namespace uniqueness, import and settings checks).
- Plugin architecture Phase 3: extracted the OMOP/FHIR demo into the standalone `pluginlake-ehds-demo` package, which plugs into core through the `pluginlake.projects` entry point and reproduces the former in-tree behaviour.
- Config-driven station deploy: `pluginlake.toml` station config (Pydantic-validated) declaring node settings and the projects to deploy (local `path` for dev or pinned `source` for prod), and `pluginlake up`/`down` CLI commands that build and run the stack, install the configured projects into the standardized images at container start, and let discovery wire their code locations and routers — no files copied by hand.
- Container entrypoint (`deploy/docker/entrypoint.sh`) that installs `$PLUGINLAKE_PROJECTS` on startup; the dev Dagster container creates its metadata database automatically, so a fresh station comes up fully working.
- `docs/guides/deploying-a-station.md`: how projects are onboarded via the entry point and how to bring a station up with `pluginlake.toml` and the CLI.
- `[monitoring] publish` sets the host address and port of Prometheus, for a hospital agent or scraper on a private network, without editing the compose files.
- Station monitoring (ADR-010): the API records request count, latency and exception metrics with bounded labels and serves them on an internal metrics port (`PLUGINLAKE_METRICS_PORT`, default 9464); compose profile `monitoring` with Prometheus, postgres-exporter and cAdvisor in the dev and production compose; scrape config in `deploy/monitoring/prometheus/`; `[monitoring]` section in `pluginlake.toml` picked up by `pluginlake up`; `docs/guides/monitoring.md`.
- `docs/background/` section for design research (not in public nav):
  - `dsp-authorization.md`: DSP design specification with options analysis, UX workflows, RBAC entity model, and implementation reference.
  - `federated-infrastructure.md`: federated infrastructure comparison (Nuts, vantage6, Flower, FLARE, EU dataspaces).

### Changed

- Refreshed Python runtime and development dependencies without changing locked major versions, including Dagster 1.13.35, FastAPI 0.168.4 and Streamlit 1.69.0.
- Breaking: rename dashboard application variables from `DASHBOARD_*` to `PLUGINLAKE_DASHBOARD_*`. Remove `DASHBOARD_APPS` rather than renaming it: the console now uses the same application and role registry as the proxy. The Compose-only `DASHBOARD_HOST_PORT` is unchanged. The optional API key can be mounted as `/run/secrets/dashboard_api_key`.
- Projects keep their chosen environment prefix and now use the component settings loader, including file secrets. `pluginlake verify` rejects a declared settings class whose `env_prefix` differs from the manifest's `config_prefix`, and unknown `.env` keys with the project's prefix are errors.
- Breaking: station TOML files now reject unknown keys at the root and in `[station]`, `[node]`, `[monitoring]` and `[[projects]]`. Remove or correct keys that older versions silently ignored. `pluginlake up` and `pluginlake setup` now accept `PLUGINLAKE_CONFIG` as an alternative to `--config`; the flag takes precedence, and the default remains `./pluginlake.toml`.
- Breaking: protected applications and bootstrap mount paths are no longer configurable. Remove `PLUGINLAKE_BOOTSTRAP_PROTECTED_SUBDOMAINS` and the `PLUGINLAKE_BOOTSTRAP_` overrides ending in `ADMIN_PAT_FILE`, `ADMIN_GRANTED_FILE`, `PROXY_CONFIG_FILE`, `GROUPS_HOOK_KEY_FILE` or `PROJECT_ID_FILE`. Also remove `PLUGINLAKE_GROUPS_HOOK_SIGNING_KEY_FILE` and `PLUGINLAKE_GROUPS_HOOK_PROJECT_ID_FILE`. These keys are rejected in `.env` and ignored in the process environment. The shipped routes, roles and Compose mounts are unchanged. Import both settings classes from `pluginlake.deploy.config`.
- Breaking: rename `PLUGINLAKE_LOG_BASE_DIR` to `PLUGINLAKE_LOGS_BASE_DIR` and `PLUGINLAKE_INGEST_DAGSTER_WEBSERVER_URL` to `PLUGINLAKE_DAGSTER_WEBSERVER_URL`; `PLUGINLAKE_LOG_LEVEL` and `OPENLINEAGE_*` are unchanged. In Python use `pluginlake.config.PluginlakeSettings`, import `LogSettings` and `ServerSettings` from `pluginlake.api.config`, and import `StorageSettings` from `pluginlake.core.config`. Pass settings explicitly to `StorageLayerManager` and `IngestionService`. Dagster still loads `-m pluginlake.definitions`; Python callers use `defs()` to build the definitions.
- Breaking: the DuckLake settings use the prefix `PLUGINLAKE_DUCKLAKE_` instead of `DUCKLAKE_` (for example `PLUGINLAKE_DUCKLAKE_PG_HOST`); rename them in your `.env`. The secret file stays `ducklake_pg_password`. They follow the new `ComponentSettings` base (ADR-014), are loaded once at start-up, and name the missing variable or secret file when a value is missing.
- Breaking: `pluginlake up --dev` and the `up-dev` recipe are removed. `just up` is the production stack for every node, and a `.localhost` domain makes it a local node. The platform development stack stays in `just dev-up` and `just dev-local`.
- `docs/guides/getting-started.md` is now the single entry point for deploying a platform node (it replaces `quick-start.md`), and the Titanic walkthrough moved to `docs/development/titanic-tutorial.md`.
- The Zitadel bootstrap is a stateless `ZitadelBootstrap` class in `pluginlake.deploy.bootstrap`.
- Existing stations rerun `just setup` once more: `pluginlake-init` now writes `bootstrap/project-id`, and the groups hook only trusts roles of that project and refuses to issue groups until the file exists. `[monitoring] cadvisor = false` now also keeps the cAdvisor container from starting, and removes a running one on the next `just up`.
- `pluginlake setup` renders the template secrets (`zitadel_config.yaml`, `zitadel_steps.yaml`) again on every run, so they follow a changed password, and the Zitadel containers are recreated when they change. Concurrent setup runs on one data folder no longer overwrite each other's secrets.
- Signing in returns the user to the page they asked for instead of the start page.
- cAdvisor no longer mounts the Docker socket. A new `docker-socket-proxy` service holds the socket and only allows the read-only Docker API calls cAdvisor needs; it runs and stops together with cAdvisor. cAdvisor turns unhealthy when it reports no compose containers, such as on a Docker host with the containerd image store.
- `pluginlake-init` waits for the groups hook, because Zitadel refuses to create the webhook target while its host does not resolve. `just setup` refuses a `PLUGINLAKE_HOME` inside the checkout other than `.pluginlake/`.
- Applications behind the proxy, except the console, no longer receive the browser's cookies, and oauth2-proxy no longer passes the access token to them. `.pluginlake/` is excluded from the Docker build context, so a development image cannot contain the secrets of a node.
- oauth2-proxy refreshes the session with Zitadel every 5 minutes, so a removed role takes effect within minutes instead of after the 7 days of the old cookie. The session at the edge ends after 30 minutes without use and at most 12 hours after signing in, which `pluginlake-init` sets as the refresh token lifetime of the Zitadel instance. `pluginlake-init` also sets the credential check lifetimes of the Zitadel login policy to 12 hours, so the user enters their password again after 12 hours, while after 30 minutes without use they are signed in again without one. `pluginlake-init` adds the refresh token grant to an existing OIDC app, and the session cookie is renamed, so everyone signs in once after the upgrade.
- `pluginlake-init` keeps targets that an operator added to the Zitadel executions of the groups hook, and updates the endpoint of an existing target with the correct API call.
- `pluginlake setup` holds its lock for the whole run, and `just setup` takes it while it creates the mkcert certificate. A secret file is written completely before it appears, and `compose.env` is replaced in one step.
- `just setup` recreates the mkcert certificate of a local node when `tls/key.pem` is missing, and `just up` and `just down` work when `PLUGINLAKE_HOME` contains a space.
- `pluginlake secrets list` and `pluginlake secrets get <name>` show the presence of the secrets of a node and read one value with an audit log line.
- `pluginlake setup` renders the Traefik routes into `${PLUGINLAKE_HOME}/traefik/routes.yaml` from `[node] domain`, so the routes follow the applications of the deployment. The Prometheus retention moved from `.env.monitoring` (removed) to `[monitoring]` in `pluginlake.toml`.
- Breaking, production compose: the data moved from named volumes to bind mounts below `PLUGINLAKE_HOME`, the Postgres mount is now `/var/lib/postgresql`, the Postgres superuser is `postgres`, and secrets are files created by `pluginlake-init` (no more `.env.production.secrets`). The old data directories cannot be copied over because they lack the `postgres` superuser and the per-service roles, so existing stations dump their databases and restore them into the new layout.
- Removed the central dashboard (`src/pluginlake-ui/central/`), `docker-compose.central.yaml` and the `just dev-central` recipe, while the core is still being built.
- The pluginlake image installs the DuckDB extensions (`ducklake`, `postgres`) at build time and uses `/opt/duckdb` as `HOME`, because the read-only container cannot download them at runtime.
- The production Dagster instance stores default IO manager output in `/app/.data/dagster` on the data mount, because `$DAGSTER_HOME` is inside the read-only image and assets using the default IO manager failed to write there.
- Every production service drops all capabilities, sets `no-new-privileges` and runs with a read-only root filesystem and a `/tmp` tmpfs. cAdvisor mounts only the cgroup tree and the Docker image metadata, and has the disk, disk I/O and network metric groups off. Marquez now uses its own non-superuser role on the main Postgres, and the separate `marquez-db` is removed. The service roles are created without superuser, create database, create role, replication and row security bypass rights, and `pluginlake-db-init` refuses to take over a database with another owner.
- The bootstrap folder is split per consumer (`admin`, `login`, `hook`, `proxy`), oauth2-proxy only mounts the root certificate from `ca/` and no longer the TLS folder, and `pluginlake-init` grants the first admin role once. `just up` does not install the `[[projects]]` of `pluginlake.toml`, `pluginlake up` does. `just setup` reads the domain inside the setup image.
- ADR-006 rewritten: scoped to Nuts as organizational identity layer only (node-to-node trust boundary). Added Processing Hub terminology, governance rules, trust boundary definitions, and credential role enforcement.
- ADR-003: clarified rejected "landing zone" alternative with explicit rationale for direct FastAPI-to-Dagster triggering.
- Docs nav restructured in `zensical.toml`: ADR-006, ADR-007, and ADR-008 added to Decisions section.
- License changed from MIT to Apache-2.0.
- Production `pluginlake` image copies `README.md`, which the project build requires.
- Production Dagster webserver/daemon image no longer installs pluginlake or its data dependencies (about 960 MB to 220 MB): it installs the new `dagster-webserver` dependency group and runs the standalone `dagster_env` launcher as a single file. `DagsterPostgresSettings` moved from `pluginlake.config` to `pluginlake.deploy.dagster_env`.
- Production compose rotates container logs (`json-file`, 5 × 10 MB per container); Docker kept them without limit before.
- Credentials are Docker Compose secrets in the dev and production compose: compose reads them from a compose-only env file (`deploy/compose/.env` in dev, the new `.env.production.secrets` in production) and mounts them under `/run/secrets/`. `DuckLakeSettings` and the new `DagsterPostgresSettings` read them with pydantic `secrets_dir`; postgres and postgres-exporter use `<VAR>_FILE`. `dagster.yaml` still needs `DAGSTER_PG_PASSWORD`, which the new `pluginlake.deploy.dagster_env` launcher sets for the Dagster processes only (and, with `--ensure-db`, replaces `$PLUGINLAKE_ENSURE_DB`). `DuckLakeSettings.pg_password` is now a `SecretStr`. Dev containers no longer load the root `.env` (optional `deploy/compose/.env.containers` instead); `.env.production` no longer holds passwords, `.env.postgres-exporter` is removed, and the Prometheus settings moved from `.env.monitoring` to `[monitoring]`. `just up`/`down` pass both production env files.
- Dependency audit: `just secure` and the security workflow use `uv audit` instead of the deprecated, archived `uv-secure` (the `security` dependency group is removed).
- Catalog endpoints share one DuckLake connection (a cursor per request) instead of opening a connection, loading the extension and attaching the catalog on every request (~190 ms to ~30 ms per request); `layer-summary` no longer queries each schema separately, and filter values are bound parameters.
- Uploads are streamed to the raw layer in 1 MB chunks and stop as soon as the size limit is exceeded, instead of being read into memory as a whole; the upload size declared by the client is checked first. `IngestionError` carries its HTTP status (`FileTooLargeError` → 413) instead of the router matching on the message text.
- `RequestLoggingMiddleware` is a pure ASGI middleware and also logs requests that end in an unhandled exception (status 500).
- `pluginlake up` deletes its temporary compose override file after running compose.
- The dashboard builds from `deploy/docker/ui.Dockerfile` and `ui.dev.Dockerfile`, replacing the four `ui-central*`/`ui-datastation*` Dockerfiles.
- Upgraded vulnerable dependencies: streamlit 1.66.1 (pillow 13.0.0; the `starlette` extra is gone, starlette is now built in), dnspython 2.9.2, filelock 4.2.9, graphql-core 3.2.13, setuptools 84.2.1, packaging 26.3, virtualenv 21.15.5; tornado is no longer installed.

### Removed

- Unused `PostgresSettings` (`PLUGINLAKE_POSTGRES_*`) and `DagsterSettings` (`PLUGINLAKE_DAGSTER_*`), which duplicated the DuckLake and Dagster connection settings; `DagsterPostgresSettings` (`DAGSTER_PG_*`, the variables `dagster.yaml` reads) replaces the latter. The generic `*_FILE` launcher and the `PLUGINLAKE_ENSURE_DB` entrypoint step are gone.
- Plugin architecture Phase 4: removed all in-tree domain code from core — the `omop/`, `fhir/`, and `assets/` packages, their Dagster definitions, OMOP/FHIR API routers and ingestion services, `utils/testdata.py`, related scripts, notebooks, and tests. This code now lives in the `pluginlake-ehds-demo` package. Core retains only the generic platform (DuckLake, storage, generic ingestion, the FastAPI gateway, and the plugin host).
- OMOP/FHIR reference docs moved out of core into the `pluginlake-ehds-demo` project (they document project-owned modules); core's reference nav and `docs/reference/{ingestion,index,utils}.md` updated accordingly. Removed the `fhir` and `synthea` optional-dependency extras.

### Fixed

- Path traversal in `POST /api/v1/ingest`: the `dataset` form field must now be a single safe path segment, and directory parts are stripped from the uploaded filename, so files can no longer be written outside the raw layer.
- Production Dagster webserver and daemon crashed at start: Dagster telemetry wrote to `$DAGSTER_HOME/logs`, which the non-root user cannot write. Telemetry is now disabled in `config/dagster/dagster.yaml` (dev and production).
- Production `dagster-daemon` exited because it got no workspace; the compose command now passes `-w /app/config/dagster/workspace.yaml`.
- Production runs failed before starting: they execute in the code server, which lacked `dagster-postgres` and `DAGSTER_PG_PASSWORD`. `dagster-postgres` is now a core dependency (moved from the `infra` extra) and the code server gets the `dagster_pg_password` secret through the `dagster_env` launcher.
- Production compute log capture failed (no `tail` in the hardened images) and the webserver could not read the logs anyway. Production now uses `config/dagster/dagster.production.yaml` with `NoOpComputeLogManager`: `context.log` messages show in the UI, step stdout/stderr in the code-server container log. The unused `dagster-compute-logs` volume is removed.

## [0.1.1] — 2026-06-03

### Security

- Tornado bumped 6.5.4 → 6.5.5 (dependabot).

## [0.1.0] — 2026-03-16

### Highlights

- DuckLake-backed data catalog with PostgreSQL catalog metadata.
- Dagster orchestration with custom DuckLake I/O manager.
- FHIR ingestion into OMOP CDM.
- FastAPI data access layer.
- Datastation dashboard (Streamlit).
- Docker Compose setup for dev and prod.
- Azure infrastructure (OpenTofu modules).
- Documentation site via GitHub Pages.
- CI/CD with GitHub Actions.
- OMOP vocabulary support.
