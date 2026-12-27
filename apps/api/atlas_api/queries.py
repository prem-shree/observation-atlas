"""Viewport queries: filtering, server-side clustering and historical replay."""

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import asyncpg
from atlas_core.freshness import freshness
from atlas_core.orbits import MAX_ELEMENT_AGE, bearing, position, satrec
from atlas_core.registry import CATEGORIES

VISIBLE = "('available','offline','demo')"
CELL_PX = 76           # cluster cell size in screen pixels at the requested zoom
CELL_PX_WORLD = 100    # wider below zoom 4, where a crowded map says less
EXACT_BELOW = 400      # fewer matches than this are returned individually
NO_CLUSTER_ZOOM = 13.5
REPLAY_WINDOW = {"aviation": 1200, "maritime": 1800, "weather": 7200}  # how old a recorded point may be at time T
CLUSTERED = [c for c in CATEGORIES if c != "satellite"]


@dataclass
class Viewport:
    west: float
    south: float
    east: float
    north: float
    zoom: float
    categories: list[str]
    hidden: list[str] = field(default_factory=list)  # "category.subcategory" switched off
    sources: list[str] = field(default_factory=list)
    since: datetime | None = None
    until: datetime | None = None
    at: datetime | None = None
    limit: int = 2000
    cluster: bool = True

    def boxes(self) -> list[tuple[float, float, float, float]]:
        """Split a view that crosses the antimeridian."""
        if self.east - self.west >= 360:
            return [(-180, self.south, 180, self.north)]
        w, e = (self.west + 540) % 360 - 180, (self.east + 540) % 360 - 180
        if e == -180:
            e = 180
        return [(w, self.south, e, self.north)] if w <= e else [(w, self.south, 180, self.north), (-180, self.south, e, self.north)]


class Where:
    def __init__(self):
        self.args, self.parts = [], []

    def arg(self, value) -> str:
        self.args.append(value)
        return f"${len(self.args)}"

    def sql(self) -> str:
        return " AND ".join(self.parts) or "true"


def _where(v: Viewport, categories: list[str], alias: str = "o", geom: str | None = None, times: bool = True) -> Where:
    w = Where()
    boxes = " OR ".join(
        f"{geom or alias + '.geom'} && ST_MakeEnvelope({', '.join(w.arg(float(c)) for c in b)}, 4326)" for b in v.boxes())
    w.parts.append(f"({boxes})")
    w.parts.append(f"{alias}.category = ANY({w.arg(categories)}::text[])")
    if v.hidden:
        w.parts.append(f"NOT ({alias}.category || '.' || {alias}.subcategory = ANY({w.arg(v.hidden)}::text[]))")
    if v.sources:
        w.parts.append(f"{alias}.source_id = ANY({w.arg(v.sources)}::text[])")
    if times and v.since:
        w.parts.append(f"{alias}.observed_at >= {w.arg(v.since)}")
    if times and v.until:
        w.parts.append(f"{alias}.observed_at <= {w.arg(v.until)}")
    return w


FIELDS = ("o.id, o.source_type, o.category, o.subcategory, o.name, o.latitude, o.longitude, o.heading, o.observed_at, "
          "o.refresh_interval_sec, o.availability_status, o.value_label")


def feature(r, now: datetime, replay: bool = False) -> dict:
    return {"type": "Feature", "id": r["id"], "geometry": {"type": "Point", "coordinates": [round(r["longitude"], 5), round(r["latitude"], 5)]},
            "properties": {
                "id": r["id"], "category": r["category"], "subcategory": r["subcategory"], "name": r["name"],
                "source_type": r["source_type"], "heading": r["heading"], "value": r["value_label"],
                "observed_at": r["observed_at"], "status": r["availability_status"],
                "freshness": "historical" if replay and r["category"] != "satellite" and r["source_type"] != "static_location" else
                freshness(r["source_type"], r["category"], r["observed_at"], r["refresh_interval_sec"], r["availability_status"], now)}}


async def _replay_cte(v: Viewport, w: Where) -> str:
    """The newest recorded point at or before T for each moving object, plus fixed reference sites."""
    at = w.arg(v.at)
    windows = " ".join(f"WHEN '{c}' THEN {s}" for c, s in REPLAY_WINDOW.items())
    return f"""src AS MATERIALIZED (
      SELECT o.id, o.source_id, o.source_type, o.category, o.subcategory, o.name, p.latitude, p.longitude, p.heading, p.observed_at,
        o.refresh_interval_sec, CASE WHEN o.availability_status='demo' THEN 'demo' ELSE 'available' END AS availability_status,
        CASE WHEN o.category='weather' AND p.data ? 'temperature_c' THEN round((p.data->>'temperature_c')::numeric)::text || '°'
             WHEN o.category='weather' THEN NULL ELSE o.value_label END AS value_label,
        ST_SetSRID(ST_MakePoint(p.longitude, p.latitude), 4326) AS geom, (p.longitude + 180) / 360 AS mx,
        0.5 - ln(tan(pi()/4 + radians(greatest(-85.05, least(85.05, p.latitude)))/2)) / (2*pi()) AS my
      FROM (SELECT DISTINCT ON (observation_id) * FROM track_points
            WHERE observed_at <= {at} AND observed_at > {at}::timestamptz - interval '2 hours'
            ORDER BY observation_id, observed_at DESC) p
      JOIN observations o ON o.id = p.observation_id
      WHERE o.availability_status <> 'removed' AND p.observed_at > {at}::timestamptz - make_interval(secs => CASE o.category {windows} ELSE 1800 END)
      UNION ALL
      SELECT o.id, o.source_id, o.source_type, o.category, o.subcategory, o.name, o.latitude, o.longitude, o.heading, o.observed_at,
        o.refresh_interval_sec, o.availability_status, o.value_label, o.geom, o.mx, o.my
      FROM observations o WHERE o.source_type = 'static_location' AND o.availability_status IN {VISIBLE})"""


