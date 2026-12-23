"""Settings for the storage layers, DuckLake catalog and Dagster client."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr

from pluginlake.config import ComponentSettings, ResolvedPath, StorageLayer, component_config


class StorageSettings(ComponentSettings):
    """Directory and backend for the raw, processed and output storage layers."""

    model_config = component_config("storage")

    base_dir: ResolvedPath = Field(default=Path(".data"), validate_default=True, description="Root for all layers.")
    backend: Literal["local"] = Field(default="local", description="Storage backend type.")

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

    def get_layer_path(self, layer: StorageLayer, *parts: str) -> Path:
        """Return a path within a storage layer, relative to the configured base directory."""
        return self.base_dir.joinpath(layer.value, *parts)

    def ensure_directories(self) -> None:
        """Create the base directory and all layer subdirectories."""
        for path in self.layer_dirs.values():
            path.mkdir(parents=True, exist_ok=True)

    @property
    def layer_dirs(self) -> dict[StorageLayer, Path]:
        """Return a mapping of each storage layer to its directory path."""
        return {layer: self.get_layer_path(layer) for layer in StorageLayer}


class DagsterSettings(ComponentSettings):
    """Address of the Dagster webserver used by the API's GraphQL clients."""

    model_config = component_config("dagster")

    webserver_url: str = "http://localhost:3000"


class DuckLakeSettings(ComponentSettings):
    """DuckLake catalog settings.

    Environment variables are prefixed with ``PLUGINLAKE_DUCKLAKE_``. The password is read from the secret file
    ``/run/secrets/ducklake_pg_password`` (or ``PLUGINLAKE_DUCKLAKE_PG_PASSWORD`` outside containers).
    """

    model_config = component_config("ducklake")

    pg_host: str
    pg_port: int = 5432
    pg_user: str
    pg_password: SecretStr
    pg_db: str
    catalog_name: str = "lakehouse"
    data_path: str = ".data/lakehouse"

    target_file_size: int | None = None
    parquet_compression: str | None = None
    per_thread_output: bool | None = None

    @property
    def pg_connection_string(self) -> str:
        """Build the libpq connection string for DuckLake metadata."""
        return (
            f"host={self.pg_host} port={self.pg_port} "
            f"dbname={self.pg_db} user={self.pg_user} password={self.pg_password.get_secret_value()}"
        )
