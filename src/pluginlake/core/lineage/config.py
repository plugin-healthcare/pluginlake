"""OpenLineage settings for the Dagster lineage bridge (ADR-007)."""

from pydantic import Field

from pluginlake.config import ComponentSettings, component_config


class LineageSettings(ComponentSettings):
    """Settings for emitting OpenLineage events.

    ``url`` and ``job_namespace`` use the standard OpenLineage variables
    ``OPENLINEAGE_URL`` and ``OPENLINEAGE_NAMESPACE``; the other settings use the
    ``PLUGINLAKE_LINEAGE_`` prefix. Emission is off while ``url`` is unset. With
    ``lineage = true`` in ``pluginlake.toml``, ``pluginlake up`` sets the URL to
    ``http://marquez:5000`` and the namespace to the station's ``lineage_namespace``.
    """

    model_config = component_config("lineage")
    model_config["validate_by_name"] = True

    url: str | None = Field(
        default=None,
        validation_alias="OPENLINEAGE_URL",
        description="Base URL of the OpenLineage backend, e.g. Marquez.",
    )
    job_namespace: str = Field(
        default="pluginlake",
        validation_alias="OPENLINEAGE_NAMESPACE",
        description="OpenLineage namespace for Dagster asset jobs; one per node.",
    )
    endpoint: str = Field(default="api/v1/lineage", description="OpenLineage API path relative to `url`.")
    timeout: float = Field(default=5.0, description="HTTP timeout in seconds per request.")
    retries: int = Field(default=1, ge=0, description="HTTP retries per event on connection errors and 5xx responses.")
    dataset_namespace: str = Field(default="ducklake", description="OpenLineage namespace for DuckLake datasets.")

    @property
    def enabled(self) -> bool:
        """Whether an OpenLineage backend is configured."""
        return bool(self.url)
