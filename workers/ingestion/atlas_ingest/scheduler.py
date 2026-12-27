"""Claims due sources and runs them. Several worker processes can share the work."""

import asyncio
import logging
import signal
from datetime import UTC, datetime

from atlas_core.config import get_settings
from atlas_core.db import create_pool, create_redis
from atlas_core.logging import setup_logging
from atlas_core.net import GuardedClient
from atlas_core.orbits import MAX_ELEMENT_AGE, bearing, position, satrec

from .context import host_limiter
from .runner import missing_credentials, run_source

log = logging.getLogger("atlas.scheduler")
POLL_SEC, PROPAGATE_SEC, HOUSEKEEP_SEC = 3, 15, 600
LEASE_SEC = 600  # a claim outlives a crashed worker by at most this long

CLAIM = """
UPDATE source_health h SET next_run_at = now() + make_interval(secs => $2)
FROM (SELECT h2.source_id FROM source_health h2 JOIN sources s ON s.id = h2.source_id
      WHERE s.enabled AND h2.next_run_at <= now()
      ORDER BY s.interval_sec, h2.next_run_at LIMIT $1 FOR UPDATE OF h2 SKIP LOCKED) due
WHERE h.source_id = due.source_id RETURNING h.source_id"""


class Worker:
    def __init__(self):
        self.stop = asyncio.Event()
        self.running: set[asyncio.Task] = set()
        self._sats: dict = {}

    async def start(self) -> None:
        self.pool, self.redis = await create_pool(), create_redis()
        self.client = GuardedClient(host_limiter(self.redis))
        loops = [asyncio.create_task(self._every(sec, fn)) for sec, fn in (
            (POLL_SEC, self.dispatch), (PROPAGATE_SEC, self.propagate), (HOUSEKEEP_SEC, self.housekeep))]
        await self.stop.wait()
        for t in loops:
            t.cancel()
        if self.running:
            log.info("draining", extra={"f": {"runs": len(self.running)}})
            await asyncio.wait(self.running, timeout=25)
        await self.client.aclose()
        await self.pool.close()
        await self.redis.aclose()

    async def _every(self, seconds: float, fn) -> None:
        while True:
            try:
                await fn()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("worker loop failed", extra={"f": {"loop": fn.__name__}})
            await asyncio.sleep(seconds)

    async def dispatch(self) -> None:
        await self.redis.set("worker:heartbeat", datetime.now(UTC).isoformat(), ex=120)
        free = get_settings().worker_concurrency - len(self.running)
        if free <= 0:
            return
        for r in await self.pool.fetch(CLAIM, free, float(LEASE_SEC)):
            source = dict(await self.pool.fetchrow("SELECT * FROM sources WHERE id=$1", r["source_id"]))
            if missing_credentials(source):
                await self.pool.execute("""UPDATE source_health SET state='awaiting_credentials', last_error=$2,
                    next_run_at=now() + interval '10 minutes' WHERE source_id=$1""", source["id"],
                                        "Set " + ", ".join(source["required_env"]))
                continue
            # An administrator can reschedule a source while it is running; never run it twice at once.
            if not await self.redis.set(f"lock:run:{source['id']}", 1, nx=True, ex=LEASE_SEC):
                continue
            task = asyncio.create_task(self._run(source))
            self.running.add(task)
            task.add_done_callback(self.running.discard)

    async def _run(self, source: dict) -> None:
        try:
            await run_source(self.pool, self.redis, self.client, source)
        finally:
            await self.redis.delete(f"lock:run:{source['id']}")

    async def propagate(self) -> None:
        """Refresh satellite positions from stored elements."""
        if not await self.redis.set("lock:propagate", 1, nx=True, ex=PROPAGATE_SEC - 2):
            return
        now = datetime.now(UTC)
        rows = []
        for r in await self.pool.fetch("""SELECT e.observation_id, e.epoch, e.omm FROM orbital_elements e JOIN observations o
                ON o.id = e.observation_id WHERE o.availability_status = 'available'"""):
            if now - r["epoch"] > MAX_ELEMENT_AGE:
                continue
            key = (r["observation_id"], r["epoch"])
            sat = self._sats.get(key) or self._sats.setdefault(key, satrec(r["omm"]))
            a, b = position(sat, now), position(sat, datetime.fromtimestamp(now.timestamp() + 10, UTC))
            if a and b:
                rows.append((r["observation_id"], a[0], a[1], a[2] * 1000, bearing(a[0], a[1], b[0], b[1]) % 360))
        if len(self._sats) > 4 * max(len(rows), 500):
            self._sats.clear()
        if rows:
            await self.pool.execute("""UPDATE observations o SET latitude=v.lat, longitude=v.lon, altitude=v.alt, heading=v.hdg,
                observed_at=$6, last_seen=$6 FROM unnest($1::text[], $2::float8[], $3::float8[], $4::float8[], $5::float8[])
                AS v(id, lat, lon, alt, hdg) WHERE o.id = v.id""", *(list(c) for c in zip(*rows, strict=True)), now)

    async def housekeep(self) -> None:
        if not await self.redis.set("lock:housekeep", 1, nx=True, ex=HOUSEKEEP_SEC - 30):
            return
        hours = get_settings().track_retention_hours
        await self.pool.execute("DELETE FROM track_points WHERE observed_at < now() - make_interval(hours => $1)", hours)
        await self.pool.execute("""DELETE FROM observations WHERE availability_status = 'expired'
            AND observed_at < now() - make_interval(hours => $1)""", hours)
        await self.pool.execute("DELETE FROM ingestion_runs WHERE started_at < now() - interval '14 days'")


async def main() -> None:
    setup_logging(get_settings().log_level)
    worker = Worker()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, worker.stop.set)
    log.info("worker starting")
    await worker.start()
