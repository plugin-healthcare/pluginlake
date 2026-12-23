"""Configuration for the datastation dashboard."""

from pathlib import Path

import streamlit as st
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, NestedSecretsSettingsSource, PydanticBaseSettingsSource, SettingsConfigDict


class DashboardSettings(BaseSettings, frozen=True):
    """Datastation dashboard settings.

    All settings can be overridden via environment variables
    prefixed with ``PLUGINLAKE_DASHBOARD_``.
    """

    model_config = SettingsConfigDict(
        env_prefix="PLUGINLAKE_DASHBOARD_",
        env_file=".env",
        env_file_encoding="utf-8",
        dotenv_filtering="match_prefix",
        extra="forbid",
        secrets_dir="/run/secrets",
        secrets_dir_missing="ok",
        secrets_prefix="dashboard_",
        hide_input_in_errors=True,
    )

    api_url: str = Field(
        default="http://pluginlake:8000",
        description="Base URL of the local pluginlake FastAPI.",
    )
    api_timeout: float = Field(
        default=30.0,
        description="HTTP request timeout in seconds.",
    )
    api_key: SecretStr | None = Field(
        default=None,
        description="API key for authenticating with pluginlake.",
    )
    page_title: str = Field(
        default="pluginlake",
        description="Browser tab title.",
    )
    page_icon: str = Field(
        default=":hospital:",
        description="Streamlit page icon.",
    )
    domain: str = Field(
        default="pluginlake.localhost",
        description="Public domain of the node; the other web interfaces live on subdomains of it.",
    )
    datastation_id: str = Field(
        default="ds-local-001",
        description="Unique identifier for this datastation.",
    )
    datastation_name: str = Field(
        default="demo-1",
        description="Human-readable name for this datastation.",
    )
    assets_dir: Path = Field(
        default=Path("/app/assets"),
        description="Path to the shared assets directory (logos, images).",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],  # noqa: ARG003 (pydantic-settings hook)
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Use dashboard_<field> filenames, independently of the environment prefix."""
        return init_settings, env_settings, dotenv_settings, NestedSecretsSettingsSource(file_secret_settings)

    @property
    def logo_path(self) -> Path:
        """Return the brand logo inside the configured assets directory."""
        return self.assets_dir / "logo_plugin_rgb_flavicon.svg"


@st.cache_resource
def get_settings() -> DashboardSettings:
    """Load settings once for all pages and reruns in this process."""
    return DashboardSettings()
