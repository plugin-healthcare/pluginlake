# Agent Instructions for pluginlake

This file provides instructions for AI coding agents working on this project.
It is tool-agnostic and applies to any AI assistant (GitHub Copilot, Claude, Cursor, etc.).

For tool-specific configuration, see `.github/copilot-instructions.md`.

## Session and working documents

- Local, session-guiding docs written by or for agents (handoffs, execution plans, scratch notes, task breakdowns) belong in the gitignored `.agent/memory/` folder, **not** in the repo tree or the docs website.
- Do not commit these files and do not add them to the docs nav (`zensical.toml`). Keep the repo and published site free of agent/session clutter.
- Repo content that is a genuine, durable artifact — ADRs (`docs/decisions/`), design specs (`docs/background/`), user-facing guides (`docs/development/`) — stays tracked and, where appropriate, in the nav. When unsure whether a doc is a real artifact or session guidance, ask.
- The session handoff lives at `.agent/memory/SESSION_HANDOFF.md`; read and update it each session.

## Python

- Target Python 3.13+. Do not use `from __future__ import annotations`.
- Use native type hints (`str | None`, `list[int]`, etc.) instead of `typing` equivalents.
- Write small, focused functions. Only use nested functions or inline imports when they provide a clear benefit.
- Keep classes stateless. Use classes to group related functionality, not to hold mutable state.
- Prefer returning values over mutating arguments.
- Use `logging` via `get_logger(__name__)` from `pluginlake.utils.logger`, never `print()`.
- Use Google-style docstrings.
- Always scan `pyproject.toml` for preferred code style and linting settings.

## Project tooling

- Always use `uv` as the package manager and task runner.
- All settings and tool configuration live in `pyproject.toml`.
- Run commands with `uv run` (e.g., `uv run pytest`, `uv run ruff check .`).
- Use `just` recipes for common tasks.

## Configuration

- `PluginlakeSettings` in `pluginlake/config.py` owns process-wide settings. A core component defines its own `ComponentSettings` in its `config.py` with `component_config("<component>")`. Projects keep their manifest's `config_prefix`.
- Load only the settings a process needs, once at its entry point with `.load()`. Pass them through app state, dependencies, resources or arguments. Do not create settings at module scope, in handlers or assets, or as a fallback in constructors.
- Source order is constructor arguments, environment, matching `.env` keys, mounted secret files, then defaults. Core variables use `PLUGINLAKE_<COMPONENT>_<FIELD>`; reject unknown own-prefix `.env` keys. Use `SecretStr` for secrets and mount `/run/secrets/<component>_<field>` rather than passing secret values in Compose environment variables.
- Use plain `BaseModel` for files and sections, never to read environment variables or construct runtime settings. The CLI and setup parse `pluginlake.toml` through `StationConfig`; runtime settings do not read it. Reject unknown keys in operator-edited station TOML.
- The standalone Dagster launcher and dashboard use local settings classes; the dashboard loads its settings in a cached `get_settings()`. Keep upstream Dagster and OpenLineage names where required.
- Use a constant for a fixed value. Use `Locked[T]` with an immutable typed default only if the value must be visible as a setting. Document the decision and test every source.
- See the [configuration spec](docs/background/configuration.md) for the class inventory, exceptions and CI checks.

## Code organization

- `pluginlake/utils/` contains generic, reusable functions and helpers used across the project.
- Do not put reusable code inside submodules if it will be shared elsewhere.
- Each submodule should be self-contained with clear boundaries.
- Assets and definitions go in `src/pluginlake/assets/` and `src/pluginlake/definitions/`, not in core or utils.
- Don't use `__init__.py` files for logic. They should only contain imports and module-level docstrings.

## Testing

- Use `pytest` for all tests.
- Write tests as plain functions, not inside classes. Use fixtures for shared setup.
- Only test our own code, not functionality from external packages/libraries.
- Test files mirror the source structure under `tests/unit/pluginlake/`.
- Keep tests simple and focused on one behavior per test.

## Data

- Use Polars for DataFrame operations, not pandas.
- Prefer lazy evaluation where possible.
- Only reuse data assets between pipelines if they are the exact same dataset.

## Markdown

- Do not hard-wrap lines to a fixed column width. Write each sentence or logical phrase as a single line.
- Use em dashes sparingly; prefer commas, colons, or parentheses.
- Don't overuse bold, italics or emojis. Use them only for emphasis when necessary.
- Check for zensical configs in `zensical.toml` or `pyproject.toml` before suggesting markdown formatting or structure.

## Docker and persistence

- Keep persistent container data (databases and similar) in a host folder under `.data/`, so it survives `down -v` and `docker volume prune` and is easy to back up. Do not use Docker named volumes for this.
- Prepare the host with a one-shot `plugin-init` container that runs before the other services: it creates the `.data/` folders, sets their ownership for each image and generates the required passwords and other secrets. Services depend on it with `condition: service_completed_successfully`.

## Brand and styling

- Brand colors, typography, spacing and component styles are defined in `.github/skills/plugin-brand.md`.
- Always reference that file when generating or modifying UI, documentation themes, or Streamlit custom CSS.
- Logo and brand assets live in `assets/` at the project root.
