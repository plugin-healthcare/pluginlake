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
- Config-driven deployment: `pluginlake.toml` declares node settings. In a checkout, `pluginlake up --dev` also installs project packages (local `path` or pinned `source`) and discovers their code locations and routers without copying files.
- Container entrypoint (`deploy/docker/entrypoint.sh`) that installs `$PLUGINLAKE_PROJECTS` on startup; the dev Dagster container creates its metadata database automatically, so a fresh station comes up fully working.
- `docs/guides/deploying-a-station.md`: how projects are onboarded via the entry point and how to bring a station up with `pluginlake.toml` and the CLI.
- `[monitoring] publish` sets the host address and port of Prometheus, for a hospital agent or scraper on a private network, without editing the compose files.
- Station monitoring (ADR-010): the API records request count, latency and exception metrics with bounded labels on an internal port (`PLUGINLAKE_METRICS_PORT`, default 9464). Prometheus and postgres-exporter always run in production, with optional cAdvisor; development retains the `monitoring` profile. See `docs/guides/monitoring.md`.
- `docs/background/` section for design research (not in public nav):
  - `dsp-authorization.md`: DSP design specification with options analysis, UX workflows, RBAC entity model, and implementation reference.
  - `federated-infrastructure.md`: federated infrastructure comparison (Nuts, vantage6, Flower, FLARE, EU dataspaces).
- Release workflow (`release.yaml`): a tag `v*` on `main` that matches `pyproject.toml` creates a draft GitHub Release with the `CHANGELOG.md` section as notes (a version with a hyphen is a pre-release). Publishing it pushes `api`, `dagster-webserver` and `ui-datastation` by digest to `ghcr.io/plugin-healthcare/pluginlake/<image>`, scans them with Trivy, signs them with cosign (keyless) and attaches SBOM and build provenance attestations; only then are the digests tagged with the version (an existing tag is never moved, and a failed release can be re-run). The package is published to PyPI with trusted publishing.
- Images workflow (`images.yaml`): builds the three images on every pull request, push to `main` and daily without pushing; pull requests fail on a critical vulnerability with a fix, `main` and the daily run report findings to the Security tab. Replaces `docker-build.yaml.disabled`.
- The full production stack ships in the package (`pluginlake/deploy/stack/`: `docker-compose.yaml`, `traefik/`, `monitoring/`, `marquez/`) with an image lock (`images.json`) populated by the release workflow. The API, console, Dagster, lineage and monitoring hosts share a TLS edge with oauth2-proxy, Zitadel and per-application roles.
- `SECURITY.md` and `docs/guides/security.md`: release pipeline, how to verify images, runtime hardening, registries and known limitations.
- CI job `package`: the wheel is installed outside the checkout and the CLI and packaged stack are checked. Tests enforce digest pins in all compose files and Dockerfiles, the hardening rules of the production stack, version-pinned actions and explicit workflow permissions.
- `just images` builds the three release images locally.
- DuckDB resource limits (`DuckDBLimitSettings`): every connection gets `DUCKLAKE_MEMORY_LIMIT` (default 2GB) and spills to `DUCKLAKE_TEMP_DIRECTORY` (default `.data/tmp/duckdb`, on the data volume) up to `DUCKLAKE_MAX_TEMP_DIRECTORY_SIZE` (default 10GB). A query beyond the limits returns HTTP 507 with the limits and what to do, and fails a Dagster run with `ResourceLimitError`; before, DuckDB could take 80% of the host memory and spilling failed on the read-only filesystem. The production API container is capped at `PLUGINLAKE_API_MEM_LIMIT` (default 4g).

### Changed

