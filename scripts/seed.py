import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.security import hash_password

USERS = [  # tenant_id, username, password, role, email
    (1, "alice", "alice123", "admin", "alice@acme.com"),
    (1, "bob",   "bob123",   "user",  "bob@acme.com"),
    (2, "carol", "carol123", "admin", "carol@globex.com"),
    (2, "dave",  "dave123",  "user",  "dave@globex.com"),
]
DOCS = [
    (1, "Acme Handbook"), (1, "Acme Pricing"), (1, "Acme Security Policy"),
    (2, "Globex Roadmap"), (2, "Globex Contracts"),
]


async def main():
    engine = create_async_engine(settings.admin_database_url)  # superuser: bypasses RLS
    async with engine.begin() as c:
        if (await c.execute(text("SELECT count(*) FROM tenants"))).scalar() > 0:
            print("already seeded")
            return
        await c.execute(text("INSERT INTO tenants (name) VALUES ('Acme'), ('Globex')"))
        for t, u, p, r, e in USERS:
            await c.execute(text(
                "INSERT INTO users (tenant_id, username, password_hash, role, email) "
                "VALUES (:t, :u, :h, :r, :e)"),
                {"t": t, "u": u, "h": hash_password(p), "r": r, "e": e})
        for t, title in DOCS:
            await c.execute(text(
                "INSERT INTO documents (tenant_id, title, content) VALUES (:t, :ti, :c)"),
                {"t": t, "ti": title, "c": f"{title} content"})
    await engine.dispose()
    print("seeded: tenant 1 (Acme) has 3 docs, tenant 2 (Globex) has 2 docs")


asyncio.run(main())
