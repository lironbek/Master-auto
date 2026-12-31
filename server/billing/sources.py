"""External ticket sources: pull a customer's own service-desk tickets that are
assigned to us into the billing module, so hours and charges are tracked next
to the work the customer actually opened.

Kinds:

* ``supabase_pg`` — the customer's own service desk (tables ``service_tickets``
  / ``service_ticket_comments`` / ``service_ticket_history`` as in the Neve
  Michael system). Tickets assigned to us become tickets here; minutes stay ours.
* ``siksak`` — a subcontractor's service-call system (the SIKSAK app:
  ``service_calls`` / ``clients`` / ``technicians``). Calls logged for the
  client that represents us are work done at *our* customer: a call that
  references one of the customer's tickets ("קריאה #N מנווה מיכאל") lands as a
  time entry on that ticket; any other call becomes a ticket of its own, with
  the technician's minutes.

A workspace can have several sources. Each is stored in the workspace billing
settings (``ticket_sources``) with its read-only DSN encrypted and never
returned by the API.
"""

from __future__ import annotations

import copy

import re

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


SIKSAK_SQL = """
select s.id::text, s.call_number, s.date, coalesce(s.description,'') as description, coalesce(s.duration,0)::int as duration,
       s.status::text as status, s.billing_type::text as billing_type, coalesce(s.performed_at,'') as performed_at,
       coalesce(s.no_charge,false) as no_charge, coalesce(s.notes,'') as notes, s.created_at, s.updated_at,
       coalesce(nullif(trim(coalesce(t.first_name,'') || ' ' || coalesce(t.last_name,'')), ''), s.technician, '') as technician_name
  from service_calls s
  join clients c on c.id = s.client_id
  left join technicians t on t.id::text = s.technician
 where c.company_name = %s
"""
SIKSAK_STATUS = {"closed": "closed", "in-progress": "in_progress", "in_progress": "in_progress", "open": "open"}
SIKSAK_BILLING = {"hour_bank": "בנק שעות", "hourly": "לפי שעה", "retainer": "ריטיינר", "project": "פרויקט"}
NM_REF = re.compile(r"קריאה\s*#\s*(\d+)\s*מנווה מיכאל")
KINDS = ("supabase_pg", "siksak")
KIND_PREFIX = {"supabase_pg": "nm", "siksak": "sk"}
KIND_LABEL = {"supabase_pg": "מערכת השירות של הלקוח", "siksak": "מערכת סיקסק (קבלן משנה)"}


def fetch_siksak(dsn: str, client_name: str) -> list[Row]:
    """Service calls the subcontractor logged for the client that represents us."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, connect_timeout=10, row_factory=dict_row) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(SIKSAK_SQL, (client_name,))
            return [dict(r) for r in cur.fetchall()]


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


def _source_differs(old: Any, new: Row) -> bool:
    """Did the ticket's source info change, ignoring the synced_at stamp?"""
    if not isinstance(old, dict):
        return True
    strip = lambda d: {k: v for k, v in d.items() if k != "synced_at"}
    return strip(old) != strip(new)


def _stable_sources(lst: list[Row]) -> list[Row]:
    out = []
    for s in lst:
        d = dict(s)
        # Per-run counters (tickets_created, ...) differ between a first import
        # and a later no-op run; only the outcome (ok / error) is kept.
        ls = d.pop("last_sync", None)
        if isinstance(ls, dict):
            d["last_sync_outcome"] = {k: ls.get(k) for k in ("ok", "error")}
        out.append(d)
    return out


SOURCE_COLUMNS = ("id", "workspace_id", "ticket_sources", "ticket_source", "tickets_closed_before")


def _settings_row(store, org: str, ws: str) -> Optional[Row]:
    rows = store.list("bl_settings", organization_id=org, workspace_id=ws, columns=SOURCE_COLUMNS)
    return rows[0] if rows else None


def _sources_of(row: Row) -> list[Row]:
    lst = row.get("ticket_sources")
    if lst is None:
        old = row.get("ticket_source")
        lst = [{"id": "src_nm", "prefix": "nm", "name": KIND_LABEL["supabase_pg"], **old}] if old else []
    return [dict(x) for x in lst]


