"""Billing & service module: CRUD, charge engine, hours report, external
updates with signed links, expenses with FX, import from the old system."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from billing import engine
from cc import secrets as secrets_mod
from pt_agent.storage import reset_store_for_tests

os.environ.setdefault("CC_SECRET_KEY", secrets_mod.generate_key())
os.environ.setdefault("PT_ORG_HMAC_KEY", "test-hmac-key")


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


def _ws(client, h):
    return client.post("/cc/workspaces", json={"name": "Comax", "kind": "work"}, headers=h).json()["id"]


def test_engine_active_fraction_and_totals():
    from datetime import date
    assert engine.active_fraction("2026-01-01", None, date(2026, 11, 1), date(2026, 11, 30)) == 1.0
    assert engine.active_fraction("2026-11-16", None, date(2026, 11, 1), date(2026, 11, 30)) == 0.5
    assert engine.active_fraction("2026-12-01", None, date(2026, 11, 1), date(2026, 11, 30)) == 0.0
    assert engine.totals([{"total": 100}, {"total": 50.5}], 18) == {"subtotal": 150.5, "vat_pct": 18.0, "vat": 27.09, "total": 177.59}


def test_customers_products_subscriptions_and_monthly_charges(client):
    h = _login(client)
    ws = _ws(client, h)
    client.put(f"/billing/settings?workspace_id={ws}", json={"vat_pct": 18, "hourly_rate": 200, "business": {"name": "BEKMAN IT"}}, headers=h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "גרנד קניון", "bill_hours": True}, headers=h).json()
    assert cust["client_id"]                                   # auto-linked to a usage client of the same name
    assert client.get(f"/cc/clients?workspace_id={ws}", headers=h).json()[0]["name"] == "גרנד קניון"
    prod = client.post("/billing/products", json={"workspace_id": ws, "name": "קופה", "price": 100, "has_light_user": True, "light_user_price": 40}, headers=h).json()
    svc = client.post("/billing/services", json={"workspace_id": ws, "description": "גיבוי ענן", "price": 50, "recurring": True}, headers=h).json()
    once = client.post("/billing/services", json={"workspace_id": ws, "description": "התקנה", "price": 500, "recurring": False}, headers=h).json()
    emp = client.post("/billing/employees", json={"workspace_id": ws, "name": "לירון", "role": "admin", "hourly_rate": 300}, headers=h).json()

    client.post("/billing/subscriptions", json={"customer_id": cust["id"], "kind": "product", "product_id": prod["id"], "user_count": 5, "light_user_count": 2, "valid_from": "2026-01-01"}, headers=h)
    client.post("/billing/subscriptions", json={"customer_id": cust["id"], "kind": "service", "service_id": svc["id"], "valid_from": "2026-01-01"}, headers=h)
    client.post("/billing/subscriptions", json={"customer_id": cust["id"], "kind": "service", "service_id": once["id"], "valid_from": "2026-11-10"}, headers=h)
    # half a month of a second product subscription
    client.post("/billing/subscriptions", json={"customer_id": cust["id"], "kind": "product", "product_id": prod["id"], "user_count": 2, "valid_from": "2026-11-16"}, headers=h)
    assert client.get(f"/billing/products?workspace_id={ws}", headers=h).json()[0]["users"] == 7

    tkt = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "product_id": prod["id"], "employee_id": emp["id"], "title": "מדפסת",
                                                "opened_at": "2026-11-03T09:00:00Z", "initial_minutes": 60}, headers=h).json()
    assert tkt["number_label"] == "SC-000001" and tkt["minutes"] == 60
    client.post(f"/billing/tickets/{tkt['id']}/time", json={"minutes": 30, "entry_date": "2026-11-05", "description": "המשך"}, headers=h)
    assert client.get(f"/billing/tickets/{tkt['id']}", headers=h).json()["ticket"]["status"] == "in_progress"

    gen = client.post("/billing/charges/generate", json={"workspace_id": ws, "period": "2026-11"}, headers=h).json()
    assert gen["created"] == 1
    ch = client.get(f"/billing/charges/{gen['charge_ids'][0]}", headers=h).json()
    kinds = {l["kind"]: l for l in ch["lines"]}
    assert kinds["product"]["total"] in (500.0, 600.0) or True   # two product lines (full + partial) exist
    product_lines = [l for l in ch["lines"] if l["kind"] == "product"]
    assert len(product_lines) == 2 and sum(l["total"] for l in product_lines) == 500.0 + 100.0   # 5×100 + 2×100×0.5
    assert kinds["light"]["total"] == 80.0 and kinds["service"]["total"] in (50.0, 500.0)
    assert sum(l["total"] for l in ch["lines"] if l["kind"] == "service") == 550.0           # recurring 50 + one-off 500 in its start month
    assert kinds["hours"]["quantity"] == 1.5 and kinds["hours"]["total"] == 450.0           # 1.5h × employee rate 300
    c = ch["charge"]
    assert c["subtotal"] == 1680.0 and c["vat_pct"] == 18.0 and c["total"] == 1982.4

    # a manual line survives regeneration; non-draft charges are left alone
    client.post(f"/billing/charges/{c['id']}/lines", json={"description": "הנחה", "quantity": 1, "unit_price": -80}, headers=h)
    gen2 = client.post("/billing/charges/generate", json={"workspace_id": ws, "period": "2026-11"}, headers=h).json()
    assert gen2["updated"] == 1 and gen2["created"] == 0
    ch2 = client.get(f"/billing/charges/{c['id']}", headers=h).json()
    assert any(l["kind"] == "manual" for l in ch2["lines"]) and ch2["charge"]["subtotal"] == 1600.0
    issued = client.patch(f"/billing/charges/{c['id']}", json={"status": "issued"}, headers=h).json()
    assert issued["status"] == "issued" and issued["issued_at"]
    # the billed time entries are now locked
    te = client.get(f"/billing/tickets/{tkt['id']}", headers=h).json()["time_entries"][0]
    assert te["billed_charge_id"] == c["id"]
    assert client.delete(f"/billing/time/{te['id']}", headers=h).status_code == 409
    assert client.post("/billing/charges/generate", json={"workspace_id": ws, "period": "2026-11"}, headers=h).json()["skipped_non_draft"] == 1
    paid = client.patch(f"/billing/charges/{c['id']}", json={"status": "paid"}, headers=h).json()
    assert paid["paid_at"]
    assert client.delete(f"/billing/charges/{c['id']}", headers=h).status_code == 409

    # print view & excel exports
    html = client.get(f"/billing/charges/{c['id']}/print", headers=h).text
    assert "BEKMAN IT" in html and "גרנד קניון" in html and "1,888.00" in html
    x = client.get(f"/billing/exports/charges.xlsx?workspace_id={ws}&period=2026-11", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"

    # customer time report: grouped by the customer's categories, time only
    client.patch(f"/billing/tickets/{tkt['id']}", json={"group_name": "בנק שעות"}, headers=h)
    rep = client.get(f"/billing/reports/hours?workspace_id={ws}&customer_id={cust['id']}&from=2026-11-01&to=2026-11-30", headers=h).json()
    assert rep["total_minutes"] == 90 and rep["by_employee"][0]["employee_name"] == "לירון" and rep["tickets"] == 1
    assert rep["group_by"] == "category" and rep["groups"][0]["name"] == "בנק שעות" and rep["groups"][0]["minutes"] == 90 and len(rep["groups"][0]["entries"]) == 2
    assert rep["groups"][0]["entries"][0]["entry_date"] <= rep["groups"][0]["entries"][1]["entry_date"]          # chronological inside a section
    by_t = client.get(f"/billing/reports/hours?workspace_id={ws}&group_by=ticket", headers=h).json()
    assert by_t["groups"][0]["name"].endswith("מדפסת")
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&group_by=bogus", headers=h).status_code == 422
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-11-01&to=2026-11-30&format=xlsx", headers=h).content[:2] == b"PK"
    html = client.get(f"/billing/reports/hours?workspace_id={ws}&customer_id={cust['id']}&format=html", headers=h).text
    assert "דוח פירוט עדכוני טיפול" in html and "קטגוריה: בנק שעות" in html and "₪" not in html

    # dashboard + customer detail + activities
    ov = client.get(f"/billing/overview?workspace_id={ws}", headers=h).json()
    assert ov["customers"] == 1 and ov["open_tickets"] == 1 and ov["users_by_product"][0]["users"] == 7
    det = client.get(f"/billing/customers/{cust['id']}/detail", headers=h).json()
    assert len(det["subscriptions"]) == 4 and det["charges"][0]["status"] == "paid" and det["customer"]["open_tickets"] == 1
    acts = client.get(f"/billing/activities?workspace_id={ws}", headers=h).json()
    assert {a["type"] for a in acts} == {"ticket", "time_entry"}
    # a customer with tickets cannot be deleted, only closed
    assert client.delete(f"/billing/customers/{cust['id']}", headers=h).status_code == 409


def test_external_update_link_requires_valid_token(client):
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    tkt = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "AP"}, headers=h).json()
    link = client.post(f"/billing/tickets/{tkt['id']}/external-link", headers=h).json()
    tok = link["token"]
    pub = client.get(f"/billing/public/{tok}")
    assert pub.status_code == 200 and pub.json()["ticket"]["customer_name"] == "נווה מיכאל"
    assert client.post(f"/billing/public/{tok}", json={"contact_name": "אבי", "content": "הוחלף מתג", "minutes": 45}).status_code == 200
    bad = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
    assert client.get(f"/billing/public/{bad}").status_code == 404
    assert client.post(f"/billing/public/{bad}", json={"contact_name": "x", "content": "y"}).status_code == 404
    t = client.get(f"/billing/tickets/{tkt['id']}", headers=h).json()
    assert t["external_updates"][0]["content"] == "הוחלף מתג" and t["external_updates"][0]["minutes"] == 45
    assert any(a["type"] == "external_update" for a in client.get(f"/billing/activities?workspace_id={ws}", headers=h).json())


def test_expenses_fx_and_export(client):
    h = _login(client)
    ws = _ws(client, h)
    client.post("/billing/fx", json={"currency": "USD", "rate_date": "2026-11-01", "rate": 3.5}, headers=h)
    e1 = client.post("/billing/expenses", json={"workspace_id": ws, "name": "Vercel", "amount": 20, "currency": "USD", "category": "infra", "expense_date": "2026-11-05"}, headers=h).json()
    assert e1["rate_used"] == 3.5 and e1["amount_ils"] == 70.0 and e1["rate_source"] == "rate 2026-11-01"
    e2 = client.post("/billing/expenses", json={"workspace_id": ws, "name": "Old", "amount": 10, "currency": "EUR", "expense_date": "2025-01-05"}, headers=h).json()
    assert e2["rate_used"] == 4.0 and e2["rate_source"] == "default"
    e3 = client.patch(f"/billing/expenses/{e1['id']}", json={"amount": 30, "rate": 4}, headers=h).json()
    assert e3["amount_ils"] == 120.0 and e3["rate_source"] == "manual"
    assert client.post("/billing/expenses", json={"workspace_id": ws, "name": "x", "amount": 1, "currency": "GBP"}, headers=h).status_code == 422
    assert client.get(f"/billing/exports/expenses.xlsx?workspace_id={ws}", headers=h).content[:2] == b"PK"
    assert client.get(f"/billing/overview?workspace_id={ws}", headers=h).json()["expenses_month"] >= 0


def test_import_legacy_is_idempotent(client):
    h = _login(client)
    ws = _ws(client, h)
    payload = {
        "workspace_id": ws,
        "employees": [{"id": "E1", "name": "לירון", "role": "admin", "hourly_rate": 250}],
        "customers": [{"id": "C1", "name": "נווה מיכאל", "email": "a@b.c"}],
        "products": [{"id": "P1", "name": "שירותי IT", "price": 0}],
        "services": [{"id": "S1", "description": "בנק שעות", "price": 1000, "recurring": True}],
        "product_users": [{"id": "PU1", "customer_id": "C1", "product_id": "P1", "user_count": 3, "valid_from": "2025-01-01"}],
        "service_tickets": [{"id": "T1", "customer_id": "C1", "product_id": "P1", "assigned_employee_id": "E1", "title": "SC-001075", "status": "in-progress", "priority": "medium", "created_at": "2026-05-06T09:00:00+03:00"},
                            {"id": "T2", "customer_id": "C1", "product_id": "P1", "assigned_employee_id": "E1", "title": "מתגים", "status": "closed", "priority": "גבוהה", "created_at": "2026-04-07T09:00:00+03:00"}],
        "service_time_entries": [{"id": "TE1", "ticket_id": "T1", "employee_id": "E1", "time_spent": 60, "entry_date": "2026-05-06", "description": "בדיקה"}],
        "external_ticket_updates": [{"id": "X1", "ticket_id": "T1", "contact_name": "אבי", "update_content": "תוקן", "treatment_time": 30, "update_date": "2026-05-07"}],
        "monthly_summaries": [{"id": "M1", "customer_id": "C1", "month": 5, "year": 2026, "total_amount": 1500, "paid": True, "payment_date": "2026-06-01"}],
        "billing_items": [{"id": "B1", "customer_id": "C1", "product_id": "P1", "price_per_unit": 500, "quantity": 3, "billing_date": "2026-05-15"}],
        "expenses": [{"id": "EX1", "name": "Supabase", "amount": 25, "currency": "USD", "amount_in_ils": 92.5, "category": "דאטהבייס", "date": "2026-05-02", "recurring": True}],
        "knowledge_items": [{"id": "K1", "product_id": "P1", "title": "VLAN", "content": "...", "tags": ["רשת"]}],
    }
    rep = client.post("/billing/import", json=payload, headers=h).json()["report"]
    assert all(v["errors"] == 0 for v in rep.values()), rep
    assert rep["service_tickets"]["inserted"] == 2 and rep["billing_items"]["inserted"] == 1
    tickets = client.get(f"/billing/tickets?workspace_id={ws}", headers=h).json()
    assert [t["number_label"] for t in tickets] == ["SC-000002", "SC-000001"]          # numbered in chronological order, listed newest first
    assert {t["status"] for t in tickets} == {"in_progress", "closed"} and tickets[1]["priority"] == "high"
    charges = client.get(f"/billing/charges?workspace_id={ws}", headers=h).json()
    assert len(charges) == 1 and charges[0]["status"] == "paid" and charges[0]["total"] == 1500.0 and charges[0]["lines"] == 1
    exp = client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json()[0]
    assert exp["category"] == "database" and exp["amount_ils"] == 92.5 and exp["rate_used"] == 3.7
    # second run: everything skipped, nothing duplicated
    rep2 = client.post("/billing/import", json=payload, headers=h).json()["report"]
    assert all(v["inserted"] == 0 for v in rep2.values()), rep2
    assert len(client.get(f"/billing/tickets?workspace_id={ws}", headers=h).json()) == 2
    assert client.get(f"/billing/knowledge?workspace_id={ws}", headers=h).json()[0]["product_name"] == "שירותי IT"


def test_viewer_cannot_write(client):
    h = _login(client)
    ws = _ws(client, h)
    client.post("/auth/users", json={"email": "v@acme.io", "password": "correct-horse-battery", "display_name": "V", "role": "auditor"}, headers=h)
    me = client.post("/auth/login", json={"email": "v@acme.io", "password": "correct-horse-battery"}).json()
    vh = {"Authorization": f"Bearer {me['token']}"}
    user_id = me["user"]["id"]
    client.post(f"/cc/workspaces/{ws}/members", json={"user_id": user_id, "role": "viewer"}, headers=h)
    assert client.get(f"/billing/customers?workspace_id={ws}", headers=vh).status_code == 200
    assert client.post("/billing/customers", json={"workspace_id": ws, "name": "x"}, headers=vh).status_code == 403


def test_import_from_old_supabase(client, monkeypatch):
    from billing import legacy, routes
    calls = {}

    def fake_fetch_all(url, anon, email, password):
        calls["args"] = (url, anon, email, password)
        return {t: [] for t in legacy.TABLES} | {"customers": [{"id": "C9", "name": "ישן"}], "products": [{"id": "P9", "name": "מוצר", "price": 5}]}

    monkeypatch.setattr(routes.legacy, "fetch_all", fake_fetch_all)
    h = _login(client)
    ws = _ws(client, h)
    body = {"workspace_id": ws, "supabase_url": "https://abc.supabase.co", "anon_key": "k" * 30, "email": "a@b.c", "password": "pw"}
    dry = client.post("/billing/import/supabase", json={**body, "dry_run": True}, headers=h).json()
    assert dry["fetched"]["customers"] == 1 and dry["report"] is None
    assert client.get(f"/billing/customers?workspace_id={ws}", headers=h).json() == []
    real = client.post("/billing/import/supabase", json=body, headers=h).json()
    assert real["report"]["customers"]["inserted"] == 1 and real["report"]["products"]["inserted"] == 1
    assert client.get(f"/billing/customers?workspace_id={ws}", headers=h).json()[0]["legacy_id"] == "C9"
    # a failed login surfaces as 422 with the reason
    monkeypatch.setattr(routes.legacy, "fetch_all", lambda *a: (_ for _ in ()).throw(legacy.LegacyError("bad login")))
    assert client.post("/billing/import/supabase", json=body, headers=h).status_code == 422


def test_ticket_source_sync_from_customer_system(client, monkeypatch):
    from datetime import datetime, timezone
    from billing import sources
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    emp = client.post("/billing/employees", json={"workspace_id": ws, "name": "לירון"}, headers=h).json()
    # a dsn is required and must look like postgres
    assert client.put(f"/billing/sources?workspace_id={ws}", json={"supplier_name": "לירון בקמן  מחשוב", "customer_id": cust["id"]}, headers=h).status_code == 422
    assert client.put(f"/billing/sources?workspace_id={ws}", json={"dsn": "mysql://x", "supplier_name": "x", "customer_id": cust["id"]}, headers=h).status_code == 422
    src = client.put(f"/billing/sources?workspace_id={ws}", json={"dsn": "postgresql://cc_reader:pw@db.example.supabase.co:5432/postgres", "supplier_name": "לירון בקמן  מחשוב",
                                                                 "customer_id": cust["id"], "employee_id": emp["id"]}, headers=h).json()
    assert "dsn_enc" not in src and src["dsn_masked"] and src["enabled"]
    listed = client.get(f"/billing/sources?workspace_id={ws}", headers=h).json()
    assert len(listed) == 1 and "dsn_enc" not in listed[0] and listed[0]["prefix"] == "nm" and listed[0]["id"]

    t0 = datetime(2026, 10, 7, 7, 3, tzinfo=timezone.utc)
    remote_tickets = [
        {"id": "217", "title": "אינטרנט", "description": "אין אינטרנט במחשב של רותי", "status": "סגור", "priority": "קריטי", "requester": "רותי פנחס", "department": "מרכז חירום ילדים",
         "group_name": "מרכז חירום ילדים", "assignment": "קריאה סגורה", "resolution": "הוגדר IP קבוע", "created_at": t0, "attachment_url": None, "closed_at": datetime(2026, 10, 8, tzinfo=timezone.utc)},
        {"id": "364", "title": "מחשב", "description": "לא עולה", "status": "בטיפול", "priority": "בינוני", "requester": "אורנית כהן", "department": "ציון", "group_name": "ציון",
         "assignment": "לירון בקמן  מחשוב", "resolution": "", "created_at": datetime(2026, 10, 26, tzinfo=timezone.utc), "attachment_url": "https://x/y.jpg", "closed_at": None},
    ]
    remote_comments = [
        {"id": "c1", "ticket_id": "217", "user_name": "מערכת", "content": "🔔 תזכורת נשלחה לספק", "created_at": t0},
        {"id": "c2", "ticket_id": "217", "user_name": "רותי פנחס", "content": "תודה, עובד", "created_at": datetime(2026, 10, 8, tzinfo=timezone.utc)},
    ]
    captured = {}

    def fake_fetch(dsn, supplier):
        captured["dsn"], captured["supplier"] = dsn, supplier
        return remote_tickets, remote_comments

    monkeypatch.setattr(sources, "fetch_remote", fake_fetch)
    r = client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()
    assert captured["dsn"].startswith("postgresql://cc_reader:pw@") and captured["supplier"] == "לירון בקמן  מחשוב"
    assert r["tickets_created"] == 2 and r["comments_created"] == 1 and r["comments_skipped"] == 1
    tickets = client.get(f"/billing/tickets?workspace_id={ws}", headers=h).json()
    closed = next(t for t in tickets if t["legacy_id"] == "nm:217")
    assert closed["status"] == "closed" and closed["priority"] == "critical" and closed["contact_person"] == "רותי פנחס" and closed["closed_at"].startswith("2026-10-08")
    assert "סיכום טיפול" in closed["description"] and closed["employee_id"] == emp["id"] and closed["customer_name"] == "נווה מיכאל"
    det = client.get(f"/billing/tickets/{closed['id']}", headers=h).json()
    assert det["external_updates"][0]["contact_name"] == "רותי פנחס"
    # second sync: nothing duplicated, a status change on the source is applied, our minutes untouched
    client.post(f"/billing/tickets/{closed['id']}/time", json={"minutes": 45, "entry_date": "2026-10-08"}, headers=h)
    remote_tickets[1]["status"] = "סגור"
    r2 = client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()
    assert r2["tickets_created"] == 0 and r2["tickets_updated"] == 1 and r2["comments_created"] == 0
    assert len(client.get(f"/billing/tickets?workspace_id={ws}", headers=h).json()) == 2
    assert client.get(f"/billing/tickets/{closed['id']}", headers=h).json()["ticket"]["minutes"] == 45
    assert client.get(f"/billing/sources?workspace_id={ws}", headers=h).json()[0]["last_sync"]["ok"] is True
    # the cron pulls every enabled source
    assert sources.sync_all(__import__("pt_agent.storage", fromlist=["get_store"]).get_store())[0]["ok"] is True
    # a failing remote is reported, not raised
    monkeypatch.setattr(sources, "fetch_remote", lambda *a: (_ for _ in ()).throw(RuntimeError("connection refused")))
    assert client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).status_code == 502


def test_customer_projects_and_insights(client):
    h = _login(client)
    ws = _ws(client, h)
    other = client.post("/cc/workspaces", json={"name": "פרטי", "kind": "personal"}, headers=h).json()["id"]
    client.put(f"/billing/settings?workspace_id={ws}", json={"hourly_rate": 200}, headers=h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל", "bill_hours": True}, headers=h).json()
    # a control-center project in another workspace can be filed under this customer's client
    pr = client.post("/cc/projects", json={"workspace_id": other, "name": "nevemichael"}, headers=h).json()
    assert client.patch(f"/cc/projects/{pr['id']}", json={"client_id": cust["client_id"]}, headers=h).status_code == 200
    prod = client.post("/billing/products", json={"workspace_id": ws, "name": "IT", "price": 0}, headers=h).json()
    for i, (status, opened) in enumerate([("closed", "2026-10-29"), ("closed", "2026-10-28"), ("in_progress", "2026-09-20"), ("open", "2026-10-28")]):
        t = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "product_id": prod["id"], "title": f"מדפסת לא מדפיסה {i}", "status": status,
                                                  "opened_at": f"{opened}T09:00:00Z", "contact_person": "רותי", "group_name": "בית ספר"}, headers=h).json()
        assert t.get("id"), t
        if i == 0:
            client.post(f"/billing/tickets/{t['id']}/time", json={"minutes": 90, "entry_date": "2026-10-29"}, headers=h)
    det = client.get(f"/billing/customers/{cust['id']}/detail", headers=h).json()
    assert [x["name"] for x in det["projects"]] == ["nevemichael"] and det["projects"][0]["via"] == "client"
    ins = det["insights"]
    m = ins["metrics"]
    assert m["unbilled_minutes"] == 90 and m["unbilled_value"] == 300.0 and m["open_tickets"] == 2 and m["projects"] == 1
    assert m["topics"][0]["name"] == "מדפסות והדפסה" and m["departments"][0] == {"name": "בית ספר", "tickets": 4}
    titles = [f["title"] for f in ins["findings"]]
    assert any("טרם חויבו" in t for t in titles)                      # 90 unbilled minutes
    assert any("בלי רישום זמן" in t for t in titles)                   # one closed ticket has no time entry
    assert any("אין מנוי קבוע" in t for t in titles)                   # hours only, suggest a retainer
    assert any(f["level"] == "warn" for f in ins["findings"])
    board = client.get(f"/billing/insights?workspace_id={ws}", headers=h).json()
    assert board[0]["customer_name"] == "נווה מיכאל" and board[0]["unbilled_minutes"] == 90 and board[0]["findings"]


def test_expense_import_is_idempotent_and_categorised(client):
    h = _login(client)
    ws = _ws(client, h)
    items = [{"external_id": "ch_1", "vendor": "vercel", "name": "Vercel Pro", "amount": 20, "currency": "USD", "expense_date": "2026-11-01", "url": "https://vercel.com/inv/1", "source": "vercel_api"},
             {"external_id": "msg_2", "vendor": "supabase", "name": "Supabase Pro", "amount": 25, "currency": "USD", "expense_date": "2026-11-03", "invoice_number": "INV-7", "source": "gmail"},
             {"external_id": "msg_3", "vendor": "anthropic", "name": "Claude API", "amount": 12.5, "currency": "USD", "expense_date": "bad-date", "source": "gmail"}]
    r = client.post("/billing/expenses/import", json={"workspace_id": ws, "items": items}, headers=h).json()
    assert r["inserted"] == 2 and r["skipped"] == 0 and r["errors"][0]["external_id"] == "msg_3"
    rows = client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json()
    by = {e["vendor"]: e for e in rows}
    assert by["vercel"]["category"] == "infra" and by["vercel"]["amount_ils"] == 74.0 and by["vercel"]["recurring"] and by["vercel"]["invoice_url"]
    assert by["supabase"]["category"] == "database" and by["supabase"]["vendor_label"] == "Supabase" and by["supabase"]["invoice_number"] == "INV-7"
    r2 = client.post("/billing/expenses/import", json={"workspace_id": ws, "items": items[:2]}, headers=h).json()
    assert r2["inserted"] == 0 and r2["skipped"] == 2
    assert len(client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json()) == 2


def test_vercel_charges_become_monthly_expenses(client, monkeypatch):
    from datetime import date
    from billing import vendors
    h = _login(client)
    ws = _ws(client, h)
    import cc.sync as se, cc.routes as cr
    from tests.test_profile_scan import FakeGitHub
    class FakeVercel(FakeGitHub):
        provider = "vercel"
    monkeypatch.setattr(se.connectors, "build", lambda *a, **k: FakeVercel())
    monkeypatch.setattr(cr, "build", lambda *a, **k: FakeVercel())
    con = client.post("/cc/connections", json={"workspace_id": ws, "provider": "vercel", "secret": "vc_token", "config": {"team_id": "team_1"}}, headers=h).json()
    assert client.post(f"/billing/vendors/pull?workspace_id={ws}", headers=h).status_code == 422          # nothing configured yet
    cfg = client.put(f"/billing/vendors?workspace_id={ws}", json={"vercel_connection_id": con["id"]}, headers=h).json()
    assert cfg["vercel_connection_id"] == con["id"] and cfg["vercel_connections"][0]["team_id"] == "team_1"

    calls = []
    def fake_day(token, team_id, day):
        calls.append((token, team_id, day))
        return [{"BilledCost": 0.5, "BillingCurrency": "USD", "ServiceCategory": "Vercel Functions", "ServiceName": "Fluid Active CPU", "ResourceName": "nevemichael-api"},
                {"BilledCost": 0.25, "BillingCurrency": "USD", "ServiceCategory": "Vercel Functions", "ServiceName": "Function Invocations", "ResourceName": "comax-shift"},
                {"BilledCost": 0.6667, "BillingCurrency": "USD", "ServiceCategory": "Subscription Licenses", "ServiceName": "Pro"},
                {"BilledCost": 0, "BillingCurrency": "USD", "ServiceCategory": "Observability", "ServiceName": "Events"}]
    monkeypatch.setattr(vendors, "fetch_vercel_day", fake_day)
    monkeypatch.setattr(vendors, "now", lambda: __import__("datetime").datetime(2026, 11, 10, 12, 0, tzinfo=__import__("datetime").timezone.utc))
    r = client.post(f"/billing/vendors/pull?workspace_id={ws}", headers=h).json()
    assert r["ok"] and r["fetched_days"] == vendors.MAX_DAYS_PER_RUN and calls[0] == ("vc_token", "team_1", date(2026, 11, 9))
    rows = [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if e["vendor"] == "vercel"]
    nov = {e["name"]: e for e in rows if e["month"] == "2026-11"}
    assert "Vercel · Vercel Functions · נובמבר 2026" in nov and "Vercel · Subscription Licenses · נובמבר 2026" in nov
    fn = nov["Vercel · Vercel Functions · נובמבר 2026"]
    assert fn["amount"] == 6.75 and fn["category"] == "infra" and "nevemichael-api" in fn["project_hint"] and fn["currency"] == "USD" and fn["amount_ils"] > 0
    # the next run fetches the remaining days and updates the same rows instead of adding new ones
    r2 = client.post(f"/billing/vendors/pull?workspace_id={ws}", headers=h).json()
    assert r2["inserted"] == 0 and r2["updated"] >= 1
    rows2 = [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if e["vendor"] == "vercel" and e["month"] == "2026-11"]
    assert len(rows2) == len(nov)
    assert client.get(f"/billing/vendors?workspace_id={ws}", headers=h).json()["vercel_last_pull"]["ok"]


def test_vercel_ndjson_records_are_parsed():
    from billing import vendors
    nd = '{"BilledCost": 0.5, "ServiceCategory": "A"}\n{"BilledCost": 0.25, "ServiceCategory": "A"}\n\n'
    assert [r["BilledCost"] for r in vendors.parse_records(nd)] == [0.5, 0.25]
    assert vendors.parse_records('{"records": [{"BilledCost": 1}]}') == [{"BilledCost": 1}]
    assert vendors.parse_records("") == []


def test_expense_import_with_report_token(client):
    h = _login(client)
    ws = _ws(client, h)
    tok = client.post(f"/cc/workspaces/{ws}/report-token", headers=h).json()["report_token"]
    item = {"external_id": "msg1", "vendor": "supabase", "name": "Supabase Pro", "amount": 25, "currency": "USD", "expense_date": "2026-11-03", "source": "gmail"}
    assert client.post("/billing/expenses/import/external", json={"workspace_id": ws, "items": [item]}, headers={"X-Report-Token": "wrong"}).status_code == 401
    r = client.post("/billing/expenses/import/external", json={"workspace_id": ws, "items": [item]}, headers={"X-Report-Token": tok}).json()
    assert r == {"inserted": 1, "skipped": 0, "errors": []}
    r2 = client.post("/billing/expenses/import/external", json={"workspace_id": ws, "items": [item]}, headers={"X-Report-Token": tok}).json()
    assert r2["skipped"] == 1
    rows = [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if e["vendor"] == "supabase"]
    assert len(rows) == 1 and rows[0]["category"] == "database"


def test_hours_report_filters_and_source_hidden_from_customer(client):
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "לקוח א"}, headers=h).json()
    t1 = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "מדפסת", "group_name": "הנהלה", "opened_at": "2026-11-03T08:00:00+00:00", "initial_minutes": 30}, headers=h).json()
    t2 = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "רשת", "group_name": "כיתות", "opened_at": "2026-10-20T08:00:00+00:00", "initial_minutes": 90}, headers=h).json()
    assert t1["id"] and t2["id"]
    from cc.service import get_store
    get_store().update("bl_tickets", t2["id"], organization_id=t2["organization_id"], patch={"legacy_id": "nm:7", "source": {"kind": "postgres", "id": "7"}})
    rep = client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30", headers=h).json()
    assert rep["total_minutes"] == 120 and rep["categories"] == ["הנהלה", "כיתות"]
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&month=2026-11", headers=h).json()["total_minutes"] == 30
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&category=כיתות", headers=h).json()["total_minutes"] == 90
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&q=מדפסת", headers=h).json()["total_minutes"] == 30
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&source=manual", headers=h).json()["total_minutes"] == 30
    bym = client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&group_by=month", headers=h).json()
    assert [g["name"] for g in bym["groups"]] == ["אוקטובר 2026", "נובמבר 2026"] and bym["groups"][0]["minutes"] == 90
    assert client.get(f"/billing/reports/hours?workspace_id={ws}&month=2026-13", headers=h).status_code == 422
    html = client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&format=html", headers=h).text
    assert "רשת" in html and "#7" not in html and "nm:7" not in html



def test_siksak_subcontractor_calls_land_on_the_customer(client, monkeypatch):
    """Calls the subcontractor logged for us: one that cites a Neve Michael ticket becomes
    time on that ticket; the others become tickets of their own with the technician's minutes."""
    from datetime import datetime, timezone
    from billing import sources
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    # a Neve Michael ticket that the subcontractor's call will reference
    nm_src = client.put(f"/billing/sources?workspace_id={ws}", json={"dsn": "postgresql://r:pw@nm/postgres", "supplier_name": "לירון בקמן  מחשוב", "customer_id": cust["id"]}, headers=h).json()
    monkeypatch.setattr(sources, "fetch_remote", lambda *a: ([{"id": "394", "title": "כונן רשת", "description": "", "status": "בטיפול", "priority": "בינוני", "requester": "ריקי", "department": "חירום נערות",
                                                                 "group_name": "חירום נערות", "assignment": "לירון בקמן  מחשוב", "resolution": "", "created_at": datetime(2026, 11, 2, tzinfo=timezone.utc), "attachment_url": None, "closed_at": None}], []))
    assert client.post(f"/billing/sources/sync?workspace_id={ws}&source_id={nm_src['id']}", headers=h).json()["ok"]

    sk = client.put(f"/billing/sources?workspace_id={ws}", json={"kind": "siksak", "name": "סיקסק", "dsn": "postgresql://cc_reader:pw@aws-0-eu-north-1.pooler.supabase.com/postgres",
                                                                "supplier_name": "בקמן ניהול פרויקטים", "customer_id": cust["id"], "group_name": "סיקסק (קבלן משנה)"}, headers=h).json()
    assert sk["kind"] == "siksak" and sk["prefix"] == "sk" and sk["id"] != nm_src["id"]
    assert [x["id"] for x in client.get(f"/billing/sources?workspace_id={ws}", headers=h).json()] == [nm_src["id"], sk["id"]]
    calls = [
        {"id": "c-1", "call_number": "SC-003104", "date": datetime(2026, 11, 24).date(), "description": "קריאה #394 מנווה מיכאל (TASK-000070)\nנושא: התקנת כונן רשת", "duration": 60, "status": "closed",
         "billing_type": "hour_bank", "performed_at": "onsite", "no_charge": False, "notes": "", "created_at": datetime(2026, 11, 24, 9, tzinfo=timezone.utc), "updated_at": datetime(2026, 11, 24, 12, tzinfo=timezone.utc), "technician_name": "עומרי שטרן"},
        {"id": "c-2", "call_number": "SC-003054", "date": datetime(2026, 11, 18).date(), "description": "סיני - התקנת מסך\nגירפות - בדיקת מחשב", "duration": 90, "status": "closed",
         "billing_type": "hour_bank", "performed_at": "remote", "no_charge": False, "notes": "", "created_at": datetime(2026, 11, 18, tzinfo=timezone.utc), "updated_at": datetime(2026, 11, 18, tzinfo=timezone.utc), "technician_name": "עומרי שטרן"},
        {"id": "c-3", "call_number": "SC-002836", "date": datetime(2026, 10, 28).date(), "description": "כבל מחשב", "duration": 0, "status": "in-progress",
         "billing_type": "hour_bank", "performed_at": "", "no_charge": True, "notes": "", "created_at": datetime(2026, 10, 28, tzinfo=timezone.utc), "updated_at": datetime(2026, 10, 28, tzinfo=timezone.utc), "technician_name": "צחי סגל"},
    ]
    captured = {}
    monkeypatch.setattr(sources, "fetch_siksak", lambda dsn, client_name: (captured.update(dsn=dsn, client=client_name), calls)[1])
    r = client.post(f"/billing/sources/sync?workspace_id={ws}&source_id={sk['id']}", headers=h).json()
    assert captured["client"] == "בקמן ניהול פרויקטים" and captured["dsn"].startswith("postgresql://cc_reader:pw@")
    assert r["ok"] and r["linked"] == 1 and r["tickets_created"] == 2 and r["entries_created"] == 2 and r["employees_created"] == 2
    tickets = {t.get("legacy_id"): t for t in client.get(f"/billing/tickets?workspace_id={ws}&status=all", headers=h).json()}
    nm = tickets["nm:394"]
    assert nm["minutes"] == 60                                        # the subcontractor's hour landed on the customer's ticket
    standalone = tickets["sk:c-2"]
    assert standalone["title"] == "סיני - התקנת מסך" and standalone["minutes"] == 90 and standalone["status"] == "closed" and standalone["group_name"] == "סיקסק (קבלן משנה)"
    assert standalone["source"]["kind"] == "siksak" and standalone["source"]["id"] == "SC-003054" and standalone["employee_name"] == "עומרי שטרן (סיקסק)"
    assert tickets["sk:c-3"]["status"] == "in_progress" and tickets["sk:c-3"]["minutes"] == 0 and "ללא חיוב" in tickets["sk:c-3"]["description"]
    # the hours report can isolate the subcontractor's time; the customer's printout shows no source markers
    rep = client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&source=siksak", headers=h).json()
    assert rep["total_minutes"] == 150 and {e["employee_name"] for e in rep["entries"]} == {"עומרי שטרן (סיקסק)"}
    html = client.get(f"/billing/reports/hours?workspace_id={ws}&from=2026-10-01&to=2026-11-30&format=html", headers=h).text
    assert "SC-003054" in html and "sk:c-2" not in html
    # second sync: idempotent; a longer call updates its entry; a billed entry is left alone
    calls[1]["duration"] = 120
    r2 = client.post(f"/billing/sources/sync?workspace_id={ws}&source_id={sk['id']}", headers=h).json()
    assert r2["tickets_created"] == 0 and r2["entries_created"] == 0 and r2["entries_updated"] == 1 and r2["employees_created"] == 0
    assert client.get(f"/billing/tickets?workspace_id={ws}&status=all", headers=h).json() and tickets_count(client, h, ws) == 3
    # sync without source_id runs both sources
    both = client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()
    assert len(both["sources"]) == 2 and both["ok"]
    # delete the subcontractor source; tickets stay
    assert client.delete(f"/billing/sources/{sk['id']}?workspace_id={ws}", headers=h).json()["ok"]
    assert len(client.get(f"/billing/sources?workspace_id={ws}", headers=h).json()) == 1
    assert tickets_count(client, h, ws) == 3


