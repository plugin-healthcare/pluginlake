"""Tests for ``pluginlake up`` / ``pluginlake down``: compose profiles, lineage and monitoring."""

import json
import re
from pathlib import Path

import pytest
import yaml

from pluginlake.cli import up
from pluginlake.cli.main import main
from pluginlake.deploy.config import StationConfig, StationSettings

_COMPOSE_DIR = up._find_compose_dir()
_LINEAGE_SERVICES = ("marquez-db", "marquez", "marquez-web")


@pytest.fixture
def captured_cmd(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
        calls.append(cmd)
        return 0

    monkeypatch.setattr(up, "_run", fake_run)
    return calls


@pytest.fixture
def dev_compose() -> dict:
    assert _COMPOSE_DIR is not None
    return yaml.safe_load((_COMPOSE_DIR / "docker-compose.dev.yaml").read_text(encoding="utf-8"))


def _profiles_in(cmd: list[str]) -> list[str]:
    return [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--profile"]


def _write_config(tmp_path: Path, station: str) -> Path:
    path = tmp_path / "pluginlake.toml"
    path.write_text(f"[station]\n{station}\n", encoding="utf-8")
    return path


def test_compose_profiles_default_is_ui_only():
    assert up._compose_profiles(StationSettings()) == ["ui"]


def test_compose_profiles_with_lineage():
    settings = StationSettings(dashboards=False, lineage=True)
    assert up._compose_profiles(settings) == ["lineage"]


def test_run_up_enables_lineage_profile(tmp_path: Path, captured_cmd: list[list[str]]):
    config_path = _write_config(tmp_path, "lineage = true")
    assert up.run_up(config_path, detach=True, build=False) == 0
    assert _profiles_in(captured_cmd[0]) == ["ui", "lineage"]
    assert captured_cmd[0][-2:] == ["up", "-d"]


def test_run_up_without_lineage_omits_profile(tmp_path: Path, captured_cmd: list[list[str]]):
    config_path = _write_config(tmp_path, "lineage = false")
    assert up.run_up(config_path, build=False) == 0
    assert "lineage" not in _profiles_in(captured_cmd[0])


@pytest.mark.parametrize("field", ['lineage = "maybe"', "linage = true"])
def test_run_up_invalid_config_returns_error(tmp_path: Path, captured_cmd: list[list[str]], field: str):
    config_path = _write_config(tmp_path, field)
    assert up.run_up(config_path) == 1
    assert captured_cmd == []


def test_cli_selects_station_file_by_precedence(tmp_path: Path, monkeypatch, captured_cmd):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLUGINLAKE_CONFIG", raising=False)
    _write_config(tmp_path, "dashboards = true")
    Path("dotenv.toml").write_text("[station]\ndashboards = false\n")
    Path("env.toml").write_text("[station]\nlineage = true\n")

    assert main(["up"]) == 0
    assert _profiles_in(captured_cmd[-1]) == ["ui"]
    Path(".env").write_text("PLUGINLAKE_CONFIG=dotenv.toml\n")
    assert main(["up"]) == 0
    assert _profiles_in(captured_cmd[-1]) == []
    monkeypatch.setenv("PLUGINLAKE_CONFIG", "env.toml")
    assert main(["up"]) == 0
    assert _profiles_in(captured_cmd[-1]) == ["ui", "lineage"]
    assert main(["up", "--config", "dotenv.toml"]) == 0
    assert _profiles_in(captured_cmd[-1]) == []


def test_run_down_stops_all_profiles(captured_cmd: list[list[str]]):
    assert up.run_down(volumes=True) == 0
    assert _profiles_in(captured_cmd[0]) == ["ui", "lineage", "monitoring"]
    assert captured_cmd[0][-2:] == ["down", "-v"]


def test_override_sets_openlineage_env_on_dagster_when_enabled(tmp_path: Path):
    config = StationConfig(station=StationSettings(lineage=True, lineage_namespace="ds-test-001"))
    env = up._build_override(config, tmp_path / "pluginlake.toml")["services"]["dagster"]["environment"]
    assert env["OPENLINEAGE_URL"] == "http://marquez:5000"
    assert env["OPENLINEAGE_NAMESPACE"] == "ds-test-001"


def test_override_omits_openlineage_env_when_disabled(tmp_path: Path):
    override = up._build_override(StationConfig(), tmp_path / "pluginlake.toml")
    for service in override["services"].values():
        assert "OPENLINEAGE_URL" not in service["environment"]


def test_lineage_services_only_in_lineage_profile(dev_compose: dict):
    for name in _LINEAGE_SERVICES:
        assert dev_compose["services"][name]["profiles"] == ["lineage"]


def test_marquez_images_are_pinned(dev_compose: dict):
    for name in ("marquez", "marquez-web"):
        image = dev_compose["services"][name]["image"]
        repo, _, tag = image.partition(":")
        assert repo == f"marquezproject/{name}"
        assert re.fullmatch(r"\d+\.\d+\.\d+", tag)


def test_marquez_uses_dedicated_persistent_database(dev_compose: dict):
    services = dev_compose["services"]
    assert services["marquez"]["environment"]["POSTGRES_HOST"] == "marquez-db"
    volume_name, _, mount = services["marquez-db"]["volumes"][0].partition(":")
    assert volume_name in dev_compose["volumes"]
    assert volume_name not in str(services["postgres"]["volumes"])
    assert mount.startswith("/var/lib/postgresql/17/data")


def test_marquez_ui_bound_to_loopback_only(dev_compose: dict):
    services = dev_compose["services"]
    assert "ports" not in services["marquez"]
    assert "ports" not in services["marquez-db"]
    for port in services["marquez-web"]["ports"]:
        assert port.startswith("127.0.0.1:")


@pytest.fixture
def override_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture compose invocations (command and override contents) instead of running them."""
    captured: list[dict] = []

    def _fake_run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
        files = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "-f"]
        override = json.loads(Path(files[1]).read_text(encoding="utf-8")) if len(files) > 1 else None
        captured.append({"cmd": cmd, "override": override, "env": env})
        return 0

    monkeypatch.setattr(up, "_run", _fake_run)
    return captured


def _config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "pluginlake.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_up_without_monitoring(tmp_path: Path, override_calls: list[dict]):
    assert up.run_up(_config(tmp_path, "[station]\n")) == 0
    cmd, override = override_calls[0]["cmd"], override_calls[0]["override"]
    assert "monitoring" not in _profiles_in(cmd)
    assert "prometheus" not in override["services"]


def test_up_with_monitoring(tmp_path: Path, override_calls: list[dict]):
    config = _config(tmp_path, '[monitoring]\nenabled = true\nstation_id = "ds-001"\n')
    assert up.run_up(config, detach=True) == 0
    cmd, override = override_calls[0]["cmd"], override_calls[0]["override"]
    assert "monitoring" in _profiles_in(cmd)
    assert "--scale" not in cmd
    assert override["services"]["prometheus"]["environment"] == {
        "PROMETHEUS_STATION_ID": "ds-001",
        "PROMETHEUS_SCRAPE_CADVISOR": "true",
        "PROMETHEUS_RETENTION": "15d",
    }


def test_up_without_cadvisor_scales_it_to_zero(tmp_path: Path, override_calls: list[dict]):
    config = _config(tmp_path, "[monitoring]\nenabled = true\ncadvisor = false\n")
    up.run_up(config)
    cmd, override = override_calls[0]["cmd"], override_calls[0]["override"]
    assert cmd[cmd.index("--scale") + 1] == "cadvisor=0"
    assert cmd.index("--scale") > cmd.index("up")
    assert override["services"]["prometheus"]["environment"]["PROMETHEUS_SCRAPE_CADVISOR"] == "false"


def test_up_invalid_monitoring_config(tmp_path: Path, override_calls: list[dict], capsys: pytest.CaptureFixture[str]):
    config = _config(tmp_path, '[monitoring]\nstation_id = "not valid"\n')
    assert up.run_up(config) == 1
    assert not override_calls
    assert "Invalid station config" in capsys.readouterr().err


def test_down_always_includes_monitoring(override_calls: list[dict]):
    assert up.run_down() == 0
    cmd = override_calls[0]["cmd"]
    assert "monitoring" in _profiles_in(cmd)
    assert cmd[-1] == "down"
