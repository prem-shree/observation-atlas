"""The runner and store against a real PostGIS database."""

from datetime import UTC, datetime, timedelta

import pytest
from atlas_core.net import UpstreamError
from atlas_ingest import policy, runner, scheduler, store
from atlas_ingest.adapters import ADAPTERS, Adapter
from atlas_ingest.context import BudgetExhausted, Context, NotModified, host_limiter
from atlas_ingest.model import Observation


def ship(i, lat, lon, when, **kw):
    return Observation(str(i), "track", "maritime", "cargo", f"Ship {i}", lat, lon, observed_at=when, refresh_interval_sec=60, **kw)


@pytest.fixture
async def source(pool, monkeypatch):
    """A throwaway source whose adapter returns whatever the test puts in `feed`."""
    feed = {"items": [], "error": None}

    async def fetch(ctx):
        if feed["error"]:
            raise feed["error"]
        return feed["items"]
    monkeypatch.setitem(ADAPTERS, "fake", Adapter(fetch, complete=False, expire_after=1800, history=True))
    monkeypatch.setattr(policy, "RETRY_LIMIT", 0)
    await pool.execute("DELETE FROM sources WHERE id='fake'")
    await pool.execute("""INSERT INTO sources (id, name, organization, adapter, category, api_endpoint, license_name, license_tier, attribution_text, interval_sec, min_interval_sec, managed)
        VALUES ('fake','Fake','Tests','fake','maritime','https://x.example/','Test','public_domain','Test',60,60,false)""")
    await pool.execute("INSERT INTO source_health (source_id) VALUES ('fake')")
    feed["row"] = dict(await pool.fetchrow("SELECT * FROM sources WHERE id='fake'"))
    yield feed
    await pool.execute("DELETE FROM sources WHERE id='fake'")


async def go(pool, redis, feed, *items, error=None):
    feed["items"], feed["error"] = list(items), error
    return await runner.run_source(pool, redis, None, feed["row"])


async def health(pool):
    return await pool.fetchrow("SELECT * FROM source_health WHERE source_id='fake'")


async def test_store_and_track(pool, redis, source):
    now = datetime.now(UTC).replace(microsecond=0)
    assert await go(pool, redis, source, ship(1, 60, 25, now - timedelta(minutes=3))) == "ok"
    await go(pool, redis, source, ship(1, 60.00001, 25, now - timedelta(minutes=2)))  # barely moved: no new point
    await go(pool, redis, source, ship(1, 60.01, 25, now - timedelta(minutes=1)))
    await go(pool, redis, source, ship(1, 61, 25, now - timedelta(minutes=9)))  # late, older report must not win
    row = await pool.fetchrow("SELECT latitude, observed_at, ST_Y(geom) AS y FROM observations WHERE id='fake:1'")
    assert row["latitude"] == row["y"] == 60.01 and row["observed_at"] == now - timedelta(minutes=1)
    assert await pool.fetchval("SELECT count(*) FROM track_points WHERE observation_id='fake:1'") == 2
    h = await health(pool)
    assert h["state"] == "healthy" and h["runs_total"] == 4 and h["next_run_at"] > now


async def test_moving_objects_expire(pool, redis, source):
    now = datetime.now(UTC)
    await go(pool, redis, source, ship(1, 60, 25, now), ship(2, 60, 26, now - timedelta(hours=1)))
    states = dict(await pool.fetch("SELECT id, availability_status FROM observations WHERE source_id='fake'"))
    assert states == {"fake:1": "available", "fake:2": "expired"}


