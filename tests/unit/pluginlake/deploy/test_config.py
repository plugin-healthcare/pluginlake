"""Tests for station deployment configuration."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from pluginlake.config import SettingsLoadError
from pluginlake.deploy.config import (
    BootstrapSettings,
    GroupsHookSettings,
    MonitoringSettings,
    ProjectSpec,
    StationConfig,
    load_station_config,
)


@pytest.mark.parametrize(
    ("settings", "obsolete_key"),
    [
        (BootstrapSettings, "PLUGINLAKE_BOOTSTRAP_PROTECTED_SUBDOMAINS"),
        (GroupsHookSettings, "PLUGINLAKE_GROUPS_HOOK_SIGNING_KEY_FILE"),
    ],
)
def test_dotenv_cannot_override_edge_contracts(tmp_path, monkeypatch, settings, obsolete_key):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(f"{obsolete_key}=unused\n", encoding="utf-8")
    with pytest.raises(SettingsLoadError, match=obsolete_key):
        settings.load()


def test_local_project_install_spec():
    project = ProjectSpec(name="ehds-demo", path=Path("../pluginlake-ehds-demo"))
    assert project.is_local
    assert project.install_spec() == "-e /opt/projects/pluginlake-ehds-demo"


def test_source_project_install_spec():
    project = ProjectSpec(name="x", source="x @ git+https://example.com/x@v1")
    assert not project.is_local
    assert project.install_spec() == "x @ git+https://example.com/x@v1"


def test_requires_exactly_one_origin():
    with pytest.raises(ValueError, match="exactly one"):
        ProjectSpec(name="x")
    with pytest.raises(ValueError, match="exactly one"):
        ProjectSpec(name="x", path=Path("a"), source="b==1.0")


def test_projects_env_joins_specs():
    config = StationConfig(
        projects=[
            ProjectSpec(name="a", path=Path("../a")),
            ProjectSpec(name="b", source="b==1.0"),
        ]
    )
    assert config.projects_env() == "-e /opt/projects/a b==1.0"
    assert [p.name for p in config.local_projects] == ["a"]


def test_duplicate_names_rejected():
    with pytest.raises(ValueError, match="duplicate project names"):
        StationConfig(
            projects=[
                ProjectSpec(name="a", path=Path("../a")),
                ProjectSpec(name="a", source="a==1.0"),
            ]
        )


def test_load_station_config(tmp_path: Path):
    toml = tmp_path / "pluginlake.toml"
    toml.write_text(
        '[station]\nendpoint_url = "http://x"\n\n[[projects]]\nname = "ehds-demo"\npath = "../pluginlake-ehds-demo"\n',
        encoding="utf-8",
    )
    config = load_station_config(toml)
    assert config.station.endpoint_url == "http://x"
    assert config.station.dashboards is True
    assert config.station.lineage is False
    assert config.projects[0].name == "ehds-demo"
    assert config.projects_env() == "-e /opt/projects/pluginlake-ehds-demo"


def test_load_missing_config_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_station_config(tmp_path / "nope.toml")


@pytest.mark.parametrize(
    ("toml", "location"),
    [
        ("[stations]", ("stations",)),
        ("[station]\ndashbord = true", ("station", "dashbord")),
        ('[node]\ndomian = "lake.test"', ("node", "domian")),
        ("[monitoring]\nenable = true", ("monitoring", "enable")),
        ('[[projects]]\nname = "demo"\npath = "../demo"\nbranch = "main"', ("projects", 0, "branch")),
    ],
)
def test_unknown_station_config_keys_are_rejected(tmp_path, toml, location):
    path = tmp_path / "pluginlake.toml"
    path.write_text(toml, encoding="utf-8")
    with pytest.raises(ValidationError) as error:
        load_station_config(path)
    assert [(e["loc"], e["type"]) for e in error.value.errors()] == [(location, "extra_forbidden")]


def test_monitoring_defaults_off():
    monitoring = StationConfig().monitoring
    assert monitoring.enabled is False
    assert monitoring.cadvisor is True


def test_load_monitoring_section(tmp_path: Path):
    toml = tmp_path / "pluginlake.toml"
    toml.write_text(
        '[monitoring]\nenabled = true\ncadvisor = false\nstation_id = "ds-001"\n',
        encoding="utf-8",
    )
    monitoring = load_station_config(toml).monitoring
    assert monitoring.enabled is True
    assert monitoring.cadvisor is False
    assert monitoring.station_id == "ds-001"


@pytest.mark.parametrize("publish", ["9090", "localhost:9090", "10.0.0.5", "10.0.0.5:9090:1"])
def test_monitoring_rejects_invalid_publish(publish: str):
    with pytest.raises(ValueError, match="publish"):
        MonitoringSettings(publish=publish)


@pytest.mark.parametrize("station_id", ["has space", 'quo"te', ""])
def test_monitoring_rejects_unsafe_station_id(station_id: str):
    with pytest.raises(ValueError, match="station_id"):
        MonitoringSettings(station_id=station_id)


def test_load_station_config_lineage_enabled(tmp_path: Path):
    toml = tmp_path / "pluginlake.toml"
    toml.write_text('[station]\nlineage = true\nlineage_namespace = "ds-test-001"\n', encoding="utf-8")
    station = load_station_config(toml).station
    assert station.lineage is True
    assert station.lineage_namespace == "ds-test-001"


def test_lineage_namespace_must_not_be_empty():
    with pytest.raises(ValueError, match="lineage_namespace"):
        StationConfig.model_validate({"station": {"lineage_namespace": ""}})
