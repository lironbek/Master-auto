"""HTTP API for the external Agent Chat Bridge (mounted at ``/agent-chat``).

Flow (mirrors the Shlomit Fridman webhook bridge):
1. Authenticated user opens/sends in a conversation for an ``agent_slug``.
2. The server saves the user message and POSTs it to the agent's Grok Bot
   webhook with ``Authorization: Bearer <webhook_secret>``.
3. The Grok Bot agent replies via ``POST /agent-chat/reply`` (Bearer callback
   secret, or the agent's webhook secret when no dedicated callback secret is
   set).
4. The frontend polls ``GET .../messages`` every few seconds.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cc.service import audit, iso, new_id
from pt_agent.api.auth import Principal, current_principal
from pt_agent.models import Role
from pt_agent.storage import get_store

from . import agents as registry

router = APIRouter(prefix="/agent-chat", tags=["agent-chat"])
Row = dict[str, Any]

RECENT_MESSAGE_LIMIT = 20
WEBHOOK_TIMEOUT_S = 12.0


def _store():
    return get_store()


def _assert_agent_access(p: Principal, slug: str) -> registry.ChatAgent:
    agent = registry.get_agent(slug)
    if agent is None:
        raise HTTPException(status_code=404, detail="unknown agent")
    if p.role is Role.AGENT_ONLY:
        if (p.allowed_agent_slug or "").lower() != agent.slug:
            raise HTTPException(status_code=403, detail="agent access denied")
    elif p.role not in (Role.ORG_ADMIN, Role.SURVEY_MANAGER, Role.DEVELOPER, Role.EXECUTIVE,
                        Role.PT_TESTER, Role.AUDITOR, Role.CLIENT):
        raise HTTPException(status_code=403, detail="agent access denied")
    # Org members (non-agent_only) may use any known agent; agent_only is locked above.
    return agent


def _own_conversation(p: Principal, conversation_id: str, *, agent_slug: Optional[str] = None) -> Row:
    conv = _store().get("agent_chat_conversations", conversation_id, organization_id=p.organization_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    if conv.get("user_id") != p.user_id and p.role is not Role.ORG_ADMIN:
        raise HTTPException(status_code=403, detail="conversation access denied")
    if agent_slug and conv.get("agent_slug") != agent_slug:
        raise HTTPException(status_code=404, detail="conversation not found")
    if p.role is Role.AGENT_ONLY and conv.get("agent_slug") != (p.allowed_agent_slug or ""):
        raise HTTPException(status_code=403, detail="agent access denied")
    return conv


def _serialize_message(row: Row) -> dict:
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": row["content"],
        "delivery_status": row.get("delivery_status") or "pending",
        "delivery_error": row.get("delivery_error") or None,
        "reply_to_message_id": row.get("reply_to_message_id") or None,
        "created_at": row.get("created_at"),
    }


def _serialize_conversation(row: Row, *, message_count: Optional[int] = None) -> dict:
    out = {
        "id": row["id"],
        "agent_slug": row["agent_slug"],
        "user_id": row["user_id"],
        "title": row.get("title") or "",
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }
    if message_count is not None:
        out["message_count"] = message_count
    return out


# --- catalogue / status -------------------------------------------------------

@router.get("/agents")
def list_chat_agents(p: Principal = Depends(current_principal)):
    """Known agents and whether their webhook env vars are configured."""
    items = []
    for a in registry.list_agents():
        if p.role is Role.AGENT_ONLY and a.slug != (p.allowed_agent_slug or ""):
            continue
        items.append(registry.agent_status(a.slug))
    return {"agents": items}


@router.get("/{agent_slug}/status")
def agent_connection_status(agent_slug: str, p: Principal = Depends(current_principal)):
    agent = _assert_agent_access(p, agent_slug)
    return registry.agent_status(agent.slug)


# --- conversations ------------------------------------------------------------

class CreateConversation(BaseModel):
    title: str = Field(default="", max_length=200)


@router.get("/{agent_slug}/conversations")
def list_conversations(agent_slug: str, p: Principal = Depends(current_principal)):
    agent = _assert_agent_access(p, agent_slug)
    rows = _store().list(
        "agent_chat_conversations",
        organization_id=p.organization_id,
        agent_slug=agent.slug,
        user_id=p.user_id,
    )
    # newest first (ORDER_COLUMN is updated_at ascending — reverse here)
    rows = sorted(rows, key=lambda r: str(r.get("updated_at") or ""), reverse=True)
    out = []
    for conv in rows[:50]:
        msgs = _store().list(
            "agent_chat_messages",
            organization_id=p.organization_id,
            conversation_id=conv["id"],
        )
        out.append(_serialize_conversation(conv, message_count=len(msgs)))
    return {
        "agent": registry.agent_status(agent.slug),
        "conversations": out,
    }


@router.post("/{agent_slug}/conversations")
def create_conversation(agent_slug: str, body: CreateConversation, p: Principal = Depends(current_principal)):
    agent = _assert_agent_access(p, agent_slug)
    title = (body.title or "").strip() or f"שיחה עם {agent.display_name}"
    now = iso()
    row = _store().insert("agent_chat_conversations", {
        "id": new_id("ach"),
        "organization_id": p.organization_id,
        "agent_slug": agent.slug,
        "user_id": p.user_id,
        "title": title[:200],
        "created_at": now,
        "updated_at": now,
    })
    audit(p, "agent_chat.conversation.create", detail=f"{agent.slug}:{row['id']}")
    return {"conversation": _serialize_conversation(row, message_count=0), "agent": registry.agent_status(agent.slug)}


@router.get("/{agent_slug}/conversations/active")
def get_or_create_active(agent_slug: str, p: Principal = Depends(current_principal)):
    """Return the user's most recent conversation for this agent, creating one if needed."""
    agent = _assert_agent_access(p, agent_slug)
    rows = _store().list(
        "agent_chat_conversations",
        organization_id=p.organization_id,
        agent_slug=agent.slug,
        user_id=p.user_id,
    )
    rows = sorted(rows, key=lambda r: str(r.get("updated_at") or ""), reverse=True)
    if rows:
        conv = rows[0]
        msgs = _store().list(
            "agent_chat_messages",
            organization_id=p.organization_id,
            conversation_id=conv["id"],
        )
        return {
            "conversation": _serialize_conversation(conv, message_count=len(msgs)),
            "agent": registry.agent_status(agent.slug),
            "created": False,
        }
    now = iso()
    conv = _store().insert("agent_chat_conversations", {
        "id": new_id("ach"),
        "organization_id": p.organization_id,
        "agent_slug": agent.slug,
        "user_id": p.user_id,
        "title": f"שיחה עם {agent.display_name}",
        "created_at": now,
        "updated_at": now,
    })
    return {
        "conversation": _serialize_conversation(conv, message_count=0),
        "agent": registry.agent_status(agent.slug),
        "created": True,
    }


