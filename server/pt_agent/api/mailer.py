"""Transactional email for password reset.

Configured by environment on the server (all optional; nothing is sent when
no provider is configured, and the request still succeeds generically):

- ``RESEND_API_KEY``                       send through the Resend HTTP API
  (same key the alert notifier in ``cc/notify.py`` uses).
- ``SMTP_HOST`` [+ ``SMTP_PORT`` (587), ``SMTP_USER``, ``SMTP_PASSWORD``,
  ``SMTP_STARTTLS`` (1), ``SMTP_SSL`` (0)]  send through SMTP (stdlib).
- ``PASSWORD_RESET_EMAIL_FROM`` [or ``CC_ALERT_EMAIL_FROM``]  sender address.

Never raises; failures are returned so the caller can audit them. The reset
link (which contains the token) is never written to logs.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Optional

import httpx


DEFAULT_FROM = "control-center@resend.dev"


def sender() -> str:
    return (os.environ.get("PASSWORD_RESET_EMAIL_FROM", "").strip()
            or os.environ.get("CC_ALERT_EMAIL_FROM", "").strip()
            or DEFAULT_FROM)


def provider() -> Optional[str]:
    if os.environ.get("RESEND_API_KEY", "").strip():
        return "resend"
    if os.environ.get("SMTP_HOST", "").strip():
        return "smtp"
    return None


def _send_resend(to: str, subject: str, text: str, html: str) -> tuple[bool, str]:
    r = httpx.post(
        "https://api.resend.com/emails", timeout=8.0,
        headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY'].strip()}"},
        json={"from": sender(), "to": [to], "subject": subject, "text": text, "html": html},
    )
    return r.status_code < 400, f"resend {r.status_code}"


def _send_smtp(to: str, subject: str, text: str, html: str) -> tuple[bool, str]:
    host = os.environ["SMTP_HOST"].strip()
    use_ssl = os.environ.get("SMTP_SSL", "0") == "1"
    port = int(os.environ.get("SMTP_PORT", "").strip() or (465 if use_ssl else 587))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender()
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if use_ssl:
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(host, port, timeout=10)
    try:
        if not use_ssl and os.environ.get("SMTP_STARTTLS", "1") != "0":
            server.starttls(context=ssl.create_default_context())
        if user:
            server.login(user, password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass
    return True, "smtp ok"


def send_email(to: str, subject: str, text: str, html: str) -> tuple[bool, str]:
    """Send one email. Returns (ok, short status). Never raises."""
    p = provider()
    if not p:
        return False, "no mail provider configured"
    try:
        if p == "resend":
            return _send_resend(to, subject, text, html)
        return _send_smtp(to, subject, text, html)
    except Exception as exc:
        return False, f"{p} {type(exc).__name__}"


def reset_email(link: str, minutes: int) -> tuple[str, str, str]:
    subject = "איפוס סיסמה – מרכז הבקרה"
    text = (
        "שלום,\n\n"
        "התקבלה בקשה לאיפוס הסיסמה שלך במרכז הבקרה.\n"
        f"כדי לבחור סיסמה חדשה יש לפתוח את הקישור הבא (בתוקף ל-{minutes} דקות, לשימוש חד-פעמי):\n\n"
        f"{link}\n\n"
        "אם לא ביקשת לאפס את הסיסמה, אפשר להתעלם מההודעה. הסיסמה הנוכחית לא תשתנה.\n"
    )
    html = (
        '<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;color:#1e293b;line-height:1.6">'
        "<p>שלום,</p>"
        "<p>התקבלה בקשה לאיפוס הסיסמה שלך במרכז הבקרה.</p>"
        f'<p><a href="{link}" style="display:inline-block;background:#4f46e5;color:#fff;padding:10px 18px;'
        'border-radius:8px;text-decoration:none">בחירת סיסמה חדשה</a></p>'
        f'<p style="font-size:13px;color:#64748b">הקישור בתוקף ל-{minutes} דקות ולשימוש חד-פעמי.<br>'
        f'אם הכפתור לא עובד, אפשר להעתיק את הכתובת: <span dir="ltr">{link}</span></p>'
        '<p style="font-size:13px;color:#64748b">אם לא ביקשת לאפס את הסיסמה, אפשר להתעלם מההודעה. הסיסמה הנוכחית לא תשתנה.</p>'
        "</div>"
    )
    return subject, text, html
