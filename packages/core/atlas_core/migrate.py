"""Apply SQL migrations, sync the source registry and load bundled seeds. Safe to run repeatedly."""

import asyncio
import csv
import gzip
import hashlib
import io
import logging
from datetime import datetime

import asyncpg

from . import jsonx
from .config import get_settings
from .db import _init, audit
from .logging import setup_logging
from .registry import DEMO_SOURCE, REJECTED, SOURCES, Source

log = logging.getLogger("atlas.migrate")
LOCK = 727_001


async def run_migrations(conn: asyncpg.Connection) -> list[str]:
    await conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())""")
    done = {r["version"]: r["checksum"] for r in await conn.fetch("SELECT version, checksum FROM schema_migrations")}
    applied = []
    for path in sorted(get_settings().migrations_dir.glob("*.sql")):
        sql = path.read_text()
        checksum = hashlib.sha256(sql.encode()).hexdigest()
        if path.stem in done:
            if done[path.stem] != checksum:
                raise RuntimeError(f"migration {path.name} changed after it was applied; add a new migration instead")
            continue
        async with conn.transaction():
            await conn.execute(sql)
            await conn.execute("INSERT INTO schema_migrations (version, checksum) VALUES ($1,$2)", path.stem, checksum)
        applied.append(path.stem)
        log.info("migration applied", extra={"f": {"version": path.stem}})
    return applied


async def upsert_source(conn: asyncpg.Connection, src: Source) -> None:
    row = src.row()
    cols = list(row)
    # enabled and interval_sec belong to the administrator once the source exists.
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols if c not in ("id", "enabled", "interval_sec"))
    await conn.execute(
        f"""INSERT INTO sources ({', '.join(cols)}) VALUES ({', '.join(f'${i + 1}' for i in range(len(cols)))})
            ON CONFLICT (id) DO UPDATE SET {updates},
              interval_sec = greatest(sources.interval_sec, EXCLUDED.min_interval_sec), updated_at = now()
            WHERE sources.managed""", *row.values())
    await conn.execute("INSERT INTO source_health (source_id) VALUES ($1) ON CONFLICT DO NOTHING", src.id)
    decision = ("approved_credentials_required" if src.required_env else
                "approved_metadata_only" if src.media_policy == "link_only" else "approved")
    await conn.execute(
        """INSERT INTO source_reviews (source_id, name, decision, basis, terms_url, reviewer)
           VALUES ($1,$2,$3,$4,$5,'registry') ON CONFLICT DO NOTHING""",
        src.id, src.name, decision, src.review, src.terms_url)


async def sync_registry(conn: asyncpg.Connection) -> None:
    removed = {r["value"] for r in await conn.fetch("SELECT value FROM blocklist WHERE kind='source'")}
    sources = [*SOURCES, *([DEMO_SOURCE] if get_settings().seed_demo else [])]
    for src in sources:
        if src.id not in removed:
            await upsert_source(conn, src)
    for sid, name, basis, url in REJECTED:
        await conn.execute(
            """INSERT INTO source_reviews (source_id, name, decision, basis, terms_url, reviewer)
               VALUES ($1,$2,'rejected',$3,$4,'registry') ON CONFLICT DO NOTHING""", sid, name, basis, url)


async def seed_places(conn: asyncpg.Connection) -> int:
    if await conn.fetchval("SELECT count(*) FROM places"):
        return 0
    path = get_settings().seeds_dir / "places.csv.gz"
    if not path.exists():
        log.warning("place seed missing", extra={"f": {"path": str(path)}})
        return 0
    rows = []
    with gzip.open(path, "rb") as fh:
        for r in csv.DictReader(io.TextIOWrapper(fh, "utf-8")):
            bbox = [float(x) for x in r["bbox"].split()] if r["bbox"] else None
            rows.append((int(r["id"]), r["kind"], r["name"], r["ascii_name"], r["country"] or None,
                         float(r["latitude"]), float(r["longitude"]), int(r["population"]), bbox))
    await conn.copy_records_to_table("places", records=rows, columns=[
        "id", "kind", "name", "ascii_name", "country", "latitude", "longitude", "population", "bbox"])
    return len(rows)


async def seed_reference(conn: asyncpg.Connection) -> int:
    """Bundled airports and ports, only for sources that have never delivered anything."""
    path = get_settings().seeds_dir / "reference.jsonl.gz"
    if not path.exists():
        return 0
    with gzip.open(path, "rb") as fh:
        head, *lines = [jsonx.loads(line) for line in fh.read().splitlines()]
    taken = datetime.fromisoformat(head["snapshot"])
    wanted = {r["id"] for r in await conn.fetch("""SELECT s.id FROM sources s JOIN source_health h ON h.source_id = s.id
        WHERE h.last_success_at IS NULL AND NOT EXISTS (SELECT 1 FROM observations o WHERE o.source_id = s.id)""")}
    tiers = {s.id: s.license_tier for s in SOURCES}
    # last_seen is the day the snapshot was taken, so its age is visible.
    rows = [(r["id"], r["source_id"], "static_location", r["category"], r["subcategory"], r["name"], r["latitude"], r["longitude"], r["altitude"], taken,
             r["attribution_url"], tiers[r["source_id"]], r["codes"], r["value_label"], r["metadata"] | {"bundled_snapshot": taken.date().isoformat()})
            for r in lines if r["source_id"] in wanted]
    await conn.copy_records_to_table("observations", records=rows, columns=[
        "id", "source_id", "source_type", "category", "subcategory", "name", "latitude", "longitude", "altitude", "last_seen",
        "attribution_url", "license_tier", "codes", "value_label", "metadata"])
    return len(rows)


async def main() -> None:
    setup_logging(get_settings().log_level)
    conn = None
    for attempt in range(30):
        try:
            conn = await asyncpg.connect(get_settings().database_url)
            break
        except (OSError, asyncpg.PostgresError):
            if attempt == 29:
                raise
            await asyncio.sleep(1)
    await _init(conn)
    try:
        await conn.execute("SELECT pg_advisory_lock($1)", LOCK)
        applied = await run_migrations(conn)
        await sync_registry(conn)
        places = await seed_places(conn)
        reference = await seed_reference(conn)
        if applied:
            await audit(conn, "migrate", "schema.migrated", None, versions=applied)
        log.info("database ready", extra={"f": {"migrations": applied, "places": places, "reference": reference}})
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