# --- messages -----------------------------------------------------------------

@router.get("/{agent_slug}/messages")
def list_messages(
    agent_slug: str,
    conversation_id: str = Query(...),
    after: Optional[str] = Query(default=None),
    p: Principal = Depends(current_principal),
):
    agent = _assert_agent_access(p, agent_slug)
    _own_conversation(p, conversation_id, agent_slug=agent.slug)
    rows = _store().list(
        "agent_chat_messages",
        organization_id=p.organization_id,
        conversation_id=conversation_id,
    )
    rows = sorted(rows, key=lambda r: str(r.get("created_at") or ""))
    if after:
        rows = [r for r in rows if str(r.get("created_at") or "") > after]
    return {
        "messages": [_serialize_message(r) for r in rows],
        "count": len(rows),
        "agent": registry.agent_status(agent.slug),
    }


class SendMessage(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    conversation_id: Optional[str] = None


@router.post("/{agent_slug}/send")
def send_message(agent_slug: str, body: SendMessage, request: Request, p: Principal = Depends(current_principal)):
    agent = _assert_agent_access(p, agent_slug)
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")

    status = registry.agent_status(agent.slug)
    if not status["configured"]:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "agent_webhook_not_configured",
                "message": f"Webhook env vars for agent '{agent.slug}' are not set yet "
                           f"({agent.slug.upper()}_AGENT_WEBHOOK_URL / "
                           f"{agent.slug.upper()}_AGENT_WEBHOOK_SECRET).",
                "agent": status,
            },
        )

    if body.conversation_id:
        conv = _own_conversation(p, body.conversation_id, agent_slug=agent.slug)
    else:
        active = get_or_create_active(agent_slug, p)
        conv = _store().get(
            "agent_chat_conversations",
            active["conversation"]["id"],
            organization_id=p.organization_id,
        )

    now = iso()
    msg = _store().insert("agent_chat_messages", {
        "id": new_id("acm"),
        "organization_id": p.organization_id,
        "conversation_id": conv["id"],
        "role": "user",
        "content": text[:8000],
        "delivery_status": "pending",
        "created_at": now,
    })
    _store().update(
        "agent_chat_conversations",
        conv["id"],
        organization_id=p.organization_id,
        patch={"updated_at": now},
    )

    recent_rows = _store().list(
        "agent_chat_messages",
        organization_id=p.organization_id,
        conversation_id=conv["id"],
    )
    recent_rows = sorted(recent_rows, key=lambda r: str(r.get("created_at") or ""))[-RECENT_MESSAGE_LIMIT:]
    recent_messages = [
        {"id": r["id"], "role": r["role"], "content": r["content"], "created_at": r.get("created_at")}
        for r in recent_rows
    ]

    reply_callback_url = f"{registry.public_api_base(str(request.base_url))}/agent-chat/reply"
    payload = {
        "conversation_id": conv["id"],
        "message_id": msg["id"],
        "agent_slug": agent.slug,
        "user_id": p.user_id,
        "user_name": p.display_name or p.email,
        "text": text[:8000],
        "recent_messages": recent_messages,
        "reply_callback_url": reply_callback_url,
        "sent_at": msg.get("created_at") or now,
    }

    url = registry.webhook_url(agent.slug)
    secret = registry.webhook_secret(agent.slug)
    delivery_status = "pending"
    delivery_error = ""
    try:
        r = httpx.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
            timeout=WEBHOOK_TIMEOUT_S,
        )
        if 200 <= r.status_code < 300:
            delivery_status = "delivered"
        else:
            delivery_status = "failed"
            delivery_error = f"webhook_status_{r.status_code}"
    except httpx.HTTPError as exc:
        delivery_status = "failed"
        delivery_error = f"webhook_unreachable:{type(exc).__name__}"

    updated = _store().update(
        "agent_chat_messages",
        msg["id"],
        organization_id=p.organization_id,
        patch={"delivery_status": delivery_status, "delivery_error": delivery_error or None},
    ) or {**msg, "delivery_status": delivery_status, "delivery_error": delivery_error or None}

    audit(
        p,
        "agent_chat.send",
        detail=f"{agent.slug}:{msg['id']}:{delivery_status}",
        decision=delivery_status,
    )
    return {
        "success": delivery_status == "delivered",
        "message": _serialize_message(updated),
        "agent": status,
        "error": delivery_error or None,
    }


