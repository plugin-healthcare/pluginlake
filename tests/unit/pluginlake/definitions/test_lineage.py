"""Tests for the core lineage sensor definitions."""

from unittest.mock import MagicMock, patch

from dagster import RunStatusSensorContext

from pluginlake.core.lineage.config import LineageSettings
from pluginlake.definitions.lineage import lineage_definitions


def test_no_sensor_without_lineage_url():
    defs = lineage_definitions(LineageSettings(url=None))
    assert not defs.get_repository_def().sensor_defs


def test_sensor_registered_with_lineage_url():
    defs = lineage_definitions(LineageSettings(url="http://marquez:5000"))
    assert [s.name for s in defs.get_repository_def().sensor_defs] == ["openlineage_sensor"]


def test_sensor_tick_uses_settings_from_its_code_location():
    settings = LineageSettings(url="http://marquez:5000", job_namespace="station-a")
    repo = lineage_definitions(settings).get_repository_def()
    sensor = repo.get_sensor_def("openlineage_sensor")
    context = MagicMock(spec=RunStatusSensorContext)
    context.repository_def = repo
    with patch("pluginlake.definitions.lineage.build_run_events", return_value=[]) as build:
        sensor(context)
    assert build.call_args.kwargs["settings"] is settings
