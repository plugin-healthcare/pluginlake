"""Dagster entry point for the station's project definitions and core sensors."""

from dagster import Definitions, definitions

from pluginlake.core.lineage.config import LineageSettings
from pluginlake.definitions.lineage import lineage_definitions
from pluginlake.plugins.dagster import load_merged_definitions


@definitions
def defs() -> Definitions:
    """Build the station's definitions and load lineage settings when Dagster opens the code location."""
    return Definitions.merge(load_merged_definitions(), lineage_definitions(LineageSettings.load()))
