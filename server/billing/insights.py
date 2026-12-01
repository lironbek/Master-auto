"""Insights and recommendations for a billing customer: what to bill, what is
stuck, where the load comes from, what the relationship costs us. Pure
functions over store rows; returns metrics plus a short list of findings.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from typing import Any, Optional

from cc.service import now, parse_dt

from . import engine

Row = dict[str, Any]

TOPICS = [
    ("מדפסות והדפסה", r"מדפס|הדפס|סורק|סריק|פקס"),
    ("אינטרנט ורשת", r"אינטרנט|רשת|wifi|wi-fi|VLAN|מתג|נתב|ראוטר|AP\b|חיבור"),
    ("מחשבים וציוד קצה", r"מחשב|מסך|מקלדת|עכבר|נייד|לפטופ|מיני"),
    ("מצלמות ואבטחה", r"מצלמ|אבטח"),
    ("שמע ומולטימדיה", r"רמקול|שמע|מיקרופון|זום|מקרן"),
    ("משתמשים ומייל", r"מייל|דוא\"ל|משתמש|סיסמ|חשבון"),
    ("ציוד והזמנות", r"הזמנ|כבל|ציוד|אספק"),
]


def _topic(text: str) -> str:
    for name, pat in TOPICS:
        if re.search(pat, text, flags=re.I):
            return name
    return "אחר"


def _days(a: Any, b: Any) -> Optional[float]:
    da, db = parse_dt(a), parse_dt(b)
    if not da or not db:
        return None
    return round((db - da).total_seconds() / 86400, 1)


def customer_insights(store, org: str, customer: Row, *, tickets: list[Row], entries: list[Row], charges: list[Row],
                      subscriptions: list[Row], projects: list[Row], costs: list[Row], settings: Row, expenses: Optional[list[Row]] = None) -> dict[str, Any]:
    today = now().date()
    month = today.strftime("%Y-%m")
    rate = float(customer.get("hourly_rate") or settings.get("hourly_rate") or 0)
    findings: list[Row] = []
    expenses = expenses or []
    prev_month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    rebill_prev = [e for e in expenses if e.get("rebill") and str(e.get("expense_date") or "")[:7] == prev_month]
    rebill_prev_total = engine.money(sum(float(e.get("amount_ils") or 0) for e in rebill_prev))
    if rebill_prev:
        has_charge = any(str(c.get("period") or "") == prev_month for c in charges)
        names = ", ".join(sorted({(e.get("vendor_label") or e.get("name") or "")[:40] for e in rebill_prev}))
        findings.append({"level": "info" if has_charge else "warn", "title": f"הוצאות לחיוב מחדש ב-{prev_month}: {rebill_prev_total:,.0f} ₪",
                         "detail": f"{names}. " + ("יש חיוב לתקופה; ודא שהסכום כלול בו." if has_charge else "אין עדיין חיוב לתקופה: הסכום צריך להיכנס לחיוב החודשי."),
                         "action": "charges" if has_charge else "generate"})

    # --- time & billing -------------------------------------------------------
    unbilled = [e for e in entries if not e.get("billed_charge_id")]
    unbilled_min = sum(int(e.get("minutes") or 0) for e in unbilled)
    month_min = sum(int(e.get("minutes") or 0) for e in entries if str(e.get("entry_date", ""))[:7] == month)
    by_month: dict[str, int] = {}
    for e in entries:
        k = str(e.get("entry_date", ""))[:7]
        if k:
            by_month[k] = by_month.get(k, 0) + int(e.get("minutes") or 0)
    months_sorted = sorted(by_month)[-6:]
    avg_min = round(sum(by_month[m] for m in months_sorted) / len(months_sorted)) if months_sorted else 0
    if unbilled_min:
        findings.append({"level": "warn", "title": f"{engine_h(unbilled_min)} שעות טיפול שטרם חויבו",
                         "detail": (f"שווי משוער {engine.money(unbilled_min / 60 * rate):,.0f} ₪ לפי תעריף {rate:,.0f} ₪ לשעה. " if rate else "אין תעריף שעה מוגדר, אז אי אפשר לתמחר אותן. ")
                                   + "הפקת חיוב לחודש הנוכחי תכניס אותן לשורת 'שעות טיפול'." if customer.get("bill_hours") else
                                   "הלקוח לא מסומן 'חיוב לפי שעות', אז הן לא ייכנסו לחיוב אוטומטית.",
                         "action": {"label": "הפק חיוב", "kind": "generate"}})
    if customer.get("bill_hours") and not rate:
        findings.append({"level": "warn", "title": "חיוב לפי שעות בלי תעריף", "detail": "הגדר תעריף שעה ללקוח (או ברירת מחדל בהגדרות), אחרת שורת השעות תצא באפס.",
                         "action": {"label": "עריכת לקוח", "kind": "edit"}})
    no_time = [t for t in tickets if t.get("status") in ("resolved", "closed") and not any(e.get("ticket_id") == t["id"] for e in entries)]
    if no_time:
        findings.append({"level": "warn", "title": f"{len(no_time)} קריאות שנסגרו בלי רישום זמן",
                         "detail": "עבודה שנעשתה ולא תחויב. פתח כל קריאה והוסף את הדקות.", "action": {"label": "לקריאות", "kind": "tickets"}})

    # --- subscriptions & retainer --------------------------------------------
    live_subs = [s for s in subscriptions if not s.get("valid_until") or str(s["valid_until"])[:10] >= today.isoformat()]
    monthly_fixed = 0.0
    products = {p["id"]: p for p in store.list("bl_products", organization_id=org, workspace_id=customer["workspace_id"])}
    services = {s["id"]: s for s in store.list("bl_services", organization_id=org, workspace_id=customer["workspace_id"])}
    for s in live_subs:
        if s.get("kind", "product") == "product":
            p = products.get(s.get("product_id") or "")
            if p:
                monthly_fixed += int(s.get("user_count") or 0) * float(p.get("price") or 0) + int(s.get("light_user_count") or 0) * float(p.get("light_user_price") or 0)
        else:
            sv = services.get(s.get("service_id") or "")
            if sv and sv.get("recurring"):
                monthly_fixed += float(s.get("quantity") or 1) * float(sv.get("price") or 0)
    if not live_subs and avg_min:
        suggested = round(avg_min / 60 * (rate or 0)) if rate else None
        findings.append({"level": "info", "title": "אין מנוי קבוע, כל החיוב לפי שעות",
                         "detail": f"ממוצע {engine_h(avg_min)} שעות בחודש ב-{len(months_sorted)} החודשים האחרונים. "
                                   + (f"ריטיינר חודשי של כ-{suggested:,} ₪ (כולל {engine_h(avg_min)} שעות) ייתן הכנסה יציבה ויפשט את החיוב." if suggested else "הגדר תעריף כדי לקבל הצעת ריטיינר."),
                         "action": {"label": "הוסף מנוי", "kind": "subs"}})

    # --- tickets: load, aging, resolution ------------------------------------
    open_t = [t for t in tickets if t.get("status") in ("open", "in_progress")]
    oldest = None
    for t in open_t:
        d = _days(t.get("opened_at"), now())
        if d is not None and (oldest is None or d > oldest[0]):
            oldest = (d, t)
    if oldest and oldest[0] >= 14:
        findings.append({"level": "warn", "title": f"קריאה פתוחה כבר {int(oldest[0])} ימים",
                         "detail": f"{oldest[1].get('title', '')} ({oldest[1].get('contact_person') or 'ללא איש קשר'}). קריאות ישנות פוגעות באמון הלקוח; סגור או עדכן סטטוס.",
                         "action": {"label": "פתח קריאה", "kind": "ticket", "ticket_id": oldest[1]["id"]}})
    closed = [t for t in tickets if t.get("status") in ("resolved", "closed") and t.get("closed_at")]
    res_days = [d for d in (_days(t.get("opened_at"), t.get("closed_at")) for t in closed) if d is not None]
    avg_res = round(sum(res_days) / len(res_days), 1) if res_days else None
    opened_by_month: dict[str, int] = {}
    for t in tickets:
        k = str(t.get("opened_at", ""))[:7]
        if k:
            opened_by_month[k] = opened_by_month.get(k, 0) + 1
    last3 = sorted(opened_by_month)[-3:]
    trend = None
    if len(last3) >= 2 and opened_by_month[last3[-2]]:
        trend = round((opened_by_month[last3[-1]] - opened_by_month[last3[-2]]) / opened_by_month[last3[-2]] * 100)
        if trend >= 50 and opened_by_month[last3[-1]] >= 4:
            findings.append({"level": "info", "title": f"עלייה של {trend}% בקריאות החודש", "detail": "בדוק אם יש בעיה חוזרת (ראה נושאים) שאפשר לפתור בשורש במקום לטפל כל פעם מחדש."})
    topics = Counter(_topic(f"{t.get('title', '')} {t.get('description', '')}") for t in tickets)
    departments = Counter((t.get("group_name") or "ללא מחלקה") for t in tickets)
    contacts = Counter((t.get("contact_person") or "ללא") for t in tickets)
    if topics and tickets:
        top, n = topics.most_common(1)[0]
        if n >= 3 and n / len(tickets) >= 0.3 and top != "אחר":
            findings.append({"level": "info", "title": f"{n} מתוך {len(tickets)} קריאות הן על {top}",
                             "detail": "נושא חוזר הוא הזדמנות להצעת פרויקט (שדרוג תשתית, החלפת ציוד, הדרכה) במקום תיקונים חוזרים."})

    # --- money: revenue vs. our costs ----------------------------------------
    revenue_6m = 0.0
    paid_6m = 0.0
    cutoff = (today.replace(day=1) - timedelta(days=180)).strftime("%Y-%m")
    for c in charges:
        if c.get("status") in ("issued", "paid") and c.get("period", "") >= cutoff:
            revenue_6m += engine.money(c.get("total"))
            if c.get("status") == "paid":
                paid_6m += engine.money(c.get("total"))
    unpaid = [c for c in charges if c.get("status") == "issued"]
    unpaid_total = engine.money(sum(engine.money(c.get("total")) for c in unpaid))
    overdue = [c for c in unpaid if (_days(c.get("issued_at"), now()) or 0) > 30]
    if overdue:
        findings.append({"level": "warn", "title": f"{len(overdue)} חיובים ממתינים לתשלום מעל 30 יום",
                         "detail": f"סה\"כ {engine.money(sum(engine.money(c.get('total')) for c in overdue)):,.0f} ₪. שלח תזכורת או סמן כשולם אם התקבל.", "action": {"label": "לחיובים", "kind": "charges"}})
    cost_6m = engine.money(sum(float(c.get("amount") or 0) for c in costs if str(c.get("period_start") or c.get("created_at") or "")[:7] >= cutoff))
    if cost_6m and revenue_6m and cost_6m > revenue_6m * 0.5:
        findings.append({"level": "warn", "title": "העלויות שלנו על הפרויקטים של הלקוח גבוהות ביחס להכנסה",
                         "detail": f"ב-6 חודשים: עלויות {cost_6m:,.0f} ₪ מול הכנסה {revenue_6m:,.0f} ₪. שקול לגלם את עלויות הענן והבינה המלאכותית בחיוב (שורת 'שימוש')."})
    if not findings:
        findings.append({"level": "good", "title": "הכול מסודר", "detail": "אין שעות לא מחויבות, אין חיובים באיחור ואין קריאות תקועות."})

    return {
        "metrics": {
            "unbilled_minutes": unbilled_min, "unbilled_value": engine.money(unbilled_min / 60 * rate) if rate else None, "hourly_rate": rate or None,
            "minutes_month": month_min, "avg_minutes_month": avg_min, "minutes_by_month": [{"month": m, "minutes": by_month[m]} for m in months_sorted],
            "open_tickets": len(open_t), "oldest_open_days": int(oldest[0]) if oldest else 0, "avg_resolution_days": avg_res,
            "tickets_by_month": [{"month": m, "tickets": opened_by_month[m]} for m in sorted(opened_by_month)[-6:]], "trend_pct": trend,
            "topics": [{"name": k, "tickets": v} for k, v in topics.most_common(6)],
            "departments": [{"name": k, "tickets": v} for k, v in departments.most_common(6)],
            "contacts": [{"name": k, "tickets": v} for k, v in contacts.most_common(5)],
            "monthly_fixed": engine.money(monthly_fixed), "revenue_6m": engine.money(revenue_6m), "paid_6m": engine.money(paid_6m),
            "unpaid_total": unpaid_total, "cost_6m": cost_6m, "projects": len(projects), "rebill_prev_month": rebill_prev_total,
            "expenses_6m": engine.money(sum(float(e.get("amount_ils") or 0) for e in expenses if str(e.get("expense_date") or "")[:7] >= cutoff)),
        },
        "findings": findings,
    }


def engine_h(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"
