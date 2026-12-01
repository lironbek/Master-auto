"""Per-request read cache for the Postgres store.

Every request resolves the principal, the visible workspaces and the
workspace settings, and most handlers list the same tables several times.
With the database a continent away each round trip costs ~100 ms, so a
request that repeats ten lookups spends a second doing nothing new.

The cache lives in a ``ContextVar``: the HTTP middleware opens a fresh dict
per request, so nothing leaks between requests or into the cron, and any
write through the store drops the whole cache for that request. Cached
rows are deep-copied on the way out so callers may mutate what they get.
"""

from __future__ import annotations

import copy
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Optional

_cache: ContextVar[Optional[dict]] = ContextVar("pt_request_cache", default=None)


@contextmanager
def request_cache() -> Iterator[dict]:
    """Enable the cache for the duration of the block (one HTTP request)."""
    token = _cache.set({})
    try:
        yield _cache.get()  # type: ignore[misc]
    finally:
        _cache.reset(token)


def get(key: tuple) -> tuple[bool, Any]:
    c = _cache.get()
    if c is None or key not in c:
        return False, None
    return True, copy.deepcopy(c[key])


def put(key: tuple, value: Any) -> None:
    c = _cache.get()
    if c is not None:
        c[key] = copy.deepcopy(value)


def invalidate() -> None:
    c = _cache.get()
    if c is not None:
        c.clear()


def active() -> bool:
    return _cache.get() is not None
