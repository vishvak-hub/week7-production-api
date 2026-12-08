import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.celery_app import celery
from app.config import settings


async def _reindex(tenant_id: int) -> int:
    engine = create_async_engine(settings.app_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                               {"t": str(tenant_id)})
            await asyncio.sleep(2)  # simulate embedding work
            # no WHERE on purpose: RLS limits this to the tenant's rows
            res = await conn.execute(text("UPDATE documents SET indexed = true"))
            return res.rowcount
    finally:
        await engine.dispose()


@celery.task(name="reindex_tenant")
def reindex_tenant(tenant_id: int) -> dict:
    n = asyncio.run(_reindex(tenant_id))
    return {"tenant_id": tenant_id, "documents_reindexed": n}