# --- agent reply callback -----------------------------------------------------

class ReplyIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=16000)
    reply_to_message_id: Optional[str] = Field(default=None, max_length=80)
    agent_slug: Optional[str] = Field(default=None, max_length=64)


@router.post("/reply")
def agent_reply(
    body: ReplyIn,
    authorization: Optional[str] = Header(default=None),
):
    """Authenticated callback for the external Grok Bot agent.

    Accepts ``Authorization: Bearer <AGENT_CHAT_CALLBACK_SECRET>``, or the
    agent's own ``{SLUG}_AGENT_WEBHOOK_SECRET`` when no dedicated callback
    secret is configured.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="authentication required")
    token = authorization.split(" ", 1)[1].strip()
    matched = registry.verify_callback_bearer(token)
    if matched is None:
        raise HTTPException(status_code=401, detail="invalid callback secret")

    store = _store()
    # Callbacks are unauthenticated as a user session — locate the conversation
    # across organisations (same pattern as cron/reporter lookups).
    conv = None
    for org_id in store.list_organization_ids():
        conv = store.get("agent_chat_conversations", body.conversation_id, organization_id=org_id)
        if conv:
            break
    if conv is None:
        raise HTTPException(status_code=404, detail="conversation not found")

    slug = (body.agent_slug or conv.get("agent_slug") or "").lower()
    if matched != "*" and matched != slug:
        raise HTTPException(status_code=403, detail="callback secret does not match agent")
    if slug != conv.get("agent_slug"):
        raise HTTPException(status_code=400, detail="agent_slug mismatch")
    if registry.get_agent(slug) is None:
        raise HTTPException(status_code=404, detail="unknown agent")

    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")

    if body.reply_to_message_id:
        parent = store.get(
            "agent_chat_messages",
            body.reply_to_message_id,
            organization_id=conv["organization_id"],
        )
        if parent is None or parent.get("conversation_id") != conv["id"]:
            raise HTTPException(status_code=400, detail="reply_to_message_id not in conversation")

    now = iso()
    row = store.insert("agent_chat_messages", {
        "id": new_id("acm"),
        "organization_id": conv["organization_id"],
        "conversation_id": conv["id"],
        "role": "assistant",
        "content": text[:16000],
        "delivery_status": "delivered",
        "created_at": now,
        "reply_to_message_id": body.reply_to_message_id,
    })
    store.update(
        "agent_chat_conversations",
        conv["id"],
        organization_id=conv["organization_id"],
        patch={"updated_at": now},
    )
    return {"ok": True, "message": _serialize_message(row)}
