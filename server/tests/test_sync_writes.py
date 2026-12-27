"""Scheduled sync must not rewrite what did not change: providers return the
same recent events on every run, and each needless read/write is database egress."""

from __future__ import annotations

import os

import pytest

from cc import secrets as secrets_mod
from cc import sync as sync_engine
from cc.connectors import AssetRecord, EventRecord, SyncResult
from pt_agent.storage import MemoryStore

os.environ.setdefault("CC_SECRET_KEY", secrets_mod.generate_key())
DSN = os.environ.get("PT_TEST_DATABASE_URL", "").strip()
T0 = "2026-12-01T10:00:00Z"


def _event(i: int, **over) -> EventRecord:
    base = dict(external_id=f"run:{i}", asset_external_id="1", kind="workflow_run", result="success", occurred_at=T0,
                title=f'CI "{i}", main', environment="production", url="https://gh/x", meta={"branch": "main", "number": i})
    return EventRecord(**{**base, **over})


@pytest.fixture(params=["memory", "postgres"])
def env(request, monkeypatch):
    if request.param == "postgres":
        if not DSN:
            pytest.skip("PT_TEST_DATABASE_URL not set")
        from pt_agent.db.migrate import migrate
        from pt_agent.storage.postgres import PostgresStore
        migrate(DSN)
        store = PostgresStore(DSN)
    else:
        store = MemoryStore()
    uid = os.urandom(4).hex()
    org = f"org_{uid}"
    ws, prj, ses = f"ws_{uid}", f"prj_{uid}", f"ses_{uid}"
    store.insert("workspaces", {"id": ws, "organization_id": org, "name": "W", "kind": "work", "created_at": T0})
    store.insert("cc_projects", {"id": prj, "organization_id": org, "workspace_id": ws, "name": "P", "created_at": T0})
    store.insert("work_sessions", {"id": ses, "organization_id": org, "workspace_id": ws, "project_id": prj, "title": "S",
                                   "started_at": T0, "created_at": T0})
    con = store.insert("connections", {"id": f"con_{uid}", "organization_id": org, "workspace_id": ws, "provider": "github",
                                       "account_label": "a", "status": "ok", "secret_enc": secrets_mod.encrypt("s"), "created_at": T0})
    state = {"events": [_event(i) for i in range(5)], "project": prj, "session": ses}

    class Fake:
        def sync(self, *, since=None):
            return SyncResult(assets=[AssetRecord(external_id="1", kind="repo", name="a/b")], events=state["events"])

    monkeypatch.setattr(sync_engine.connectors, "build", lambda *a: Fake())
    calls: list[tuple[str, str]] = []
    for name in ("list", "list_in", "get", "update", "insert"):
        def wrap(table, *a, _f=getattr(store, name), _n=name, **k):
            calls.append((_n, table))
            return _f(table, *a, **k)
        monkeypatch.setattr(store, name, wrap)

    def run():
        calls.clear()
        out = sync_engine.run_connection_sync(store, org, con)
        assert out["status"] == "ok", out
        return out, [n for n, t in calls if t == "activity_events"]

    def rows():
        return {r["external_id"]: r for r in store.list("activity_events", organization_id=org)}
    return store, org, state, run, rows


def test_unchanged_events_cost_one_read_and_no_writes(env):
    _, _, _, run, rows = env
    out, _ = run()
    assert out["events"] == 5 and len(rows()) == 5
    out, ops = run()
    assert out["events"] == 5
    assert [o for o in ops if o != "list"] == ["list_in"]


def test_only_the_changed_event_is_written(env):
    _, _, state, run, rows = env
    run()
    state["events"][2] = _event(2, result="failure", occurred_at="2026-12-01T11:00:00Z")
    _, ops = run()
    assert ops.count("update") == 1 and "insert" not in ops
    assert rows()["run:2"]["result"] == "failure" and rows()["run:1"]["result"] == "success"
    # An older snapshot arriving late does not regress it.
    state["events"][2] = _event(2)
    _, ops = run()
    assert "update" not in ops and rows()["run:2"]["result"] == "failure"


def test_duplicate_event_in_one_batch_is_stored_once(env):
    _, _, state, run, rows = env
    state["events"] = [_event(1), _event(1)]
    run()
    assert len(rows()) == 1


def test_session_linked_event_keeps_its_project(env):
    store, org, state, run, rows = env
    run()
    ev = rows()["run:0"]
    store.update("activity_events", ev["id"], organization_id=org, patch={"session_id": state["session"], "project_id": state["project"]})
    _, ops = run()
    assert "update" not in ops
    state["events"][0] = _event(0, title="renamed")
    run()
    ev = rows()["run:0"]
    assert ev["title"] == "renamed" and ev["project_id"] == state["project"] and ev["session_id"] == state["session"]


def test_list_in_is_scoped_and_rejects_untyped_columns(env):
    store, org, _, run, _ = env
    run()
    assert len(store.list_in("activity_events", "external_id", ["run:0", "run:1", "nope"], organization_id=org)) == 2
    assert store.list_in("activity_events", "external_id", ["run:0"], organization_id="other") == []
    assert store.list_in("activity_events", "external_id", [], organization_id=org) == []
    with pytest.raises(ValueError):
        store.list_in("activity_events", "meta", ["x"], organization_id=org)


def test_supabase_list_in_quotes_and_chunks(monkeypatch):
    from pt_agent.storage.supabase import SupabaseStore
    store, seen = SupabaseStore("https://x.example", "k"), []
    monkeypatch.setattr(store, "_req", lambda method, table, params=None: seen.append(params) or [])
    store.list_in("activity_events", "external_id", ['a"b,c'] + [f"e{i}" for i in range(60)], organization_id="o", workspace_id="w")
    assert len(seen) == 2
    assert seen[0]["external_id"].startswith('in.("a\\"b,c",') and seen[0]["workspace_id"] == "eq.w"
