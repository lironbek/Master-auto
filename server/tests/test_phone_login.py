"""Sign in with a one-time code sent by WhatsApp (Green API)."""

from __future__ import annotations

import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app import app as cc_app
from pt_agent.api import password_reset as pr
from pt_agent.api import phone_login as pl
from pt_agent.storage import reset_store_for_tests

PW = "correct horse battery"


class WhatsApp:
    def __init__(self):
        self.sent = []

    def __call__(self, phone, text):
        self.sent.append((phone, text))
        return True, "sent"

    def last_code(self) -> str:
        return re.search(r"\d{6}", self.sent[-1][1]).group(0)


@pytest.fixture
def wa(monkeypatch):
    box = WhatsApp()
    monkeypatch.setattr(pl, "send_whatsapp", box)
    monkeypatch.setenv("GREEN_API_INSTANCE_ID", "1101000000")
    monkeypatch.setenv("GREEN_API_TOKEN", "test-token-not-real")
    return box


@pytest.fixture
def client(wa):
    reset_store_for_tests()
    pr.reset_rate_limits_for_tests()
    tag = uuid.uuid4().hex[:8]
    with TestClient(cc_app) as c:
        r = c.post("/auth/register-org", json={"organization_name": "Acme", "email": f"admin-{tag}@acme.io", "password": PW})
        assert r.status_code == 200, r.text
        c.headers.update({"Authorization": f"Bearer {r.json()['token']}"})
        c.phone = "05" + str(uuid.uuid4().int)[:8]   # unique Israeli mobile per test
        yield c
    reset_store_for_tests()


def anon(c):
    h = dict(c.headers)
    h.pop("Authorization", None)
    h.pop("authorization", None)
    return h


def set_phone(c, phone=None, password=PW):
    return c.put("/auth/me/phone", json={"phone": phone or c.phone, "current_password": password})


def test_normalize():
    assert pl.normalize_phone("054-123 4567") == "972541234567"
    assert pl.normalize_phone("+972 54 123 4567") == "972541234567"
    assert pl.normalize_phone("00351912345678") == "351912345678"


def test_set_phone_needs_password(client):
    assert set_phone(client, password="wrong").status_code == 400
    r = set_phone(client)
    assert r.status_code == 200 and r.json()["phone"] == pl.normalize_phone(client.phone)
    assert client.get("/auth/me/phone").json()["phone"] == pl.normalize_phone(client.phone)


def test_full_login_flow(client, wa):
    set_phone(client)
    r = client.post("/auth/phone/request", json={"phone": client.phone}, headers=anon(client))
    assert r.status_code == 200 and r.json()["message"] == pl.GENERIC_REQUEST_MESSAGE
    assert wa.sent and wa.sent[-1][0] == pl.normalize_phone(client.phone)
    code = wa.last_code()
    r = client.post("/auth/phone/verify", json={"phone": client.phone, "code": code}, headers=anon(client))
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    # one-time: the same code does not work twice
    assert client.post("/auth/phone/verify", json={"phone": client.phone, "code": code}, headers=anon(client)).status_code == 400


def test_unknown_phone_is_generic_and_sends_nothing(client, wa):
    r = client.post("/auth/phone/request", json={"phone": "0599999999"}, headers=anon(client))
    assert r.status_code == 200 and r.json()["message"] == pl.GENERIC_REQUEST_MESSAGE
    assert wa.sent == []


def test_wrong_codes_lock_the_code(client, wa):
    set_phone(client)
    client.post("/auth/phone/request", json={"phone": client.phone}, headers=anon(client))
    code = wa.last_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(pl.OTP_MAX_ATTEMPTS):
        assert client.post("/auth/phone/verify", json={"phone": client.phone, "code": wrong}, headers=anon(client)).status_code == 400
    assert client.post("/auth/phone/verify", json={"phone": client.phone, "code": code}, headers=anon(client)).status_code == 400


def test_otp_cannot_reset_password(client, wa):
    set_phone(client)
    client.post("/auth/phone/request", json={"phone": client.phone}, headers=anon(client))
    code = wa.last_code()
    me = client.get("/auth/me").json()["user"]["id"]
    r = client.post("/auth/reset-password", json={"token": f"otp:{me}:{code}", "new_password": "another password 9"}, headers=anon(client))
    assert r.status_code == 400


def test_phone_taken_by_other_user(client):
    set_phone(client)
    tag = uuid.uuid4().hex[:8]
    r = client.post("/auth/users", json={"email": f"dev-{tag}@acme.io", "password": PW, "role": "developer"})
    assert r.status_code == 200, r.text
    tok = client.post("/auth/login", json={"email": f"dev-{tag}@acme.io", "password": PW}).json()["token"]
    r = client.put("/auth/me/phone", json={"phone": client.phone, "current_password": PW}, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 409


def test_not_configured(client, monkeypatch):
    monkeypatch.delenv("GREEN_API_TOKEN")
    assert client.get("/auth/phone/available").json() == {"available": False}
    assert client.post("/auth/phone/request", json={"phone": client.phone}, headers=anon(client)).status_code == 503
