"""Password reset, change password and admin password reset."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import app as cc_app
from pt_agent.api import mailer
from pt_agent.api import password_reset as pr
from pt_agent.api.auth import _token_hash, verify_password
from pt_agent.storage import get_store, reset_store_for_tests

EMAIL = "admin@acme.io"
OLD = "correct horse battery"
NEW = "brand new password 1"
GENERIC = pr.GENERIC_FORGOT_MESSAGE


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, to, subject, text, html):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html})
        return True, "test ok"

    def last_token(self) -> str:
        link = next(w for w in self.sent[-1]["text"].split() if "/reset-password?token=" in w)
        return parse_qs(urlparse(link).query)["token"][0]


@pytest.fixture
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(mailer, "send_email", box)
    monkeypatch.setenv("CC_PUBLIC_URL", "https://master-auto-lake.vercel.app")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    return box


@pytest.fixture
def emails(request, monkeypatch):
    """Unique emails per test so the suite also runs against a persistent Postgres DB."""
    import hashlib
    import uuid
    tag = hashlib.sha1(request.node.name.encode()).hexdigest()[:6] + uuid.uuid4().hex[:6]
    m = {EMAIL: f"admin-{tag}@acme.io", "dev@acme.io": f"dev-{tag}@acme.io",
         "b@b.io": f"b-{tag}@b.io", "nobody@example.com": f"nobody-{tag}@example.com"}
    monkeypatch.setitem(globals(), "_EMAILS", m)
    return m


_EMAILS: dict = {}


def em(email: str) -> str:
    return _EMAILS.get(email, email)


class _C:
    """TestClient wrapper that maps canonical test emails to this test's unique ones."""

    def __init__(self, c):
        self._c = c

    def __getattr__(self, name):
        return getattr(self._c, name)

    def post(self, url, **kw):
        body = kw.get("json")
        if isinstance(body, dict) and "email" in body:
            kw = dict(kw, json=dict(body, email=em(body["email"])))
        return self._c.post(url, **kw)


@pytest.fixture
def client(outbox, emails):
    reset_store_for_tests()
    pr.reset_rate_limits_for_tests()
    with TestClient(cc_app) as c:
        c = _C(c)
        r = c.post("/auth/register-org", json={"organization_name": "Acme", "email": EMAIL, "password": OLD})
        assert r.status_code == 200, r.text
        yield c
    reset_store_for_tests()


def login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def forgot(client, email=EMAIL):
    return client.post("/auth/forgot-password", json={"email": email})


def user_row(email=EMAIL):
    return get_store().find_one("users", email=em(email))


# --- forgot password ---------------------------------------------------------

def test_forgot_known_email_sends_hebrew_link_and_stores_only_hash(client, outbox):
    r = forgot(client)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "message": GENERIC}
    assert len(outbox.sent) == 1
    assert outbox.sent[0]["to"] == em(EMAIL)
    assert "איפוס סיסמה" in outbox.sent[0]["subject"]
    token = outbox.last_token()
    rows = get_store().list("password_reset_tokens", organization_id=user_row()["organization_id"])
    assert len(rows) == 1
    assert rows[0]["token_hash"] == _token_hash(token)
    assert token not in str(rows[0])
    assert rows[0]["used_at"] in (None, "")
    exp = datetime.fromisoformat(rows[0]["expires_at"])
    assert timedelta(minutes=55) < exp - datetime.now(timezone.utc) <= timedelta(minutes=60, seconds=5)


def test_forgot_unknown_email_same_response_and_no_email(client, outbox):
    known = forgot(client)
    unknown = forgot(client, "nobody@example.com")
    assert unknown.status_code == known.status_code == 200
    assert unknown.json() == known.json()
    assert len(outbox.sent) == 1


def test_forgot_invalidates_previous_unused_tokens(client, outbox):
    forgot(client)
    first = outbox.last_token()
    forgot(client)
    second = outbox.last_token()
    assert first != second
    assert client.post("/auth/reset-password", json={"token": first, "new_password": NEW}).status_code == 400
    assert client.post("/auth/reset-password", json={"token": second, "new_password": NEW}).status_code == 200


def test_forgot_rate_limit_per_email_stops_sending_but_keeps_generic_answer(client, outbox):
    for _ in range(pr.FORGOT_PER_EMAIL[0] + 2):
        r = forgot(client)
        assert r.status_code == 200 and r.json()["message"] == GENERIC
    assert len(outbox.sent) == pr.FORGOT_PER_EMAIL[0]


def test_forgot_without_mail_provider_still_generic(client, monkeypatch):
    monkeypatch.setattr(mailer, "send_email", lambda *a: (False, "no mail provider configured"))
    r = forgot(client)
    assert r.status_code == 200 and r.json()["message"] == GENERIC


def test_forgot_without_public_url_does_not_send(client, outbox, monkeypatch):
    monkeypatch.delenv("CC_PUBLIC_URL", raising=False)
    r = forgot(client, )
    assert r.status_code == 200
    assert outbox.sent == []


