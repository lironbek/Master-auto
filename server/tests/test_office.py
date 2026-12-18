"""Office section: floors, agents, status reports from scheduled runs, sources,
the one-time import from the standalone app, and workspace boundaries."""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from pt_agent.storage import reset_store_for_tests


@pytest.fixture
def client():
    reset_store_for_tests()
    from app import app
    with TestClient(app) as c:
        yield c
    reset_store_for_tests()


def _login(client, org="Acme", email="admin@acme.io"):
    r = client.post("/auth/register-org", json={"organization_name": org, "email": email, "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _ws(client, h, name="אישי"):
    return client.post("/cc/workspaces", json={"name": name, "kind": "personal"}, headers=h).json()["id"]


LEGACY = {
    "offices": [
        {"id": "personal", "name": "אישי", "ord": 0, "kind": "personal", "created_at": 1790000000000},
        {"id": "comax", "name": "COMAX", "ord": 2, "kind": "comax", "created_at": 1790000000000},
        {"id": "management", "name": "הנהלה", "ord": 3, "kind": "management", "created_at": 1790000000000},
    ],
    "agents": [
        {"id": "liron", "name": "לירון", "role": "מנהל", "office_id": "management", "is_manager": True, "status": "idle"},
        {"id": "finance", "name": "כספים", "role": "חשבוניות", "office_id": "personal", "schedule": "0 8 * * 1-5",
         "status": "done", "task": "סיכום", "updated_at": 1790000500000, "trigger_id": "trg_1"},
    ],
    "events": [{"id": 1, "agent_id": "finance", "status": "done", "task": "סיכום", "ts": 1790000500000}],
    "docs": [{"id": 1, "agent_id": "finance", "title": "נהלים", "kind": "file", "content": "שלום", "chars": 4}],
}


def test_import_state_and_idempotency(client):
    h = _login(client)
    ws = _ws(client, h)
    r = client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["added"] == {"floors": 3, "agents": 2, "events": 1, "docs": 1}
    again = client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=h).json()
    assert again["added"] == {"floors": 0, "agents": 0, "events": 0, "docs": 0}

    st = client.get("/office/state", headers=h).json()
    assert [f["kind"] for f in st["offices"]][-1] == "management"
    fin = next(a for a in st["agents"] if a["id"] == "finance")
    assert fin["schedule"] == "0 8 * * 1-5" and fin["updated_at"] == 1790000500000
    assert fin["office_id"] == next(f["id"] for f in st["offices"] if f["kind"] == "personal")
    assert st["events"][0]["agent_id"] == "finance"
    assert st["docs"][0]["agent_id"] == "finance" and "content" not in st["docs"][0]
    assert st["admin"] is True and st["chat"] is False


def test_status_report_needs_the_workspace_token(client):
    h = _login(client)
    ws = _ws(client, h)
    client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=h)
    body = {"workspace_id": ws, "agent": "finance", "status": "running", "task": "בודק חשבוניות"}
    assert client.post("/office/report", json=body).status_code == 401
    token = client.post(f"/cc/workspaces/{ws}/report-token", headers=h).json()["report_token"]
    assert client.post("/office/report", json=body, headers={"X-Report-Token": "wrong"}).status_code == 401
    r = client.post("/office/report", json=body, headers={"X-Report-Token": token})
    assert r.status_code == 200 and r.json()["status"] == "running"
    r = client.get("/office/report", params={"workspace_id": ws, "agent": "finance", "status": "done", "task": "סיים", "token": token})
    assert r.status_code == 200
    assert client.post("/office/report", json={**body, "agent": "nobody"}, headers={"X-Report-Token": token}).status_code == 404
    st = client.get("/office/state", headers=h).json()
    fin = next(a for a in st["agents"] if a["id"] == "finance")
    assert fin["status"] == "done" and fin["task"] == "סיים"
    assert [e["status"] for e in st["events"][:2]] == ["done", "running"]


def test_floors_agents_and_docs_crud(client):
    h = _login(client)
    _ws(client, h)
    f1 = client.post("/office/offices", json={"name": "אישי", "kind": "personal"}, headers=h).json()["id"]
    mg = client.post("/office/offices", json={"name": "הנהלה", "kind": "management"}, headers=h).json()["id"]
    f2 = client.post("/office/offices", json={"name": "קומקס", "kind": "comax"}, headers=h).json()["id"]
    floors = client.get("/office/state", headers=h).json()["offices"]
    assert floors[-1]["id"] == mg  # management stays on top
    assert client.delete(f"/office/offices/{mg}", headers=h).status_code == 400

    a = client.post("/office/agents", json={"name": "Sales Bot", "role": "לידים", "officeId": f2}, headers=h).json()["id"]
    assert a == "sales-bot"
    assert client.post("/office/agents", json={"name": "x", "id": "sales-bot", "officeId": f2}, headers=h).status_code == 409
    assert client.post("/office/agents", json={"name": "x", "id": "Bad Id!", "officeId": f2}, headers=h).status_code == 400
    assert client.post("/office/agents", json={"name": "x", "officeId": mg}, headers=h).status_code == 400
    assert client.patch(f"/office/agents/{a}", json={"summary": "מטפל בלידים", "status": "error", "task": "נפל"}, headers=h).status_code == 200

    doc = client.post("/office/docs", json={"agentId": a, "file_name": "notes.md", "file_b64": base64.b64encode("# כותרת\nטקסט".encode()).decode()}, headers=h)
    assert doc.status_code == 200 and doc.json()["kind"] == "file"
    assert client.post("/office/docs", json={"agentId": a, "file_name": "x.exe", "file_b64": "AAAA"}, headers=h).status_code == 400
    assert client.post("/office/docs", json={"agentId": a, "url": "http://127.0.0.1/admin"}, headers=h).status_code == 400
    assert client.post("/office/docs", json={"agentId": a, "url": "file:///etc/passwd"}, headers=h).status_code == 400

    client.delete(f"/office/offices/{f2}", headers=h)
    st = client.get("/office/state", headers=h).json()
    agent = next(x for x in st["agents"] if x["id"] == a)
    assert agent["office_id"] == f1 and agent["summary"] == "מטפל בלידים" and agent["status"] == "error"
    assert client.delete(f"/office/docs/{doc.json()['id']}", headers=h).status_code == 200
    assert client.delete(f"/office/agents/{a}", headers=h).status_code == 200
    assert not [x for x in client.get("/office/state", headers=h).json()["agents"] if x["id"] == a]


def test_chat_without_a_key_says_so(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    h = _login(client)
    ws = _ws(client, h)
    client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=h)
    r = client.post("/office/chat", json={"agentId": "finance", "messages": [{"role": "user", "content": "מה שלומך?"}]}, headers=h)
    assert r.status_code == 503 and r.json()["detail"] == "no_api_key"


def test_other_organisations_see_nothing(client):
    h = _login(client)
    ws = _ws(client, h)
    client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=h)
    other = _login(client, org="Other", email="admin@other.io")
    _ws(client, other)
    st = client.get("/office/state", headers=other).json()
    assert st["agents"] == [] and st["offices"] == []
    assert client.patch("/office/agents/finance", json={"summary": "x"}, headers=other).status_code == 404
    assert client.post("/office/import", json={"workspace_id": ws, **LEGACY}, headers=other).status_code == 404
