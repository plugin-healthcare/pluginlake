"""Check durable admission under concurrent delivery and a lost acknowledgement."""

# ruff: noqa: INP001, S101
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from pathlib import Path
from uuid import uuid4

import pytest


def submit(database: Path, sender: str, key: str, payload: bytes) -> str:
    """Queue one item or return its existing receipt on an identical retry."""
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT receipt, payload FROM work WHERE sender = ? AND request_key = ?", (sender, key)
        ).fetchone()
        if existing is not None:
            receipt, original = existing
            if original != payload:
                msg = "Request key already used for different content"
                raise ValueError(msg)
            return receipt
        receipt = uuid4().hex
        conn.execute("INSERT INTO work VALUES (?, ?, ?, ?)", (sender, key, payload, receipt))
        return receipt


def test_retry_after_lost_acknowledgement(tmp_path: Path) -> None:
    """Concurrent retries use one receipt, and conflicting content cannot replace the job."""
    database = tmp_path / "jobs.sqlite"
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute(
            "CREATE TABLE work (sender TEXT NOT NULL, request_key TEXT NOT NULL, payload BLOB NOT NULL, "
            "receipt TEXT NOT NULL UNIQUE, PRIMARY KEY(sender, request_key))"
        )
    deliver = partial(submit, database, "station-a", "upload-01")
    original = b"synthetic input"
    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(deliver, [original] * 4))
    assert len(set(receipts)) == 1
    assert deliver(original) == receipts[0]
    with pytest.raises(ValueError, match="different content"):
        deliver(b"changed input")
    with closing(sqlite3.connect(database)) as conn:
        assert conn.execute("SELECT receipt, payload FROM work").fetchall() == [(receipts[0], original)]

    assert submit(database, "station-b", "upload-01", original) != receipts[0]
