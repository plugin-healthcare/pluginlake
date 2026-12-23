# Configuration structure

Design specification for how pluginlake reads, validates and passes on its configuration with Pydantic.
The decision itself is recorded in [ADR-014](../decisions/adr-014-configuration-structure.md); this document gives the rules, the reasoning and the inventory of the existing classes.

## Summary

- Every component has one settings class, a subclass of `ComponentSettings`, that reads `PLUGINLAKE_<COMPONENT>_<FIELD>` from the environment and `.env`, and `<component>_<field>` from the secrets directory.
- There is no single settings object for the whole platform; each process loads only the components it uses, once, at start-up, and passes them on.
- `BaseSettings` is a source of values; `BaseModel` is the shape of a file or a section and never reads the environment.
- `pluginlake.toml` is read in one place, by the CLI and `pluginlake setup`, through the file model `StationConfig`; containers receive its values as environment variables.
- Fixed values that an operator must not change are constants, or locked fields that reject a value from any source.

## Terms

| Term | Meaning | Example |
| --- | --- | --- |
| Component | A part of core with its own settings, usually one package or one service | `ducklake`, `ingest`, `metrics`, `bootstrap` |
| Project | A project package plugged in through the `pluginlake.projects` entry point (ADR-009) | `ehds-demo` |
| Process | One running program that loads settings: the API, a Dagster code server or run, a dashboard, a CLI command, a one-shot init script | `pluginlake-api` container |
| Settings class | A `BaseSettings` subclass: reads values from sources | `DuckLakeSettings` |
| File model | A `BaseModel` tree that describes a file | `StationConfig` for `pluginlake.toml` |
| Section model | A `BaseModel` that describes one part of a file model | `MonitoringSettings` in `StationConfig` |

## Hierarchy

Two shapes were compared in a scratch test against pydantic-settings 2.16.

Option A, a small root plus one settings class per component, each loaded on its own:

```python
# pluginlake/config.py
class PluginlakeSettings(BaseSettings):          # root: PLUGINLAKE_DEBUG, PLUGINLAKE_LOG_LEVEL
    debug: bool = False
    log_level: LogLevel = LogLevel.INFO

class ComponentSettings(BaseSettings):           # shared sources and load(), no fields
    ...

# pluginlake/core/config.py
class DuckLakeSettings(ComponentSettings):       # PLUGINLAKE_DUCKLAKE_*, /run/secrets/ducklake_*
    model_config = component_config("ducklake")
    pg_host: str
    pg_password: SecretStr

# pluginlake/api/config.py
class IngestionSettings(ComponentSettings):      # PLUGINLAKE_INGEST_*
    model_config = component_config("ingest")
    max_file_size_mb: int = 500

# project package, e.g. ehds_demo/config.py
class EhdsDemoSettings(ProjectSettings):         # project-chosen prefix, declared in the manifest
    model_config = project_settings_config("OMOP_")
```

Option B, one root `BaseSettings` with a nested `BaseModel` section per component (`env_nested_delimiter="__"`, so `PLUGINLAKE_DUCKLAKE__PG_HOST`).

| Criterion | A | B |
| --- | --- | --- |
| A process that does not use a component (dashboard, dagster-webserver) | Does not load it | Must provide every required field and secret of every section, or all sections become optional |
| Each service only gets its own secrets | Yes | No, the root needs all of them |
| `dagster-webserver` image without pluginlake installed | Keeps its own small class | Cannot import the root |
| Prefix | `PLUGINLAKE_<COMPONENT>_` | `PLUGINLAKE_<COMPONENT>__` (double underscore) |
| Required fields | Stay required | Lose meaning or block unrelated processes |
| Testing | One class per test | Whole tree per test |

Option A is chosen.
Option B fails the first criterion in practice: in the scratch test, a process without DuckLake variables raised `Field required` for the `ducklake` section.

The hierarchy is therefore by role, not one object tree:

```text
PluginlakeSettings              root: global process fields (debug, log level)
ComponentSettings               base for components and projects that install core
├── DuckLakeSettings            core/config.py
├── StorageSettings             core/config.py
├── IngestionSettings           api/config.py
├── ...
└── ProjectSettings             plugins/base.py, base for project settings
    └── <Project>Settings       in the project package
StationConfig (BaseModel)       file model of pluginlake.toml, read by CLI and setup only
├── StationSettings, NodeSettings, MonitoringSettings, ProjectSpec   section models
InitConfig (BaseModel)          file model of secrets.toml
```