def get_sources(store, org: str, ws: str) -> list[Row]:
    """All sources of the workspace. A settings row from before multi-source
    support holds one ``ticket_source``; it is read as the first entry."""
    return _sources_of(_settings_row(store, org, ws) or {})


def get_source(store, org: str, ws: str, source_id: Optional[str] = None) -> Optional[Row]:
    lst = get_sources(store, org, ws)
    if source_id:
        return next((x for x in lst if x.get("id") == source_id), None)
    return lst[0] if lst else None


def _write_sources(store, org: str, ws: str, lst: list[Row]) -> None:
    row = _settings_row(store, org, ws)
    patch = {"ticket_sources": lst, "ticket_source": None}
    if row:
        store.update("bl_settings", row["id"], organization_id=org, patch=patch)
    else:
        store.insert("bl_settings", {"id": f"set_{ws}", "organization_id": org, "workspace_id": ws, "created_at": iso(), **patch})


def public_source(src: Optional[Row]) -> Optional[Row]:
    if not src:
        return None
    out = {k: v for k, v in src.items() if k != "dsn_enc"}
    out.setdefault("kind_label", KIND_LABEL.get(src.get("kind", ""), src.get("kind", "")))
    return out


def save_source(store, org: str, ws: str, *, kind: str, dsn: Optional[str], supplier_name: str, customer_id: str,
                employee_id: Optional[str], product_id: Optional[str], enabled: bool, source_id: Optional[str] = None,
                name: str = "", group_name: str = "") -> Row:
    lst = get_sources(store, org, ws)
    current = next((x for x in lst if x.get("id") == source_id), None) if source_id else None
    if source_id and current is None:
        raise KeyError(source_id)
    if current is None:
        base = KIND_PREFIX.get(kind, kind[:2])
        used = {x.get("prefix") for x in lst}
        prefix = base if base not in used else next(f"{base}{i}" for i in range(2, 100) if f"{base}{i}" not in used)
        current = {"id": new_id("src"), "prefix": prefix, "created_at": iso()}
        lst.append(current)
    current.update({"kind": kind, "name": (name or "").strip() or KIND_LABEL.get(kind, kind), "supplier_name": supplier_name.strip(), "customer_id": customer_id,
                    "employee_id": employee_id or None, "product_id": product_id or None, "group_name": (group_name or "").strip(), "enabled": enabled, "updated_at": iso()})
    if dsn:
        current["dsn_enc"] = encrypt(dsn.strip())
        current["dsn_masked"] = mask(dsn.strip().split("@")[-1] if "@" in dsn else dsn.strip())
    _write_sources(store, org, ws, lst)
    return public_source(current) or {}


def delete_source(store, org: str, ws: str, source_id: str) -> bool:
    lst = get_sources(store, org, ws)
    keep = [x for x in lst if x.get("id") != source_id]
    if len(keep) == len(lst):
        return False
    _write_sources(store, org, ws, keep)
    return True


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
    cutoff = closed_before(store, org, ws)
    prefix = src.get("prefix") or "nm"
    for r in tickets:
        legacy = f"{prefix}:{r['id']}"
        status = STATUS.get(str(r.get("status") or "").strip(), "open")
        desc = (r.get("description") or "").strip()
        if r.get("resolution"):
            desc = f"{desc}\n\nסיכום טיפול (מהמערכת של הלקוח): {r['resolution'].strip()}".strip()
        opened = _dt(r.get("created_at")) or now()
        if cutoff and opened.date() < cutoff and status not in ("closed", "resolved"):
            status = "closed"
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
            # Only a real change is written: the source stamp (synced_at) alone
            # used to rewrite every known ticket on every run.
            if changed or _source_differs(cur.get("source"), fields["source"]):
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
        legacy = f"{prefix}c:{c['id']}"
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


def closed_before(store, org: str, ws: str) -> Optional[date]:
    """Workspace rule: tickets opened before this date count as closed, whatever
    the remote system still says (the owner archived that period)."""
    row = _settings_row(store, org, ws) or {}
    v = row.get("tickets_closed_before")
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _first_line(text: str, limit: int = 200) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:limit]
    return ""