- Run `pluginlake setup` before packaged `pluginlake up`: setup generates `.pluginlake/compose.env`, routes and secrets. For a local checkout, `just setup` also creates a trusted certificate for `.localhost` with mkcert. Operators supply TLS for real domains.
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
- `pluginlake setup` renders the Traefik routes into `${PLUGINLAKE_HOME}/traefik/routes.yaml` from `[node] domain`. Prometheus retention now lives in `[monitoring]` in `pluginlake.toml`.
- Breaking, production Compose: data moved from named volumes to bind mounts below `PLUGINLAKE_HOME`, the Postgres mount is now `/var/lib/postgresql`, and the superuser is `postgres`. Existing volumes and manual secrets are not automatically adopted. Do not use `down -v` during migration: keep the originals and restore database dumps into the new per-service databases before retiring the old volumes. Dev PostgreSQL, Prometheus and the Marquez database still use named volumes.
- Removed the central dashboard (`src/pluginlake-ui/central/`), `docker-compose.central.yaml` and the `just dev-central` recipe, while the core is still being built.
- The pluginlake image installs the DuckDB extensions (`ducklake`, `postgres`) at build time and uses `/opt/duckdb` as `HOME`, because the read-only container cannot download them at runtime.
- The production Dagster instance stores default IO manager output in `/app/.data/dagster` on the data mount, because `$DAGSTER_HOME` is inside the read-only image and assets using the default IO manager failed to write there.
- Production services drop capabilities by default, set `no-new-privileges` and use a read-only root filesystem and `/tmp` tmpfs. Traefik adds `NET_BIND_SERVICE`; cAdvisor and its socket proxy run as root. cAdvisor mounts the cgroup tree and Docker image metadata, and disables disk, disk I/O and network metric groups. Production Marquez uses its own non-superuser role and database on the main Postgres. The service roles have no superuser, create database, create role, replication or row security bypass rights; `pluginlake-db-init` refuses to take over a database with another owner.
- The bootstrap folder is split per consumer (`admin`, `login`, `hook`, `proxy`), oauth2-proxy only mounts the root certificate from `ca/` and no longer the TLS folder, and `pluginlake-init` grants the first admin role once. `just setup` reads the domain inside the setup image.
- ADR-006 rewritten: scoped to Nuts as organizational identity layer only (node-to-node trust boundary). Added Processing Hub terminology, governance rules, trust boundary definitions, and credential role enforcement.
- ADR-003: clarified rejected "landing zone" alternative with explicit rationale for direct FastAPI-to-Dagster triggering.
- Docs nav restructured in `zensical.toml`: ADR-006, ADR-007, and ADR-008 added to Decisions section.
- License changed from MIT to Apache-2.0.
- Production `pluginlake` image copies `README.md`, which the project build requires.
- Production Dagster webserver/daemon image no longer installs pluginlake or its data dependencies (about 960 MB to 220 MB): it installs the new `dagster-webserver` dependency group and runs the standalone `dagster_env` launcher as a single file. `DagsterPostgresSettings` moved from `pluginlake.config` to `pluginlake.deploy.dagster_env`.
- Production compose rotates container logs (`json-file`, 5 × 10 MB per container); Docker kept them without limit before.
- Credentials are mounted under `/run/secrets/`: production uses files generated in `.pluginlake/secrets/` (directory `0700`, files `0400`); dev Compose sources its secrets from `deploy/compose/.env`. `DuckLakeSettings` and `DagsterPostgresSettings` read them with pydantic `secrets_dir`; Postgres and postgres-exporter use `<VAR>_FILE`. The `pluginlake.deploy.dagster_env` launcher exports `DAGSTER_PG_PASSWORD` only to Dagster. `DuckLakeSettings.pg_password` is now a `SecretStr`. Dev containers no longer load the root `.env` (optional `deploy/compose/.env.containers` instead).
- Dependency audit: `just secure` and the security workflow use `uv audit` instead of the deprecated, archived `uv-secure` (the `security` dependency group is removed).
- Catalog endpoints share one DuckLake connection (a cursor per request) instead of opening a connection, loading the extension and attaching the catalog on every request (~190 ms to ~30 ms per request); `layer-summary` no longer queries each schema separately, and filter values are bound parameters.
- Uploads are streamed to the raw layer in 1 MB chunks and stop as soon as the size limit is exceeded, instead of being read into memory as a whole; the upload size declared by the client is checked first. `IngestionError` carries its HTTP status (`FileTooLargeError` → 413) instead of the router matching on the message text.
- `RequestLoggingMiddleware` is a pure ASGI middleware and also logs requests that end in an unhandled exception (status 500).
- Settings classes share one `model_config` via `pluginlake.config.settings_config()` (also used by `project_settings_config`).
- `pluginlake up --dev` deletes its temporary compose override file after running compose.
- The dashboard builds from `deploy/docker/ui.Dockerfile` and `ui.dev.Dockerfile`.
- Upgraded vulnerable dependencies: streamlit 1.66.1 (pillow 13.0.0; the `starlette` extra is gone, starlette is now built in), dnspython 2.9.2, filelock 4.2.9, graphql-core 3.2.13, setuptools 84.2.1, packaging 26.3, virtualenv 21.15.5; tornado is no longer installed.
- `pluginlake up` / `down` use the packaged production stack with the released images by default; `--dev` runs the dev stack of a source checkout as before. The production stack does not install `[[projects]]` yet and refuses a config that lists them.
- Only Traefik publishes public ports by default (80/443). Prometheus also binds to loopback for local scrapers; neither PostgreSQL nor the Dagster code server publishes a host port. The console, lineage and monitoring run without production profiles.
- All images in the compose files and all base images in the Dockerfiles are pinned by digest; Dependabot also updates the packaged stack. The dev compose drops all capabilities and sets `no-new-privileges`, and publishes Postgres on `127.0.0.1` only.
- The production image `pluginlake` is renamed to `api` (`deploy/docker/api.Dockerfile`). It installs the package non-editable with precompiled bytecode and includes the DuckDB extensions instead of downloading them at runtime.
- The checkout's `just up` / `just down` use the same packaged Compose file with `deploy/compose/docker-compose.build.yaml` for locally built images.
- Stricter linting: CI runs `ruff check --no-fix` and `ruff format --check`, the pydoclint rules (`DOC201`, `DOC202`, `DOC402`, `DOC403`, `DOC501`) check docstring sections, the dashboards no longer skip docstring rules, and ty warnings fail the check (`error-on-warning`).
- All GitHub Actions are pinned to a commit SHA with the version as comment (e.g. `actions/checkout@<sha> # v7.0.1`) and every workflow job declares minimal permissions.

