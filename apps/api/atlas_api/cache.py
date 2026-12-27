import asyncio
import hashlib
import logging

from atlas_core import jsonx
from redis.exceptions import RedisError

log = logging.getLogger("atlas.cache")
_building: dict[str, asyncio.Task] = {}


def key_for(prefix: str, *parts) -> str:
    return f"cache:{prefix}:{hashlib.sha256(jsonx.dumps(parts)).hexdigest()[:32]}"


async def cached_json(redis, key: str, ttl: int, build) -> tuple[bytes, bool]:
    """(body, hit). Falls through to the database when Redis is unavailable."""
    try:
        if hit := await redis.get(key):
            return hit, True
    except RedisError:
        log.warning("cache read failed")
    # Identical requests that arrive together share one query. The task is shielded, so one client
    # hanging up does not cancel the work the others are waiting for.
    task = _building.get(key)
    if task is None:
        task = _building[key] = asyncio.create_task(_build(redis, key, ttl, build))
        task.add_done_callback(lambda _: _building.pop(key, None))
    return await asyncio.shield(task), False


async def _build(redis, key: str, ttl: int, build) -> bytes:
    body = jsonx.dumps(await build())
    try:
        await redis.set(key, body, ex=ttl)
    except RedisError:
        log.warning("cache write failed")
    return body
