"""Shared test fixtures for pluginlake."""

import pytest

from pluginlake.config import PluginlakeSettings


@pytest.fixture
def settings():
    """Provide a default Settings instance."""
    return PluginlakeSettings.load()
