# ADR-014: Configuration structure

- **Status:** Proposed
- **Date:** 2026-12-10
- **Authors:** pluginlake team

## TL;DR

Every component has its own settings class with the prefix `PLUGINLAKE_<COMPONENT>_`, loaded once per process and passed on, with secrets read from files.
`BaseSettings` reads sources; `BaseModel` describes files and sections and never reads the environment.
`pluginlake.toml` is read only by the CLI and setup.
The rules, the inventory of existing classes and the reasoning are in the [configuration design spec](../background/configuration.md).

## Context

Settings classes and plain models were mixed without a clear hierarchy, used several prefix schemes, and were created inside request handlers and at module level.
A node runs several containers, and each should only receive the settings and secrets it needs.
Some images, such as the Dagster webserver and the dashboards, do not install pluginlake.

## Alternatives

| | Per-component settings classes | One root settings class with nested sections |
| --- | --- | --- |
| Environment variables | `PLUGINLAKE_DUCKLAKE_PG_HOST` | `PLUGINLAKE_DUCKLAKE__PG_HOST` |
| Process without a component | Does not load it | Must provide its required fields and secrets |
| Secrets per service | Only its own | All of them |

## Decision

- A component's settings class subclasses `ComponentSettings` and uses `component_config("<component>")` from `pluginlake.config`.
- Sources, highest priority first: constructor arguments, environment variables, `.env` (only keys with the component's prefix), secret files, defaults ([pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)).
- Secret fields are `SecretStr` and are read from `/run/secrets/<component>_<field>`.
- Unknown keys with the component's prefix in `.env` are an error.
- Settings are built once at process start with `load()` and passed on: FastAPI app state and dependencies, Dagster resources, function arguments.
- `pluginlake.toml` is validated by its file model and reaches containers as environment variables; settings classes do not read it.
- Projects use the same settings base and sources, but choose their own environment prefix and declare it in the manifest (ADR-009). The prefix is not derived from the project id.
- The dashboard and the Dagster webserver launcher keep self-contained settings classes because their images do not install core. The OpenLineage variables keep their upstream names.

## Consequences

- Core component renames such as `DUCKLAKE_*` require operators to update their `.env` files; existing project prefixes need not change.
- A missing value fails at start-up with the name of the variable or secret file to set.
- Tests build settings with constructor arguments or a temporary secrets directory, without patching modules.

## Open questions

- Which settings are locked against change on a node, and whether they are constants or fields that reject every source.
- Where `pluginlake.toml` and the secrets directory live once the node folder layout is decided.