async def test_complete_feed_marks_withdrawn_records(pool, redis, source, monkeypatch):
    monkeypatch.setitem(ADAPTERS, "fake", Adapter(ADAPTERS["fake"].fetch, complete=True))
    now = datetime.now(UTC)
    await go(pool, redis, source, ship(1, 1, 1, now), ship(2, 2, 2, now))
    await go(pool, redis, source, ship(1, 1, 1, now))
    assert await pool.fetchval("SELECT availability_status FROM observations WHERE id='fake:2'") == "unavailable"
    # An empty response is treated as a fault, not as every record being withdrawn.
    assert await go(pool, redis, source) == "error"
    assert await pool.fetchval("SELECT availability_status FROM observations WHERE id='fake:1'") == "available"


async def test_quarantine_and_recovery(pool, redis, source):
    now = datetime.now(UTC)
    for _ in range(policy.QUARANTINE_AFTER):
        assert await go(pool, redis, source, error=UpstreamError("x.example returned HTTP 500", 500)) == "error"
    h = await health(pool)
    assert h["state"] == "quarantined" and h["quarantined_at"] and h["next_run_at"] > now + timedelta(hours=5)
    await go(pool, redis, source, ship(1, 1, 1, now))
    h = await health(pool)
    assert h["state"] == "healthy" and h["consecutive_failures"] == 0 and h["quarantined_at"] is None


async def test_an_adapter_bug_is_contained(pool, redis, source):
    assert await go(pool, redis, source, error=KeyError("boom")) == "error"
    assert "KeyError" in (await health(pool))["last_error"]


async def test_unchanged_feed_counts_as_seen(pool, redis, source):
    await go(pool, redis, source, ship(1, 1, 1, datetime.now(UTC)))
    before = await pool.fetchval("SELECT last_seen FROM observations WHERE id='fake:1'")
    assert await go(pool, redis, source, error=NotModified()) == "unchanged"
    assert await pool.fetchval("SELECT last_seen FROM observations WHERE id='fake:1'") > before


async def test_removed_records_stay_removed(pool, redis, source):
    now = datetime.now(UTC)
    await go(pool, redis, source, ship(1, 1, 1, now))
    await pool.execute("UPDATE observations SET availability_status='removed' WHERE id='fake:1'")
    await go(pool, redis, source, ship(1, 1.5, 1, now + timedelta(seconds=1)))
    assert await pool.fetchval("SELECT availability_status FROM observations WHERE id='fake:1'") == "removed"
    await pool.execute("INSERT INTO blocklist (kind,value,reason,created_by) VALUES ('observation','fake:9','test','t')")
    async with pool.acquire() as c:
        assert "fake:9" in await store.blocked_ids(c, "fake")
    await go(pool, redis, source, ship(9, 1, 1, now))
    assert not await pool.fetchval("SELECT 1 FROM observations WHERE id='fake:9'")


async def test_two_workers_never_claim_the_same_source(pool, source):
    import asyncio
    await pool.execute("UPDATE source_health SET next_run_at = now() + interval '1 day'")
    await pool.execute("UPDATE source_health SET next_run_at = now() - interval '1 minute' WHERE source_id='fake'")
    got = await asyncio.gather(*(pool.fetch(scheduler.CLAIM, 5, 600.0) for _ in range(6)))
    assert sum(len(g) for g in got) == 1


async def test_daily_budget_and_host_spacing(redis):
    import time
    ctx = Context({"id": "b", "config": {}, "daily_budget": 2, "allowed_hosts": []}, None, redis)
    await ctx._spend_budget()
    await ctx._spend_budget()
    with pytest.raises(BudgetExhausted) as e:
        await ctx._spend_budget()
    assert 0 < e.value.retry_after <= 86400
    acquire, t = host_limiter(redis, 80), time.monotonic()
    for _ in range(4):
        await acquire("h")
    assert time.monotonic() - t >= 0.22


async def test_migrations_and_audit_log(pool):
    from atlas_core.migrate import run_migrations
    async with pool.acquire() as c:
        assert await run_migrations(c) == []
        await c.execute("INSERT INTO audit_log (actor, action) VALUES ('t','t')")
        with pytest.raises(Exception, match="append-only"):
            await c.execute("DELETE FROM audit_log")