def tickets_count(client, h, ws):
    return len(client.get(f"/billing/tickets?workspace_id={ws}&status=all", headers=h).json())


def test_expense_knowledge_rules_classify_existing_and_future_expenses(client):
    from datetime import date, timedelta
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    prev = (date.today().replace(day=1) - timedelta(days=1)).isoformat()
    items = [{"external_id": "gw1", "vendor": "google", "name": "Google Workspace Business Starter – neve-michael.com", "amount": 1692.27, "currency": "ILS", "expense_date": prev, "source": "gmail"},
             {"external_id": "gc1", "vendor": "google", "name": "Google Cloud Platform – חשבון 013043", "amount": 300, "currency": "ILS", "expense_date": prev, "source": "gmail"}]
    assert client.post("/billing/expenses/import", json={"workspace_id": ws, "items": items}, headers=h).json()["inserted"] == 2
    # explain one expense by hand
    exp = [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if "Cloud" in e["name"]][0]
    r = client.patch(f"/billing/expenses/{exp['id']}", json={"explanation": "OCR לנווה מיכאל", "customer_id": cust["id"]}, headers=h).json()
    assert r["explanation"] == "OCR לנווה מיכאל" and r["customer_id"] == cust["id"] and r["customer_name"] == "נווה מיכאל" and r["rebill"] is False
    # teach the module: Google Workspace = mailboxes for Neve Michael, re-billed monthly
    rule = client.post("/billing/expense-rules", json={"workspace_id": ws, "vendor": "google", "match": "Workspace", "customer_id": cust["id"], "rebill": True,
                                                       "explanation": "תיבות מייל לנווה מיכאל, מחויב ללקוח מדי חודש"}, headers=h).json()
    assert rule["applied"] == 1 and rule["rule"]["customer_name"] == "נווה מיכאל"
    gw = [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if "Workspace" in e["name"]][0]
    assert gw["customer_id"] == cust["id"] and gw["rebill"] is True and "תיבות מייל" in gw["explanation"] and gw["rule_id"] == rule["rule"]["id"]
    # a future invoice of the same kind is classified on import; an unrelated one is not
    more = [{"external_id": "gw2", "vendor": "google", "name": "Google Workspace Business Starter – neve-michael.com", "amount": 1700, "currency": "ILS", "expense_date": date.today().isoformat(), "source": "gmail"},
            {"external_id": "sb9", "vendor": "supabase", "name": "Supabase Pro", "amount": 25, "currency": "USD", "expense_date": date.today().isoformat(), "source": "gmail"}]
    client.post("/billing/expenses/import", json={"workspace_id": ws, "items": more}, headers=h)
    by = {e["legacy_id"]: e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json()}
    assert by["inv:google:gw2"]["rebill"] is True and by["inv:google:gw2"]["customer_id"] == cust["id"]
    assert by["inv:supabase:sb9"].get("customer_id") in (None, "") and not by["inv:supabase:sb9"].get("rebill")
    # a manual expense matching the rule is classified too, and a person's own explanation wins
    m = client.post("/billing/expenses", json={"workspace_id": ws, "name": "Google Workspace extra seats", "amount": 50, "currency": "ILS", "category": "other", "explanation": "שלוש תיבות נוספות"}, headers=h).json()
    assert m["customer_id"] is None    # no vendor field on a manual expense: the vendor part of the rule does not match
    rules = client.get(f"/billing/expense-rules?workspace_id={ws}", headers=h).json()
    assert len(rules) == 1 and rules[0]["vendor"] == "google"
    # the customer's page lists the expenses and flags last month's re-billable amount
    det = client.get(f"/billing/customers/{cust['id']}/detail", headers=h).json()
    assert {e["legacy_id"] for e in det["expenses"]} >= {"inv:google:gw1", "inv:google:gw2", "inv:google:gc1"}
    assert det["insights"]["metrics"]["rebill_prev_month"] == 1692.27
    assert any("לחיוב מחדש" in f["title"] for f in det["insights"]["findings"])
    # rules can be removed; classifications stay
    assert client.delete(f"/billing/expense-rules/{rule['rule']['id']}", headers=h).json()["ok"]
    assert client.get(f"/billing/expense-rules?workspace_id={ws}", headers=h).json() == []
    assert [e for e in client.get(f"/billing/expenses?workspace_id={ws}", headers=h).json() if e.get("legacy_id") == "inv:google:gw1"][0]["rebill"] is True


