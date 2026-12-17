"""Pool de conexiones a Postgres (Supabase o local)."""
from collections.abc import AsyncIterator

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from core.config import get_settings

_pool: AsyncConnectionPool | None = None


async def open_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        s = get_settings()
        _pool = AsyncConnectionPool(
            s.database_url, min_size=1, max_size=s.db_pool_max, open=False,
            kwargs={"row_factory": dict_row, "autocommit": False},
        )
        await _pool.open(wait=True)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def get_conn() -> AsyncIterator:
    """Dependencia de FastAPI: una transacción por solicitud."""
    pool = await open_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            yield conn
