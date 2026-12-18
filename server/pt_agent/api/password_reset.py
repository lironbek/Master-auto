"""Password reset and password change.

- ``POST /auth/forgot-password``  always answers with the same generic message
  (no account enumeration). For a known email it creates a one-time token
  (only its SHA-256 hash is stored, valid ``RESET_TOKEN_MINUTES``), invalidates
  the user's earlier unused tokens and emails a Hebrew reset link.
- ``POST /auth/reset-password``   validates the token and sets the new password
  with the same scrypt hash as login; all of the user's sessions are revoked.
- ``POST /auth/change-password``  a logged-in user changes their own password
  after confirming the current one; other sessions are revoked.
- ``POST /auth/users/{id}/reset-password``  an organisation admin sets a new
  password for a user in the same organisation; that user's sessions are revoked.
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from ..models import AuditEvent, Role
from ..storage import get_store
from . import mailer
from .auth import Principal, _token_hash, current_principal, hash_password, require_role, verify_password

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

RESET_TOKEN_MINUTES = 60
GENERIC_FORGOT_MESSAGE = "אם הכתובת רשומה במערכת, נשלח אליה קישור לאיפוס הסיסמה."
INVALID_TOKEN_MESSAGE = "הקישור לאיפוס הסיסמה אינו תקף או שפג תוקפו. יש לבקש קישור חדש."

# Basic abuse protection (per warm serverless instance; best effort).
FORGOT_PER_EMAIL = (3, 15 * 60)
FORGOT_PER_IP = (10, 15 * 60)
RESET_PER_IP = (20, 15 * 60)
CHANGE_PER_USER = (10, 15 * 60)

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _rate_limited(key: str, limit: int, window: int) -> bool:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        return False


def reset_rate_limits_for_tests() -> None:
    with _lock:
        _hits.clear()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _too_many() -> HTTPException:
    return HTTPException(status_code=429, detail="יותר מדי ניסיונות. יש לנסות שוב בעוד כמה דקות.")


def _audit(org_id: str, actor: str, action: str, decision: str, detail: str = "") -> None:
    try:
        get_store().insert("audit_events", AuditEvent(
            organization_id=org_id, actor=actor, action=action, decision=decision, detail=detail[:500]
        ).model_dump(mode="json"))
    except Exception:
        pass


def _parse_dt(v) -> Optional[datetime]:
    if v is None or v == "":
        return None
    dt = datetime.fromisoformat(v) if isinstance(v, str) else v
    if isinstance(dt, datetime) and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _revoke_sessions(org_id: str, user_id: str, keep_token_hash: Optional[str] = None) -> int:
    """Delete every session of the user (optionally keeping the current one)."""
    store = get_store()
    n = 0
    for s in store.list("sessions", organization_id=org_id, user_id=user_id):
        if keep_token_hash and s.get("token_hash") == keep_token_hash:
            continue
        if store.delete("sessions", s["id"], organization_id=org_id):
            n += 1
    return n


def _invalidate_open_tokens(org_id: str, user_id: str) -> None:
    store = get_store()
    stamp = _now().isoformat()
    for t in store.list("password_reset_tokens", organization_id=org_id, user_id=user_id):
        if not t.get("used_at"):
            store.update("password_reset_tokens", t["id"], organization_id=org_id, patch={"used_at": stamp})


def _public_base() -> str:
    """Frontend base URL for the reset link. Taken only from server config so a
    forged Origin/Host header can never redirect a reset link elsewhere."""
    return (os.environ.get("CC_PUBLIC_URL", "").strip()
            or os.environ.get("APP_PUBLIC_URL", "").strip()).rstrip("/")


# --- models -------------------------------------------------------------------

class ForgotPassword(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ResetPassword(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class AdminResetPassword(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


# --- endpoints ----------------------------------------------------------------

@router.post("/forgot-password")
def forgot_password(body: ForgotPassword, request: Request):
    email = body.email.strip().lower()
    ip = _client_ip(request)
    email_key = hashlib.sha256(email.encode()).hexdigest()[:16]
    limited = _rate_limited(f"fp:ip:{ip}", *FORGOT_PER_IP)
    limited = _rate_limited(f"fp:em:{email_key}", *FORGOT_PER_EMAIL) or limited
    generic = {"ok": True, "message": GENERIC_FORGOT_MESSAGE}
    if limited:
        # Same generic answer, and no token/email is created.
        return generic

    store = get_store()
    user = store.find_one("users", email=email)
    if not user:
        return generic
    org_id = user["organization_id"]

    _invalidate_open_tokens(org_id, user["id"])
    token = secrets.token_urlsafe(32)
    store.insert("password_reset_tokens", {
        "id": f"prt_{secrets.token_hex(8)}",
        "organization_id": org_id,
        "user_id": user["id"],
        "token_hash": _token_hash(token),
        "expires_at": (_now() + timedelta(minutes=RESET_TOKEN_MINUTES)).isoformat(),
        "used_at": None,
        "created_at": _now().isoformat(),
    })

    base = _public_base()
    if not base:
        log.warning("password reset: CC_PUBLIC_URL is not set; reset email not sent")
        _audit(org_id, user["email"], "auth.password_reset.request", "email_not_sent", "CC_PUBLIC_URL missing")
        return generic
    link = f"{base}/reset-password?token={quote(token)}"
    subject, text, html = mailer.reset_email(link, RESET_TOKEN_MINUTES)
    ok, status = mailer.send_email(user["email"], subject, text, html)
    if ok:
        _audit(org_id, user["email"], "auth.password_reset.request", "email_sent", status)
    else:
        log.warning("password reset: email not sent (%s)", status)
        _audit(org_id, user["email"], "auth.password_reset.request", "email_not_sent", status)
    return generic


@router.post("/reset-password")
def reset_password(body: ResetPassword, request: Request):
    if _rate_limited(f"rp:ip:{_client_ip(request)}", *RESET_PER_IP):
        raise _too_many()
    store = get_store()
    row = store.find_one("password_reset_tokens", token_hash=_token_hash(body.token.strip()))
    # WhatsApp login codes share this table (id prefix otp_); they never reset a password.
    if not row or row.get("used_at") or str(row.get("id", "")).startswith("otp_"):
        raise HTTPException(status_code=400, detail=INVALID_TOKEN_MESSAGE)
    exp = _parse_dt(row.get("expires_at"))
    if exp is None or exp < _now():
        raise HTTPException(status_code=400, detail=INVALID_TOKEN_MESSAGE)
    org_id = row["organization_id"]
    user = store.get("users", row["user_id"], organization_id=org_id)
    if not user:
        raise HTTPException(status_code=400, detail=INVALID_TOKEN_MESSAGE)
    if verify_password(body.new_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="הסיסמה החדשה חייבת להיות שונה מהסיסמה הנוכחית.")

    # Claim the token first so two concurrent requests cannot both use it.
    store.update("password_reset_tokens", row["id"], organization_id=org_id, patch={"used_at": _now().isoformat()})
    store.update("users", user["id"], organization_id=org_id, patch={"password_hash": hash_password(body.new_password)})
    _invalidate_open_tokens(org_id, user["id"])
    revoked = _revoke_sessions(org_id, user["id"])
    _audit(org_id, user["email"], "auth.password_reset.complete", "ok", f"sessions revoked: {revoked}")
    return {"ok": True, "message": "הסיסמה עודכנה. אפשר להתחבר עם הסיסמה החדשה."}


def _bearer_hash(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return _token_hash(authorization.split(" ", 1)[1].strip())
    return None


@router.post("/change-password")
def change_password(body: ChangePassword, authorization: Optional[str] = Header(default=None),
                    p: Principal = Depends(current_principal)):
    if _rate_limited(f"cp:user:{p.user_id}", *CHANGE_PER_USER):
        raise _too_many()
    store = get_store()
    user = store.get("users", p.user_id, organization_id=p.organization_id)
    if not user or not verify_password(body.current_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="הסיסמה הנוכחית שגויה.")
    if body.current_password == body.new_password:
        raise HTTPException(status_code=400, detail="הסיסמה החדשה חייבת להיות שונה מהסיסמה הנוכחית.")
    store.update("users", user["id"], organization_id=p.organization_id,
                 patch={"password_hash": hash_password(body.new_password)})
    _invalidate_open_tokens(p.organization_id, user["id"])
    revoked = _revoke_sessions(p.organization_id, user["id"], keep_token_hash=_bearer_hash(authorization))
    _audit(p.organization_id, p.actor, "auth.password_change", "ok", f"other sessions revoked: {revoked}")
    return {"ok": True, "message": "הסיסמה עודכנה."}


@router.post("/users/{user_id}/reset-password")
def admin_reset_password(user_id: str, body: AdminResetPassword, authorization: Optional[str] = Header(default=None),
                         p: Principal = Depends(require_role(Role.ORG_ADMIN))):
    store = get_store()
    user = store.get("users", user_id, organization_id=p.organization_id)
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    store.update("users", user["id"], organization_id=p.organization_id,
                 patch={"password_hash": hash_password(body.new_password)})
    _invalidate_open_tokens(p.organization_id, user["id"])
    # Resetting one's own password keeps the admin's current session.
    keep = _bearer_hash(authorization) if user["id"] == p.user_id else None
    revoked = _revoke_sessions(p.organization_id, user["id"], keep_token_hash=keep)
    _audit(p.organization_id, p.actor, "auth.password_reset.admin", "ok",
           f"target: {user['email']} · sessions revoked: {revoked}")
    return {"ok": True, "message": "הסיסמה עודכנה והמשתמש נותק מכל המכשירים."}
