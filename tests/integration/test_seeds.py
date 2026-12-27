"""Offline start and demonstration mode."""

import httpx
from atlas_core import migrate
from atlas_core.config import get_settings
from atlas_ingest import runner


async def test_offline_start_has_real_reference_data(pool):
    async with pool.acquire() as c:
        await c.execute("DELETE FROM observations")
        await c.execute("UPDATE source_health SET last_success_at = NULL")
        n = await migrate.seed_reference(c)
        assert n > 5000 and await migrate.seed_reference(c) == 0
        r = await c.fetchrow("SELECT * FROM observations WHERE codes @> '{JFK}'")
        assert r["metadata"]["bundled_snapshot"] and r["subcategory"] == "large_airport"
        assert await c.fetchval("SELECT count(*) FROM observations WHERE source_type <> 'static_location'") == 0  # nothing pretends to be live


async def test_demo_records_are_always_labelled(pool, redis, monkeypatch):
    monkeypatch.setattr(get_settings(), "seed_demo", True)
    async with pool.acquire() as c:
        await migrate.sync_registry(c)
    source = dict(await pool.fetchrow("SELECT * FROM sources WHERE id='demo'"))
    assert await runner.run_source(pool, redis, None, source) == "ok"
    rows = await pool.fetch("SELECT * FROM observations WHERE source_id='demo'")
    assert rows and all(r["availability_status"] == "demo" and r["name"].startswith("DEMO") and r["metadata"]["notice"] for r in rows)
    from atlas_api.main import app
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/api/v1") as http:
        d = (await http.get("/observations/viewport", params={"bbox": "-180,-85,180,85", "sources": "demo", "zoom": 14})).json()
        assert {f["properties"]["freshness"] for f in d["features"]} == {"demo"}
    await pool.execute("DELETE FROM sources WHERE id='demo'")
