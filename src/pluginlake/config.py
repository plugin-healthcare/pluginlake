"""Process-wide settings and shared configuration for pluginlake components."""

import logging
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Never, Self, TypeVar

from pydantic import AfterValidator, BeforeValidator, Field, SecretStr, ValidationError
from pydantic_core import PydanticCustomError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from pluginlake.utils.settings_sources import MountedSecretConfig, mounted_secrets, secret_prefix

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class LogLevel(StrEnum):
    """Supported log levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class StorageLayer(StrEnum):
    """Storage layers following the medallion architecture.

    Attributes:
        RAW: Bronze layer — raw ingested data, stored as-is.
        PROCESSED: Silver layer — cleaned and transformed data.
        OUTPUT: Gold layer — curated, publication-ready datasets.
    """

    RAW = "raw"
    PROCESSED = "processed"
    OUTPUT = "output"


# ---------------------------------------------------------------------------
# Shared settings config
# ---------------------------------------------------------------------------

SECRETS_DIR = Path("/run/secrets")
"""Where compose mounts secret files; :class:`ComponentSettings` reads them when the directory exists."""


def settings_config(env_prefix: str = "") -> SettingsConfigDict:
    """Configure permissive settings such as the process-wide root.

    Settings read a ``.env`` file and ignore unknown keys, so one ``.env`` can
    serve every settings class.

    Args:
        env_prefix: Environment-variable prefix of the settings class.

    Returns:
        The settings config dict.
    """
    return SettingsConfigDict(
        env_prefix=env_prefix,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        dotenv_filtering=None,
        secrets_dir=None,
    )


ResolvedPath = Annotated[Path, AfterValidator(Path.resolve)]
"""A path made absolute (relative to the working directory) on validation."""


# ---------------------------------------------------------------------------
# Component settings
# ---------------------------------------------------------------------------

_COMPONENT_NAME = re.compile(r"^[a-z][a-z0-9_]*[a-z0-9]$")

_T = TypeVar("_T")
_LOCKED_ERROR = "locked_setting"
_LOCKED_MESSAGE = "setting is locked; remove the override"
_SAFE_REASONS = {
    "missing": "Field required",
    "extra_forbidden": "Unknown setting",
    _LOCKED_ERROR: _LOCKED_MESSAGE,
}


def _reject_locked_input(_value: object) -> Never:
    raise PydanticCustomError(_LOCKED_ERROR, _LOCKED_MESSAGE)


# A `type` statement would hide Field's validate_default and frozen flags from Pydantic.
Locked = Annotated[_T, Field(validate_default=False, frozen=True), BeforeValidator(_reject_locked_input)]
"""A setting with a trusted, already-typed default. Explicit input is never accepted."""


def prefixed_settings_config(env_prefix: str, *, secrets_prefix: str | None = None) -> SettingsConfigDict:
    """Configure the shared sources for core or project settings; secret names default to the environment prefix."""
    return MountedSecretConfig(
        env_prefix=env_prefix,
        env_file=".env",
        env_file_encoding="utf-8",
        dotenv_filtering="match_prefix",
        extra="forbid",
        hide_input_in_errors=True,
        secrets_dir=SECRETS_DIR,
        mounted_file_prefix=secrets_prefix,
    )


class SettingsLoadError(ValueError):
    """Settings could not be loaded; the message names the variables and secret files to set."""


def component_config(component: str) -> SettingsConfigDict:
    """Return the ``model_config`` of a :class:`ComponentSettings` subclass.

    Args:
        component: Lowercase component name, such as ``ducklake``.

    Returns:
        A config that reads ``PLUGINLAKE_<COMPONENT>_<FIELD>`` from the environment and ``.env``, and
        ``<component>_<field>`` from the secrets directory. Unknown ``PLUGINLAKE_<COMPONENT>_`` keys in ``.env``
        are an error; other keys in ``.env`` belong to other components and are skipped.

    Raises:
        ValueError: If the component name is not lowercase letters, digits and underscores.
    """
    if not _COMPONENT_NAME.match(component):
        msg = f"invalid component name {component!r}: use lowercase letters, digits and underscores."
        raise ValueError(msg)
    return prefixed_settings_config(f"PLUGINLAKE_{component.upper()}_", secrets_prefix=f"{component}_")


class ComponentSettings(BaseSettings):
    """Base class for the settings of one component (see ``docs/background/configuration.md``).

    A subclass sets ``model_config = component_config("<component>")``. Sources, highest priority first:
    constructor arguments, environment variables, ``.env``, secret files, field defaults.
    Build an instance once at process start with :meth:`load` and pass it on; do not create one in a handler.
    """

    model_config = prefixed_settings_config("")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],  # noqa: ARG003 (part of the pydantic-settings hook)
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Read only mounted files that correspond to this component's fields."""
        return (init_settings, env_settings, dotenv_settings, mounted_secrets(file_secret_settings))

    @classmethod
    def load(cls) -> Self:
        """Load the settings from their sources.

        Returns:
            The validated settings.

        Raises:
            SettingsLoadError: If a value is missing or invalid, naming the variable or secret file to set.
        """
        try:
            return cls()
        except ValidationError as exc:
            raise SettingsLoadError(cls._describe(exc)) from None

    @classmethod
    def _describe(cls, exc: ValidationError) -> str:
        env_prefix = cls.model_config.get("env_prefix", "")
        secrets_prefix = secret_prefix(cls.model_config)
        secrets_dir = cls.model_config.get("secrets_dir")
        lines = [f"Invalid {cls.__name__}:"]
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            field = str(error["loc"][0]) if error["loc"] else ""
            source = f"{env_prefix}{field}".upper()
            annotation = cls.model_fields[field].annotation if field in cls.model_fields else None
            if annotation is SecretStr and secrets_dir:
                directories = (secrets_dir,) if isinstance(secrets_dir, (str, Path)) else secrets_dir
                for directory in directories:
                    source += f" or the secret file {Path(directory) / f'{secrets_prefix}{field}'}"
            # Validator messages can interpolate the rejected input, even for SecretStr fields.
            reason = _SAFE_REASONS.get(error["type"], "Invalid value")
            lines.append(f"  {source}: {reason}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Base settings
# ---------------------------------------------------------------------------


class PluginlakeSettings(ComponentSettings):
    """Base settings for pluginlake.

    All settings can be overridden via environment variables
    prefixed with ``PLUGINLAKE_``.
    """

    model_config = settings_config("PLUGINLAKE_")

    config: Path = Path("pluginlake.toml")
    debug: bool = False
    log_level: LogLevel = LogLevel.INFO
    verbose: bool = False

    @property
    def effective_log_level(self) -> int:
        """Return the effective log level, accounting for verbose/debug flags."""
        if self.debug or self.verbose:
            return logging.DEBUG
        return logging.getLevelNamesMapping()[self.log_level.value]