A process that needs several components may group them in a plain container that it builds at start-up, for example an `ApiState` dataclass or `app.state` attributes.
That container is not a settings class and has no sources of its own.

## `BaseSettings` and `BaseModel`

- `BaseSettings` is a source: it reads the environment, `.env` and secret files.
  Use it only for a component's runtime settings (`ComponentSettings`), the root `PluginlakeSettings`, and the self-contained exceptions listed below.
- `BaseModel` is a shape: a file (`StationConfig`, `InitConfig`, `ProjectManifest`), a section of a file, a request or response, or a fixed value such as an application definition.
  A `BaseModel` never reads `os.environ`, never calls a settings class and never has a settings class as a default factory.
- A `BaseModel` that describes an operator-edited file sets `extra="forbid"`, so a typo is an error.
- Names: settings classes end in `Settings`; file models end in `Config`; section models are named after the section.
  The existing section models `StationSettings`, `NodeSettings` and `MonitoringSettings` keep their public names; their docstrings identify the TOML section. They do not read environment variables.

## Where each class lives

- A component's settings class lives in the `config.py` of the package that owns the component, such as `pluginlake/core/config.py` or `pluginlake/api/config.py`.
- The root, `ComponentSettings`, `component_config()` and shared types such as `ResolvedPath` live in `pluginlake/config.py`.
- File and section models of `pluginlake.toml` and `secrets.toml` live in `pluginlake/deploy/config.py`.
- Project settings live in the project package. The scaffold uses `ProjectSettings` from `pluginlake.plugins.base`; a direct `ComponentSettings` subclass also conforms.
- The dashboard does not install the platform. Its `config.py` defines a frozen `BaseSettings` class with the `dashboard` prefix and the same source precedence, `.env` filtering and secret filenames as core components.
- `pluginlake/deploy/dagster_env.py` keeps its own class, because the `dagster-webserver` image does not install pluginlake; it follows the same rules by convention and a test guards that it has no pluginlake imports.

## Loading and passing on

Settings are built once when a process starts and passed on as arguments.
No module-level instance, no instance created inside a request handler, asset or page, and no fallback `settings or SomeSettings()` in a constructor.

| Process | Where settings are loaded | How they are passed |
| --- | --- | --- |
| API (FastAPI) | `create_app()` or the lifespan | `app.state`, read by a dependency (`Depends`) |
| Dagster code server and runs | The resource or IO manager factory | Resource attributes, constructor arguments |
| Dashboards (Streamlit) | `get_settings()` decorated with `st.cache_resource` | Called inside functions, never at module level |
| CLI command (argparse) | The CLI entry point | Arguments to the functions it calls |
| Groups webhook | `main()` | `create_app(settings)`; the listener uses the same settings |
| One-shot scripts (`bootstrap`, `init_databases`) | `main()` | Arguments |

`ComponentSettings.load()` builds the instance and turns a `ValidationError` into a `SettingsLoadError` that names the environment variable or the secret file to set:

```text
pluginlake.config.SettingsLoadError: Invalid DuckLakeSettings:
  PLUGINLAKE_DUCKLAKE_PG_USER: Field required
  PLUGINLAKE_DUCKLAKE_PG_PASSWORD or the secret file /run/secrets/ducklake_pg_password: Field required
```

Calling `load()` also avoids `# type: ignore[missing-argument]`: the type checker sees the classmethod, not the constructor with required fields.

## Sources and precedence

Highest priority first:

1. Constructor arguments, used by tests and by CLI options.
2. Environment variables `PLUGINLAKE_<COMPONENT>_<FIELD>`.
3. `.env` in the working directory, only keys that start with the component's prefix (`dotenv_filtering="match_prefix"`).
4. Secret files `<secrets_dir>/<component>_<field>`.
5. Field defaults.

