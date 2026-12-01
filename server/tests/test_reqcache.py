"""The per-request read cache must be invisible: same answers, fewer queries, no leaks."""
import os

import pytest

from pt_agent.storage import reqcache


def test_cache_only_active_inside_request_scope():
    assert not reqcache.active()
    reqcache.put(("x",), 1)
    assert reqcache.get(("x",)) == (False, None)
    with reqcache.request_cache():
        assert reqcache.active()
        reqcache.put(("x",), {"a": [1]})
        hit, v = reqcache.get(("x",))
        assert hit and v == {"a": [1]}
        v["a"].append(2)                       # callers may mutate what they got
        assert reqcache.get(("x",))[1] == {"a": [1]}
        reqcache.invalidate()
        assert reqcache.get(("x",)) == (False, None)
    assert not reqcache.active()


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs a Postgres")
def test_postgres_store_uses_cache_within_request():
    from pt_agent.storage.postgres import PostgresStore
    st = PostgresStore(os.environ["TEST_DATABASE_URL"])
    calls = []
    orig = st._run
    st._run = lambda q, p, *, fetch: (calls.append(1), orig(q, p, fetch=fetch))[1]
    with reqcache.request_cache():
        st.list("workspaces", organization_id="org_none")
        st.list("workspaces", organization_id="org_none")
    assert len(calls) == 1
