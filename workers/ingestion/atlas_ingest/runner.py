"""Run one source once: fetch, validate, store, and record how it went."""

import asyncio
import logging
import os
import time
from datetime import UTC, datetime, timedelta

import asyncpg
import redis.asyncio as aioredis
from atlas_core.config import get_settings
from atlas_core.net import BlockedRequest, GuardedClient, UpstreamError

from . import policy, store
from .adapters import ADAPTERS
from .context import BudgetExhausted, Context, NotModified
from .model import Invalid, Observation, validate

log = logging.getLogger("atlas.ingest")


def missing_credentials(source: dict) -> list[str]:
    cfg = get_settings()
    return [e for e in source["required_env"] if not (getattr(cfg, e.lower(), "") or os.environ.get(e))]


def normalise(items: list[Observation], blocked: set[str], source_id: str, now: datetime):
    """(valid, rejected reasons, duplicate count). The newest report wins among duplicates."""
    kept: dict[str, Observation] = {}
    rejected: dict[str, int] = {}
    duplicates = 0
    for item in items:
        try:
            o = validate(item, now)
        except (Invalid, TypeError, ValueError) as exc:
            reason = str(exc) if isinstance(exc, Invalid) else "malformed record"
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        if f"{source_id}:{o.native_id}" in blocked:
            continue
        prev = kept.get(o.native_id)
        if prev:
            duplicates += 1
            if prev.observed_at and o.observed_at and o.observed_at <= prev.observed_at:
                continue
        kept[o.native_id] = o
    return list(kept.values()), rejected, duplicates


async def run_source(pool: asyncpg.Pool, redis: aioredis.Redis, client: GuardedClient, source: dict) -> str:
    spec = ADAPTERS[source["adapter"]]
    sid, started, t0 = source["id"], datetime.now(UTC), time.monotonic()
    ctx = Context(source, client, redis)
    status, error, fetched, upserted, rejected, dupes, exc_info = "ok", None, 0, 0, {}, 0, None
    http_status = retry_after = None
    try:
        for attempt in range(policy.RETRY_LIMIT + 1):
            try:
                items = await spec.fetch(ctx)
                break
            except BudgetExhausted:
                raise
            except UpstreamError as exc:
                if not policy.should_retry(exc.status, attempt):
                    raise
                await asyncio.sleep(policy.backoff(attempt + 1) / 15)
        fetched = len(items)
        async with pool.acquire() as conn:
            items, rejected, dupes = normalise(items, await store.blocked_ids(conn, sid), sid, ctx.now)
            if not items and spec.complete:
                raise UpstreamError("feed returned no usable records")
            upserted = await store.upsert(conn, source, spec, items, ctx.now)
            if spec.expire_after:
                await store.expire(conn, sid, spec.expire_after, ctx.now)
        await ctx.commit_validators()
    except NotModified:
        status = "unchanged"
        await pool.execute("UPDATE observations SET last_seen = $2 WHERE source_id = $1 AND availability_status = 'available'", sid, ctx.now)
    except UpstreamError as exc:
        status, error, http_status, retry_after = "error", str(exc), exc.status, exc.retry_after
    except BlockedRequest as exc:
        status, error = "error", f"blocked: {exc}"
    except Exception as exc:  # an adapter bug must not stop the other sources
        status, error, exc_info = "error", f"{type(exc).__name__}: {exc}"[:500], exc
    latency = round((time.monotonic() - t0) * 1000)
    await _record(pool, source, started, status, error, fetched, upserted, sum(rejected.values()), dupes, latency, ctx, retry_after)
    log.log(logging.INFO if status != "error" else logging.WARNING, "ingestion run", exc_info=exc_info, extra={"f": {
        "source": sid, "status": status, "fetched": fetched, "upserted": upserted, "rejected": rejected, "duplicates": dupes,
        "latency_ms": latency, "bytes": ctx.bytes, "error": error, "http_status": http_status}})
    return status


async def _record(pool, source, started, status, error, fetched, upserted, rejected, dupes, latency, ctx, retry_after):
    sid, interval = source["id"], source["interval_sec"]
    now = datetime.now(UTC)
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("""INSERT INTO ingestion_runs
            (source_id, started_at, finished_at, status, fetched, upserted, rejected, duplicates, latency_ms, bytes, error)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""", sid, started, now, status, fetched, upserted, rejected, dupes, latency, ctx.bytes, error)
        if status == "error":
            failures = 1 + await conn.fetchval("SELECT consecutive_failures FROM source_health WHERE source_id=$1 FOR UPDATE", sid)
            d = policy.after_failure(failures, interval, retry_after)
            await conn.execute("""UPDATE source_health SET state=$2, consecutive_failures=$3, last_attempt_at=$4, last_error=$5,
                next_run_at=$6, runs_total=runs_total+1, failures_total=failures_total+1, latency_ms=$7,
                quarantined_at = CASE WHEN $2='quarantined' THEN coalesce(quarantined_at, $4) END WHERE source_id=$1""",
                               sid, d.state, failures, started, error, now + timedelta(seconds=d.delay), float(latency))
        else:
            await conn.execute("""UPDATE source_health SET state='healthy', consecutive_failures=0, last_attempt_at=$2, last_success_at=$3,
                last_error=NULL, quarantined_at=NULL, next_run_at=$4, runs_total=runs_total+1,
                latency_ms = coalesce(latency_ms*0.7, $5::float8*0.7) + $5::float8*0.3,
                last_records = CASE WHEN $6='unchanged' THEN last_records ELSE $7 END WHERE source_id=$1""",
                               sid, started, now, started + timedelta(seconds=interval), float(latency), status, upserted)
