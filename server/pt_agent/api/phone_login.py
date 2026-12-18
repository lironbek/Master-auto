"""Sign in with a one-time code sent to the user's WhatsApp through Green API.

- ``POST /auth/phone/request``  always answers with the same generic message (no
  account enumeration). For a phone that belongs to a user it creates a 6-digit
  code (only its hash is stored, valid ``OTP_MINUTES``), drops the user's
  earlier unused codes and sends the code by WhatsApp.
- ``POST /auth/phone/verify``   checks the code (at most ``OTP_MAX_ATTEMPTS``
  wrong tries per code) and returns a session, exactly like ``/auth/login``.
- ``GET/PUT /auth/me/phone``    a logged-in user sees or sets their own phone
  (setting it needs the current password). The phone lives in the user's
  ``data`` jsonb, so no schema change is needed.

Codes are kept in ``password_reset_tokens`` with an ``otp_`` id prefix; the
password reset endpoint ignores those rows.

Green API settings come only from environment variables, never from the repo:
``GREEN_API_INSTANCE_ID``, ``GREEN_API_TOKEN`` and optionally ``GREEN_API_URL``
(the instance's apiUrl, default https://api.green-api.com).
"""

from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
from datetime import timedelta
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..models import Role
from ..storage import get_store
from .auth import Principal, _issue_session, _token_hash, current_principal, verify_password
from .password_reset import _audit, _client_ip, _now, _parse_dt, _rate_limited, _too_many

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

OTP_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
REQUEST_PER_PHONE = (3, 15 * 60)
REQUEST_PER_IP = (10, 15 * 60)
VERIFY_PER_IP = (20, 15 * 60)
GENERIC_REQUEST_MESSAGE = "אם המספר רשום במערכת, נשלח אליו קוד בוואטסאפ."
INVALID_CODE_MESSAGE = "הקוד שגוי או שפג תוקפו. אפשר לבקש קוד חדש."


