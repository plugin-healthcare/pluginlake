"""Protected applications and their edge contracts. Dashboard images bundle this module without core."""

from typing import Final

from pydantic import BaseModel


class Application(BaseModel, frozen=True):
    """Public subdomain, internal service and access policy of one application."""

    name: str
    upstream: str
    role: str
    browser: bool
    receives_cookies: bool = False
    link_label: str | None = None
    link_path: str = "/"


APPLICATIONS: Final = (
    Application(
        name="api",
        upstream="http://pluginlake:8000",
        role="api",
        browser=False,
        link_label="API documentation",
        link_path="/docs",
    ),
    Application(
        name="console",
        upstream="http://dashboard-datastation:8501",
        role="console",
        browser=True,
        receives_cookies=True,
    ),
    Application(
        name="dagster", upstream="http://dagster-webserver:3000", role="dagster", browser=True, link_label="Dagster"
    ),
    Application(
        name="lineage", upstream="http://marquez-web:3000", role="marquez", browser=True, link_label="Lineage (Marquez)"
    ),
    Application(
        name="prometheus",
        upstream="http://prometheus:9090",
        role="prometheus",
        browser=True,
        link_label="Metrics (Prometheus)",
    ),
)

SESSION_COOKIE: Final = "_pluginlake_session"
# oauth2-proxy splits large cookies into numbered parts.
SESSION_COOKIES: Final = (SESSION_COOKIE, *(f"{SESSION_COOKIE}_{part}" for part in range(4)))
# Traefik replaces these even when oauth2-proxy omits them, so clients cannot supply identity headers.
IDENTITY_HEADERS: Final = (
    "X-Auth-Request-User",
    "X-Auth-Request-Email",
    "X-Auth-Request-Groups",
    "X-Auth-Request-Access-Token",
)
