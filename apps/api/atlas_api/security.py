"""Rate limiting, abuse bans, admin authentication and response headers."""

import hashlib
import hmac
import ipaddress
import logging
import time

from atlas_core.config import get_settings
from fastapi import HTTPException, Request
from redis.exceptions import RedisError

log = logging.getLogger("atlas.security")
MIN_TOKEN = 24
BAN_AFTER, BAN_SEC = 5, 600  # exceeded windows inside ten minutes, then a ten minute ban


def _trusted(peer: str) -> bool:
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    return any(ip in ipaddress.ip_network(n.strip(), strict=False) for n in get_settings().trusted_proxies.split(",") if n.strip())


def client_ip(request: Request) -> str:
    """The nearest address that is not one of our own proxies. A client cannot forge it by sending the header."""
    peer = request.client.host if request.client else "unknown"
    if not _trusted(peer):
        return peer
    for hop in reversed([h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]):
        if not _trusted(hop):
            return hop
    return peer


def client_key(request: Request) -> str:
    """Addresses are only ever stored hashed."""
    return hashlib.sha256(client_ip(request).encode()).hexdigest()[:20]


async def enforce(request: Request, bucket: str, limit: int, window: int = 60) -> None:
    redis, who = request.app.state.redis, client_key(request)
    try:
        if ttl := max(await redis.ttl(f"ban:{who}"), 0):
            raise HTTPException(429, "Too many requests. Try again later.", {"Retry-After": str(ttl)})
        key = f"rl:{bucket}:{who}:{int(time.time() // window)}"
        used = await redis.incr(key)
        if used == 1:
            await redis.expire(key, window + 5)
        if used <= limit:
            return
        if used == limit + 1:
            strikes = await redis.incr(f"strikes:{who}")
            await redis.expire(f"strikes:{who}", BAN_SEC)
            if strikes >= BAN_AFTER:
                await redis.set(f"ban:{who}", 1, ex=BAN_SEC)
                log.warning("client banned", extra={"f": {"client": who, "bucket": bucket}})
    except RedisError:
        return  # reads stay available when Redis is down; nginx applies its own limit
    raise HTTPException(429, "Too many requests. Slow down.", {"Retry-After": str(window - int(time.time()) % window)})


def limit(bucket: str, per_minute: int | None = None, setting: str | None = None):
    async def dependency(request: Request) -> None:
        await enforce(request, bucket, per_minute or getattr(get_settings(), setting or "rate_limit_per_minute"))
    return dependency


async def require_admin(request: Request) -> str:
    token = get_settings().admin_token
    if len(token) < MIN_TOKEN:
        raise HTTPException(503, f"Admin access is off. Set ADMIN_TOKEN to at least {MIN_TOKEN} characters.")
    await enforce(request, "admin", 240)
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.encode(), token.encode()):
        await enforce(request, "admin-fail", 10)
        log.warning("admin authentication failed", extra={"f": {"client": client_key(request)}})
        raise HTTPException(401, "Invalid admin token.", {"WWW-Authenticate": "Bearer"})
    return "admin"


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}
