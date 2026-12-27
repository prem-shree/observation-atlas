"""Rebuild database/seeds/reference.jsonl.gz: a dated snapshot of public-domain airports and ports.

It gives a new deployment a usable map before, or without, its first successful ingestion.
The live adapters write the same ids, so the first real run replaces every row.
"""

import asyncio
import gzip
from datetime import UTC, datetime
from pathlib import Path

from atlas_core import jsonx
from atlas_core.net import GuardedClient
from atlas_core.registry import SOURCES_BY_ID
from atlas_ingest.adapters import ADAPTERS
from atlas_ingest.context import Context
from atlas_ingest.runner import normalise

OUT = Path(__file__).resolve().parents[1] / "database" / "seeds" / "reference.jsonl.gz"
KEEP = {"large_airport", "medium_airport", "port"}


class NoCache:
    async def get(self, *_):
        return None


async def main() -> None:
    client, now, lines = GuardedClient(), datetime.now(UTC).replace(microsecond=0), []
    for sid in ("ourairports", "natural_earth_ports"):
        ctx = Context(SOURCES_BY_ID[sid].row(), client, NoCache())
        good, _, _ = normalise(await ADAPTERS[SOURCES_BY_ID[sid].adapter].fetch(ctx), set(), sid, now)
        lines += [jsonx.dumps({"id": f"{sid}:{o.native_id}", "source_id": sid, "category": o.category, "subcategory": o.subcategory, "name": o.name,
                                "latitude": round(o.latitude, 6), "longitude": round(o.longitude, 6), "altitude": o.altitude and round(o.altitude, 1),
                                "attribution_url": o.attribution_url, "codes": o.codes, "value_label": o.value_label, "metadata": o.metadata})
                  for o in sorted(good, key=lambda o: o.native_id) if o.subcategory in KEEP]
    await client.aclose()
    with gzip.GzipFile(OUT, "wb", mtime=0) as fh:
        fh.write(b"\n".join([jsonx.dumps({"snapshot": now.isoformat()}), *lines]))
    print(len(lines), "records,", OUT.stat().st_size, "bytes")


asyncio.run(main())
