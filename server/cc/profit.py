"""Profitability per project: income from the linked billing customer's charges
against the project's costs, month by month, all in ILS.

- Income: charges (not cancelled) of the billing customer linked to the project
  (``bl_customer_id`` on the project). When one customer is linked to several
  projects, the income is split evenly between them and the row says so.
- Costs: the project's cost entries (cloud / AI, usually USD, converted with the
  billing FX rate of the month) plus expenses that name the project
  (``project_hint`` equal to the project's id or name) or belong to the linked
  customer (``customer_id`` set by an expense rule), split the same way.

Read-only: nothing here writes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

from billing import engine as bl

Row = dict[str, Any]


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9א-ת]", "", str(s or "").lower())


def _months(n: int, today: date) -> list[str]:
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return list(reversed(out))


def compute(store, org: str, projects: list[Row], ws_ids: list[str], *, months: int = 6, today: Optional[date] = None) -> dict[str, Any]:
    today = today or bl.now().date()
    keys = _months(months, today)
    first = keys[0]
    settings = {ws: bl.settings_for(store, org, ws) for ws in ws_ids}
    any_settings = next(iter(settings.values()), {})

    customers: dict[str, Row] = {}
    charges: list[Row] = []
    expenses: list[Row] = []
    for ws in ws_ids:
        for c in store.list("bl_customers", organization_id=org, workspace_id=ws):
            customers[c["id"]] = c
        charges += [c for c in store.list("bl_charges", organization_id=org, workspace_id=ws)
                    if c.get("status") != "cancelled" and str(c.get("period") or "") >= first]
        expenses += [e for e in store.list("bl_expenses", organization_id=org, workspace_id=ws)
                     if str(e.get("expense_date") or "")[:7] >= first]
    costs: list[Row] = []
    for ws in {p["workspace_id"] for p in projects}:
        costs += store.list("cost_entries", organization_id=org, workspace_id=ws)

    # Several projects may share a customer: count how many, to split evenly.
    share: dict[str, int] = {}
    for p in projects:
        cid = p.get("bl_customer_id")
        if cid and cid in customers:
            share[cid] = share.get(cid, 0) + 1

    fx_cache: dict[tuple[str, str], float] = {}

    def to_ils(amount: Any, currency: str, month: str) -> float:
        cur = (currency or "USD").upper()
        k = (cur, month)
        if k not in fx_cache:
            fx_cache[k] = bl.fx_rate(store, org, cur, bl.period_bounds(month)[1], any_settings)[0]
        return float(amount or 0) * fx_cache[k]

    rows = []
    for p in projects:
        cid = p.get("bl_customer_id") if p.get("bl_customer_id") in customers else None
        n = share.get(cid, 1) if cid else 1
        names = {_norm(p["id"]), _norm(p.get("name"))} - {""}
        income = {k: 0.0 for k in keys}
        cost_cloud = {k: 0.0 for k in keys}
        cost_exp = {k: 0.0 for k in keys}
        if cid:
            for c in charges:
                if c["customer_id"] == cid and c.get("period") in income:
                    income[c["period"]] += bl.money(c.get("total")) / n
        for c in costs:
            m = str(c.get("period_start") or c.get("created_at") or "")[:7]
            if c.get("project_id") == p["id"] and m in cost_cloud:
                cost_cloud[m] += to_ils(c.get("amount"), c.get("currency") or "USD", m)
        for e in expenses:
            m = str(e.get("expense_date") or "")[:7]
            if m not in cost_exp:
                continue
            if _norm(e.get("project_hint")) in names:
                cost_exp[m] += bl.money(e.get("amount_ils"))
            elif cid and e.get("customer_id") == cid:
                cost_exp[m] += bl.money(e.get("amount_ils")) / n
        cur = keys[-1]
        inc = [round(income[k], 2) for k in keys]
        cst = [round(cost_cloud[k] + cost_exp[k], 2) for k in keys]
        prof = [round(i - c, 2) for i, c in zip(inc, cst)]
        tot_i, tot_c = sum(inc), sum(cst)
        rows.append({
            "project_id": p["id"], "project_name": p["name"], "workspace_id": p["workspace_id"], "category": p.get("category") or "",
            "customer_id": cid, "customer_name": customers[cid]["name"] if cid else "", "shared_with": n - 1 if cid else 0,
            "months": keys, "income": inc, "costs": cst, "profit": prof,
            "month": {"income": inc[-1], "costs": cst[-1], "profit": prof[-1], "cloud": round(cost_cloud[cur], 2), "expenses": round(cost_exp[cur], 2)},
            "period": {"income": round(tot_i, 2), "costs": round(tot_c, 2), "profit": round(tot_i - tot_c, 2),
                       "margin": round(100 * (tot_i - tot_c) / tot_i) if tot_i else None},
        })
    rows.sort(key=lambda r: -r["period"]["profit"])
    return {"months": keys, "projects": rows,
            "unlinked": [r["project_id"] for r in rows if not r["customer_id"]],
            "totals": {"income": round(sum(r["period"]["income"] for r in rows), 2), "costs": round(sum(r["period"]["costs"] for r in rows), 2),
                       "profit": round(sum(r["period"]["profit"] for r in rows), 2)}}
