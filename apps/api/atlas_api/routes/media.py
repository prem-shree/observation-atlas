"""Relays permitted snapshots. Callers name an observation, never a URL."""

import asyncio
import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from atlas_core import jsonx
from atlas_core.net import BlockedRequest, UpstreamError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from redis.exceptions import RedisError

from ..security import limit
from .observations import load

router = APIRouter(tags=["media"], dependencies=[Depends(limit("media", setting="media_rate_limit_per_minute"))])
MAX_BYTES = 8 * 1024 * 1024
MAGIC = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"))
HEADERS = {"weathercam.digitraffic.fi": {"Digitraffic-User": "observation-atlas"}}
_flights: dict[str, asyncio.Lock] = {}


def sniff(body: bytes) -> str | None:
    """The type comes from the bytes: an upstream Content-Type could smuggle HTML or SVG."""
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for magic, mime in MAGIC if body.startswith(magic)), None)


async def _get(redis, key):
    try:
        return await redis.get(key)
    except RedisError:
        return None


async def _set(redis, key, value, ttl):
    try:
        await redis.set(key, value, ex=ttl)
    except RedisError:
        pass


@router.get("/media/{observation_id}/{index}", summary="A snapshot from a source whose terms permit relaying",
            responses={200: {"content": {"image/jpeg": {}}}})
async def snapshot(request: Request, observation_id: str, index: int):
    r = await load(request, observation_id)
    media = r["metadata"].get("media", [])
    if r["media_policy"] != "proxy" or not 0 <= index < len(media) or media[index]["kind"] != "snapshot":
        raise HTTPException(404, "No relayable snapshot here")
    url, refresh = media[index]["url"], int(media[index].get("refresh_sec") or 300)
    redis = request.app.state.redis
    key = "media:" + hashlib.sha256(url.encode()).hexdigest()[:32]
    lock = _flights.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            hit = await _get(redis, key)
            if not hit:
                if wait := await _get(redis, key + ":down"):
                    raise HTTPException(502, "The camera is not responding", {"Retry-After": wait.decode()})
                hit = await _fetch(request, redis, key, url, refresh, r["allowed_hosts"])
    finally:
        if not lock.locked():
            _flights.pop(key, None)
    head, _, body = hit.partition(b"\n")
    meta = jsonx.loads(head)
    headers = {"X-Fetched-At": meta["fetched_at"], "Cache-Control": "private, max-age=15", "Content-Disposition": "inline",
               "Content-Security-Policy": "default-src 'none'; sandbox"}
    if meta["captured_at"]:
        headers["X-Captured-At"] = meta["captured_at"]
    return Response(body, media_type=meta["type"], headers=headers)


async def _fetch(request, redis, key, url, refresh, allowed) -> bytes:
    try:
        res = await request.app.state.http.request(url, allowed, headers=HEADERS.get(url.split("/")[2]), max_bytes=MAX_BYTES, timeout=15)
        mime = sniff(res.body)
        if not mime:
            raise UpstreamError("upstream did not return an image")
    except (UpstreamError, BlockedRequest) as exc:
        fails = 1
        try:
            fails = await redis.incr(key + ":fails")
            await redis.expire(key + ":fails", 3600)
        except RedisError:
            pass
        wait = min(15 * 2 ** (fails - 1), 600)
        await _set(redis, key + ":down", str(wait), wait)
        gone = isinstance(exc, UpstreamError) and exc.status in (404, 410)
        raise HTTPException(502, "The camera has no image right now" if gone else "The camera is not responding", {"Retry-After": str(wait)}) from exc
    captured = None
    if lm := res.headers.get("last-modified"):
        try:
            captured = parsedate_to_datetime(lm).astimezone(UTC).isoformat()
        except (TypeError, ValueError):
            pass
    packed = jsonx.dumps({"type": mime, "fetched_at": datetime.now(UTC).isoformat(), "captured_at": captured}) + b"\n" + res.body
    await _set(redis, key, packed, max(15, min(refresh // 2, 120)))
    return packed
