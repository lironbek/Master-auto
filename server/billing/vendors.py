"""Vendor charges pulled straight from the accounts into billing expenses.

Vercel: ``GET /v1/billing/charges`` (FOCUS records) for a team, pulled one
day at a time and cached per day in the workspace billing settings, so a
scheduled run only fetches days it has not seen. Expenses are kept as one row
per month per service category (upserted as the month fills up), with the
services and projects behind the amount in the description.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any, Optional

import httpx

from cc.secrets import decrypt
from cc.service import iso, new_id, now

from . import engine

Row = dict[str, Any]
API = "https://api.vercel.com"
MAX_DAYS_PER_RUN = 12          # keeps a scheduled run well inside the function time limit


def fetch_vercel_day(token: str, team_id: str, day: date) -> list[Row]:
    """All charge records of one UTC day. Separate so tests can replace it."""
    start = f"{day.isoformat()}T00:00:00.000Z"
    end = f"{(day + timedelta(days=1)).isoformat()}T00:00:00.000Z"
    with httpx.Client(timeout=45.0, headers={"Authorization": f"Bearer {token}"}) as c:
        r = c.get(f"{API}/v1/billing/charges", params={"from": start, "to": end, "teamId": team_id})
        if r.status_code >= 400:
            raise RuntimeError(f"Vercel billing {r.status_code}: {r.text[:160]}")
        text = r.text
    return parse_records(text)


def parse_records(text: str) -> list[Row]:
    """The endpoint streams NDJSON (one FOCUS record per line); a plain JSON
    document or an envelope with a list inside is accepted too."""
    import json

    def unwrap(data) -> list[Row]:
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
        if isinstance(data, dict):
            for key in ("records", "data", "charges", "items"):
                if isinstance(data.get(key), list):
                    return unwrap(data[key])
            return [data]
        return []

    text = (text or "").strip()
    if not text:
        return []
    try:
        return unwrap(json.loads(text))
    except ValueError:
        out: list[Row] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.extend(unwrap(json.loads(line)))
            except ValueError:
                continue
        return out


def summarise_day(records: list[Row]) -> Row:
    """{category: {"amount", "currency", "services": {name: amount}, "projects": {name: amount}}}"""
    out: dict[str, Row] = {}
    for rec in records:
        amount = float(rec.get("BilledCost") or 0)
        if not amount:
            continue
        cat = rec.get("ServiceCategory") or "Other"
        b = out.setdefault(cat, {"amount": 0.0, "currency": rec.get("BillingCurrency") or "USD", "services": {}, "projects": {}})
        b["amount"] += amount
        svc = rec.get("ServiceName") or "?"
        b["services"][svc] = b["services"].get(svc, 0.0) + amount
        proj = rec.get("ResourceName") or rec.get("x_ProjectName") or (rec.get("x_CostAttribution") or {}).get("project") if isinstance(rec.get("x_CostAttribution"), dict) else rec.get("ResourceName") or rec.get("x_ProjectName")
        if proj:
            b["projects"][proj] = b["projects"].get(proj, 0.0) + amount
    return out


# What the Vercel pull reads from the settings row. The row also holds the
# ticket sources and other settings, which this path does not need.
PULL_COLUMNS = ("id", "workspace_id", "vercel_days", "vercel_last_pull")
FX_COLUMNS = ("id", "workspace_id", "fx_defaults")


def _settings_row(store, org: str, ws: str) -> Optional[Row]:
    rows = store.list("bl_settings", organization_id=org, workspace_id=ws, columns=PULL_COLUMNS)
    return rows[0] if rows else None


def _without_at(pull: Any) -> Any:
    return {k: v for k, v in pull.items() if k != "at"} if isinstance(pull, dict) else pull


def pull_vercel(store, org: str, ws: str, *, token: str, team_id: str, actor: str = "scheduler", today: Optional[date] = None,
                max_days: int = MAX_DAYS_PER_RUN, backfill_days: int = 60) -> dict[str, Any]:
    """Fetch the days not cached yet (newest first, bounded per run), then
    rebuild the monthly expense rows for every month touched."""
    today = today or now().date()
    row = _settings_row(store, org, ws)
    cache: dict[str, Row] = dict((row or {}).get("vercel_days") or {})
    wanted = [today - timedelta(days=i) for i in range(1, backfill_days + 1)]     # yesterday backwards: today is still accruing
    missing = [d for d in wanted if d.isoformat() not in cache]
    fetched, errors = 0, []
    for d in missing[:max_days]:
        try:
            cache[d.isoformat()] = summarise_day(fetch_vercel_day(token, team_id, d))
            fetched += 1
        except Exception as exc:
            errors.append(f"{d.isoformat()}: {type(exc).__name__}: {str(exc)[:120]}")
            break
    months = sorted({k[:7] for k in cache})
    settings = engine.settings_for(store, org, ws, columns=FX_COLUMNS)
    existing = {e.get("legacy_id"): e for e in store.list("bl_expenses", organization_id=org, workspace_id=ws) if (e.get("legacy_id") or "").startswith("vercel:")}
    rules = store.list("bl_expense_rules", organization_id=org, workspace_id=ws)
    inserted = updated = 0
    for month in months:
        by_cat: dict[str, Row] = {}
        for day, cats in cache.items():
            if not day.startswith(month):
                continue
            for cat, b in cats.items():
                m = by_cat.setdefault(cat, {"amount": 0.0, "currency": b.get("currency", "USD"), "services": {}, "projects": {}})
                m["amount"] += float(b.get("amount") or 0)
                for k, v in (b.get("services") or {}).items():
                    m["services"][k] = m["services"].get(k, 0.0) + v
                for k, v in (b.get("projects") or {}).items():
                    m["projects"][k] = m["projects"].get(k, 0.0) + v
        y, mo = int(month[:4]), int(month[5:7])
        month_end = date(y, mo, calendar.monthrange(y, mo)[1])
        expense_date = min(month_end, today - timedelta(days=1))
        days_in_cache = sum(1 for k in cache if k.startswith(month))
        for cat, m in by_cat.items():
            amount = engine.money(m["amount"])
            if amount < 0.01:
                continue
            key = f"vercel:{team_id}:{month}:{cat}"
            top_s = ", ".join(f"{k} ${v:,.2f}" for k, v in sorted(m["services"].items(), key=lambda x: -x[1])[:4])
            top_p = ", ".join(f"{k} ${v:,.2f}" for k, v in sorted(m["projects"].items(), key=lambda x: -x[1])[:5])
            desc = f"{cat} · {days_in_cache} ימים · {top_s}" + (f" · פרויקטים: {top_p}" if top_p else "")
            rate, src = engine.fx_rate(store, org, m["currency"], expense_date, settings)
            fields = {"name": f"Vercel · {cat} · {engine_label(month)}", "amount": amount, "currency": m["currency"], "rate_used": rate, "rate_source": src,
                      "amount_ils": engine.money(amount * rate), "category": "infra", "expense_date": expense_date.isoformat(), "description": desc[:2000],
                      "recurring": True, "vendor": "vercel", "vendor_label": "Vercel", "project_hint": ", ".join(list(m["projects"])[:5]), "source": "vercel_api",
                      "services": {k: round(v, 4) for k, v in m["services"].items()}, "projects": {k: round(v, 4) for k, v in m["projects"].items()}, "month": month}
            cur = existing.get(key)
            if cur:
                if engine.money(cur.get("amount")) != amount or cur.get("description") != fields["description"]:
                    store.update("bl_expenses", cur["id"], organization_id=org, patch=fields)
                    updated += 1
            else:
                from billing.routes import apply_expense_rules
                new_row = {"id": new_id("exp"), "organization_id": org, "workspace_id": ws, "legacy_id": key, "created_at": iso(), **fields}
                apply_expense_rules(store, org, ws, new_row, rules)
                store.insert("bl_expenses", new_row)
                inserted += 1
    result = {"ok": not errors or fetched > 0, "fetched_days": fetched, "pending_days": max(0, len(missing) - fetched), "months": months,
              "inserted": inserted, "updated": updated, "errors": errors, "at": iso(), "by": actor}
    patch = {"vercel_days": cache, "vercel_last_pull": result}
    if row:
        # Nothing new (no day fetched, same outcome as last time): the ~100KB
        # settings row is left alone instead of being rewritten every run.
        if (row.get("vercel_days") or {}) == cache and _without_at(row.get("vercel_last_pull")) == _without_at(result):
            return {**result, "settings_written": False}
        store.update("bl_settings", row["id"], organization_id=org, patch=patch)
    else:
        store.insert("bl_settings", {"id": f"set_{ws}", "organization_id": org, "workspace_id": ws, "created_at": iso(), **patch})
    return result


def engine_label(month: str) -> str:
    months = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]
    try:
        return f"{months[int(month[5:7]) - 1]} {month[:4]}"
    except (ValueError, IndexError):
        return month


def pull_all(store) -> list[dict[str, Any]]:
    """Every workspace whose billing settings point at a Vercel connection (cron)."""
    out = []
    for org in store.list_organization_ids():
        for s in store.list("bl_settings", organization_id=org, columns=("id", "workspace_id", "vendor_pull")):
            cfg = s.get("vendor_pull") or {}
            if not cfg.get("vercel_connection_id"):
                continue
            con = store.get("connections", cfg["vercel_connection_id"], organization_id=org)
            if not con or con.get("provider") != "vercel" or not con.get("secret_enc"):
                out.append({"workspace_id": s["workspace_id"], "ok": False, "error": "vercel connection missing"})
                continue
            try:
                token = decrypt(con["secret_enc"])
                team = (con.get("config") or {}).get("team_id", "")
                out.append({"workspace_id": s["workspace_id"], **pull_vercel(store, org, s["workspace_id"], token=token, team_id=team)})
            except Exception as exc:
                out.append({"workspace_id": s["workspace_id"], "ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
    return out
