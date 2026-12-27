import asyncpg
import redis.asyncio as aioredis

from . import jsonx
from .config import get_settings


async def _init(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec(
        "jsonb", schema="pg_catalog", format="binary",  # binary, because COPY needs it; the first byte is a version
        encoder=lambda v: b"\x01" + jsonx.dumps(v), decoder=lambda b: jsonx.loads(b[1:]),
    )


async def create_pool(min_size: int = 2, max_size: int = 12) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        get_settings().database_url, min_size=min_size, max_size=max_size, init=_init, command_timeout=60,
        # Room to group the whole table in memory; the default 4 MB spills world-view clustering to disk.
        server_settings={"work_mem": "48MB", "application_name": "atlas"},
    )


def create_redis() -> aioredis.Redis:
    return aioredis.from_url(get_settings().redis_url, socket_timeout=3, socket_connect_timeout=3)


async def audit(conn, actor: str, action: str, target: str | None, **details) -> None:
    await conn.execute(
        "INSERT INTO audit_log (actor, action, target, details) VALUES ($1,$2,$3,$4)", actor, action, target, details,
    )