### Removed

- Unused `PostgresSettings` (`PLUGINLAKE_POSTGRES_*`) and `DagsterSettings` (`PLUGINLAKE_DAGSTER_*`), which duplicated the DuckLake and Dagster connection settings; `DagsterPostgresSettings` (`DAGSTER_PG_*`, the variables `dagster.yaml` reads) replaces the latter. The generic `*_FILE` launcher and the `PLUGINLAKE_ENSURE_DB` entrypoint step are gone.
- Plugin architecture Phase 4: removed all in-tree domain code from core — the `omop/`, `fhir/`, and `assets/` packages, their Dagster definitions, OMOP/FHIR API routers and ingestion services, `utils/testdata.py`, related scripts, notebooks, and tests. This code now lives in the `pluginlake-ehds-demo` package. Core retains only the generic platform (DuckLake, storage, generic ingestion, the FastAPI gateway, and the plugin host).
- OMOP/FHIR reference docs moved out of core into the `pluginlake-ehds-demo` project (they document project-owned modules); core's reference nav and `docs/reference/{ingestion,index,utils}.md` updated accordingly. Removed the `fhir` and `synthea` optional-dependency extras.
- `.github/workflows/docker-build.yaml.disabled` (replaced by `images.yaml` and `release.yaml`) and manual production environment and secret templates (replaced by `pluginlake setup`).

### Fixed

- Path traversal in `POST /api/v1/ingest`: the `dataset` form field must now be a single safe path segment, and directory parts are stripped from the uploaded filename, so files can no longer be written outside the raw layer.
- Production Dagster webserver and daemon crashed at start: Dagster telemetry wrote to `$DAGSTER_HOME/logs`, which the non-root user cannot write. Telemetry is now disabled in `config/dagster/dagster.yaml` (dev and production).
- Production `dagster-daemon` exited because it got no workspace; the compose command now passes `-w /app/config/dagster/workspace.yaml`.
- Production runs failed before starting: they execute in the code server, which lacked `dagster-postgres` and `DAGSTER_PG_PASSWORD`. `dagster-postgres` is now a core dependency (moved from the `infra` extra) and the code server gets the `dagster_pg_password` secret through the `dagster_env` launcher.
- Production compute log capture failed (no `tail` in the hardened images) and the webserver could not read the logs anyway. Production now uses `config/dagster/dagster.production.yaml` with `NoOpComputeLogManager`: `context.log` messages show in the UI, step stdout/stderr in the code-server container log. The unused `dagster-compute-logs` volume is removed.
- The production API container did not start: `uvicorn` was not a dependency (only installed through dev extras). It is now a core dependency.
- Dagster webserver and daemon crashed on SQLAlchemy 2.1, which defaults `postgresql://` to psycopg 3; `dagster.yaml` now sets `scheme: postgresql+psycopg2`.
- Postgres stored its data outside the volume in the production and dev stacks (mounted at `/var/lib/postgresql/data`, the image uses `/var/lib/postgresql/17/data`), so data was lost when the container was recreated. The dev stack now keeps it in the named volume `postgres-data` instead of `.data/postgres` (`POSTGRES_DATA` is gone); `just dev-down -v` removes it.
- The production dashboard service referred to a Dockerfile that no longer existed, and the data volume of the API was not writable for the non-root user.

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