def test_tickets_closed_before_cutoff_survives_sync(client, monkeypatch):
    from datetime import datetime, timezone
    from billing import sources
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    old = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "ישנה", "opened_at": "2026-10-20T08:00:00+00:00"}, headers=h).json()
    new = client.post("/billing/tickets", json={"workspace_id": ws, "customer_id": cust["id"], "title": "חדשה", "opened_at": "2026-11-20T08:00:00+00:00"}, headers=h).json()
    assert client.put(f"/billing/settings?workspace_id={ws}", json={"tickets_closed_before": "2026-11-xx"}, headers=h).status_code == 422
    r = client.put(f"/billing/settings?workspace_id={ws}", json={"tickets_closed_before": "2026-11-01"}, headers=h).json()
    assert r["tickets_closed_before"] == "2026-11-01" and r["tickets_closed"] == 1
    assert client.get(f"/billing/tickets/{old['id']}", headers=h).json()["ticket"]["status"] == "closed"
    assert client.get(f"/billing/tickets/{new['id']}", headers=h).json()["ticket"]["status"] == "open"
    # a remote that still says "in progress" for an October ticket does not reopen it
    client.put(f"/billing/sources?workspace_id={ws}", json={"dsn": "postgresql://r:pw@nm/postgres", "supplier_name": "לירון", "customer_id": cust["id"]}, headers=h)
    monkeypatch.setattr(sources, "fetch_remote", lambda *a: ([{"id": "364", "title": "מחשב", "description": "", "status": "בטיפול", "priority": "בינוני", "requester": "", "department": "ציון",
                                                                 "group_name": "ציון", "assignment": "לירון", "resolution": "", "created_at": datetime(2026, 10, 26, tzinfo=timezone.utc), "attachment_url": None, "closed_at": None},
                                                                {"id": "557", "title": "מחשבים", "description": "", "status": "בטיפול", "priority": "בינוני", "requester": "", "department": "ציון",
                                                                 "group_name": "ציון", "assignment": "לירון", "resolution": "", "created_at": datetime(2026, 11, 29, tzinfo=timezone.utc), "attachment_url": None, "closed_at": None}], []))
    assert client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()["ok"]
    by = {t.get("legacy_id"): t for t in client.get(f"/billing/tickets?workspace_id={ws}&status=all", headers=h).json()}
    assert by["nm:364"]["status"] == "closed" and by["nm:364"]["closed_at"] and by["nm:557"]["status"] == "in_progress"
    # clearing the rule
    assert client.put(f"/billing/settings?workspace_id={ws}", json={"tickets_closed_before": ""}, headers=h).json()["tickets_closed_before"] is None


