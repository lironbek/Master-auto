"""External ticket sources: pull a customer's own service-desk tickets that are
assigned to us into the billing module, so hours and charges are tracked next
to the work the customer actually opened.

First source kind: ``supabase_pg`` — the customer's Supabase/Postgres service
desk (tables ``service_tickets`` / ``service_ticket_comments`` /
``service_ticket_history`` as in the Neve Michael system). Read-only; the DSN
of a read-only role is stored encrypted in the workspace billing settings and
never returned by the API.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from cc.secrets import decrypt, encrypt, mask
from cc.service import iso, new_id, now, parse_dt

Row = dict[str, Any]

STATUS = {"סגור": "closed", "נסגר": "closed", "closed": "closed", "בטיפול": "in_progress", "in_progress": "in_progress",
          "פתוח": "open", "חדש": "open", "open": "open", "נפתר": "resolved", "resolved": "resolved"}
PRIORITY = {"קריטי": "critical", "critical": "critical", "גבוה": "high", "high": "high", "בינוני": "medium", "medium": "medium",
            "נמוך": "low", "low": "low"}
SYSTEM_USERS = ("מערכת", "system")

TICKETS_SQL = """
select t.id::text, t.title, coalesce(t.description,'') as description, t.status, t.priority, t.requester, t.department,
       t.group_name, t.assignment, coalesce(t.resolution_summary,'') as resolution, t.created_at, t.attachment_url,
       (select max(h.created_at) from service_ticket_history h
         where h.ticket_id = t.id::text and h.change_type = 'status_change' and h.new_value in ('סגור','נסגר','closed')) as closed_at
  from service_tickets t
 where t.supplier_name = %s
"""
COMMENTS_SQL = """
select c.id::text, c.ticket_id::text, c.user_name, c.content, c.created_at
  from service_ticket_comments c join service_tickets t on t.id::text = c.ticket_id::text
 where t.supplier_name = %s
"""


def fetch_remote(dsn: str, supplier_name: str) -> tuple[list[Row], list[Row]]:
    """Rows from the customer's database. Separate so tests can replace it."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, connect_timeout=10, row_factory=dict_row) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(TICKETS_SQL, (supplier_name,))
            tickets = [dict(r) for r in cur.fetchall()]
            cur.execute(COMMENTS_SQL, (supplier_name,))
            comments = [dict(r) for r in cur.fetchall()]
    return tickets, comments


def _settings_row(store, org: str, ws: str) -> Optional[Row]:
    rows = store.list("bl_settings", organization_id=org, workspace_id=ws)
    return rows[0] if rows else None


def get_source(store, org: str, ws: str) -> Optional[Row]:
    row = _settings_row(store, org, ws)
    return (row or {}).get("ticket_source") or None


def public_source(src: Optional[Row]) -> Optional[Row]:
    if not src:
        return None
    return {k: v for k, v in src.items() if k != "dsn_enc"}


def save_source(store, org: str, ws: str, *, kind: str, dsn: Optional[str], supplier_name: str, customer_id: str,
                employee_id: Optional[str], product_id: Optional[str], enabled: bool) -> Row:
    current = get_source(store, org, ws) or {}
    src = {**current, "kind": kind, "supplier_name": supplier_name.strip(), "customer_id": customer_id, "employee_id": employee_id or None,
           "product_id": product_id or None, "enabled": enabled, "updated_at": iso()}
    if dsn:
        src["dsn_enc"] = encrypt(dsn.strip())
        src["dsn_masked"] = mask(dsn.strip().split("@")[-1] if "@" in dsn else dsn.strip())
    row = _settings_row(store, org, ws)
    if row:
        store.update("bl_settings", row["id"], organization_id=org, patch={"ticket_source": src})
    else:
        store.insert("bl_settings", {"id": f"set_{ws}", "organization_id": org, "workspace_id": ws, "created_at": iso(), "ticket_source": src})
    return public_source(src) or {}


def _dt(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=now().tzinfo)
    return parse_dt(v)


def _d(v: Any) -> str:
    dt = _dt(v)
    return (dt.date() if dt else now().date()).isoformat()


