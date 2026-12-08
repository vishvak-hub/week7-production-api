import asyncio
import os
from datetime import timedelta

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.security import create_access_token

BASE = os.getenv("API_URL", "http://localhost:8000")


def auth(username, password):
    r = httpx.post(f"{BASE}/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_tenant_a_sees_only_its_3_documents():
    r = httpx.get(f"{BASE}/documents", headers=auth("alice", "alice123"))
    assert r.status_code == 200
    assert len(r.json()) == 3
    print("Tenant A GET /documents -> 3 rows")


def test_tenant_b_document_returns_404_for_tenant_a():
    r = httpx.get(f"{BASE}/documents/4", headers=auth("alice", "alice123"))  # id 4 = Globex
    assert r.status_code == 404
    print("Tenant B document id -> 404")


def test_expired_token_is_401():
    token = create_access_token("1", 1, "admin", "alice", expires_delta=timedelta(seconds=-5))
    r = httpx.get(f"{BASE}/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    print("Expired token -> 401")


def test_missing_token_is_401():
    assert httpx.get(f"{BASE}/me").status_code == 401


def test_tampered_token_is_401():
    h = auth("alice", "alice123")
    token = h["Authorization"].split()[1]
    bad = token[:-3] + ("abc" if token[-3:] != "abc" else "xyz")
    r = httpx.get(f"{BASE}/me", headers={"Authorization": f"Bearer {bad}"})
    assert r.status_code == 401


def test_wrong_role_is_403():
    r = httpx.delete(f"{BASE}/documents/1", headers=auth("bob", "bob123"))  # bob = user
    assert r.status_code == 403


def test_rls_blocks_cross_tenant_reads_even_without_where_clause():
    async def run(tenant):
        engine = create_async_engine(settings.app_database_url)
        async with engine.begin() as conn:
            if tenant:
                await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                                   {"t": tenant})
            rows = (await conn.execute(text("SELECT id, tenant_id FROM documents"))).all()  # NO filter
        await engine.dispose()
        return rows

    rows = asyncio.run(run("1"))
    assert len(rows) == 3 and {r.tenant_id for r in rows} == {1}
    assert asyncio.run(run(None)) == []      # no tenant set -> sees nothing
    print("RLS: query without WHERE still returns only tenant 1 rows (3)")