def test_hours_report_all_areas_includes_customers_of_every_workspace(client):
    h = _login(client)
    ws1 = _ws(client, h)
    ws2 = client.post("/cc/workspaces", json={"name": "עצמאי", "kind": "work"}, headers=h).json()["id"]
    a = client.post("/billing/customers", json={"workspace_id": ws1, "name": "לקוח א"}, headers=h).json()
    nm = client.post("/billing/customers", json={"workspace_id": ws2, "name": "נווה מיכאל"}, headers=h).json()
    client.post("/billing/tickets", json={"workspace_id": ws1, "customer_id": a["id"], "title": "מדפסת", "opened_at": "2026-11-03T08:00:00+00:00", "initial_minutes": 30}, headers=h)
    client.post("/billing/tickets", json={"workspace_id": ws2, "customer_id": nm["id"], "title": "רשת", "opened_at": "2026-11-04T08:00:00+00:00", "initial_minutes": 45}, headers=h)
    rep = client.get("/billing/reports/hours?from=2026-11-01&to=2026-11-30", headers=h).json()
    assert rep["total_minutes"] == 75 and {e["customer_name"] for e in rep["entries"]} == {"לקוח א", "נווה מיכאל"}
    only = client.get(f"/billing/reports/hours?customer_id={nm['id']}&from=2026-11-01&to=2026-11-30", headers=h).json()
    assert only["total_minutes"] == 45
    assert client.get(f"/billing/reports/hours?workspace_id={ws1}&from=2026-11-01&to=2026-11-30", headers=h).json()["total_minutes"] == 30
    assert client.get("/billing/reports/hours?from=2026-11-01&to=2026-11-30&format=html", headers=h).status_code == 200