`pluginlake.toml` is not a source of a settings class.
The CLI and `pluginlake setup` read it through `StationConfig` and pass the values that containers need as environment variables (`compose.env` or the compose `environment`).
For a container the effective order is therefore: CLI option, then `pluginlake.toml` as rendered by setup, then field defaults.
Reasons: one place validates the file with `extra="forbid"`, containers do not need the file mounted, and the file stays the operator's surface for node-level choices rather than a second way to set every field.

Unknown keys:

- `ComponentSettings` uses `extra="forbid"` together with `dotenv_filtering="match_prefix"`.
  A key with the component's prefix that is not a field, such as `PLUGINLAKE_DUCKLAKE_PG_HSOT` in `.env`, is an error; keys of other components are skipped.
  Real environment variables with an unknown name are ignored by pydantic-settings, so a typo there is not detected.
- `StationConfig` and its sections use `extra="forbid"`. Both `pluginlake up` and `pluginlake setup` reject unknown keys, including in individual `[[projects]]` entries, before starting Compose or writing setup files.
- `PluginlakeSettings` keeps `extra="ignore"`: its prefix `PLUGINLAKE_` is the start of every component prefix, and with `forbid` it would reject `PLUGINLAKE_DUCKLAKE_PG_HOST` as an unknown field.

## Secrets

- Secret fields are `SecretStr`; the value is only read with `get_secret_value()` where it is used, and never logged.
- `ComponentSettings` sets `secrets_dir=/run/secrets` with `secrets_dir_missing="ok"`, so the same class works in a container and on a development machine.
- The file name is `<component>_<field>`, without the `PLUGINLAKE_` part, through `secrets_prefix` and the `NestedSecretsSettingsSource`.
  `DuckLakeSettings.pg_password` reads `/run/secrets/ducklake_pg_password`, the name already used in `secrets.toml` and the compose files.
- An environment variable wins over a secret file, which keeps local development with `.env` possible; in containers no secret is passed as an environment variable (see the secret contract in `secrets.toml`).
- Trailing newlines in a secret file are stripped.
- The secret contract (one file per secret, names and services from `secrets.toml`) does not change; the settings classes only read it.
  A secret manager that writes the same files needs no code in pluginlake.

## Prefix scheme

- `PLUGINLAKE_<COMPONENT>_` is the only scheme for pluginlake's own settings.
  Projects choose their own nonempty `config_prefix`. Choose a prefix that does not overlap with core or another installed project.
- A component name is lowercase letters, digits and underscores (`component_config()` checks this).
- No component prefix may be the start of another settings variable.
  Example of a collision: the root field `PLUGINLAKE_LOG_LEVEL` and `LogSettings` with prefix `PLUGINLAKE_LOG_`.
  A test lists all settings classes and checks this.
- Documented exceptions, which follow an upstream convention:
  - `OPENLINEAGE_URL` and `OPENLINEAGE_NAMESPACE` in `LineageSettings` (aliases of the OpenLineage client).
  - `DAGSTER_PG_*` in `dagster_env.py`, because `dagster.yaml` reads those names.
  - Variables of third-party images (`POSTGRES_*`, `ZITADEL_*`, `OAUTH2_PROXY_*`), which are not read by pluginlake code.

## Locked settings

A locked setting is a value that an operator must not change on a node, because a federation, an ADR or the supply chain depends on it.
Examples of the kind of value: the SDC threshold of a federation (ADR-006, ADR-009), the image digests of a release (`images.json`), the Nuts API version (ADR-006).

- If nobody needs to read the value from configuration, it is a constant (`Final`) in the component's `config.py`.
- If it must be visible as a setting (for example in the effective configuration that `pluginlake status` will show), it is a field marked locked, and `ComponentSettings` rejects any value from any source with a clear error.
  The scratch test showed that a `model_validator(mode="before")` on a `ComponentSettings` rejects a value from the environment, `.env`, a secret file and a constructor argument, while the default still applies, so one validator covers every source.
- Locked values that differ per federation are not node settings at all; they come with the federation's contract (ADR-008) and are out of scope here.

The list of locked settings is not decided yet; see the open questions.

## Constants and settings

A value is a setting when an operator of a node may need to change it, or when it differs between environments (development, test, production).
A value is a constant when it is part of the contract between pluginlake's own components, files or images, so changing it on one node would break that node.
Constants live in the module that owns them, with a name in capitals, and are defined once.

