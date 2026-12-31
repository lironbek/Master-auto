"""Sync egress: unchanged rows are not rewritten, reads fetch only the columns
they need, and writes do not ask the database to echo the stored row back."""

from __future__ import annotations

import os

import pytest

from cc import secrets as secrets_mod
from cc import sync as sync_engine
from cc.connectors import AssetRecord, SyncResult
from pt_agent.storage import MemoryStore

os.environ.setdefault("CC_SECRET_KEY", secrets_mod.generate_key())
T0 = "2026-12-01T10:00:00Z"


@pytest.fixture
def env(monkeypatch):
    store = MemoryStore()
    uid = os.urandom(4).hex()
    org, ws = f"org_{uid}", f"ws_{uid}"
    store.insert("workspaces", {"id": ws, "organization_id": org, "name": "W", "kind": "work", "created_at": T0})
    con = store.insert("connections", {"id": f"con_{uid}", "organization_id": org, "workspace_id": ws, "provider": "github",
                                       "account_label": "a", "status": "ok", "secret_enc": secrets_mod.encrypt("s"), "created_at": T0})
    state = {"assets": [AssetRecord(external_id=str(i), kind="repo", name=f"a/r{i}", meta={"lang": "py"}) for i in range(4)]}

    class Fake:
        def sync(self, *, since=None):
            return SyncResult(assets=list(state["assets"]), events=[])

    monkeypatch.setattr(sync_engine.connectors, "build", lambda *a: Fake())
    calls: list[tuple[str, str, dict]] = []
    for name in ("list", "list_in", "get", "update", "insert"):
        def wrap(table, *a, _f=getattr(store, name), _n=name, **k):
            calls.append((_n, table, k))
            return _f(table, *a, **k)
        monkeypatch.setattr(store, name, wrap)

    def run():
        calls.clear()
        out = sync_engine.run_connection_sync(store, org, con)
        assert out["status"] == "ok", out
        return out, [(n, k) for n, t, k in calls if t == "cc_assets"]

    def assets():
        return {r["external_id"]: r for r in store.list("cc_assets", organization_id=org)}
    return store, org, state, run, assets


def test_unchanged_assets_are_not_rewritten(env):
    _, _, _, run, assets = env
    run()
    before = assets()
    assert len(before) == 4
    _, ops = run()
    assert [n for n, _ in ops if n in ("update", "insert", "get")] == []
    assert assets() == before


def test_asset_catalog_read_selects_only_needed_columns(env):
    _, _, _, run, _ = env
    run()
    _, ops = run()
    cols = [k.get("columns") for n, k in ops if n == "list"]
    assert cols and all(c is not None and "profile" not in c and "id" in c for c in cols)


def test_only_the_changed_asset_is_written(env):
    _, _, state, run, assets = env
    run()
    state["assets"][1] = AssetRecord(external_id="1", kind="repo", name="a/renamed", meta={"lang": "py"})
    _, ops = run()
    assert [n for n, _ in ops].count("update") == 1
    assert assets()["1"]["name"] == "a/renamed"


def test_manual_description_is_kept_and_not_rewritten(env):
    store, org, _, run, assets = env
    run()
    a = assets()["2"]
    store.update("cc_assets", a["id"], organization_id=org, patch={"description": "שלי", "description_manual": True})
    _, ops = run()
    assert "update" not in [n for n, _ in ops]
    assert assets()["2"]["description"] == "שלי"


def test_reappearing_asset_is_unremoved(env):
    store, org, state, run, assets = env
    run()
    a = assets()["3"]
    store.update("cc_assets", a["id"], organization_id=org, patch={"removed_at": T0, "state": "removed_at_source"})
    run()
    assert not assets()["3"].get("removed_at")


def test_stale_threshold_matches_weekly_schedule():
    import json
    from datetime import timedelta
    from pathlib import Path
    cfg = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text())
    assert cfg["crons"] == [{"path": "/cc/sync/all", "schedule": "0 2 * * 0"}]
    assert timedelta(days=14) < sync_engine.STALE_AFTER <= timedelta(days=16)


def test_supabase_writes_return_minimal_and_reads_can_project():
    from pt_agent.storage.supabase import SupabaseStore
    store = SupabaseStore("https://x.example", "k")
    seen = []

    class Resp:
        status_code = 201
        content = b""
        text = ""

    def fake(method, url, params=None, headers=None, content=None):
        seen.append((method, params, headers.get("Prefer")))
        return Resp()

    store._client.request = fake
    row = store.insert("bl_settings", {"id": "s1", "organization_id": "o", "workspace_id": "w", "vercel_days": {"a": 1}})
    assert seen[-1][2] == "return=minimal" and row["id"] == "s1"
    store.list("bl_settings", organization_id="o", columns=("id", "workspace_id", "vendor_pull"))
    assert seen[-1][1]["select"] == "id,workspace_id,vendor_pull:data->vendor_pull"
    store.list("cc_assets", organization_id="o", columns=("id", "name", "meta"))
    assert seen[-1][1]["select"] == "id,name,meta:data->meta"
    store.list("cc_assets", organization_id="o")
    assert "select" not in seen[-1][1]


def test_supabase_update_returns_minimal(monkeypatch):
    from pt_agent.storage.supabase import SupabaseStore
    store = SupabaseStore("https://x.example", "k")
    prefs = []
    monkeypatch.setattr(store, "get", lambda *a, **k: {"id": "s1", "organization_id": "o", "vercel_days": {}})

    def req(method, table, params=None, body=None, prefer=""):
        prefs.append(prefer)
        return []
    monkeypatch.setattr(store, "_req", req)
    out = store.update("bl_settings", "s1", organization_id="o", patch={"vendor_pull": {"x": 1}})
    assert prefs == ["return=minimal"] and out["vendor_pull"] == {"x": 1}


def test_memory_projection():
    store = MemoryStore()
    store.insert("bl_settings", {"id": "s", "organization_id": "o", "workspace_id": "w", "vendor_pull": {"a": 1}, "vercel_days": {"big": 1}})
    rows = store.list("bl_settings", organization_id="o", columns=("id", "vendor_pull"))
    assert rows == [{"id": "s", "vendor_pull": {"a": 1}}]
