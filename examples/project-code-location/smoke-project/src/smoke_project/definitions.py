"""Dagster definitions for the minimal smoke project."""

from dagster import Definitions, asset


@asset
def smoke_ping() -> dict[str, str]:
    """Return a trivial marker proving the project code location loaded."""
    return {"status": "ok"}


defs = Definitions(assets=[smoke_ping])
