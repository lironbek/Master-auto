"""'What needs attention': one list across the control center and billing,
most urgent first. Read-only.

Sources:
- open alerts (production failures, sync delays, scans ...) already raised by the sync
- connections whose last sync failed
- charges issued more than OVERDUE_DAYS ago and still unpaid
- hours logged on tickets that no charge has picked up yet
- tickets open longer than STALE_TICKET_DAYS
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .service import now, parse_dt

Row = dict[str, Any]

OVERDUE_DAYS = 30
STALE_TICKET_DAYS = 14
LEVEL = {"bad": 0, "warn": 1, "info": 2}


def collect(store, org: str, ws_ids: list[str]) -> dict[str, Any]:
    items: list[Row] = []
    t_now = now()
    projects: dict[str, str] = {}
    for ws in ws_ids:
        for pr in store.list("cc_projects", organization_id=org, workspace_id=ws):
            projects[pr["id"]] = pr["name"]

    for ws in ws_ids:
        # Alerts the sync already raised (failures in production, sync delays, scans).
        for a in store.list("alerts", organization_id=org, workspace_id=ws):
            if a.get("status") != "open":
                continue
            level = "bad" if a.get("kind") in ("failure",) else "warn"
            items.append({"kind": f"alert:{a.get('kind')}", "level": level, "title": a.get("message", ""), "at": a.get("occurred_at") or a.get("created_at"),
                          "link": "/alerts", "workspace_id": ws})
        # Connections whose last sync failed.
        for c in store.list("connections", organization_id=org, workspace_id=ws):
            if c.get("status") == "error" or c.get("last_error"):
                items.append({"kind": "connection", "level": "warn", "title": f"החיבור ל-{c.get('provider')} ({c.get('account_label') or ''}) נכשל בסנכרון האחרון",
                              "detail": str(c.get("last_error") or "")[:200], "at": c.get("last_attempt_at"), "link": "/connections", "workspace_id": ws})

        customers = {c["id"]: c["name"] for c in store.list("bl_customers", organization_id=org, workspace_id=ws)}
        # Charges issued long ago and still unpaid.
        for ch in store.list("bl_charges", organization_id=org, workspace_id=ws):
            issued = parse_dt(ch.get("issued_at")) if ch.get("issued_at") else None
            if ch.get("status") == "issued" and issued and issued < t_now - timedelta(days=OVERDUE_DAYS):
                days = (t_now - issued).days
                items.append({"kind": "overdue", "level": "bad", "title": f"{customers.get(ch['customer_id'], 'לקוח')}: חיוב {ch.get('period')} לא שולם {days} ימים",
                              "amount": float(ch.get("total") or 0), "at": ch.get("issued_at"), "link": f"/billing/charges/{ch['id']}", "workspace_id": ws})
        # Hours no charge has picked up yet, per customer.
        tickets = {t["id"]: t for t in store.list("bl_tickets", organization_id=org, workspace_id=ws)}
        unbilled: dict[str, int] = {}
        for te in store.list("bl_time_entries", organization_id=org, workspace_id=ws):
            if te.get("billed_charge_id"):
                continue
            t = tickets.get(te.get("ticket_id"))
            if t:
                unbilled[t["customer_id"]] = unbilled.get(t["customer_id"], 0) + int(te.get("minutes") or 0)
        for cid, minutes in unbilled.items():
            if minutes >= 30:
                items.append({"kind": "unbilled", "level": "info", "title": f"{customers.get(cid, 'לקוח')}: {round(minutes / 60, 1)} שעות שעוד לא חויבו",
                              "minutes": minutes, "customer_id": cid, "link": f"/billing/customers/{cid}", "workspace_id": ws})
        # Tickets open for a long time.
        old = [t for t in tickets.values() if t.get("status") in ("open", "in_progress")
               and (parse_dt(t.get("opened_at")) or t_now) < t_now - timedelta(days=STALE_TICKET_DAYS)]
        by_customer: dict[str, int] = {}
        for t in old:
            by_customer[t["customer_id"]] = by_customer.get(t["customer_id"], 0) + 1
        for cid, n in by_customer.items():
            items.append({"kind": "stale_tickets", "level": "warn", "title": f"{customers.get(cid, 'לקוח')}: {n} קריאות פתוחות מעל {STALE_TICKET_DAYS} יום",
                          "count": n, "link": "/billing/tickets", "workspace_id": ws})

    items.sort(key=lambda i: (LEVEL.get(i["level"], 3), str(i.get("at") or "")), reverse=False)
    # Newest first inside each level.
    out: list[Row] = []
    for lvl in ("bad", "warn", "info"):
        out += sorted([i for i in items if i["level"] == lvl], key=lambda i: str(i.get("at") or ""), reverse=True)
    counts = {lvl: sum(1 for i in out if i["level"] == lvl) for lvl in ("bad", "warn", "info")}
    return {"items": out, "counts": counts}
