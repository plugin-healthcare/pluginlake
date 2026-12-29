"""Tests for the packaged production CLI and the source checkout's dev stack."""

import json
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from pluginlake.cli import main, up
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
    assert up.run_up(config_path, detach=True, build=False, dev=True) == 0
    assert _profiles_in(captured_cmd[0]) == ["ui", "lineage"]
    assert captured_cmd[0][-2:] == ["up", "-d"]


def test_run_up_without_lineage_omits_profile(tmp_path: Path, captured_cmd: list[list[str]]):
    config_path = _write_config(tmp_path, "lineage = false")
    assert up.run_up(config_path, build=False, dev=True) == 0
    assert "lineage" not in _profiles_in(captured_cmd[0])


def test_run_up_invalid_config_returns_error(tmp_path: Path, captured_cmd: list[list[str]]):
    config_path = _write_config(tmp_path, 'lineage = "maybe"')
    assert up.run_up(config_path, dev=True) == 1
    assert captured_cmd == []


def test_run_down_stops_all_profiles(captured_cmd: list[list[str]]):
    assert up.run_down(volumes=True, dev=True) == 0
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
        assert re.fullmatch(r"\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", tag)


def test_marquez_uses_dedicated_persistent_database(dev_compose: dict):
    services = dev_compose["services"]
    assert services["marquez"]["environment"]["POSTGRES_HOST"] == "marquez-db"
    volume_name, _, mount = services["marquez-db"]["volumes"][0].partition(":")
    assert volume_name in dev_compose["volumes"]
    assert volume_name not in str(services["postgres"]["volumes"])
    assert mount.startswith("/var/lib/postgresql/17/data")


def test_postgres_data_in_named_volume_at_pgdata(dev_compose: dict):
    volume_name, _, mount = dev_compose["services"]["postgres"]["volumes"][0].partition(":")
    assert volume_name in dev_compose["volumes"]
    assert mount == "/var/lib/postgresql/17/data"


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

    def _fake_run(cmd: list[str], cwd: Path, env: dict[str, str] | None, *, check: bool) -> subprocess.CompletedProcess:
        files = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "-f"]
        override = json.loads(Path(files[1]).read_text(encoding="utf-8")) if len(files) > 1 else None
        captured.append({"cmd": cmd, "cwd": cwd, "override": override, "env": env})
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(up.subprocess, "run", _fake_run)
    return captured


def _config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "pluginlake.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_up_without_monitoring(tmp_path: Path, override_calls: list[dict]):
    assert up.run_up(_config(tmp_path, "[station]\n"), dev=True) == 0
    cmd, override = override_calls[0]["cmd"], override_calls[0]["override"]
    assert "monitoring" not in _profiles_in(cmd)
    assert "prometheus" not in override["services"]


def test_up_with_monitoring(tmp_path: Path, override_calls: list[dict]):
    config = _config(tmp_path, '[monitoring]\nenabled = true\nstation_id = "ds-001"\n')
    assert up.run_up(config, detach=True, dev=True) == 0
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
    up.run_up(config, dev=True)
    cmd, override = override_calls[0]["cmd"], override_calls[0]["override"]
    assert cmd[cmd.index("--scale") + 1] == "cadvisor=0"
    assert cmd.index("--scale") > cmd.index("up")
    assert override["services"]["prometheus"]["environment"]["PROMETHEUS_SCRAPE_CADVISOR"] == "false"


def test_up_invalid_monitoring_config(tmp_path: Path, override_calls: list[dict], capsys: pytest.CaptureFixture[str]):
    config = _config(tmp_path, '[monitoring]\nstation_id = "not valid"\n')
    assert up.run_up(config, dev=True) == 1
    assert not override_calls
    assert "Invalid station config" in capsys.readouterr().err


def test_down_always_includes_monitoring(override_calls: list[dict]):
    assert up.run_down(dev=True) == 0
    cmd = override_calls[0]["cmd"]
    assert "monitoring" in _profiles_in(cmd)
    assert cmd[-1] == "down"


