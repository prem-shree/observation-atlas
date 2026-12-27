"""What an adapter may use: guarded HTTP with rate limits and daily budgets, and a small cache."""

import asyncio
import base64
import gzip
import time
from datetime import UTC, datetime

import redis.asyncio as aioredis
from atlas_core import jsonx
from atlas_core.net import Fetched, GuardedClient, UpstreamError

HOST_MIN_GAP_MS = 300
HOST_HEADERS = {
    "meri.digitraffic.fi": {"Digitraffic-User": "observation-atlas"},
    "tie.digitraffic.fi": {"Digitraffic-User": "observation-atlas"},
    "weathercam.digitraffic.fi": {"Digitraffic-User": "observation-atlas"},
}


class NotModified(Exception):
    """The feed has not changed since the last successful run."""


class BudgetExhausted(UpstreamError):
    pass


def host_limiter(redis: aioredis.Redis, min_gap_ms: int = HOST_MIN_GAP_MS):
    """Space requests to one host across every worker process."""
    async def acquire(host: str) -> None:
        while not await redis.set(f"hostgap:{host}", 1, nx=True, px=min_gap_ms):
            wait = await redis.pttl(f"hostgap:{host}")
            await asyncio.sleep(max(wait, 5) / 1000)
    return acquire


class Context:
    def __init__(self, source: dict, client: GuardedClient, redis: aioredis.Redis):
        self.source = source
        self.config = source["config"] or {}
        self.now = datetime.now(UTC)
        self.bytes = 0
        self.http_ms = 0.0
        self._client = client
        self._redis = redis
        self._validators: dict[str, dict] = {}

    async def _spend_budget(self) -> None:
        budget = self.source.get("daily_budget")
        if not budget:
            return
        key = f"budget:{self.source['id']}:{int(time.time() // 86400)}"
        used = await self._redis.incr(key)
        await self._redis.expire(key, 90_000)
        if used > budget:
            raise BudgetExhausted("daily request budget used", 429, 86400 - time.time() % 86400)

    async def fetch(self, url: str, *, method: str = "GET", headers: dict | None = None, data=None,
                    max_bytes: int = 64 << 20, conditional: bool = False) -> Fetched:
        await self._spend_budget()
        send = dict(HOST_HEADERS.get(url.split("/")[2], {}), **(headers or {}))
        key = f"etag:{self.source['id']}:{url}"
        if conditional and (saved := await self._redis.get(key)):
            send.update(jsonx.loads(saved))
        res = await self._client.request(url, self.source["allowed_hosts"], method=method, headers=send, data=data,
                                         max_bytes=max_bytes)
        self.bytes += len(res.body)
        self.http_ms += res.elapsed_ms
        if res.not_modified:
            raise NotModified
        if conditional:
            v = {h: res.headers[r] for h, r in (("If-None-Match", "etag"), ("If-Modified-Since", "last-modified"))
                 if r in res.headers}
            if v:
                self._validators[key] = v
        return res

    async def commit_validators(self) -> None:
        """Remember ETags only once the data they describe has been stored."""
        for key, v in self._validators.items():
            await self._redis.set(key, jsonx.dumps(v), ex=30 * 86400)

    async def json(self, url: str, **kw):
        try:
            return jsonx.loads((await self.fetch(url, **kw)).body)
        except jsonx.DecodeError as exc:
            raise UpstreamError(f"invalid JSON from {url.split('/')[2]}") from exc

    async def text(self, url: str, **kw) -> str:
        return (await self.fetch(url, **kw)).body.decode("utf-8", "replace")

    async def gunzip(self, url: str, limit: int = 128 << 20, **kw) -> bytes:
        body = (await self.fetch(url, **kw)).body
        return bounded_gunzip(body, limit) if body[:2] == b"\x1f\x8b" else body

    async def cached(self, name: str, ttl: int, load) -> bytes:
        key = f"adapter:{self.source['id']}:{name}"
        if hit := await self._redis.get(key):
            return gzip.decompress(base64.b64decode(hit))
        body = await load()
        await self._redis.set(key, base64.b64encode(gzip.compress(body)), ex=ttl)
        return body


def bounded_gunzip(body: bytes, limit: int) -> bytes:
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(body)) as fh:
        out = fh.read(limit + 1)
    if len(out) > limit:
        raise UpstreamError("decompressed response too large")
    return out