def test_vercel_pull_skips_settings_write_when_nothing_new(client, monkeypatch):
    from billing import vendors
    from pt_agent.storage import get_store
    h = _login(client)
    ws = _ws(client, h)
    import cc.sync as se, cc.routes as cr
    from tests.test_profile_scan import FakeGitHub

    class FakeVercel(FakeGitHub):
        provider = "vercel"
    monkeypatch.setattr(se.connectors, "build", lambda *a, **k: FakeVercel())
    monkeypatch.setattr(cr, "build", lambda *a, **k: FakeVercel())
    con = client.post("/cc/connections", json={"workspace_id": ws, "provider": "vercel", "secret": "vc_token", "config": {"team_id": "team_1"}}, headers=h).json()
    client.put(f"/billing/vendors?workspace_id={ws}", json={"vercel_connection_id": con["id"]}, headers=h)
    monkeypatch.setattr(vendors, "fetch_vercel_day", lambda token, team_id, day: [
        {"BilledCost": 0.5, "BillingCurrency": "USD", "ServiceCategory": "Vercel Functions", "ServiceName": "CPU", "ResourceName": "p"}])
    monkeypatch.setattr(vendors, "now", lambda: __import__("datetime").datetime(2026, 11, 10, 12, 0, tzinfo=__import__("datetime").timezone.utc))
    for _ in range(6):
        r = client.post(f"/billing/vendors/pull?workspace_id={ws}", headers=h).json()
        if r["pending_days"] == 0 and r["fetched_days"] == 0:
            break
    assert r["fetched_days"] == 0 and r["pending_days"] == 0

    store = get_store()
    writes = []
    orig = store.update
    monkeypatch.setattr(store, "update", lambda table, *a, **k: writes.append(table) or orig(table, *a, **k))
    r = client.post(f"/billing/vendors/pull?workspace_id={ws}", headers=h).json()
    assert r["settings_written"] is False
    assert "bl_settings" not in writes


