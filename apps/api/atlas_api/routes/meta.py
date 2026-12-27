from datetime import UTC, datetime
from typing import Annotated

from atlas_core.db import audit
from atlas_core.registry import CATEGORIES
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..cache import cached_json, key_for
from ..security import enforce, limit

router = APIRouter(tags=["sources"], dependencies=[Depends(limit("api"))])
PUBLIC = """s.id, s.name, s.organization, s.category, s.homepage, s.api_endpoint, s.docs_url, s.auth, s.license_name, s.license_url, s.license_tier,
  s.terms_url, s.attribution_text, s.attribution_url, s.rate_limit, s.update_frequency, s.coverage, s.coverage_bbox, s.data_format,
  s.redistribution, s.media_policy, s.interval_sec, s.enabled, s.notes, h.state, h.last_success_at, h.last_records"""


def source_state(r) -> str:
    return "disabled" if not r["enabled"] else (r["state"] or "pending")


@router.get("/sources", summary="Every registered source with licence, limits and health")
async def sources(request: Request):
    async def build():
        rows = await request.app.state.pool.fetch(f"""SELECT {PUBLIC}, (SELECT count(*) FROM observations o WHERE o.source_id=s.id
            AND o.availability_status IN ('available','offline','demo')) AS observations
            FROM sources s LEFT JOIN source_health h ON h.source_id=s.id ORDER BY s.category, s.name""")
        reviews = await request.app.state.pool.fetch(
            "SELECT source_id, name, decision, basis, terms_url, reviewed_at FROM source_reviews WHERE decision IN ('rejected','removed') ORDER BY name")
        return {"sources": [dict(r) | {"state": source_state(r)} for r in rows], "not_included": [dict(r) for r in reviews]}
    body, _ = await cached_json(request.app.state.redis, key_for("sources"), 15, build)
    return Response(body, media_type="application/json")


@router.get("/sources/{source_id}")
async def source(request: Request, source_id: str):
    r = await request.app.state.pool.fetchrow(
        f"SELECT {PUBLIC} FROM sources s LEFT JOIN source_health h ON h.source_id=s.id WHERE s.id=$1", source_id)
    if not r:
        raise HTTPException(404, "Source not found")
    reviews = await request.app.state.pool.fetch(
        "SELECT decision, basis, terms_url, reviewed_at FROM source_reviews WHERE source_id=$1 ORDER BY reviewed_at", source_id)
    return dict(r) | {"state": source_state(r), "reviews": [dict(x) for x in reviews]}


@router.get("/categories", summary="Layers with counts and source health")
async def categories(request: Request):
    async def build():
        counts: dict[str, dict[str, int]] = {}
        latest: dict[str, datetime] = {}
        for r in await request.app.state.pool.fetch("""SELECT category, subcategory, count(*) AS n, max(observed_at) AS latest FROM observations
                WHERE availability_status IN ('available','offline','demo') GROUP BY 1, 2"""):
            counts.setdefault(r["category"], {})[r["subcategory"]] = r["n"]
            if r["latest"] and (r["category"] not in latest or r["latest"] > latest[r["category"]]):
                latest[r["category"]] = r["latest"]
        health: dict[str, list] = {}
        for r in await request.app.state.pool.fetch("""SELECT s.id, s.name, s.category, s.enabled, h.state, h.last_success_at FROM sources s
                LEFT JOIN source_health h ON h.source_id=s.id ORDER BY s.name"""):
            health.setdefault(r["category"], []).append({"id": r["id"], "name": r["name"], "state": source_state(r), "last_success_at": r["last_success_at"]})
        return {"categories": [{"id": c, "label": d["label"], "count": sum(counts.get(c, {}).values()), "latest_observation": latest.get(c),
                                "subcategories": [{"id": s, "label": label, "count": counts.get(c, {}).get(s, 0)} for s, label in d["subcategories"].items()],
                                "sources": health.get(c, [])} for c, d in CATEGORIES.items()]}
    body, _ = await cached_json(request.app.state.redis, key_for("categories"), 15, build)
    return Response(body, media_type="application/json")


@router.get("/statistics", tags=["health"])
async def statistics(request: Request):
    async def build():
        p = request.app.state.pool
        tot = await p.fetchrow("""SELECT count(*) AS observations, count(DISTINCT source_id) AS sources_reporting FROM observations
            WHERE availability_status IN ('available','offline','demo')""")
        runs = await p.fetchrow("""SELECT count(*) AS runs, count(*) FILTER (WHERE status='error') AS errors, coalesce(sum(upserted),0) AS upserted,
            max(finished_at) FILTER (WHERE status<>'error') AS last_success FROM ingestion_runs WHERE started_at > now() - interval '1 hour'""")
        points = await p.fetchrow("SELECT min(observed_at) AS oldest, max(observed_at) AS newest FROM track_points")
        states = await p.fetch("""SELECT CASE WHEN NOT s.enabled THEN 'disabled' ELSE coalesce(h.state,'pending') END AS state, count(*) AS n
            FROM sources s LEFT JOIN source_health h ON h.source_id=s.id GROUP BY 1""")
        return {**dict(tot), "last_hour": dict(runs), "history": dict(points), "sources": {r["state"]: r["n"] for r in states}, "generated_at": datetime.now(UTC)}
    body, _ = await cached_json(request.app.state.redis, key_for("statistics"), 10, build)
    return Response(body, media_type="application/json")


class Takedown(BaseModel):
    observation_id: Annotated[str | None, Field(pattern=r"^[a-z0-9_]+:[A-Za-z0-9._-]{1,120}$")] = None
    source_id: Annotated[str | None, Field(pattern=r"^[a-z0-9_]{2,48}$")] = None
    contact: Annotated[str, Field(min_length=3, max_length=200)]
    reason: Annotated[str, Field(min_length=10, max_length=4000)]


@router.post("/takedown", tags=["governance"], status_code=202, summary="Ask for an observation or source to be removed")
async def takedown(request: Request, body: Takedown):
    await enforce(request, "takedown", 5, 3600)
    if not body.observation_id and not body.source_id:
        raise HTTPException(422, "Name an observation_id or a source_id")
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        rid = await conn.fetchval("INSERT INTO takedown_requests (observation_id, source_id, contact, reason) VALUES ($1,$2,$3,$4) RETURNING id",
                                  body.observation_id, body.source_id, body.contact, body.reason)
        await audit(conn, "public", "takedown.requested", body.observation_id or body.source_id, request=rid)
    return {"id": rid, "status": "open"}




@router.get("/health", tags=["health"], summary="Readiness of the database, cache and worker")
async def health(request: Request, response: Response):
    checks = {}
    try:
        await request.app.state.pool.fetchval("SELECT 1", timeout=3)
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "down"
    try:
        beat = await request.app.state.redis.get("worker:heartbeat")
        checks["cache"], checks["worker"] = "ok", "ok" if beat else "down"
    except Exception:
        checks["cache"], checks["worker"] = "down", "unknown"
    if checks["database"] != "ok":
        response.status_code = 503
    return {"status": "ok" if set(checks.values()) == {"ok"} else "degraded" if checks["database"] == "ok" else "down", "checks": checks,
            "time": datetime.now(UTC)}
