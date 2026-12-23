"""Tests for shared project base classes and naming helpers."""

import duckdb
import pytest
from pydantic import SecretStr

from pluginlake.config import SettingsLoadError
from pluginlake.plugins.base import (
    Connector,
    ProjectSettings,
    asset_urn,
    catalog_table,
    data_path,
    project_settings_config,
)


def test_asset_urn_format():
    assert asset_urn("ehds-demo", "raw", "patients") == "urn:pluginlake:ehds-demo:dataset:raw:patients"


def test_catalog_table_format():
    assert catalog_table("ducklake", "processed", "omop_person") == "ducklake.processed.omop_person"


def test_data_path_local():
    assert data_path("/srv/data", "ehds-demo", "raw", "patients") == "/srv/data/ehds-demo/raw/patients/"


def test_data_path_preserves_uri_scheme():
    assert data_path("s3://bucket", "proj", "raw", "t") == "s3://bucket/proj/raw/t/"


def test_data_path_strips_trailing_slash_on_base():
    assert data_path("/srv/data/", "proj", "raw", "t") == "/srv/data/proj/raw/t/"


def test_project_settings_load_from_their_own_sources(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CUSTOM_TOKEN", raising=False)
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "custom_token").write_text("file-value\n")
    dotenv = tmp_path / ".env"
    dotenv.write_text("UNRELATED_TOKEN=ignored\n")

    class Settings(ProjectSettings):
        model_config = project_settings_config("CUSTOM_")
        model_config["secrets_dir"] = secrets

        token: SecretStr

    assert Settings.load().token.get_secret_value() == "file-value"
    dotenv.write_text("CUSTOM_TOKEN=dotenv-value\n")
    assert Settings.load().token.get_secret_value() == "dotenv-value"
    monkeypatch.setenv("CUSTOM_TOKEN", "env-value")
    assert Settings.load().token.get_secret_value() == "env-value"
    assert Settings(token=SecretStr("explicit")).token.get_secret_value() == "explicit"

    dotenv.write_text("CUSTOM_TOKNE=typo\n")
    with pytest.raises(SettingsLoadError, match="CUSTOM_TOKNE"):
        Settings.load()


def test_connector_requires_implementation():
    class MyConnector(Connector):
        @property
        def name(self) -> str:
            return "my"

        def configure_duckdb(self, conn: duckdb.DuckDBPyConnection) -> None:
            del conn

    connector = MyConnector()
    assert connector.name == "my"
    assert isinstance(connector, Connector)
