"""Zitadel Actions v2 webhook that exposes the project roles of a user as ``groups`` claim.

Zitadel calls this service on the functions ``preuserinfo`` and ``preaccesstoken`` and signs the
request with the signing key of the target. oauth2-proxy needs ``groups`` as a list, while Zitadel
only emits its roles claim as an object.

The service is stateless and fails closed: a missing key or project id, a bad signature or an old timestamp
all produce an error, and the target is configured with ``interruptOnError`` so Zitadel then
refuses to issue the token.
"""

import hashlib
import hmac
import json
import time
from typing import Annotated

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request

from pluginlake.deploy.config import BOOTSTRAP_DIR, HOOK_KEY_FILENAME, PROJECT_ID_FILENAME, GroupsHookSettings
from pluginlake.utils.logger import get_logger, setup_logging

logger = get_logger(__name__)

# Only the producer's hook subdirectory is mounted in this container.
HOOK_KEY_FILE = BOOTSTRAP_DIR / HOOK_KEY_FILENAME
PROJECT_ID_FILE = BOOTSTRAP_DIR / PROJECT_ID_FILENAME


def parse_signature(header: str) -> tuple[int, str] | None:
    """Parse ``t=<timestamp>,v1=<hex>`` and return the timestamp and signature, or None when malformed."""
    parts = dict(item.partition("=")[::2] for item in header.split(","))
    try:
        return int(parts["t"]), parts["v1"]
    except (KeyError, ValueError):
        return None


def verify_signature(body: bytes, header: str, key: str, tolerance: int, now: float | None = None) -> bool:
    """Check the HMAC-SHA256 signature of a Zitadel webhook call and that it is recent."""
    parsed = parse_signature(header)
    if parsed is None:
        return False
    timestamp, signature = parsed
    if abs((time.time() if now is None else now) - timestamp) > tolerance:
        return False
    expected = hmac.new(key.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def groups_from_payload(payload: dict, project_id: str) -> list[str]:
    """Return the unique role keys of the user grants on ``project_id``, in order of first appearance.

    Grants on other projects are ignored, so a role of the same name in an unrelated project gives no access.
    """
    grants = [grant for grant in payload.get("user_grants") or [] if grant.get("project_id") == project_id]
    roles = [role for grant in grants for role in grant.get("roles") or []]
    return list(dict.fromkeys(roles))


def create_app(settings: GroupsHookSettings) -> FastAPI:
    """Build the webhook application."""
    app = FastAPI(title="pluginlake groups hook", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/groups")
    async def groups(request: Request, zitadel_signature: Annotated[str, Header()] = "") -> dict:
        if not HOOK_KEY_FILE.is_file() or not (key := HOOK_KEY_FILE.read_text().strip()):
            raise HTTPException(status_code=503, detail="signing key not available")
        if not PROJECT_ID_FILE.is_file() or not (project_id := PROJECT_ID_FILE.read_text().strip()):
            raise HTTPException(status_code=503, detail="project id not available")
        body = await request.body()
        if not verify_signature(body, zitadel_signature, key, settings.tolerance_seconds):
            logger.warning("Rejected a call with an invalid or expired signature")
            raise HTTPException(status_code=401, detail="invalid signature")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as error:
            raise HTTPException(status_code=400, detail="invalid body") from error
        groups = groups_from_payload(payload, project_id)
        logger.info("Returned %d groups for function %s", len(groups), payload.get("function"))
        return {"append_claims": [{"key": "groups", "value": groups}]}

    return app


def main() -> None:
    """Entry point of the ``zitadel-groups-hook`` container."""
    setup_logging()
    settings = GroupsHookSettings.load()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