def normalize_phone(raw: str) -> str:
    """Digits only, international form. An Israeli local number (05x...) becomes 9725x...."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 10:
        digits = "972" + digits[1:]
    return digits


def _valid_phone(p: str) -> bool:
    return 8 <= len(p) <= 15


def green_configured() -> bool:
    return bool(os.environ.get("GREEN_API_INSTANCE_ID", "").strip() and os.environ.get("GREEN_API_TOKEN", "").strip())


def send_whatsapp(phone: str, text: str) -> tuple[bool, str]:
    instance = os.environ.get("GREEN_API_INSTANCE_ID", "").strip()
    token = os.environ.get("GREEN_API_TOKEN", "").strip()
    if not instance or not token:
        return False, "green api not configured"
    base = (os.environ.get("GREEN_API_URL", "").strip() or "https://api.green-api.com").rstrip("/")
    url = f"{base}/waInstance{instance}/sendMessage/{token}"
    try:
        r = httpx.post(url, json={"chatId": f"{phone}@c.us", "message": text}, timeout=15)
    except httpx.HTTPError as exc:
        return False, f"green api error: {type(exc).__name__}"
    if r.status_code >= 300:
        return False, f"green api status {r.status_code}"
    return True, "sent"


def _code_hash(user_id: str, code: str) -> str:
    return _token_hash(f"otp:{user_id}:{code}")


def _open_codes(org_id: str, user_id: str) -> list[dict]:
    return [t for t in get_store().list("password_reset_tokens", organization_id=org_id, user_id=user_id)
            if str(t.get("id", "")).startswith("otp_") and not t.get("used_at")]


def _close(row: dict) -> None:
    get_store().update("password_reset_tokens", row["id"], organization_id=row["organization_id"],
                       patch={"used_at": _now().isoformat()})


def _user_by_phone(phone: str) -> Optional[dict]:
    return get_store().find_one("users", phone=phone) if phone else None


class PhoneRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=32)


class PhoneVerify(BaseModel):
    phone: str = Field(min_length=6, max_length=32)
    code: str = Field(min_length=4, max_length=10)


class SetPhone(BaseModel):
    phone: str = Field(default="", max_length=32)
    current_password: str = Field(min_length=1, max_length=200)


@router.get("/phone/available")
def phone_available():
    """Lets the login page show the WhatsApp option only when sending is set up."""
    return {"available": green_configured()}


@router.post("/phone/request")
def phone_request(body: PhoneRequest, request: Request):
    phone = normalize_phone(body.phone)
    generic = {"ok": True, "message": GENERIC_REQUEST_MESSAGE}
    if not green_configured():
        raise HTTPException(status_code=503, detail="כניסה עם קוד בוואטסאפ עוד לא הוגדרה בשרת.")
    limited = _rate_limited(f"otp:ip:{_client_ip(request)}", *REQUEST_PER_IP)
    limited = _rate_limited(f"otp:ph:{_token_hash(phone)[:16]}", *REQUEST_PER_PHONE) or limited
    if limited or not _valid_phone(phone):
        return generic
    user = _user_by_phone(phone)
    if not user:
        return generic
    org_id = user["organization_id"]
    for old in _open_codes(org_id, user["id"]):
        _close(old)
    code = f"{secrets.randbelow(1_000_000):06d}"
    get_store().insert("password_reset_tokens", {
        "id": f"otp_{secrets.token_hex(8)}",
        "organization_id": org_id,
        "user_id": user["id"],
        "token_hash": _code_hash(user["id"], code),
        "expires_at": (_now() + timedelta(minutes=OTP_MINUTES)).isoformat(),
        "used_at": None,
        "created_at": _now().isoformat(),
        "kind": "phone_otp",
        "attempts": 0,
    })
    ok, status = send_whatsapp(phone, f"קוד הכניסה שלך למרכז הבקרה: {code}\nהקוד תקף {OTP_MINUTES} דקות. אם לא ביקשת אותו, אפשר להתעלם מההודעה.")
    _audit(org_id, user["email"], "auth.phone_otp.request", "sent" if ok else "not_sent", status)
    if not ok:
        log.warning("phone otp: whatsapp not sent (%s)", status)
    return generic


@router.post("/phone/verify")
def phone_verify(body: PhoneVerify, request: Request):
    if _rate_limited(f"otpv:ip:{_client_ip(request)}", *VERIFY_PER_IP):
        raise _too_many()
    phone = normalize_phone(body.phone)
    code = re.sub(r"\D", "", body.code)
    user = _user_by_phone(phone) if _valid_phone(phone) else None
    if not user or len(code) != 6:
        raise HTTPException(status_code=400, detail=INVALID_CODE_MESSAGE)
    org_id = user["organization_id"]
    rows = sorted(_open_codes(org_id, user["id"]), key=lambda r: str(r.get("created_at", "")), reverse=True)
    row = rows[0] if rows else None
    exp = _parse_dt(row.get("expires_at")) if row else None
    if not row or exp is None or exp < _now():
        raise HTTPException(status_code=400, detail=INVALID_CODE_MESSAGE)
    if not hmac.compare_digest(row.get("token_hash", ""), _code_hash(user["id"], code)):
        attempts = int(row.get("attempts") or 0) + 1
        patch: dict = {"attempts": attempts}
        if attempts >= OTP_MAX_ATTEMPTS:
            patch["used_at"] = _now().isoformat()
        get_store().update("password_reset_tokens", row["id"], organization_id=org_id, patch=patch)
        _audit(org_id, user["email"], "auth.phone_otp.verify", "wrong_code", f"attempt {attempts}")
        raise HTTPException(status_code=400, detail=INVALID_CODE_MESSAGE)
    _close(row)
    mem = get_store().list("memberships", organization_id=org_id, user_id=user["id"])
    role = mem[0]["role"] if mem else Role.DEVELOPER.value
    org = get_store().find_one("organizations", id=org_id) or {}
    out = _issue_session(org_id, user["id"])
    out.update({"organization": {"id": org_id, "name": org.get("name", "")},
                "user": {"id": user["id"], "email": user["email"],
                         "display_name": user.get("display_name", ""), "role": role}})
    _audit(org_id, user["email"], "auth.phone_otp.verify", "ok")
    return out


def _mask(phone: str) -> str:
    return f"+{phone[:3]}…{phone[-3:]}" if phone else ""


@router.get("/me/phone")
def my_phone(p: Principal = Depends(current_principal)):
    user = get_store().get("users", p.user_id, organization_id=p.organization_id) or {}
    phone = user.get("phone") or ""
    return {"phone": phone, "masked": _mask(phone), "whatsapp_login": green_configured()}


@router.put("/me/phone")
def set_my_phone(body: SetPhone, p: Principal = Depends(current_principal)):
    store = get_store()
    user = store.get("users", p.user_id, organization_id=p.organization_id)
    if not user or not verify_password(body.current_password, user.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="הסיסמה הנוכחית שגויה.")
    phone = normalize_phone(body.phone) if body.phone.strip() else ""
    if phone and not _valid_phone(phone):
        raise HTTPException(status_code=422, detail="מספר הטלפון לא תקין.")
    if phone:
        other = _user_by_phone(phone)
        if other and other["id"] != user["id"]:
            raise HTTPException(status_code=409, detail="המספר כבר משויך למשתמש אחר.")
    store.update("users", user["id"], organization_id=p.organization_id, patch={"phone": phone})
    for old in _open_codes(p.organization_id, user["id"]):
        _close(old)
    _audit(p.organization_id, p.actor, "auth.phone.set", "ok", _mask(phone) or "removed")
    return {"phone": phone, "masked": _mask(phone), "whatsapp_login": green_configured()}
