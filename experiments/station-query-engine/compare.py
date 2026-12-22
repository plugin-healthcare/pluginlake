"""Compare fixed SQL and property-graph queries against two read-only products."""

# ruff: noqa: INP001
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from pluginlake.utils.logger import get_logger, setup_logging

ROOT = Path(__file__).resolve().parent
EXPECTED = [(0, 0), (1, 5000), (2, 10000)]
logger = get_logger(__name__)


def populate() -> None:
    """Build a synthetic lake and export its tables to a DuckDB file."""
    with duckdb.connect() as con:
        con.execute("LOAD ducklake")
        con.execute("ATTACH 'ducklake:catalog.ducklake' AS lake (DATA_PATH 'data/')")
        con.execute("CREATE TABLE lake.subject AS SELECT i AS id FROM range(100000) t(i)")
        con.execute("CREATE TABLE lake.category AS SELECT i AS id FROM range(3) t(i)")
        con.execute("""
            CREATE TABLE lake.membership AS
            SELECT id AS subject_id, 1 AS category_id FROM lake.subject WHERE id % 20 = 0
            UNION ALL
            SELECT id, 2 FROM lake.subject WHERE id % 10 = 0
        """)
        con.execute("ATTACH 'product.duckdb' AS product")
        con.execute("COPY FROM DATABASE lake TO product")


def compare(source: str) -> None:
    """Check SQL and graph counts against the fixture's independent expected values."""
    with duckdb.connect() as con:
        if source == "lake":
            con.execute("LOAD ducklake")
            con.execute("ATTACH 'ducklake:catalog.ducklake' AS prod (DATA_PATH 'data/', READ_ONLY)")
        else:
            con.execute("ATTACH 'product.duckdb' AS prod (READ_ONLY)")
        con.execute("LOAD duckpgq")
        con.execute("SET active_grammar_extensions = ['duckpgq']")
        con.execute((ROOT / "graph.sql").read_text())
        for filename in ("relational.sql", "graph-count.sql"):
            counts = con.execute((ROOT / filename).read_text()).fetchall()
            if counts != EXPECTED:
                msg = f"{source}/{filename}: expected {EXPECTED}, observed {counts}"
                raise ValueError(msg)
            logger.info("%s/%s: %s", source, filename, counts)


if __name__ == "__main__":
    setup_logging()
    with TemporaryDirectory() as directory, chdir(directory):
        populate()
        compare("lake")
        compare("export")
