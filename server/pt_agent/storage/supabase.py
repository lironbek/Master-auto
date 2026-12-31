"""Supabase (PostgREST) store.

A thin client over the REST endpoint so no heavy SDK is needed in the
serverless bundle. Rows are written with typed key columns plus the full
record in ``data`` (see db/migrations/0001_init.sql).
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Optional

import httpx

from .columns import Row

from .columns import GLOBAL_LOOKUP_TABLES  # noqa: E402
from .columns import ORDER_COLUMN, TYPED, check_columns, merge as _merge, require_typed, split as _split  # noqa: E402


class SupabaseStore:
    def __init__(self, url: str, service_role_key: str, *, timeout: float = 10.0):
        self._base = url.rstrip("/") + "/rest/v1"
        self._headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._client = httpx.Client(timeout=timeout)

    # -- helpers -----------------------------------------------------------
    def _req(self, method: str, table: str, *, params: Optional[dict] = None,
             body: Any = None, prefer: str = "") -> list[Row]:
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer
        r = self._client.request(
            method, f"{self._base}/{table}", params=params, headers=headers,
            content=json.dumps(body, default=str) if body is not None else None,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"supabase {method} {table}: {r.status_code} {r.text[:300]}")
        if not r.content:
            return []
        out = r.json()
        return out if isinstance(out, list) else [out]

    @staticmethod
    def _select(table: str, columns: Optional[Iterable[str]]) -> dict:
        """PostgREST ``select`` for a projection. A field kept in ``data`` is read
        as ``name:data->name`` so the big jsonb blob itself is not transferred."""
        if columns is None:
            return {}
        typed = TYPED[table]
        parts = []
        for c in check_columns(table, columns):
            if c in typed or c == "data":
                parts.append(c)
            else:
                parts.append(f"{c}:data->{c}")
        return {"select": ",".join(parts)}

    # -- Store protocol ----------------------------------------------------
    # Writes ask for ``return=minimal``: the stored row is the row we sent, so
    # echoing it back only costs egress. The locally known row is returned.
    def insert(self, table: str, row: Row) -> Row:
        self._req("POST", table, body=_split(table, row), prefer="return=minimal")
        return dict(row)

    def get(self, table: str, row_id: str, *, organization_id: str, columns: Optional[Iterable[str]] = None) -> Optional[Row]:
        rows = self._req(
            "GET", table,
            params={"id": f"eq.{row_id}", "organization_id": f"eq.{organization_id}", "limit": "1",
                    **self._select(table, columns)},
        )
        return _merge(rows[0]) if rows else None

    def update(self, table: str, row_id: str, *, organization_id: str, patch: Row) -> Optional[Row]:
        current = self.get(table, row_id, organization_id=organization_id)
        if current is None:
            return None
        current.update(patch)
        rows = self._req(
            "PATCH", table,
            params={"id": f"eq.{row_id}", "organization_id": f"eq.{organization_id}"},
            body=_split(table, current), prefer="return=minimal",
        )
        return current

    def delete(self, table: str, row_id: str, *, organization_id: str) -> bool:
        rows = self._req("DELETE", table, params={"id": f"eq.{row_id}", "organization_id": f"eq.{organization_id}"}, prefer="return=representation")
        return bool(rows)

    def list(self, table: str, *, organization_id: str, columns: Optional[Iterable[str]] = None, **filters: Any) -> list[Row]:
        params = {"organization_id": f"eq.{organization_id}", **self._select(table, columns)}
        for k, v in filters.items():
            params[k] = f"eq.{v}"
        return [_merge(r) for r in self._req("GET", table, params=params)]

    def list_in(self, table: str, column: str, values: Iterable[str], *, organization_id: str,
                columns: Optional[Iterable[str]] = None, **filters: Any) -> list[Row]:
        """``list`` restricted to rows whose typed ``column`` is one of ``values``.
        Chunked: the values travel in the URL."""
        require_typed(table, column)
        wanted = sorted(set(values))
        out: list[Row] = []
        for i in range(0, len(wanted), 50):
            quoted = ",".join('"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' for v in wanted[i:i + 50])
            params = {"organization_id": f"eq.{organization_id}", column: f"in.({quoted})", **self._select(table, columns)}
            params.update({k: f"eq.{v}" for k, v in filters.items()})
            out.extend(_merge(r) for r in self._req("GET", table, params=params))
        out.sort(key=lambda r: str(r.get(ORDER_COLUMN.get(table, "created_at"), "")))
        return out

    def find_one(self, table: str, **filters: Any) -> Optional[Row]:
        if table not in GLOBAL_LOOKUP_TABLES:
            raise ValueError(f"find_one not permitted on {table}")
        typed = _split(table, {k: None for k in filters})
        # Keys that are not typed columns live in the data jsonb (e.g. users.phone).
        params = {(k if k in typed and k != "data" else f"data->>{k}"): f"eq.{v}" for k, v in filters.items()}
        params["limit"] = "1"
        rows = self._req("GET", table, params=params)
        return _merge(rows[0]) if rows else None

    def list_organization_ids(self) -> list[str]:
        rows = self._req("GET", "organizations", params={"select": "id", "order": "created_at"})
        return [r["id"] for r in rows]
