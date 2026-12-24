"""Tests for pluginlake.config."""

import logging
import traceback
from pathlib import Path

import pytest
from pydantic import ValidationError, field_validator

from pluginlake.api.config import LogSettings, ServerSettings
from pluginlake.config import (
    ComponentSettings,
    Locked,
    LogLevel,
    PluginlakeSettings,
    SettingsLoadError,
    StorageLayer,
    component_config,
)
from pluginlake.core.config import StorageSettings


def test_defaults(settings):
    assert settings.debug is False
    assert settings.verbose is False
    assert settings.log_level == LogLevel.INFO


def test_debug_overrides_log_level():
    s = PluginlakeSettings(debug=True, log_level=LogLevel.WARNING)
    assert s.effective_log_level == logging.DEBUG


def test_verbose_overrides_log_level():
    s = PluginlakeSettings(verbose=True, log_level=LogLevel.WARNING)
    assert s.effective_log_level == logging.DEBUG


def test_effective_log_level():
    s = PluginlakeSettings(log_level=LogLevel.ERROR)
    assert s.effective_log_level == logging.ERROR


def test_from_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PLUGINLAKE_LOG_LEVEL", "WARNING")
    monkeypatch.setenv("PLUGINLAKE_DEBUG", "true")
    s = PluginlakeSettings.load()
    assert s.log_level == LogLevel.WARNING
    assert s.debug is True


def test_storage_layer_values():
    assert StorageLayer.RAW == "raw"
    assert StorageLayer.PROCESSED == "processed"
    assert StorageLayer.OUTPUT == "output"


def test_storage_layer_iteration():
    layers = list(StorageLayer)
    assert len(layers) == len(StorageLayer)


def test_storage_settings_defaults():
    s = StorageSettings()
    assert s.base_dir.is_absolute()
    assert s.backend == "local"


def test_storage_settings_resolves_to_absolute(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "relative")
    assert s.base_dir.is_absolute()