def apply_siksak(store, org: str, ws: str, src: Row, calls: list[Row]) -> dict[str, int]:
    """Subcontractor calls → time on the customer's tickets. A call that cites a
    customer ticket is attached to it; the rest become tickets of their own.
    Each call is one time entry (legacy ``<prefix>:<call id>``) carrying the
    technician's minutes; entries already billed are left untouched."""
    customer_id, product_id = src["customer_id"], src.get("product_id")
    prefix = src.get("prefix") or "sk"
    group = src.get("group_name") or "סיקסק (קבלן משנה)"
    all_tickets = store.list("bl_tickets", organization_id=org, workspace_id=ws)
    by_legacy = {t.get("legacy_id"): t for t in all_tickets if t.get("legacy_id")}
    nm_by_ref = {str(t["legacy_id"]).split(":", 1)[1]: t for t in all_tickets if str(t.get("legacy_id") or "").startswith("nm")
                 and ":" in str(t.get("legacy_id")) and t.get("customer_id") == customer_id}
    next_number = max([int(t.get("number") or 0) for t in all_tickets] + [0]) + 1
    entries = {e.get("legacy_id"): e for e in store.list("bl_time_entries", organization_id=org, workspace_id=ws) if e.get("legacy_id")}
    employees = {e["name"]: e for e in store.list("bl_employees", organization_id=org, workspace_id=ws)}
    rep = {"tickets_created": 0, "tickets_updated": 0, "entries_created": 0, "entries_updated": 0, "linked": 0, "employees_created": 0}
    cutoff = closed_before(store, org, ws)

    def employee_for(tech: str) -> Optional[str]:
        tech = (tech or "").strip()
        if not tech:
            return src.get("employee_id")
        name = f"{tech} (סיקסק)"
        if name not in employees:
            employees[name] = store.insert("bl_employees", {"id": new_id("emp"), "organization_id": org, "workspace_id": ws, "name": name, "email": "", "phone": "",
                                                            "active": True, "hourly_rate": None, "created_at": iso(), "source": "siksak"})
            rep["employees_created"] += 1
        return employees[name]["id"]

    for c in calls:
        legacy = f"{prefix}:{c['id']}"
        desc = (c.get("description") or "").strip()
        status = SIKSAK_STATUS.get(str(c.get("status") or "").strip(), "open")
        opened = _dt(c.get("date")) or _dt(c.get("created_at")) or now()
        if cutoff and opened.date() < cutoff and status not in ("closed", "resolved"):
            status = "closed"
        tech = (c.get("technician_name") or "").strip()
        meta = f"{c.get('call_number') or ''} · {tech}" + (f" · {SIKSAK_BILLING.get(c.get('billing_type'), c.get('billing_type'))}" if c.get("billing_type") else "") \
            + (" · ביצוע מרחוק" if c.get("performed_at") == "remote" else " · ביצוע באתר" if c.get("performed_at") == "onsite" else "") + (" · ללא חיוב" if c.get("no_charge") else "")
        m = NM_REF.search(desc)
        target = nm_by_ref.get(m.group(1)) if m else None
        if target is not None:
            rep["linked"] += 1
            ticket_id = target["id"]
        else:
            closed = _dt(c.get("updated_at")) if status in ("closed", "resolved") else None
            if status in ("closed", "resolved") and not closed:
                closed = opened
            fields = {"title": _first_line(desc) or (c.get("call_number") or f"קריאה {c['id']}"), "description": (desc + f"\n\n{meta}").strip()[:5000],
                      "status": status, "priority": "medium", "contact_person": tech[:120], "group_name": group[:120], "image_url": "",
                      "opened_at": iso(opened), "closed_at": iso(closed) if closed else None,
                      "source": {"kind": "siksak", "id": c.get("call_number") or str(c["id"]), "technician": tech, "billing_type": c.get("billing_type") or "", "synced_at": iso()}}
            cur = by_legacy.get(legacy)
            if cur:
                changed = {k: v for k, v in fields.items() if cur.get(k) != v and k != "source"}
                if changed or _source_differs(cur.get("source"), fields["source"]):
                    store.update("bl_tickets", cur["id"], organization_id=org, patch={**changed, "source": fields["source"]})
                rep["tickets_updated"] += bool(changed)
                ticket_id = cur["id"]
            else:
                row = store.insert("bl_tickets", {"id": new_id("tkt"), "organization_id": org, "workspace_id": ws, "number": next_number, "customer_id": customer_id,
                                                  "product_id": product_id, "employee_id": employee_for(tech), "contact_phone": "", "created_at": iso(), "legacy_id": legacy, **fields})
                next_number += 1
                by_legacy[legacy] = row
                rep["tickets_created"] += 1
                ticket_id = row["id"]
        minutes = int(c.get("duration") or 0)
        entry_desc = f"{meta}: {_first_line(desc, 160)}" if target is not None else meta
        cur_e = entries.get(legacy)
        if cur_e is None:
            if minutes > 0 or target is not None:
                entries[legacy] = store.insert("bl_time_entries", {"id": new_id("tme"), "organization_id": org, "workspace_id": ws, "ticket_id": ticket_id, "employee_id": employee_for(tech),
                                                                   "description": entry_desc[:2000], "minutes": minutes, "entry_date": opened.date().isoformat(), "billed_charge_id": None,
                                                                   "legacy_id": legacy, "created_at": iso(), "source": "siksak"})
                rep["entries_created"] += 1
        elif not cur_e.get("billed_charge_id") and (int(cur_e.get("minutes") or 0) != minutes or cur_e.get("description") != entry_desc[:2000]):
            store.update("bl_time_entries", cur_e["id"], organization_id=org, patch={"minutes": minutes, "description": entry_desc[:2000]})
            rep["entries_updated"] += 1
    return rep


