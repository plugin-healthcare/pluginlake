"""Dashboard settings, API client and public links."""

from importlib import import_module
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

DASHBOARD_DIR = Path(__file__).resolve().parents[3] / "src/pluginlake-ui/datastation"


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(DASHBOARD_DIR))
    monkeypatch.chdir(tmp_path)
    config = import_module("config")
    client = import_module("client")
    config.get_settings.clear()
    client.get_client.clear()
    yield config
    client.get_client.clear()
    config.get_settings.clear()


def test_settings_are_loaded_once_from_the_new_prefix(dashboard, tmp_path, monkeypatch):
    monkeypatch.delenv("PLUGINLAKE_DASHBOARD_ASSETS_DIR", raising=False)
    monkeypatch.delenv("PLUGINLAKE_DASHBOARD_DOMAIN", raising=False)
    (tmp_path / ".env").write_text("DASHBOARD_DOMAIN=obsolete.test\nPLUGINLAKE_DASHBOARD_ASSETS_DIR=/brand\n")
    settings = dashboard.get_settings()
    assert settings.domain == "pluginlake.localhost"
    assert settings.logo_path == Path("/brand/logo_plugin_rgb_flavicon.svg")
    monkeypatch.setenv("PLUGINLAKE_DASHBOARD_DOMAIN", "changed.test")
    assert dashboard.get_settings() is settings


def test_client_uses_configured_api_and_mounted_key(dashboard, tmp_path, monkeypatch):
    monkeypatch.delenv("PLUGINLAKE_DASHBOARD_API_KEY", raising=False)
    monkeypatch.setenv("PLUGINLAKE_DASHBOARD_API_URL", "https://internal.test")
    monkeypatch.setitem(dashboard.DashboardSettings.model_config, "secrets_dir", tmp_path)
    (tmp_path / "unrelated.der").write_bytes(b"\xff")
    (tmp_path / "dashboard_api_key").write_text("test-key\n")

    def respond(_transport, request):
        assert str(request.url) == "https://internal.test/health"
        assert request.headers["X-API-Key"] == "test-key"
        return httpx.Response(200, json={"status": "ok"}, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    assert import_module("client").get_client().health() == {"status": "ok"}


def test_dashboard_settings_source_precedence(dashboard, tmp_path, monkeypatch):
    monkeypatch.delenv("PLUGINLAKE_DASHBOARD_DOMAIN", raising=False)
    monkeypatch.setitem(dashboard.DashboardSettings.model_config, "secrets_dir", tmp_path)
    (tmp_path / "dashboard_domain").write_text("file.test")
    assert dashboard.DashboardSettings().domain == "file.test"
    (tmp_path / ".env").write_text("PLUGINLAKE_DASHBOARD_DOMAIN=dotenv.test\n")
    assert dashboard.DashboardSettings().domain == "dotenv.test"
    monkeypatch.setenv("PLUGINLAKE_DASHBOARD_DOMAIN", "env.test")
    assert dashboard.DashboardSettings().domain == "env.test"
    assert dashboard.DashboardSettings(domain="init.test").domain == "init.test"


def test_dashboard_rejects_unknown_own_prefix_in_dotenv(dashboard, tmp_path):
    (tmp_path / ".env").write_text("PLUGINLAKE_DASHBOARD_DOMIAN=typo.test\n")
    with pytest.raises(ValidationError, match="domian"):
        dashboard.get_settings()


def test_links_use_registered_roles_and_public_hosts(dashboard):
    settings = dashboard.DashboardSettings(domain="station.test")
    visible_links = import_module("components.links").visible_links
    assert not visible_links(settings, {"lineage", "console", "unknown"})
    assert list(visible_links(settings, {"dagster", "marquez", "prometheus", "api"}).items()) == [
        ("Dagster", "https://dagster.station.test/"),
        ("Lineage (Marquez)", "https://lineage.station.test/"),
        ("Metrics (Prometheus)", "https://prometheus.station.test/"),
        ("API documentation", "https://api.station.test/docs"),
    ]