Classification of the values found in the review:

| Value | Now | Destination |
| --- | --- | --- |
| Applications behind the proxy: public name, upstream URL, required role, middleware and sidebar link | Bootstrap, routes and dashboard use `APPLICATIONS` from `pluginlake.deploy.applications` | Dashboard images copy this one module at build time; no generated environment variable or duplicate role map |
| Identity headers, session cookie name and parts (`deploy/routes.py`) | Constants | Stay constants, next to `APPLICATIONS` |
| File and folder names below the node folder (`deploy/setup.py`: `compose.env`, `tls/`, `traefik/routes.yaml`, `.setup.lock`) | Constants | Stay constants; they are the layout contract with the compose file. Moved to one `layout` module when the node folder layout is settled |
| Paths inside containers (`/ca`, `/tls`, `/opt/projects`, `/bootstrap/...`) | Constants | Stay constants; they match the Compose mounts, not operator settings |
| `ducklake` catalog alias and default schema `main` (`io_manager.py`) | Constants | Stay constants |
| Hosts, ports and timeout in `utils/devenv.py` | Constants | Settings of the development environment, read by the dev tooling only |
| Station file path | Root setting `PluginlakeSettings.config`, default `pluginlake.toml` | Override with `PLUGINLAKE_CONFIG` or an explicit CLI `--config`; only `up` and `setup` read the file |
| Compose profiles and the Marquez URL (`cli/up.py`) | Constants | Stay constants |
| `/run/secrets` | Defined twice | Once in `pluginlake/config.py`, plus the self-contained copy in `dagster_env.py` |

## Command line

The current CLI uses `argparse`. A separate CLI migration plans to use Typer.
Typer 0.29 validates each option with Pydantic internally, but does not take a Pydantic model as a parameter; bridges such as `typantic` are third-party and not needed.

- `up` and `setup` select the station file in this order: `--config`, `PLUGINLAKE_CONFIG` in the process environment, `PLUGINLAKE_CONFIG` in the working directory's `.env`, then `./pluginlake.toml`.
- `load_station_config()` parses the selected file into `StationConfig`; settings classes select the path but do not parse TOML.
- pydantic-settings' own `CliApp` was considered; it would generate options from settings classes, but mixes the command tree with the settings and gives less control over help and output than Typer with Rich.

## Projects

- `ProjectSettings` subclasses `ComponentSettings`, so projects use the same source precedence, filtered `.env`, file secrets and `load()` error reporting as core.
- Pass the complete project-chosen prefix to `project_settings_config()`. For example, `project_settings_config("OMOP_")` reads `OMOP_PASSWORD` or `/run/secrets/omop_password` for a `password: SecretStr` field.
- `pluginlake init` suggests a prefix based on the project id; it is not a naming requirement. If a manifest declares settings, `pluginlake verify` checks the base class and exact match of `config_prefix` with `env_prefix`, then calls the class's `load()` using the current environment and mounted secrets.
- Projects and federations are many to many; settings that belong to a federation (contracts, permits, SDC) are not project settings.

## Inventory

Destination of every existing configuration class.
API request and response models are not configuration and are left out.

