"""Root settings for pluginlake.

Provides Pydantic Settings-based configuration with environment variable
support and a medallion-architecture storage layer structure:

All settings can be overridden via environment variables. See each class
for the applicable prefix.
"""

import logging
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, SecretStr, ValidationError
from pydantic_settings import (
    BaseSettings,
    NestedSecretsSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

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
    """Return the ``model_config`` of settings classes that are not yet a :class:`ComponentSettings`.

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
    )


ResolvedPath = Annotated[Path, AfterValidator(Path.resolve)]
"""A path made absolute (relative to the working directory) on validation."""


# ---------------------------------------------------------------------------
# Component settings
# ---------------------------------------------------------------------------

_COMPONENT_NAME = re.compile(r"^[a-z][a-z0-9_]*[a-z0-9]$")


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
    return SettingsConfigDict(
        env_prefix=f"PLUGINLAKE_{component.upper()}_",
        env_file=".env",
        env_file_encoding="utf-8",
        dotenv_filtering="match_prefix",
        extra="forbid",
        secrets_dir=SECRETS_DIR,
        secrets_dir_missing="ok",
        secrets_prefix=f"{component}_",
    )


class ComponentSettings(BaseSettings):
    """Base class for the settings of one component (see ``docs/background/configuration.md``).

    A subclass sets ``model_config = component_config("<component>")``. Sources, highest priority first:
    constructor arguments, environment variables, ``.env``, secret files, field defaults.
    Build an instance once at process start with :meth:`load` and pass it on; do not create one in a handler.
    """

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],  # noqa: ARG003 (part of the pydantic-settings hook)
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Read secret files by ``secrets_prefix`` instead of the full environment prefix."""
        return (init_settings, env_settings, dotenv_settings, NestedSecretsSettingsSource(file_secret_settings))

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
            raise SettingsLoadError(cls._describe(exc)) from exc

    @classmethod
    def _describe(cls, exc: ValidationError) -> str:
        env_prefix = cls.model_config.get("env_prefix", "")
        secrets_prefix = cls.model_config.get("secrets_prefix", "")
        lines = [f"Invalid {cls.__name__}:"]
        for error in exc.errors():
            field = str(error["loc"][0]) if error["loc"] else ""
            source = f"{env_prefix}{field}".upper()
            annotation = cls.model_fields[field].annotation if field in cls.model_fields else None
            if annotation is SecretStr:
                source += f" or the secret file {SECRETS_DIR / f'{secrets_prefix}{field}'}"
            lines.append(f"  {source}: {error['msg']}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Base settings
# ---------------------------------------------------------------------------


class Settings(BaseSettings):
    """Base settings for pluginlake.

    All settings can be overridden via environment variables
    prefixed with ``PLUGINLAKE_``.
    """

    model_config = settings_config("PLUGINLAKE_")

    debug: bool = False
    log_level: LogLevel = LogLevel.INFO
    verbose: bool = False

    @property
    def effective_log_level(self) -> int:
        """Return the effective log level, accounting for verbose/debug flags."""
        if self.debug or self.verbose:
            return logging.DEBUG
        return logging.getLevelNamesMapping()[self.log_level.value]


# ---------------------------------------------------------------------------
# Storage settings
# ---------------------------------------------------------------------------


class StorageSettings(BaseSettings):
    """Storage layer configuration.

    Defines the base data directory and the medallion-architecture
    layer structure (raw / processed / output).

    Environment variables are prefixed with ``PLUGINLAKE_STORAGE_``.

    Examples:
        >>> settings = StorageSettings(base_dir="/tmp/data")
        >>> settings.raw_dir
        PosixPath('/tmp/data/raw')
        >>> settings.get_layer_path(StorageLayer.OUTPUT, "patients.parquet")
        PosixPath('/tmp/data/output/patients.parquet')
    """

    model_config = settings_config("PLUGINLAKE_STORAGE_")

    base_dir: ResolvedPath = Field(
        default=Path(".data"),
        validate_default=True,
        description="Root directory for all storage layers.",
    )
    backend: Literal["local"] = Field(
        default="local",
        description="Storage backend type. Currently only 'local' is supported.",
    )

    # -- Layer directory properties ------------------------------------------

    @property
    def raw_dir(self) -> Path:
        """Path to the raw (bronze) storage layer."""
        return self.get_layer_path(StorageLayer.RAW)

    @property
    def processed_dir(self) -> Path:
        """Path to the processed (silver) storage layer."""
        return self.get_layer_path(StorageLayer.PROCESSED)

    @property
    def output_dir(self) -> Path:
        """Path to the output (gold) storage layer."""
        return self.get_layer_path(StorageLayer.OUTPUT)

    # -- Helper methods ------------------------------------------------------

    def get_layer_path(self, layer: StorageLayer, *parts: str) -> Path:
        """Return a path within a specific storage layer.

        Args:
            layer: The storage layer to build the path in.
            *parts: Additional path segments appended after the layer directory.

        Returns:
            Absolute path combining base_dir, layer, and any extra segments.
        """
        return self.base_dir.joinpath(layer.value, *parts)

    def ensure_directories(self) -> None:
        """Create the base directory and all layer subdirectories.

        Raises:
            OSError: If directory creation fails due to permissions or
                other filesystem errors.
        """
        for path in self.layer_dirs.values():
            path.mkdir(parents=True, exist_ok=True)

    @property
    def layer_dirs(self) -> dict[StorageLayer, Path]:
        """Return a mapping of each storage layer to its directory path."""
        return {layer: self.get_layer_path(layer) for layer in StorageLayer}


# ---------------------------------------------------------------------------
# Server settings
# ---------------------------------------------------------------------------


class ServerSettings(BaseSettings):
    """HTTP server configuration.

    Environment variables are prefixed with ``PLUGINLAKE_SERVER_``.
    """

    model_config = settings_config("PLUGINLAKE_SERVER_")

    host: str = Field(default="0.0.0.0", description="Bind address for the HTTP server.")  # noqa: S104
    port: int = Field(default=8000, description="Port for the HTTP server.")


# ---------------------------------------------------------------------------
# Log settings
# ---------------------------------------------------------------------------


class LogSettings(BaseSettings):
    """Operational JSONL log configuration.

    Environment variables are prefixed with ``PLUGINLAKE_LOG_``.
    """

    model_config = settings_config("PLUGINLAKE_LOG_")

    base_dir: ResolvedPath = Field(
        default=Path(".data/logs"),
        validate_default=True,
        description="Root directory for operational JSONL logs.",
    )

    @property
    def query_log_dir(self) -> Path:
        """Path to the query/traffic log directory."""
        return self.base_dir / "query_log"

    @property
    def ingestion_log_dir(self) -> Path:
        """Path to the ingestion history log directory."""
        return self.base_dir / "ingestion_log"

    def ensure_directories(self) -> None:
        """Create both log subdirectories."""
        self.query_log_dir.mkdir(parents=True, exist_ok=True)
        self.ingestion_log_dir.mkdir(parents=True, exist_ok=True)