def sync(store, org: str, ws: str, *, actor: str = "scheduler", source_id: Optional[str] = None) -> dict[str, Any]:
    """Sync one source (or, without ``source_id``, every enabled one; the
    result of the last is returned with ``sources`` holding all of them)."""
    lst = get_sources(store, org, ws)
    before = copy.deepcopy(lst)
    todo = [x for x in lst if (x.get("id") == source_id if source_id else (x.get("enabled") and x.get("dsn_enc")))]
    if not todo:
        return {"ok": False, "error": "no enabled ticket source"}
    results = []
    for src in todo:
        if not src.get("enabled") and source_id is None:
            continue
        if not src.get("dsn_enc"):
            result = {"ok": False, "error": "no dsn", "at": iso(), "by": actor}
        else:
            try:
                if src.get("kind") == "siksak":
                    calls = fetch_siksak(decrypt(src["dsn_enc"]), src["supplier_name"])
                    rep = apply_siksak(store, org, ws, src, calls)
                    result = {"ok": True, "fetched_tickets": len(calls), **rep, "at": iso(), "by": actor}
                else:
                    tickets, comments = fetch_remote(decrypt(src["dsn_enc"]), src["supplier_name"])
                    rep = apply(store, org, ws, src, tickets, comments)
                    result = {"ok": True, "fetched_tickets": len(tickets), "fetched_comments": len(comments), **rep, "at": iso(), "by": actor}
            except Exception as exc:
                result = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}", "at": iso(), "by": actor}
        src["last_sync"] = result
        results.append({"source_id": src.get("id"), "name": src.get("name"), **result})
    # last_sync.at moves on every run; the settings row (which also holds the
    # ~100KB Vercel day cache) is rewritten only when something else changed.
    if _stable_sources(lst) != _stable_sources(before):
        _write_sources(store, org, ws, lst)
    last = results[-1]
    return {**last, "sources": results, "ok": all(r.get("ok") for r in results)}


def sync_all(store) -> list[dict[str, Any]]:
    """Every workspace with an enabled source (called by the cron)."""
    out = []
    for org in store.list_organization_ids():
        for s_row in store.list("bl_settings", organization_id=org, columns=SOURCE_COLUMNS):
            ws = s_row["workspace_id"]
            if any(x.get("enabled") and x.get("dsn_enc") for x in _sources_of(s_row)):
                out.append({"workspace_id": ws, **sync(store, org, ws)})
    return out
