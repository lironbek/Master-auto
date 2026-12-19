"""Management dashboard: profitability per project and the attention list."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from cc.service import iso, now
from pt_agent.storage import get_store, reset_store_for_tests


@pytest.fixture
def client():
    reset_store_for_tests()
    from app import app
    with TestClient(app) as c:
        yield c
    reset_store_for_tests()


def _login(client):
    r = client.post("/auth/register-org", json={"organization_name": "Acme", "email": "admin@acme.io", "password": "correct-horse-battery"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_profitability_income_costs_split_and_attention(client):
    h = _login(client)
    ws = client.post("/cc/workspaces", json={"name": "עצמאי", "kind": "work"}, headers=h).json()["id"]
    month = now().strftime("%Y-%m")
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    a = client.post("/cc/projects", json={"workspace_id": ws, "name": "nevemichael"}, headers=h).json()
    b = client.post("/cc/projects", json={"workspace_id": ws, "name": "nm-site"}, headers=h).json()
    lone = client.post("/cc/projects", json={"workspace_id": ws, "name": "solo"}, headers=h).json()
    assert client.patch(f"/cc/projects/{a['id']}", json={"bl_customer_id": "nope"}, headers=h).status_code == 422
    for pr in (a, b):
        assert client.patch(f"/cc/projects/{pr['id']}", json={"bl_customer_id": cust["id"]}, headers=h).status_code == 200

    store = get_store()
    org = a["organization_id"]
    store.insert("bl_charges", {"id": "chg_1", "organization_id": org, "workspace_id": ws, "customer_id": cust["id"], "period": month,
                                "status": "issued", "total": 1000, "issued_at": iso(now() - timedelta(days=40)), "created_at": iso()})
    client.post("/cc/costs", json={"workspace_id": ws, "project_id": a["id"], "provider": "vercel", "kind": "actual", "amount": 10, "currency": "ILS"}, headers=h)
    store.insert("bl_expenses", {"id": "exp_1", "organization_id": org, "workspace_id": ws, "name": "Supabase", "amount": 50, "currency": "ILS", "rate_used": 1,
                                 "amount_ils": 50, "category": "database", "expense_date": now().date().isoformat(), "description": "", "recurring": True,
                                 "project_hint": "nevemichael", "created_at": iso()})

    rep = client.get("/cc/profitability", headers=h).json()
    rows = {r["project_id"]: r for r in rep["projects"]}
    assert rows[a["id"]]["month"]["income"] == 500 and rows[b["id"]]["month"]["income"] == 500
    assert rows[a["id"]]["shared_with"] == 1
    assert rows[a["id"]]["month"]["costs"] == 60 and rows[a["id"]]["month"]["profit"] == 440
    assert rows[lone["id"]]["customer_id"] is None and lone["id"] in rep["unlinked"]
    assert rep["totals"]["income"] == 1000

    # Clearing the link removes the income.
    client.patch(f"/cc/projects/{b['id']}", json={"bl_customer_id": ""}, headers=h)
    rows = {r["project_id"]: r for r in client.get("/cc/profitability", headers=h).json()["projects"]}
    assert rows[a["id"]]["month"]["income"] == 1000 and rows[b["id"]]["month"]["income"] == 0

    # Attention: the 40-day-old unpaid charge and unbilled hours show up.
    client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "רשת", "opened_at": iso(now() - timedelta(days=20)), "initial_minutes": 90}, headers=h)
    att = client.get("/cc/attention", headers=h).json()
    kinds = [i["kind"] for i in att["items"]]
    assert "overdue" in kinds and "unbilled" in kinds and "stale_tickets" in kinds
    assert att["items"][0]["level"] == "bad"
    assert att["counts"]["bad"] >= 1
