import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from ..cache import cached_json, key_for
from ..queries import VISIBLE
from ..security import limit

router = APIRouter(tags=["search"], dependencies=[Depends(limit("search", 180))])
DECIMAL = re.compile(r"^\s*([+-]?\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])?\s*[,;\s]\s*([+-]?\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?\s*$", re.I)
DMS = re.compile(r"""^\s*(\d{1,2})[°\s]+(\d{1,2})['′\s]+(?:(\d{1,2}(?:\.\d+)?)["″\s]*)?([NS])[,\s]*
                     (\d{1,3})[°\s]+(\d{1,2})['′\s]+(?:(\d{1,2}(?:\.\d+)?)["″\s]*)?([EW])\s*$""", re.I | re.X)


def parse_coordinates(q: str) -> tuple[float, float] | None:
    if m := DECIMAL.match(q):
        lat, lon = float(m[1]), float(m[3])
        if (m[2] or "").upper() == "S":
            lat = -abs(lat)
        if (m[4] or "").upper() == "W":
            lon = -abs(lon)
    elif m := DMS.match(q):
        lat = int(m[1]) + int(m[2]) / 60 + float(m[3] or 0) / 3600
        lon = int(m[5]) + int(m[6]) / 60 + float(m[7] or 0) / 3600
        lat, lon = -lat if m[4].upper() == "S" else lat, -lon if m[8].upper() == "W" else lon
    else:
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


@router.get("/search", summary="Places, coordinates, airports, ports, vessels, cameras and sources")
async def search(request: Request, q: Annotated[str, Query(min_length=1, max_length=80)],
                 limit: Annotated[int, Query(ge=1, le=25)] = 10):
    q = re.sub(r"\s+", " ", q).strip()

    async def build():
        out = []
        if c := parse_coordinates(q):
            out.append({"kind": "coordinates", "name": f"{c[0]:.5f}, {c[1]:.5f}", "detail": "Go to coordinates",
                        "latitude": c[0], "longitude": c[1], "zoom": 11})
        if len(q) < 2:
            return {"query": q, "results": out}
        like = re.sub(r"([\\%_])", r"\\\1", q.lower())
        pool = request.app.state.pool
        places = await pool.fetch("""SELECT kind, name, country, latitude, longitude, population, bbox,
                   lower(ascii_name) LIKE $1 || '%' AS prefix FROM places
            WHERE lower(ascii_name) LIKE $1 || '%' OR ($3 AND ascii_name % $2)
            ORDER BY (lower(ascii_name) = $2) DESC, (kind='country') DESC, (lower(ascii_name) LIKE $1 || '%') DESC, population DESC LIMIT 6""",
                                  like, q.lower(), len(q) >= 4)
        found = [{"kind": p["kind"], "name": p["name"], "detail": p["country"] if p["kind"] == "city" else "Country",
                  "latitude": p["latitude"], "longitude": p["longitude"], "bbox": p["bbox"], "zoom": 10} for p in places]
        near = [f for f, p in zip(found, places, strict=True) if p["prefix"]]
        fuzzy = [f for f, p in zip(found, places, strict=True) if not p["prefix"]]
        obs = await pool.fetch(f"""
            WITH hit AS (
              (SELECT id, 0 AS r FROM observations WHERE codes @> ARRAY[upper($2)] LIMIT 12)
              UNION ALL
              (SELECT id, CASE WHEN lower(name) LIKE $1 || '%' THEN 1 ELSE 2 END FROM observations
               WHERE $3 AND name ILIKE '%' || $1 || '%' LIMIT 400))
            SELECT o.id, o.category, o.subcategory, o.name, o.latitude, o.longitude, o.codes, o.value_label,
                   o.metadata->>'municipality' AS town, o.metadata->>'country' AS country, o.metadata->>'locality' AS locality, min(h.r) AS r
            FROM hit h JOIN observations o USING (id) WHERE o.availability_status IN {VISIBLE} GROUP BY o.id
            ORDER BY min(h.r), array_position(ARRAY['large_airport','medium_airport','port','station'], o.subcategory) NULLS LAST, length(o.name)
            LIMIT $4""", like, q, len(q) >= 3, limit)
        hits = [{"kind": "observation", "id": r["id"], "category": r["category"], "subcategory": r["subcategory"], "name": r["name"],
                 "detail": ", ".join(x for x in (r["value_label"] if r["category"] == "aviation" and r["subcategory"].endswith("airport") else None,
                                                 r["town"], r["country"], r["locality"]) if x) or None,
                 "latitude": r["latitude"], "longitude": r["longitude"], "zoom": 12} for r in obs]
        src = await pool.fetch("""SELECT id, name, organization, coverage_bbox FROM sources
            WHERE name ILIKE '%' || $1 || '%' OR organization ILIKE '%' || $1 || '%' ORDER BY name LIMIT 3""", like)
        sourced = [{"kind": "source", "id": s["id"], "name": s["name"], "detail": s["organization"], "bbox": s["coverage_bbox"]} for s in src]
        # An exact code (JFK, EGLL, an MMSI) comes first, then names that start with the query, then looser matches.
        def rank(*wanted):
            return [h for h, r in zip(hits, obs, strict=True) if r["r"] in wanted]
        ranked = rank(0) + near + rank(1) + rank(2) if len(q) >= 3 else near + rank(0, 1, 2)
        if len(ranked) < 3:  # a likely typo
            ranked += fuzzy
        return {"query": q, "results": (out + ranked)[:limit + 3] + sourced}
    body, _ = await cached_json(request.app.state.redis, key_for("search", q.lower(), limit), 60, build)
    return Response(body, media_type="application/json")
