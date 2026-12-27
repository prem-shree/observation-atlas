"""Bulk upsert, change detection and track recording."""

from datetime import datetime, timedelta

import asyncpg

from .adapters import Adapter
from .model import Observation

COLS = ("id", "source_id", "source_type", "category", "subcategory", "name", "latitude", "longitude", "heading", "altitude",
        "observed_at", "last_seen", "refresh_interval_sec", "attribution_url", "license_tier", "availability_status", "codes",
        "value_label", "metadata")
CHUNK = 10_000


async def upsert(conn: asyncpg.Connection, source: dict, spec: Adapter, items: list[Observation], now: datetime) -> int:
    """Store one run atomically. Returns the number of rows written."""
    sid = source["id"]
    async with conn.transaction():
        await conn.execute("CREATE TEMP TABLE batch (LIKE observations INCLUDING DEFAULTS) ON COMMIT DROP")
        await conn.execute("ALTER TABLE batch DROP COLUMN geom, DROP COLUMN mx, DROP COLUMN my, ADD COLUMN speed double precision")
        for i in range(0, len(items), CHUNK):
            await conn.copy_records_to_table("batch", columns=[*COLS, "speed"], records=[
                (f"{sid}:{o.native_id}", sid, o.source_type, o.category, o.subcategory, o.name, o.latitude, o.longitude, o.heading,
                 o.altitude, o.observed_at, now, o.refresh_interval_sec, o.attribution_url, source["license_tier"],
                 o.availability_status, o.codes, o.value_label, o.metadata, o.speed) for o in items[i:i + CHUNK]])
        updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in COLS if c not in ("id", "source_id", "availability_status"))
        # Never overwrite newer data with older, and never bring back a record that was taken down.
        tag = await conn.execute(f"""
            INSERT INTO observations ({', '.join(COLS)}) SELECT {', '.join(COLS)} FROM batch
            ON CONFLICT (id) DO UPDATE SET {updates}, updated_at = now(),
              availability_status = CASE WHEN observations.availability_status = 'removed' THEN 'removed'
                                         ELSE EXCLUDED.availability_status END
            WHERE observations.observed_at IS NULL OR EXCLUDED.observed_at IS NULL
               OR EXCLUDED.observed_at >= observations.observed_at""")
        if spec.history:
            # Keep a point when the object moved about 100 m, or every 10 minutes; one row per distinct report.
            await conn.execute("""
                WITH fresh AS (
                  SELECT b.* FROM batch b JOIN observations o USING (id)
                  WHERE b.observed_at IS NOT NULL AND o.availability_status <> 'removed' AND (o.track_at IS NULL OR (
                    b.observed_at > o.track_at AND (b.observed_at >= o.track_at + interval '10 minutes'
                      OR abs(b.latitude - o.track_lat) > 0.0009
                      OR abs(b.longitude - o.track_lon) * cos(radians(b.latitude)) > 0.0009)))
                ), ins AS (
                  INSERT INTO track_points (observation_id, observed_at, latitude, longitude, altitude, heading, speed, data)
                  SELECT id, observed_at, latitude, longitude, altitude, heading, speed, metadata->'readings' FROM fresh
                  ON CONFLICT DO NOTHING
                )
                UPDATE observations o SET track_at = f.observed_at, track_lat = f.latitude, track_lon = f.longitude
                FROM fresh f WHERE o.id = f.id""")
        if spec.complete:
            await conn.execute("""UPDATE observations SET availability_status = 'unavailable', updated_at = now()
                WHERE source_id = $1 AND last_seen < $2 AND availability_status IN ('available', 'offline')""", sid, now)
        if any(o.metadata.get("omm") for o in items):
            await conn.execute("""INSERT INTO orbital_elements (observation_id, norad_id, epoch, omm)
                SELECT id, (metadata->>'norad_id')::int, (metadata->>'elements_epoch')::timestamptz, metadata->'omm' FROM batch
                ON CONFLICT (observation_id) DO UPDATE SET epoch = EXCLUDED.epoch, omm = EXCLUDED.omm""")
            await conn.execute("UPDATE observations SET metadata = metadata - 'omm' WHERE source_id = $1", sid)
        return int(tag.split()[-1])


async def expire(conn: asyncpg.Connection, source_id: str, seconds: int, now: datetime) -> None:
    await conn.execute("""UPDATE observations SET availability_status = 'expired', updated_at = now()
        WHERE source_id = $1 AND observed_at < $2 AND availability_status IN ('available','offline')""",
                       source_id, now - timedelta(seconds=seconds))


async def blocked_ids(conn: asyncpg.Connection, source_id: str) -> set[str]:
    rows = await conn.fetch("SELECT value FROM blocklist WHERE kind='observation' AND value LIKE $1 || ':%'", source_id)
    return {r["value"] for r in rows}