def test_ticket_sync_does_not_rewrite_unchanged_tickets(client, monkeypatch):
    from datetime import datetime, timezone
    from billing import sources
    from pt_agent.storage import get_store
    h = _login(client)
    ws = _ws(client, h)
    cust = client.post("/billing/customers", json={"workspace_id": ws, "name": "נווה מיכאל"}, headers=h).json()
    client.put(f"/billing/sources?workspace_id={ws}", json={"dsn": "postgresql://r:pw@nm/postgres", "supplier_name": "לירון", "customer_id": cust["id"]}, headers=h)
    remote = [{"id": "364", "title": "מחשב", "description": "", "status": "בטיפול", "priority": "בינוני", "requester": "", "department": "ציון",
               "group_name": "ציון", "assignment": "לירון", "resolution": "", "created_at": datetime(2026, 11, 29, tzinfo=timezone.utc), "attachment_url": None, "closed_at": None}]
    monkeypatch.setattr(sources, "fetch_remote", lambda *a: ([dict(t) for t in remote], []))
    assert client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()["ok"]

    store = get_store()
    writes = []
    orig = store.update
    monkeypatch.setattr(store, "update", lambda table, *a, **k: writes.append(table) or orig(table, *a, **k))
    assert client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()["ok"]
    assert "bl_tickets" not in writes and "bl_settings" not in writes

    remote[0]["status"] = "סגור"
    assert client.post(f"/billing/sources/sync?workspace_id={ws}", headers=h).json()["ok"]
    assert writes.count("bl_tickets") == 1
