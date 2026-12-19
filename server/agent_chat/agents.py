"""Configured external chat agents (Grok Bot webhook targets).

Each agent is identified by a slug (e.g. ``telm``). Connection settings come
from environment variables:

- ``{SLUG_UPPER}_AGENT_WEBHOOK_URL``     — POST target for user messages
- ``{SLUG_UPPER}_AGENT_WEBHOOK_SECRET``  — Bearer token sent to that webhook
- ``AGENT_CHAT_CALLBACK_SECRET``         — optional dedicated secret for
  ``POST /agent-chat/reply``; when unset, each agent's webhook secret is
  accepted as the callback Bearer token
- ``AGENT_CHAT_PUBLIC_API_URL``          — optional absolute API base used in
  ``reply_callback_url`` (falls back to the incoming request base URL)

To add another agent later, register it in ``KNOWN_AGENTS`` and set the two
``{SLUG}_AGENT_WEBHOOK_*`` env vars on the API deployment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ChatAgent:
    slug: str
    display_name: str


# Built-in catalogue. Webhook URL/secret are never hardcoded — only names.
KNOWN_AGENTS: dict[str, ChatAgent] = {
    "telm": ChatAgent(slug="telm", display_name="תלם"),
}


def get_agent(slug: str) -> Optional[ChatAgent]:
    return KNOWN_AGENTS.get((slug or "").strip().lower())


def list_agents() -> list[ChatAgent]:
    return list(KNOWN_AGENTS.values())


def _env_prefix(slug: str) -> str:
    return slug.strip().upper().replace("-", "_")


def webhook_url(slug: str) -> str:
    return os.environ.get(f"{_env_prefix(slug)}_AGENT_WEBHOOK_URL", "").strip()


def webhook_secret(slug: str) -> str:
    return os.environ.get(f"{_env_prefix(slug)}_AGENT_WEBHOOK_SECRET", "").strip()


def callback_secret() -> str:
    """Dedicated callback secret, if configured."""
    return os.environ.get("AGENT_CHAT_CALLBACK_SECRET", "").strip()


def is_configured(slug: str) -> bool:
    return bool(webhook_url(slug) and webhook_secret(slug))


def agent_status(slug: str) -> dict:
    agent = get_agent(slug)
    if agent is None:
        return {"slug": slug, "known": False, "configured": False}
    return {
        "slug": agent.slug,
        "display_name": agent.display_name,
        "known": True,
        "configured": is_configured(agent.slug),
    }


def verify_callback_bearer(token: str) -> Optional[str]:
    """Return the agent slug that matches ``token``, or ``*`` for the dedicated
    callback secret. ``None`` means the token is not accepted."""
    dedicated = callback_secret()
    if dedicated and token == dedicated:
        return "*"
    for slug in KNOWN_AGENTS:
        secret = webhook_secret(slug)
        if secret and token == secret:
            return slug
    return None


def public_api_base(request_base: str) -> str:
    """Return an absolute API origin without a trailing slash."""
    override = os.environ.get("AGENT_CHAT_PUBLIC_API_URL", "").strip().rstrip("/")
    if override:
        return override
    return (request_base or "").strip().rstrip("/")
