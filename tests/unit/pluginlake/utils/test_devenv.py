"""Tests for configuring local development service checks."""

from unittest.mock import patch

from pluginlake.utils.devenv import check_dev_services


def test_checks_use_configured_endpoints_and_timeout(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLUGINLAKE_DEVENV_POSTGRES_HOST", "postgres.test")
    monkeypatch.setenv("PLUGINLAKE_DEVENV_POSTGRES_PORT", "5433")
    monkeypatch.setenv("PLUGINLAKE_DEVENV_DAGSTER_URL", "http://dagster.test/server_info")
    monkeypatch.setenv("PLUGINLAKE_DEVENV_API_URL", "http://api.test/health")
    monkeypatch.setenv("PLUGINLAKE_DEVENV_TIMEOUT", "1.5")
    with (
        patch("pluginlake.utils.devenv.socket.create_connection") as connect,
        patch("pluginlake.utils.devenv.httpx.get") as get,
    ):
        statuses = check_dev_services()
    connect.assert_called_once_with(("postgres.test", 5433), timeout=1.5)
    assert [(c.args[0], c.kwargs["timeout"]) for c in get.call_args_list] == [
        ("http://dagster.test/server_info", 1.5),
        ("http://api.test/health", 1.5),
    ]
    assert all(s.ok for s in statuses)
