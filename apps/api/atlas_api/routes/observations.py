import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from atlas_core.config import get_settings
from atlas_core.freshness import freshness
from atlas_core.orbits import ground_track, satrec
from atlas_core.registry import CATEGORIES
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ..cache import cached_json, key_for
from ..queries import FIELDS, VISIBLE, Viewport, feature, viewport
from ..security import limit

router = APIRouter(tags=["observations"], dependencies=[Depends(limit("api"))])
ObservationId = Annotated[str, Query(pattern=r"^[a-z0-9_]+:[A-Za-z0-9._-]{1,120}$")]


def csv_list(value: str | None, cap: int = 40) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()][:cap]


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    try:
        w, s, e, n = (float(x) for x in value.split(","))
    except ValueError:
        raise HTTPException(422, "bbox must be west,south,east,north") from None
    if not all(map(math.isfinite, (w, s, e, n))) or not (-90 <= s < n <= 90) or abs(w) > 540 or abs(e) > 540 or w == e:
        raise HTTPException(422, "bbox is out of range")
    return w, s, e, n


def utc(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(422, f"{name} needs a time zone, for example 2026-01-31T12:00:00Z")
    return value.astimezone(UTC)


def build_viewport(
    bbox: Annotated[str, Query(description="west,south,east,north. West may exceed east across the antimeridian.")],
    zoom: Annotated[float, Query(ge=0, le=24)] = 2,
    categories: Annotated[str | None, Query(description="Comma separated. Default: all.")] = None,
    hidden: Annotated[str | None, Query(description="Comma separated category.subcategory pairs to leave out.")] = None,
    sources: str | None = None,
    since: Annotated[datetime | None, Query(description="Only observations made at or after this time.")] = None,
    until: datetime | None = None,
    at: Annotated[datetime | None, Query(description="Replay recorded positions as of this time.")] = None,
    cluster: bool = True,
    limit: Annotated[int, Query(ge=1, le=5000)] = 2000,
) -> Viewport:
    cats = csv_list(categories) if categories is not None else list(CATEGORIES)
    if bad := set(cats) - set(CATEGORIES):
        raise HTTPException(422, f"unknown categories: {', '.join(sorted(bad))[:100]}")
    at = utc(at, "at")
    if at:
        now = datetime.now(UTC)
        if at > now + timedelta(minutes=1):
            raise HTTPException(422, "at is in the future")
        if at < now - timedelta(hours=get_settings().track_retention_hours):
            raise HTTPException(422, f"history is kept for {get_settings().track_retention_hours} hours")
    return Viewport(*parse_bbox(bbox), zoom, cats, sorted(csv_list(hidden)), sorted(csv_list(sources)), utc(since, "since"),
                    utc(until, "until"), at, min(limit, get_settings().max_features), cluster)


@router.get("/observations/viewport", summary="Clustered or individual observations for a map view, as GeoJSON")
async def get_viewport(request: Request, v: Annotated[Viewport, Depends(build_viewport)]):
    async def build():
        async with request.app.state.pool.acquire() as conn:
            return await viewport(conn, v)
    body, hit = await cached_json(request.app.state.redis, key_for("viewport", v.__dict__), 120 if v.at else 10, build)
    return Response(body, media_type="application/geo+json", headers={"X-Cache": "hit" if hit else "miss", "Cache-Control": "private, max-age=5"})


@router.get("/observations", summary="Page through observations as GeoJSON")
async def list_observations(
    request: Request, bbox: str | None = None, categories: str | None = None, sources: str | None = None,
    since: datetime | None = None, until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    cursor: Annotated[str | None, Query(max_length=180, description="`next_cursor` from the previous page.")] = None,
):
    v = build_viewport(bbox or "-180,-90,180,90", 0, categories, None, sources, since, until, None, False, limit)
    from ..queries import _where
    w = _where(v, v.categories)
    w.parts.append(f"o.availability_status IN {VISIBLE}")
    if cursor:
        w.parts.append(f"o.id > {w.arg(cursor)}")
    rows = await request.app.state.pool.fetch(
        f"SELECT {FIELDS} FROM observations o WHERE {w.sql()} ORDER BY o.id LIMIT {w.arg(limit + 1)}", *w.args)
    now = datetime.now(UTC)
    return {"type": "FeatureCollection", "features": [feature(r, now) for r in rows[:limit]],
            "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}


async def load(request: Request, observation_id: str):
    r = await request.app.state.pool.fetchrow("""SELECT o.*, s.name AS source_name, s.organization, s.homepage, s.license_name, s.license_url,
        s.attribution_text, s.attribution_url AS source_attribution_url, s.media_policy, s.notes AS source_notes, s.category AS source_category,
        s.allowed_hosts, h.state AS source_state, h.last_success_at FROM observations o JOIN sources s ON s.id = o.source_id
        LEFT JOIN source_health h ON h.source_id = s.id WHERE o.id = $1 AND o.availability_status <> 'removed'""", observation_id)
    if not r:
        raise HTTPException(404, "Observation not found")
    return r


def public_media(r) -> list[dict]:
    """Media the source's permissions allow, addressed so the browser never supplies an upstream URL."""
    out = []
    for i, m in enumerate(r["metadata"].get("media", [])):
        item = {k: m[k] for k in ("kind", "label", "refresh_sec", "observed_at") if m.get(k) is not None}
        if m["kind"] == "link":
            item |= {"delivery": "link", "src": m["url"]}
        elif r["media_policy"] not in ("proxy", "direct"):
            continue
        elif m["kind"] == "snapshot" and r["media_policy"] == "proxy":
            item |= {"delivery": "proxy", "src": f"/api/v1/media/{r['id']}/{i}"}
        else:
            item |= {"delivery": "direct", "src": m["url"]}
        out.append(item)
    return out


@router.get("/observations/{observation_id}", summary="One observation with provenance and licence")
async def get_observation(request: Request, observation_id: str):
    r = await load(request, observation_id)
    meta = {k: v for k, v in r["metadata"].items() if k not in ("media", "omm")}
    return {
        "id": r["id"], "source_id": r["source_id"], "source_type": r["source_type"], "category": r["category"],
        "subcategory": r["subcategory"], "subcategory_label": CATEGORIES[r["category"]]["subcategories"].get(r["subcategory"]),
        "name": r["name"], "latitude": r["latitude"], "longitude": r["longitude"], "heading": r["heading"], "altitude": r["altitude"],
        "observed_at": r["observed_at"], "last_seen": r["last_seen"], "refresh_interval_sec": r["refresh_interval_sec"],
        "attribution_url": r["attribution_url"], "license_tier": r["license_tier"], "availability_status": r["availability_status"],
        "freshness": freshness(r["source_type"], r["category"], r["observed_at"], r["refresh_interval_sec"], r["availability_status"]),
        "metadata": meta, "media": public_media(r), "has_track": r["source_type"] == "track",
        "source": {"id": r["source_id"], "name": r["source_name"], "organization": r["organization"], "homepage": r["homepage"],
                   "license_name": r["license_name"], "license_url": r["license_url"], "attribution_text": r["attribution_text"],
                   "attribution_url": r["source_attribution_url"], "notes": r["source_notes"], "state": r["source_state"],
                   "last_success_at": r["last_success_at"]}}


@router.get("/tracks/{observation_id}", tags=["tracks"], summary="Recorded track, or a computed orbit for satellites")
async def get_track(request: Request, observation_id: str, hours: Annotated[float, Query(gt=0, le=168)] = 6,
                    at: datetime | None = None):
    r = await load(request, observation_id)
    if r["source_type"] != "track":
        raise HTTPException(404, "This observation has no track")
    centre = utc(at, "at") or datetime.now(UTC)
    kind: Literal["recorded", "estimated"] = "recorded"
    if r["category"] == "satellite":
        e = await request.app.state.pool.fetchrow("SELECT epoch, omm FROM orbital_elements WHERE observation_id=$1", observation_id)
        if not e:
            raise HTTPException(404, "No orbital elements for this satellite")
        period = float(r["metadata"].get("period_min") or 95)
        span = min(period, 1440)
        points, kind = ground_track(satrec(e["omm"]), centre, int(span / 2), int(span), max(30, int(span * 60 / 180))), "estimated"
    else:
        rows = await request.app.state.pool.fetch("""SELECT observed_at, latitude, longitude, altitude, heading, speed, data FROM (
            SELECT * FROM track_points WHERE observation_id=$1 AND observed_at > $2 AND observed_at <= $3
            ORDER BY observed_at DESC LIMIT 3000) t ORDER BY observed_at""", observation_id, centre - timedelta(hours=hours), centre)
        points = [dict(p) for p in rows]
    return {"id": observation_id, "kind": kind, "points": points, "retention_hours": get_settings().track_retention_hours,
            "gap_sec": max((r["refresh_interval_sec"] or 600) * 3, 900)}


@router.get("/timeline", tags=["tracks"], summary="Where recorded history exists, per category")
async def timeline(request: Request, hours: Annotated[int, Query(ge=1, le=168)] = 24):
    hours = min(hours, get_settings().track_retention_hours)
    bucket = 300 if hours <= 6 else 900

    async def build():
        rows = await request.app.state.pool.fetch("""SELECT o.category, extract(epoch FROM p.observed_at)::bigint / $2 * $2 AS t, count(*) AS n
            FROM track_points p JOIN observations o ON o.id = p.observation_id
            WHERE p.observed_at > now() - make_interval(hours => $1) AND p.observed_at <= now() AND o.availability_status <> 'removed'
            GROUP BY 1, 2 ORDER BY 2""", hours, bucket)
        out: dict[str, list] = {}
        for r in rows:
            out.setdefault(r["category"], []).append([r["t"], r["n"]])
        return {"hours": hours, "bucket_sec": bucket, "generated_at": datetime.now(UTC), "categories": out,
                "retention_hours": get_settings().track_retention_hours, "no_history": ["traffic_camera", "webcam"], "computed": ["satellite"]}
    body, _ = await cached_json(request.app.state.redis, key_for("timeline", hours), 60, build)
    return Response(body, media_type="application/json")
