"""Configuration module for pluginlake API."""

from pathlib import Path

from pydantic import Field

from pluginlake.config import ComponentSettings, ResolvedPath, component_config


class ServerSettings(ComponentSettings):
    """Bind address and port for the HTTP server."""

    model_config = component_config("server")

    host: str = Field(default="0.0.0.0", description="Bind address for the HTTP server.")  # noqa: S104
    port: int = Field(default=8000, description="Port for the HTTP server.")


class LogSettings(ComponentSettings):
    """Directories for the operational JSONL logs."""

    model_config = component_config("logs")

    base_dir: ResolvedPath = Field(default=Path(".data/logs"), validate_default=True)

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


class IngestionSettings(ComponentSettings):
    """Settings for the data ingestion endpoint.

    Controls file upload limits and allowed file types.
    Environment variables are prefixed with ``PLUGINLAKE_INGEST_``.
    """

    model_config = component_config("ingest")

    max_file_size_mb: int = Field(
        default=500,
        description="Maximum upload file size in megabytes.",
    )
    allowed_extensions: list[str] = Field(
        default=[".csv", ".json", ".parquet", ".ndjson", ".xlsx"],
        description="Allowed file extensions for upload.",
    )
    dagster_job_name: str = Field(
        default="ingest_raw_file_job",
        description="Default Dagster job name to trigger after ingestion.",
    )

    @property
    def max_file_size_bytes(self) -> int:
        """Maximum file size in bytes."""
        return self.max_file_size_mb * 1024 * 1024


class MetricsSettings(ComponentSettings):
    """Settings for the Prometheus ``/metrics`` endpoint.

    The endpoint is served on a separate port so it is never reachable through
    the public API port; compose binds it to ``0.0.0.0`` and only ``expose``s it
    on the internal network. Outside a container it defaults to loopback.
    Environment variables are prefixed with ``PLUGINLAKE_METRICS_``.
    """

    model_config = component_config("metrics")

    enabled: bool = Field(default=True, description="Collect HTTP metrics and serve them on the metrics port.")
    host: str = Field(default="127.0.0.1", description="Bind address of the internal metrics server.")
    port: int = Field(default=9464, ge=1, le=65535, description="Port of the internal metrics server.")
