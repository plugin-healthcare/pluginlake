"""Tests for the pluginlake API layer.

Covers middleware logging, CORS headers, exception handlers,
and auth placeholder behaviour.
"""

import logging
from http import HTTPStatus
from unittest.mock import Mock

import duckdb
import pytest
from fastapi import APIRouter, Depends
from starlette.testclient import TestClient

from pluginlake.api.app import create_app
from pluginlake.api.exceptions import PluginLakeError
from pluginlake.api.routers import catalog
from pluginlake.api.security import CurrentUser, User, require_role


@pytest.fixture
def app():
    """Create a fresh app instance for each test."""
    return create_app()


@pytest.fixture
def client(app):
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Health & readiness
# ---------------------------------------------------------------------------


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == {"status": "ok"}


def test_ready_endpoint(client):
    resp = client.get("/ready")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == {"status": "ready"}


# ---------------------------------------------------------------------------
# CORS middleware
# ---------------------------------------------------------------------------


def test_cors_allows_any_origin(client):
    resp = client.options(
        "/health",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://example.com"


# ---------------------------------------------------------------------------
# Request logging middleware
# ---------------------------------------------------------------------------


def test_request_logging_middleware(client, caplog):
    with caplog.at_level(logging.INFO, logger="pluginlake"):
        client.get("/health")

    messages = [r.message for r in caplog.records]
    assert any("Request" in m and "/health" in m for m in messages)
    assert any("Response" in m and "200" in m for m in messages)


# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------


def test_unhandled_exception_returns_500(app, client):
    router = APIRouter()

    @router.get("/fail")
    def _fail():
        msg = "boom"
        raise RuntimeError(msg)

    app.include_router(router)

    resp = client.get("/fail")
    assert resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert resp.json() == {"detail": "Internal server error."}


def test_domain_error_returns_custom_status(app, client):
    router = APIRouter()

    @router.get("/domain-error")
    def _domain_error():
        raise PluginLakeError(detail="Not found", status_code=HTTPStatus.NOT_FOUND)

    app.include_router(router)

    resp = client.get("/domain-error")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert resp.json() == {"detail": "Not found"}


def test_duckdb_out_of_memory_returns_507_with_limits(app, client, monkeypatch):
    monkeypatch.setenv("DUCKLAKE_MEMORY_LIMIT", "64MB")
    router = APIRouter()

    @router.get("/too-big")
    def _too_big():
        conn = duckdb.connect()
        conn.execute("SET memory_limit = '32MB'")
        conn.execute("SET temp_directory = ''")
        conn.execute("SELECT i % 100000 AS g, list(i) FROM range(5000000) t(i) GROUP BY g").fetchall()

    app.include_router(router)

    resp = client.get("/too-big")
    assert resp.status_code == HTTPStatus.INSUFFICIENT_STORAGE
    assert "64MB of memory" in resp.json()["detail"]
    assert "DUCKLAKE_MEMORY_LIMIT" in resp.json()["detail"]


@pytest.mark.parametrize("path", ["schemas", "tables", "columns", "column-stats", "layer-summary"])
def test_catalog_resource_limit_is_not_an_empty_result(client, monkeypatch, path):
    error = duckdb.OutOfMemoryException("query exceeded its memory limit")
    results = [[{"table_schema": "demo", "table_name": "large"}], error] if path == "layer-summary" else [error]
    monkeypatch.setattr(catalog, "_query_ducklake", Mock(side_effect=results))
    resp = client.get(f"/api/v1/catalog/{path}", params={"schema": "demo", "table": "large"})
    assert resp.status_code == HTTPStatus.INSUFFICIENT_STORAGE
    assert "DUCKLAKE_MEMORY_LIMIT" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# Auth placeholder — passes through
# ---------------------------------------------------------------------------


def test_auth_placeholder_returns_anonymous_user(app, client):
    router = APIRouter()

    @router.get("/me")
    async def _me(user: CurrentUser) -> dict:
        return {"id": user.id, "name": user.name}

    app.include_router(router)

    resp = client.get("/me")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["id"] == "anonymous"
    assert data["name"] == "Anonymous User"


def test_require_role_placeholder_passes(app, client):
    router = APIRouter()

    @router.get("/admin", dependencies=[Depends(require_role("admin"))])
    def _admin():
        return {"access": "granted"}

    app.include_router(router)

    resp = client.get("/admin")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == {"access": "granted"}


# ---------------------------------------------------------------------------
# Auth model
# ---------------------------------------------------------------------------


def test_user_defaults():
    user = User()
    assert user.id == "anonymous"
    assert "viewer" in user.roles


def test_user_custom():
    user = User(id="u1", name="Admin", roles={"admin", "viewer"})
    assert user.id == "u1"
    assert "admin" in user.roles
