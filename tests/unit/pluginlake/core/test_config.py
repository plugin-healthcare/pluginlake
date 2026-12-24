"""Tests for the DuckLake settings."""

from pathlib import Path
from typing import cast

import pytest

from pluginlake.config import SettingsLoadError
from pluginlake.core.config import DuckLakeSettings


@pytest.fixture
def secrets_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Run without a ``.env`` and read secret files from a temporary directory."""
    monkeypatch.chdir(tmp_path)
    directory = tmp_path / "secrets"
    directory.mkdir()
    monkeypatch.setitem(cast("dict[str, object]", DuckLakeSettings.model_config), "secrets_dir", directory)
    for name in ("HOST", "USER", "DB", "PASSWORD"):
        monkeypatch.delenv(f"PLUGINLAKE_DUCKLAKE_PG_{name}", raising=False)
    return directory


@pytest.fixture
def ducklake_env(monkeypatch: pytest.MonkeyPatch, secrets_dir: Path) -> Path:
    monkeypatch.setenv("PLUGINLAKE_DUCKLAKE_PG_HOST", "postgres")
    monkeypatch.setenv("PLUGINLAKE_DUCKLAKE_PG_USER", "ducklake")
    monkeypatch.setenv("PLUGINLAKE_DUCKLAKE_PG_DB", "ducklake")
    return secrets_dir


def test_password_from_secret_file(ducklake_env: Path):
    (ducklake_env / "ducklake_unrelated.der").write_bytes(b"\xff")
    (ducklake_env / "ducklake_pg_password").write_text("from-secret\n", encoding="utf-8")
    settings = DuckLakeSettings.load()
    assert settings.pg_password.get_secret_value() == "from-secret"
    assert "password=from-secret" in settings.pg_connection_string


def test_environment_wins_over_secret_file(monkeypatch: pytest.MonkeyPatch, ducklake_env: Path):
    (ducklake_env / "ducklake_pg_password").write_text("from-secret", encoding="utf-8")
    monkeypatch.setenv("PLUGINLAKE_DUCKLAKE_PG_PASSWORD", "from-env")
    assert DuckLakeSettings.load().pg_password.get_secret_value() == "from-env"


def test_password_is_hidden_in_repr(ducklake_env: Path):
    (ducklake_env / "ducklake_pg_password").write_text("from-secret", encoding="utf-8")
    assert "from-secret" not in repr(DuckLakeSettings.load())


@pytest.mark.usefixtures("secrets_dir")
def test_load_names_what_is_missing():
    with pytest.raises(SettingsLoadError) as excinfo:
        DuckLakeSettings.load()
    message = str(excinfo.value)
    assert "PLUGINLAKE_DUCKLAKE_PG_HOST" in message
    assert "ducklake_pg_password" in message
