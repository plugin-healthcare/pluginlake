"""Settings for local development tools."""

from pydantic import Field

from pluginlake.config import ComponentSettings, component_config


class DevEnvSettings(ComponentSettings):
    """Endpoints and timeout for checking the local development stack."""

    model_config = component_config("devenv")

    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    dagster_url: str = "http://localhost:3000/server_info"
    api_url: str = "http://localhost:8000/health"
    timeout: float = Field(default=2.0, gt=0)