| Class | File | Destination | Notes |
| --- | --- | --- | --- |
| `Settings` | `config.py` | Stays, renamed `PluginlakeSettings` | Root, `extra="ignore"` |
| `StorageSettings` | `config.py` | Stays as component `storage`, moves to `core/config.py` | Remove the fallback in `core/storage/layers.py` |
| `ServerSettings` | `config.py` | Stays as component `server`, moves to `api/config.py` | |
| `LogSettings` | `config.py` | Stays as component `logs`, moves to `api/config.py` | Prefix `PLUGINLAKE_LOG_` collides with `PLUGINLAKE_LOG_LEVEL` |
| `DuckLakeSettings` | `core/config.py` | Stays, done in the proof of concept | Remove the unused `attach_url` |
| `DuckDBLimitSettings` | `core/config.py` (open hardening branch) | Merge into `DuckLakeSettings` | Same component and prefix |
| `IngestionSettings` | `api/config.py` | Stays as component `ingest` | `dagster_webserver_url` moves to `DagsterSettings` |
| `DagsterSettings` (new) | `core/config.py` | New, component `dagster` | Dagster webserver URL, used by the ingest and assets routers |
| `MetricsSettings` | `api/config.py` | Stays as component `metrics` | |
| `LineageSettings` | `core/lineage/config.py` | Stays as component `lineage` | Keeps the `OPENLINEAGE_*` aliases |
| `BootstrapSettings` | `deploy/config.py` | Migrated to component `bootstrap` | Hosts and roles come from `APPLICATIONS`; mounted paths are not settings |
| `GroupsHookSettings` | `deploy/config.py` | Migrated to component `groups_hook` | Listener and signature tolerance are settings; the hook reads its mounted key and project ID on each request |
| `DagsterPostgresSettings` | `deploy/dagster_env.py` | Stays, self-contained | Exception: no pluginlake imports |
| `ProjectSettings` | `plugins/base.py` | Migrated to `ComponentSettings` | Project-chosen prefix, matching the manifest's `config_prefix` |
| `DashboardSettings` | `pluginlake-ui/datastation/config.py` | Migrated to component `dashboard` | Prefix `PLUGINLAKE_DASHBOARD_`; `get_settings()` cached; sidebar uses shared registry metadata |
| `StationConfig` | `deploy/config.py` | Stays, file model of `pluginlake.toml` | `extra="forbid"` on the file and every section |
| `StationSettings` | `deploy/config.py` | Stays | `[station]` section model, not a settings class |
| `NodeSettings` | `deploy/config.py` | Stays | `[node]` section model |
| `MonitoringSettings` | `deploy/config.py` | Stays | `[monitoring]` section model |
| `ProjectSpec` | `deploy/config.py` | Stays | Section model |
| `InitConfig`, `SecretSpec` | `deploy/config.py` | Stay | File model of `secrets.toml` |
| `ImportSpec`, `ProjectManifest` | `plugins/manifest.py` | Stay | Models of a project's manifest, not settings |
| `ImageLock` | `deploy/images.py` (open hardening branch) | Stays | File model of `images.json`; its digests are locked values |

## Proof of concept

DuckLake follows this structure on the settings branch:

- `ComponentSettings`, `component_config()` and `SettingsLoadError` in `pluginlake/config.py`.
- `DuckLakeSettings` reads `PLUGINLAKE_DUCKLAKE_*` and the secret file `ducklake_pg_password`; the old `DUCKLAKE_*` variables are renamed in the compose files, `.env.example` and the smoke environment.
- The API loads the settings once in the lifespan, opens the shared DuckLake connection there and gives each catalog request a cursor through a `Depends`; the module-level cached connection is gone.
- The Dagster IO manager factory loads the settings once per run and passes them to `setup_ducklake()`, which no longer has a fallback.
- Tests cover a secret file, environment over secret file, the error for missing values, `.env` keys of other components, and an unknown key with the component's prefix.
- Verified against a real PostgreSQL with only a secret file for the password: the IO manager path created a table and the API returned it through the catalog endpoints.

## Rules for `AGENTS.md`

To replace the current "Configuration" section:

- Every component has one settings class, a subclass of `ComponentSettings` with `model_config = component_config("<component>")`, in the `config.py` of the package that owns it.
- Core environment variables are `PLUGINLAKE_<COMPONENT>_<FIELD>`; projects use their manifest's `config_prefix` unchanged.
- Use `BaseSettings` only for settings read from the environment, `.env` or secret files. Use `BaseModel` for files, sections and fixed values; a `BaseModel` never reads the environment.
- Load settings once at process start with `.load()` and pass them on (app state and `Depends`, Dagster resources, function arguments). Never create settings in a handler, asset, page or at module level.
- Secret fields are `SecretStr` and come from `/run/secrets/<component>_<field>`. Never put a secret in an environment variable in compose.
- `pluginlake.toml` is read only through `StationConfig`; settings classes do not read it.
- A value an operator must not change is a constant or a locked field, not a normal setting.

## Open questions

- Which settings are locked, per ADR (Nuts, SDC, supply chain), and should `pluginlake status` show the effective configuration including them?
- Should the node folder layout (config, data, logs, secrets) from the node set-up spike change where `pluginlake.toml` and the secrets directory live, and thereby the default of `SECRETS_DIR`?