def apply(store, org: str, ws: str, src: Row, tickets: list[Row], comments: list[Row]) -> dict[str, int]:
    """Upsert tickets (by legacy id ``nm:<id>``) and comments as external
    updates. Minutes are never touched: time is ours to log."""
    customer_id, employee_id, product_id = src["customer_id"], src.get("employee_id"), src.get("product_id")
    existing = {t.get("legacy_id"): t for t in store.list("bl_tickets", organization_id=org, workspace_id=ws) if t.get("legacy_id")}
    next_number = max([int(t.get("number") or 0) for t in existing.values()] + [int(t.get("number") or 0) for t in store.list("bl_tickets", organization_id=org, workspace_id=ws)] + [0]) + 1
    rep = {"tickets_created": 0, "tickets_updated": 0, "comments_created": 0, "comments_skipped": 0}
    ids: dict[str, str] = {}
    for r in tickets:
        legacy = f"nm:{r['id']}"
        status = STATUS.get(str(r.get("status") or "").strip(), "open")
        desc = (r.get("description") or "").strip()
        if r.get("resolution"):
            desc = f"{desc}\n\nסיכום טיפול (מהמערכת של הלקוח): {r['resolution'].strip()}".strip()
        opened = _dt(r.get("created_at")) or now()
        closed = _dt(r.get("closed_at")) if status in ("closed", "resolved") else None
        if status in ("closed", "resolved") and not closed:
            closed = opened
        fields = {"title": (r.get("title") or "").strip()[:200] or f"קריאה {r['id']}", "description": desc[:5000], "status": status,
                  "priority": PRIORITY.get(str(r.get("priority") or "").strip(), "medium"), "contact_person": (r.get("requester") or "")[:120],
                  "group_name": (r.get("department") or r.get("group_name") or "")[:120], "image_url": (r.get("attachment_url") or "")[:600],
                  "opened_at": iso(opened), "closed_at": iso(closed) if closed else None,
                  "source": {"kind": src["kind"], "id": str(r["id"]), "assignment": r.get("assignment") or "", "synced_at": iso()}}
        cur = existing.get(legacy)
        if cur:
            changed = {k: v for k, v in fields.items() if cur.get(k) != v and k != "source"}
            store.update("bl_tickets", cur["id"], organization_id=org, patch={**changed, "source": fields["source"]})
            ids[str(r["id"])] = cur["id"]
            rep["tickets_updated"] += bool(changed)
        else:
            row = store.insert("bl_tickets", {"id": new_id("tkt"), "organization_id": org, "workspace_id": ws, "number": next_number, "customer_id": customer_id,
                                              "product_id": product_id, "employee_id": employee_id, "contact_phone": "", "created_at": iso(), "legacy_id": legacy, **fields})
            next_number += 1
            ids[str(r["id"])] = row["id"]
            rep["tickets_created"] += 1
    have = {u.get("legacy_id") for u in store.list("bl_external_updates", organization_id=org, workspace_id=ws) if u.get("legacy_id")}
    for c in comments:
        tid = ids.get(str(c.get("ticket_id")))
        legacy = f"nmc:{c['id']}"
        user = (c.get("user_name") or "").strip()
        if not tid or legacy in have:
            continue
        if user in SYSTEM_USERS or str(c.get("content") or "").startswith("🔔"):
            rep["comments_skipped"] += 1
            continue
        store.insert("bl_external_updates", {"id": new_id("xup"), "organization_id": org, "workspace_id": ws, "ticket_id": tid, "contact_name": user[:120] or "לקוח",
                                             "contact_phone": "", "content": str(c.get("content") or "")[:4000], "minutes": None, "update_date": _d(c.get("created_at")),
                                             "created_at": iso(), "legacy_id": legacy, "source": "customer_system"})
        rep["comments_created"] += 1
    return rep


def sync(store, org: str, ws: str, *, actor: str = "scheduler") -> dict[str, Any]:
    src = get_source(store, org, ws)
    if not src or not src.get("enabled") or not src.get("dsn_enc"):
        return {"ok": False, "error": "no enabled ticket source"}
    row = _settings_row(store, org, ws)
    try:
        tickets, comments = fetch_remote(decrypt(src["dsn_enc"]), src["supplier_name"])
        rep = apply(store, org, ws, src, tickets, comments)
        result = {"ok": True, "fetched_tickets": len(tickets), "fetched_comments": len(comments), **rep, "at": iso(), "by": actor}
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}", "at": iso(), "by": actor}
    if row:
        store.update("bl_settings", row["id"], organization_id=org, patch={"ticket_source": {**src, "last_sync": result}})
    return result


def sync_all(store) -> list[dict[str, Any]]:
    """Every workspace with an enabled source (called by the cron)."""
    out = []
    for org in store.list_organization_ids():
        for s in store.list("bl_settings", organization_id=org):
            src = s.get("ticket_source") or {}
            if src.get("enabled") and src.get("dsn_enc"):
                out.append({"workspace_id": s["workspace_id"], **sync(store, org, s["workspace_id"])})
    return out