def test_storage_settings_layer_dirs(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    assert s.raw_dir == tmp_path / "lake" / "raw"
    assert s.processed_dir == tmp_path / "lake" / "processed"
    assert s.output_dir == tmp_path / "lake" / "output"


def test_storage_settings_get_layer_path(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    path = s.get_layer_path(StorageLayer.RAW, "patients", "file.parquet")
    assert path == tmp_path / "lake" / "raw" / "patients" / "file.parquet"


def test_storage_settings_get_layer_path_no_parts(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    path = s.get_layer_path(StorageLayer.OUTPUT)
    assert path == tmp_path / "lake" / "output"


def test_storage_settings_ensure_directories(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    s.ensure_directories()
    assert (tmp_path / "lake" / "raw").is_dir()
    assert (tmp_path / "lake" / "processed").is_dir()
    assert (tmp_path / "lake" / "output").is_dir()


def test_storage_settings_ensure_directories_idempotent(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    s.ensure_directories()
    s.ensure_directories()
    assert (tmp_path / "lake" / "raw").is_dir()


def test_storage_settings_layer_dirs_property(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    dirs = s.layer_dirs
    assert len(dirs) == len(StorageLayer)
    assert dirs[StorageLayer.RAW] == tmp_path / "lake" / "raw"
    assert dirs[StorageLayer.PROCESSED] == tmp_path / "lake" / "processed"
    assert dirs[StorageLayer.OUTPUT] == tmp_path / "lake" / "output"


def test_storage_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("PLUGINLAKE_STORAGE_BASE_DIR", str(tmp_path / "envdata"))
    monkeypatch.setenv("PLUGINLAKE_STORAGE_BACKEND", "local")
    s = StorageSettings()
    assert s.base_dir == tmp_path / "envdata"
    assert s.backend == "local"


def test_server_settings_defaults():
    s = ServerSettings()
    assert s.host == "0.0.0.0"  # noqa: S104
    assert s.port == ServerSettings.model_fields["port"].default


def test_server_settings_from_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PLUGINLAKE_SERVER_HOST", "127.0.0.1")
    monkeypatch.setenv("PLUGINLAKE_SERVER_PORT", "9090")
    s = ServerSettings()
    assert s.host == "127.0.0.1"
    assert s.port == 9090


def test_all_default_configs_load():
    """All settings classes with only optional fields instantiate without error."""
    PluginlakeSettings.load()
    StorageSettings()
    ServerSettings()


def test_invalid_log_level_gives_clear_error():
    with pytest.raises(ValidationError, match="log_level"):
        PluginlakeSettings(log_level="NONEXISTENT")  # type: ignore[invalid-argument-type]


def test_invalid_storage_backend_gives_clear_error():
    with pytest.raises(ValidationError, match="backend"):
        StorageSettings(backend="s3")  # ty: ignore[invalid-argument-type]


def test_storage_layers_writable_after_ensure(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    s.ensure_directories()
    for layer_dir in s.layer_dirs.values():
        assert layer_dir.is_dir()
        test_file = layer_dir / "_write_test"
        test_file.write_text("ok")
        assert test_file.read_text() == "ok"
        test_file.unlink()


def test_storage_layers_writable_via_get_layer_path(tmp_path: Path):
    s = StorageSettings(base_dir=tmp_path / "lake")
    s.ensure_directories()
    target = s.get_layer_path(StorageLayer.RAW, "test.parquet")
    target.write_text("data")
    assert target.read_text() == "data"


# ---------------------------------------------------------------------------
# LogSettings
# ---------------------------------------------------------------------------


def test_log_settings_defaults():
    s = LogSettings()
    assert s.base_dir.is_absolute()


def test_log_settings_directory_properties(tmp_path: Path):
    s = LogSettings(base_dir=tmp_path / "logs")
    assert s.query_log_dir == tmp_path / "logs" / "query_log"
    assert s.ingestion_log_dir == tmp_path / "logs" / "ingestion_log"


def test_log_settings_ensure_directories(tmp_path: Path):
    s = LogSettings(base_dir=tmp_path / "logs")
    s.ensure_directories()
    assert s.query_log_dir.is_dir()
    assert s.ingestion_log_dir.is_dir()


def test_log_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("PLUGINLAKE_LOGS_BASE_DIR", str(tmp_path / "custom"))
    s = LogSettings()
    assert s.base_dir == tmp_path / "custom"


# ---------------------------------------------------------------------------
# ComponentSettings
# ---------------------------------------------------------------------------


class _ExampleSettings(ComponentSettings):
    model_config = component_config("example")

    url: str = "http://example"


class _LockedExampleSettings(_ExampleSettings):
    revision: Locked[int] = 1


def test_locked_setting_keeps_default_and_allows_other_overrides(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLUGINLAKE_EXAMPLE_REVISION", raising=False)
    settings = _LockedExampleSettings(url="http://override", _secrets_dir=tmp_path)
    assert settings.model_dump() == {"revision": 1, "url": "http://override"}
    with pytest.raises(ValidationError, match="Field is frozen"):
        settings.revision = 2  # ty: ignore[invalid-assignment] (exercise the runtime lock)


def test_locked_setting_rejects_even_its_default_as_an_argument():
    with pytest.raises(ValidationError, match=r"(?s)revision.*setting is locked"):
        _LockedExampleSettings(revision=1)


@pytest.mark.parametrize("source", ["env", "dotenv", "secret"])
def test_load_names_locked_setting_from_each_source(source, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    key = "PLUGINLAKE_EXAMPLE_REVISION"
    monkeypatch.delenv(key, raising=False)
    monkeypatch.setitem(_LockedExampleSettings.model_config, "secrets_dir", tmp_path)
    if source == "env":
        monkeypatch.setenv(key, "2")
    elif source == "dotenv":
        (tmp_path / ".env").write_text(f"{key}=2\n")
    else:
        (tmp_path / "example_revision").write_text("2\n")
    with pytest.raises(SettingsLoadError, match=f"{key}: .*setting is locked"):
        _LockedExampleSettings.load()


def test_component_settings_skip_other_components_in_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("PLUGINLAKE_EXAMPLE_URL=http://dotenv\nPLUGINLAKE_SERVER_PORT=1\n", encoding="utf-8")
    assert _ExampleSettings.load().url == "http://dotenv"


def test_component_settings_reject_unknown_own_key_in_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("PLUGINLAKE_EXAMPLE_ULR=private-test-value\n", encoding="utf-8")
    with pytest.raises(SettingsLoadError, match="PLUGINLAKE_EXAMPLE_ULR") as error:
        _ExampleSettings.load()
    assert "private-test-value" not in "".join(traceback.format_exception(error.value))


def test_settings_traceback_omits_validator_supplied_values(monkeypatch):
    class ValidatedSettings(_ExampleSettings):
        @field_validator("url")
        @classmethod
        def validate_url(cls, value: str) -> str:
            msg = f"Invalid address: {value}"
            raise ValueError(msg)

    monkeypatch.setenv("PLUGINLAKE_EXAMPLE_URL", "private-test-value")
    with pytest.raises(SettingsLoadError, match="PLUGINLAKE_EXAMPLE_URL: Invalid value") as error:
        ValidatedSettings.load()
    assert "private-test-value" not in "".join(traceback.format_exception(error.value))


def test_component_config_rejects_invalid_name():
    with pytest.raises(ValueError, match="invalid component name"):
        component_config("Duck-Lake")
