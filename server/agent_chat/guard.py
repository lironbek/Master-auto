"""HTTP middleware that keeps ``agent_only`` users inside their lane.

An ``agent_only`` session may only call:
- ``/healthz``
- self-service ``/auth/*`` endpoints (me, logout, change-password, phone)
- ``/agent-chat/agents`` and ``/agent-chat/{allowed_agent_slug}/...``

Everything else (projects, billing, office, other agents, admin user APIs,
etc.) returns HTTP 403. The reply callback (``POST /agent-chat/reply``) uses a
Bearer webhook secret, not a user session, so it is not reached through this
path when a user token is presented — and is refused for agent_only sessions.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from pt_agent.models import Role
from pt_agent.storage import get_store


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _session_principal(authorization: Optional[str]) -> Optional[dict]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        return None
    store = get_store()
    sess = store.find_one("sessions", token_hash=_token_hash(token))
    if not sess:
        return None
    exp = sess.get("expires_at")
    exp_dt = datetime.fromisoformat(exp) if isinstance(exp, str) else exp
    if exp_dt is not None and exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    if exp_dt is not None and exp_dt < _now():
        return None
    user = store.get("users", sess["user_id"], organization_id=sess["organization_id"])
    if not user:
        return None
    mem = store.list("memberships", organization_id=sess["organization_id"], user_id=user["id"])
    role = mem[0]["role"] if mem else Role.DEVELOPER.value
    return {
        "role": role,
        "allowed_agent_slug": (user.get("allowed_agent_slug") or "").strip().lower() or None,
        "user_id": user["id"],
    }


# Paths an agent_only user may always call (exact or prefix).
_AUTH_ALLOW_EXACT = {
    "/auth/me",
    "/auth/logout",
    "/auth/change-password",
    "/auth/me/phone",
}
_AUTH_ALLOW_PREFIX = (
    "/auth/me/phone",
)


def _agent_only_allowed(path: str, slug: Optional[str]) -> bool:
    if path == "/healthz":
        return True
    if path in _AUTH_ALLOW_EXACT or any(path.startswith(p) for p in _AUTH_ALLOW_PREFIX):
        return True
    if path == "/agent-chat/agents":
        return True
    if not slug:
        return False
    # Only the assigned agent — never /agent-chat/reply (callback secret) or other slugs.
    prefix = f"/agent-chat/{slug}"
    return path == prefix or path.startswith(prefix + "/")


class AgentOnlyAccessMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip CORS preflight and unauthenticated probes quickly.
        if request.method == "OPTIONS":
            return await call_next(request)
        auth = request.headers.get("authorization")
        try:
            principal = _session_principal(auth)
        except Exception:
            # Auth resolution failures fall through to route handlers.
            return await call_next(request)
        if not principal or principal["role"] != Role.AGENT_ONLY.value:
            return await call_next(request)

        path = request.url.path
        # Mounted PT sub-app lives under /pt — never allow.
        if path.startswith("/pt"):
            return JSONResponse({"detail": "agent_only access denied"}, status_code=403)
        if not _agent_only_allowed(path, principal.get("allowed_agent_slug")):
            return JSONResponse(
                {
                    "detail": "agent_only users may only access their assigned agent chat",
                    "allowed_agent_slug": principal.get("allowed_agent_slug"),
                },
                status_code=403,
            )
        return await call_next(request)
