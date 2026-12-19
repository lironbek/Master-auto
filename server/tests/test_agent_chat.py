"""Agent Chat Bridge + agent_only access control."""

from __future__ import annotations

import os

import httpx
import pytest
from fastapi.testclient import TestClient

from cc import secrets as secrets_mod
from pt_agent.storage import reset_store_for_tests

os.environ.setdefault("CC_SECRET_KEY", secrets_mod.generate_key())


@pytest.fixture
def client(monkeypatch):
    reset_store_for_tests()
    monkeypatch.delenv("TELM_AGENT_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("TELM_AGENT_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("AGENT_CHAT_CALLBACK_SECRET", raising=False)
    from app import app
    with TestClient(app) as c:
        yield c
    reset_store_for_tests()


def _admin(client):
    r = client.post("/auth/register-org", json={
        "organization_name": "Acme", "email": "admin@acme.io", "password": "correct-horse-battery",
        "display_name": "Admin",
    })
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _create_agent_only(client, headers, email="telm-user@acme.io"):
    r = client.post("/auth/users", json={
        "email": email,
        "password": "correct-horse-battery",
        "display_name": "TELM User",
        "role": "agent_only",
        "allowed_agent_slug": "telm",
    }, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "agent_only"
    assert body["allowed_agent_slug"] == "telm"
    login = client.post("/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert login.status_code == 200
    assert login.json()["user"]["allowed_agent_slug"] == "telm"
    return {"Authorization": f"Bearer {login.json()['token']}"}, body


def test_agent_only_blocked_from_cc_and_allowed_chat(client, monkeypatch):
    h = _admin(client)
    ah, user = _create_agent_only(client, h)

    assert client.get("/cc/overview", headers=ah).status_code == 403
    assert client.get("/billing/employees", headers=ah).status_code == 403
    assert client.get("/auth/users", headers=ah).status_code == 403
    assert client.get("/office/state", headers=ah).status_code == 403

    me = client.get("/auth/me", headers=ah)
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "agent_only"

    status = client.get("/agent-chat/telm/status", headers=ah)
    assert status.status_code == 200
    assert status.json()["configured"] is False

    # Wrong / unknown agent
    assert client.get("/agent-chat/other/status", headers=ah).status_code in (403, 404)


def test_agent_only_requires_slug_on_create(client):
    h = _admin(client)
    r = client.post("/auth/users", json={
        "email": "bad@acme.io", "password": "correct-horse-battery",
        "role": "agent_only",
    }, headers=h)
    assert r.status_code == 422


def test_send_without_webhook_returns_clear_503(client):
    h = _admin(client)
    active = client.get("/agent-chat/telm/conversations/active", headers=h)
    assert active.status_code == 200
    assert active.json()["agent"]["configured"] is False
    conv_id = active.json()["conversation"]["id"]

    r = client.post("/agent-chat/telm/send", json={"conversation_id": conv_id, "text": "שלום"}, headers=h)
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert detail["error"] == "agent_webhook_not_configured"


def test_send_webhook_and_reply_callback(client, monkeypatch):
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_URL", "https://hooks.example/telm")
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_SECRET", "telm-secret")

    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "post", fake_post)

    h = _admin(client)
    active = client.get("/agent-chat/telm/conversations/active", headers=h).json()
    conv_id = active["conversation"]["id"]

    sent = client.post("/agent-chat/telm/send", json={"conversation_id": conv_id, "text": "היי תלם"}, headers=h)
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["success"] is True
    assert body["message"]["delivery_status"] == "delivered"
    assert body["message"]["role"] == "user"
    assert captured["url"] == "https://hooks.example/telm"
    assert captured["headers"]["Authorization"] == "Bearer telm-secret"
    assert captured["json"]["text"] == "היי תלם"
    assert captured["json"]["conversation_id"] == conv_id
    assert captured["json"]["agent_slug"] == "telm"
    assert "reply_callback_url" in captured["json"]
    assert captured["json"]["reply_callback_url"].endswith("/agent-chat/reply")

    msg_id = body["message"]["id"]
    reply = client.post("/agent-chat/reply", json={
        "conversation_id": conv_id,
        "reply_to_message_id": msg_id,
        "text": "שלום מהצד של תלם",
        "agent_slug": "telm",
    }, headers={"Authorization": "Bearer telm-secret"})
    assert reply.status_code == 200, reply.text
    assert reply.json()["message"]["role"] == "assistant"
    assert reply.json()["message"]["content"] == "שלום מהצד של תלם"

    msgs = client.get(f"/agent-chat/telm/messages?conversation_id={conv_id}", headers=h).json()
    roles = [m["role"] for m in msgs["messages"]]
    assert roles == ["user", "assistant"]


def test_reply_rejects_bad_secret(client, monkeypatch):
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_URL", "https://hooks.example/telm")
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_SECRET", "telm-secret")
    h = _admin(client)
    conv_id = client.get("/agent-chat/telm/conversations/active", headers=h).json()["conversation"]["id"]
    r = client.post("/agent-chat/reply", json={
        "conversation_id": conv_id, "text": "nope",
    }, headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_agent_only_cannot_see_other_users_conversation(client, monkeypatch):
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_URL", "https://hooks.example/telm")
    monkeypatch.setenv("TELM_AGENT_WEBHOOK_SECRET", "telm-secret")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200))

    h = _admin(client)
    admin_conv = client.get("/agent-chat/telm/conversations/active", headers=h).json()["conversation"]["id"]
    ah, _ = _create_agent_only(client, h)
    r = client.get(f"/agent-chat/telm/messages?conversation_id={admin_conv}", headers=ah)
    assert r.status_code == 403


def test_patch_user_to_agent_only(client):
    h = _admin(client)
    created = client.post("/auth/users", json={
        "email": "dev@acme.io", "password": "correct-horse-battery",
        "display_name": "Dev", "role": "developer",
    }, headers=h).json()
    patched = client.patch(f"/auth/users/{created['id']}", json={
        "role": "agent_only", "allowed_agent_slug": "telm",
    }, headers=h)
    assert patched.status_code == 200, patched.text
    assert patched.json()["role"] == "agent_only"
    assert patched.json()["allowed_agent_slug"] == "telm"