async def _satellites(conn: asyncpg.Connection, v: Viewport, now: datetime) -> list[dict]:
    if "satellite" not in v.categories or (v.since and v.since > now):
        return []
    when = v.at or now
    full = Viewport(-180, -90, 180, 90, v.zoom, ["satellite"], v.hidden, v.sources)
    w = _where(full, ["satellite"], times=False)
    if not v.at:
        box = _where(v, ["satellite"], times=False)
        rows = await conn.fetch(f"SELECT {FIELDS} FROM observations o WHERE {box.sql()} AND o.availability_status IN {VISIBLE}", *box.args)
        return [feature(r, now) for r in rows]
    out = []
    rows = await conn.fetch(f"""SELECT {FIELDS}, e.omm, e.epoch FROM observations o JOIN orbital_elements e ON e.observation_id = o.id
        WHERE {w.sql()} AND o.availability_status IN {VISIBLE}""", *w.args)
    for r in rows:
        if abs(when - r["epoch"]) > MAX_ELEMENT_AGE:
            continue
        sat = satrec(r["omm"])
        a, b = position(sat, when), position(sat, when + timedelta(seconds=10))
        if a and b and any(s <= a[0] <= n and x <= a[1] <= y for x, s, y, n in v.boxes()):
            d = dict(r) | {"latitude": a[0], "longitude": a[1], "heading": bearing(a[0], a[1], b[0], b[1]), "observed_at": when}
            out.append(feature(d, now, True))
    return out


async def viewport(conn: asyncpg.Connection, v: Viewport) -> dict:
    now = datetime.now(UTC)
    cats = [c for c in v.categories if c in CLUSTERED]
    unavailable = []
    if v.at:
        # Imagery is never archived, so cameras have no past to show.
        unavailable = [c for c in cats if c in ("traffic_camera", "webcam")]
        cats = [c for c in cats if c not in unavailable]
    sats = await _satellites(conn, v, now)
    counts: dict[str, int] = {"satellite": len(sats)} if sats else {}
    features, total, clustered = [], 0, False
    if cats:
        w = _where(v, cats, times=not v.at)
        if v.at:
            cte = await _replay_cte(v, w)
        else:
            w.parts.append(f"o.availability_status IN {VISIBLE}")
            cte = "src AS NOT MATERIALIZED (SELECT * FROM observations)"
        for r in await conn.fetch(f"WITH {cte} SELECT o.category, count(*) AS n FROM src o WHERE {w.sql()} GROUP BY 1", *w.args):
            counts[r["category"]] = r["n"]
            total += r["n"]
        if total:
            clustered = v.cluster and total > EXACT_BELOW and v.zoom < NO_CLUSTER_ZOOM
            if clustered:
                features = await _clusters(conn, v, w, cte, cats, now)
            else:
                rows = await conn.fetch(f"WITH {cte} SELECT {FIELDS} FROM src o WHERE {w.sql()} ORDER BY o.id LIMIT {w.arg(v.limit)}", *w.args)
                features = [feature(r, now, bool(v.at)) for r in rows]
    returned = len(features)
    return {"type": "FeatureCollection", "features": features + sats, "meta": {
        "total": total + len(sats), "counts": counts, "clustered": clustered, "truncated": not clustered and total > returned,
        "generated_at": now, "at": v.at, "no_history": unavailable}}


async def _clusters(conn, v: Viewport, w: Where, cte: str, cats: list[str], now: datetime) -> list[dict]:
    # World width in pixels is 512 * 2^zoom, matching MapLibre.
    scale = w.arg(512 * 2 ** math.floor(v.zoom) / (CELL_PX if v.zoom >= 4 else CELL_PX_WORLD))
    per_cat = ", ".join(f"count(*) FILTER (WHERE o.category='{c}') AS {c}" for c in cats)
    rows = await conn.fetch(f"""WITH {cte}
          SELECT floor(o.mx * {scale})::int AS cx, floor(o.my * {scale})::int AS cy, count(*) AS n, avg(o.longitude) AS lon,
                 avg(o.latitude) AS lat, min(o.id) AS one, {per_cat}
          FROM src o WHERE {w.sql()} GROUP BY 1, 2 ORDER BY n DESC LIMIT {w.arg(v.limit)}""", *w.args)
    # Cells holding one record show the record itself.
    alone = Where()
    ids = alone.arg([r["one"] for r in rows if r["n"] == 1])
    if v.at:
        cte = await _replay_cte(v, alone)
    singles = {r["id"]: r for r in await conn.fetch(f"WITH {cte} SELECT {FIELDS} FROM src o WHERE o.id = ANY({ids}::text[])", *alone.args)}
    out = []
    for r in rows:
        if r["n"] == 1 and (single := singles.get(r["one"])):
            out.append(feature(single, now, bool(v.at)))
            continue
        out.append({"type": "Feature", "id": f"cluster:{r['cx']}:{r['cy']}", "geometry": {
            "type": "Point", "coordinates": [round(r["lon"], 5), round(r["lat"], 5)]}, "properties": {
                "cluster": True, "count": r["n"], "mix": {c: r[c] for c in cats if r[c]}}})
    return out