def test_dev_cli_mounts_projects_without_rebuild(tmp_path: Path, override_calls: list[dict]):
    config = _config(tmp_path, '[[projects]]\nname = "demo"\npath = "demo"\n')
    with patch("pluginlake.cli.main.setup_logging"):
        assert main(["up", "--config", str(config), "--dev", "--no-build", "-d"]) == 0
        assert main(["down", "--dev", "-v"]) == 0
    start, stop = override_calls
    assert start["cmd"][-2:] == ["up", "-d"]
    for service in ("dagster", "pluginlake"):
        entry = start["override"]["services"][service]
        assert entry["environment"]["PLUGINLAKE_PROJECTS"] == "-e /opt/projects/demo"
        assert entry["volumes"] == [f"{tmp_path / 'demo'}:/opt/projects/demo"]
    assert _profiles_in(stop["cmd"]) == ["ui", "lineage", "monitoring"]
    assert stop["cmd"][-2:] == ["down", "-v"]


_IMAGE_ENV = {"PLUGINLAKE_IMAGE_API": "ghcr.io/plugin-healthcare/pluginlake/api:0.2.0@sha256:" + "a" * 64}


@pytest.fixture
def released_station(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(up, "released_image_env", lambda: dict(_IMAGE_ENV))
    for key in ("PLUGINLAKE_HOME", "PLUGINLAKE_UID", "PLUGINLAKE_GID"):
        monkeypatch.delenv(key, raising=False)
    return _config(tmp_path, '[node]\ndomain = "station.example.org"\n[monitoring]\ncadvisor = false\n')


@pytest.mark.parametrize("custom_home", [None, "node-data"])
def test_prod_cli_setup_up_down_use_one_packaged_stack(
    released_station: Path, custom_home: str | None, monkeypatch: pytest.MonkeyPatch, override_calls: list[dict]
):
    if custom_home:
        monkeypatch.setenv("PLUGINLAKE_HOME", custom_home)
    monkeypatch.setenv("PLUGINLAKE_IMAGE_API", "local:latest")
    station = released_station.parent
    env_file = station / (custom_home or ".pluginlake") / "compose.env"
    config_arg = ["--config", str(released_station)]
    with patch("pluginlake.cli.main.setup_logging"):
        assert main(["setup", *config_arg, "--host-home", "/on/docker-host/node"]) == 0
        (env_file.parent / "secrets" / "zitadel_admin_password").unlink()  # Not mounted by any service.
        assert main(["up", *config_arg, "-d"]) == 0
        assert main(["down", *config_arg, "-v"]) == 0
    assert "CADVISOR_REPLICAS='0'" in env_file.read_text(encoding="utf-8").splitlines()
    base = ["docker", "compose", "--project-directory", str(station), "--env-file", str(env_file)]
    base += ["-f", str(up.PROD_COMPOSE_FILE)]
    assert [call["cmd"] for call in override_calls] == [[*base, "up", "-d"], [*base, "down", "-v"]]
    for call in override_calls:
        assert call["cwd"] == station
        assert call["env"]["PLUGINLAKE_IMAGE_API"] == _IMAGE_ENV["PLUGINLAKE_IMAGE_API"]
        assert call["env"]["PLUGINLAKE_STACK_DIR"] == str(up.STACK_DIR)
        assert "PLUGINLAKE_HOME" not in call["env"]  # Compose must use the Docker host path from setup.


def test_setup_explicit_home_and_docker_host_path(released_station: Path, monkeypatch: pytest.MonkeyPatch):
    home = released_station.parent / "mounted"
    monkeypatch.setenv("PLUGINLAKE_HOME", "unused")
    with patch("pluginlake.cli.main.setup_logging"):
        assert main(["setup", "--config", str(released_station), "--home", str(home), "--host-home", "/srv/node"]) == 0
    assert "PLUGINLAKE_HOME='/srv/node'" in (home / "compose.env").read_text(encoding="utf-8").splitlines()
    assert not (released_station.parent / "unused").exists()


@pytest.fixture
def prepared_station(released_station: Path) -> Path:
    with patch("pluginlake.cli.main.setup_logging"):
        assert main(["setup", "--config", str(released_station)]) == 0
    return released_station


@pytest.mark.parametrize("problem", ["missing", "directory", "unreadable", "symlink-loop"])
def test_bad_mounted_secret_blocks_only_up(
    prepared_station: Path, problem: str, captured_cmd: list[list[str]], capsys: pytest.CaptureFixture[str]
):
    folder = prepared_station.parent / ".pluginlake" / "secrets"
    secret = folder / "zitadel_steps.yaml"
    password = (folder / "zitadel_admin_password").read_text().strip()
    if problem == "unreadable":
        secret.chmod(0o040)  # Group-read does not confer access when the UID matches the owner.
    else:
        secret.unlink()
        if problem == "directory":
            secret.mkdir()
        elif problem == "symlink-loop":
            secret.symlink_to(secret.name)

    assert up.run_up(prepared_station, detach=True) == 1
    assert not captured_cmd
    output = capsys.readouterr()
    assert secret.name in output.err
    assert password not in output.err + output.out
    assert up.run_down(config_path=prepared_station) == 0
    assert captured_cmd[0][-1] == "down"


def test_up_checks_effective_compose_identity(
    prepared_station: Path, captured_cmd: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys
):
    home = prepared_station.parent / ".pluginlake"
    folder = home / "secrets"
    owner = (folder / "postgres_password").stat()
    env_file = home / "compose.env"
    env_file.write_text(
        env_file.read_text().replace(f"PLUGINLAKE_UID='{owner.st_uid}'", f"PLUGINLAKE_UID='{owner.st_uid + 1}'")
    )
    for secret in folder.iterdir():
        secret.chmod(0o040)
    assert up.run_up(prepared_station, detach=True) == 0  # The configured GID, not the CLI's UID, grants access.

    monkeypatch.setenv("PLUGINLAKE_GID", str(owner.st_gid + 1))
    assert up.run_up(prepared_station, detach=True) == 1
    assert "postgres_password" in capsys.readouterr().err
    assert len(captured_cmd) == 1


@pytest.mark.parametrize("identity", ["missing", "invalid", "bad-encoding"])
def test_up_fails_closed_on_unknown_identity(
    prepared_station: Path, identity: str, captured_cmd: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys
):
    env_file = prepared_station.parent / ".pluginlake" / "compose.env"
    if identity == "missing":
        env_file.write_text("PLUGINLAKE_UID='1000'\n")
    elif identity == "bad-encoding":
        env_file.write_bytes(b"\xff")
    else:
        monkeypatch.setenv("PLUGINLAKE_GID", "invalid-value")
    assert up.run_up(prepared_station, detach=True) == 1
    assert not captured_cmd
    err = capsys.readouterr().err
    assert "PLUGINLAKE_GID" in err
    assert "invalid-value" not in err


def test_prod_up_without_released_images(
    tmp_path: Path, override_calls: list[dict], capsys: pytest.CaptureFixture[str]
):
    assert up.run_up(_config(tmp_path, "[station]\n")) == 1
    assert not override_calls
    assert "no released images" in capsys.readouterr().err


def test_prod_up_rejects_projects(
    released_station: Path, override_calls: list[dict], capsys: pytest.CaptureFixture[str]
):
    config = _config(released_station.parent, '[[projects]]\nname = "demo"\nsource = "demo==1.0"\n')
    assert up.run_up(config) == 1
    assert not override_calls
    assert "--dev" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["up", "down"])
def test_prod_requires_setup(
    released_station: Path, command: str, override_calls: list[dict], capsys: pytest.CaptureFixture[str]
):
    with patch("pluginlake.cli.main.setup_logging"):
        assert main([command, "--config", str(released_station)]) == 1
    assert not override_calls
    error = capsys.readouterr().err
    assert str(released_station.parent / ".pluginlake" / "compose.env") in error
    assert "pluginlake setup" in error