def test_mailer_reports_unconfigured(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert mailer.provider() is None
    ok, status = mailer.send_email("a@b.c", "s", "t", "<p>t</p>")
    assert not ok and "no mail provider" in status


# --- reset password ----------------------------------------------------------

def test_reset_with_valid_token_updates_hash_and_revokes_sessions(client, outbox):
    s1 = login(client, EMAIL, OLD).json()["token"]
    s2 = login(client, EMAIL, OLD).json()["token"]
    forgot(client)
    token = outbox.last_token()
    r = client.post("/auth/reset-password", json={"token": token, "new_password": NEW})
    assert r.status_code == 200, r.text
    stored = user_row()["password_hash"]
    assert stored.startswith("scrypt$") and len(stored.split("$")) == 3
    assert verify_password(NEW, stored) and not verify_password(OLD, stored)
    assert login(client, EMAIL, OLD).status_code == 401
    assert login(client, EMAIL, NEW).status_code == 200
    assert client.get("/auth/me", headers=bearer(s1)).status_code == 401
    assert client.get("/auth/me", headers=bearer(s2)).status_code == 401


def test_reset_token_is_single_use(client, outbox):
    forgot(client)
    token = outbox.last_token()
    assert client.post("/auth/reset-password", json={"token": token, "new_password": NEW}).status_code == 200
    r = client.post("/auth/reset-password", json={"token": token, "new_password": "another password 2"})
    assert r.status_code == 400
    assert login(client, EMAIL, NEW).status_code == 200


def test_reset_expired_token_rejected(client, outbox):
    forgot(client)
    token = outbox.last_token()
    store = get_store()
    row = store.find_one("password_reset_tokens", token_hash=_token_hash(token))
    store.update("password_reset_tokens", row["id"], organization_id=row["organization_id"],
                 patch={"expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()})
    r = client.post("/auth/reset-password", json={"token": token, "new_password": NEW})
    assert r.status_code == 400
    assert login(client, EMAIL, OLD).status_code == 200


def test_reset_invalid_token_rejected(client):
    r = client.post("/auth/reset-password", json={"token": "x" * 43, "new_password": NEW})
    assert r.status_code == 400
    assert r.json()["detail"] == pr.INVALID_TOKEN_MESSAGE


def test_reset_short_password_rejected_and_token_kept(client, outbox):
    forgot(client)
    token = outbox.last_token()
    assert client.post("/auth/reset-password", json={"token": token, "new_password": "short"}).status_code == 422
    assert client.post("/auth/reset-password", json={"token": token, "new_password": NEW}).status_code == 200


def test_reset_same_as_current_password_rejected(client, outbox):
    forgot(client)
    token = outbox.last_token()
    assert client.post("/auth/reset-password", json={"token": token, "new_password": OLD}).status_code == 400


# --- change password (logged in) ---------------------------------------------

def test_change_password_keeps_current_session_and_revokes_others(client):
    s1 = login(client, EMAIL, OLD).json()["token"]
    s2 = login(client, EMAIL, OLD).json()["token"]
    r = client.post("/auth/change-password", headers=bearer(s1),
                    json={"current_password": OLD, "new_password": NEW})
    assert r.status_code == 200, r.text
    assert client.get("/auth/me", headers=bearer(s1)).status_code == 200
    assert client.get("/auth/me", headers=bearer(s2)).status_code == 401
    assert login(client, EMAIL, NEW).status_code == 200
    assert login(client, EMAIL, OLD).status_code == 401


def test_change_password_wrong_current_rejected(client):
    s1 = login(client, EMAIL, OLD).json()["token"]
    r = client.post("/auth/change-password", headers=bearer(s1),
                    json={"current_password": "wrong password", "new_password": NEW})
    assert r.status_code == 400
    assert login(client, EMAIL, OLD).status_code == 200


def test_change_password_requires_login(client):
    r = client.post("/auth/change-password", json={"current_password": OLD, "new_password": NEW})
    assert r.status_code == 401


# --- admin reset -------------------------------------------------------------\n
def _add_user(client, admin_tok, email="dev@acme.io", password="devpassword1", role="developer"):
    r = client.post("/auth/users", headers=bearer(admin_tok),
                    json={"email": email, "password": password, "role": role})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_admin_reset_sets_password_and_revokes_target_sessions(client, outbox):
    admin = login(client, EMAIL, OLD).json()["token"]
    uid = _add_user(client, admin)
    dev = login(client, "dev@acme.io", "devpassword1").json()["token"]
    forgot(client, "dev@acme.io")
    pending = outbox.last_token()
    r = client.post(f"/auth/users/{uid}/reset-password", headers=bearer(admin), json={"new_password": NEW})
    assert r.status_code == 200, r.text
    assert login(client, "dev@acme.io", NEW).status_code == 200
    assert login(client, "dev@acme.io", "devpassword1").status_code == 401
    assert client.get("/auth/me", headers=bearer(dev)).status_code == 401
    assert client.get("/auth/me", headers=bearer(admin)).status_code == 200
    # a pending emailed reset link is invalidated by the admin reset
    assert client.post("/auth/reset-password", json={"token": pending, "new_password": "yet another pw"}).status_code == 400


def test_non_admin_cannot_reset_others(client):
    admin = login(client, EMAIL, OLD).json()["token"]
    _add_user(client, admin)
    target = user_row()["id"]
    dev = login(client, "dev@acme.io", "devpassword1").json()["token"]
    r = client.post(f"/auth/users/{target}/reset-password", headers=bearer(dev), json={"new_password": NEW})
    assert r.status_code == 403
    assert login(client, EMAIL, OLD).status_code == 200


def test_admin_cannot_reset_user_of_other_org(client):
    admin = login(client, EMAIL, OLD).json()["token"]
    other = client.post("/auth/register-org", json={"organization_name": "B", "email": "b@b.io", "password": "bbbbbbbb1"})
    assert other.status_code == 200
    other_id = user_row("b@b.io")["id"]
    r = client.post(f"/auth/users/{other_id}/reset-password", headers=bearer(admin), json={"new_password": NEW})
    assert r.status_code == 404
    assert login(client, "b@b.io", "bbbbbbbb1").status_code == 200
