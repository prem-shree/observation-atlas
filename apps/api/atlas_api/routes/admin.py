"""Source administration. Every change is written to the append-only audit log."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from atlas_core.db import audit
from atlas_core.net import BlockedRequest, check_url, is_public_ip
from atlas_core.registry import CATEGORIES
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from ..security import require_admin

router = APIRouter(prefix="/admin", tags=["admin"])
Actor = Annotated[str, Depends(require_admin)]


async def _flush(request: Request) -> None:
    redis = request.app.state.redis
    keys = [k async for k in redis.scan_iter("cache:*", count=500)]
    if keys:
        await redis.delete(*keys)


@router.get("/overview")
async def overview(request: Request, _: Actor):
    p = request.app.state.pool
    rows = await p.fetch("""SELECT s.*, h.state, h.consecutive_failures, h.last_attempt_at, h.last_success_at, h.next_run_at, h.quarantined_at,
        h.last_error, h.latency_ms, h.runs_total, h.failures_total, h.last_records,
        (SELECT count(*) FROM observations o WHERE o.source_id=s.id AND o.availability_status IN ('available','offline','demo')) AS observations,
        (SELECT json_build_object('runs', count(*), 'errors', count(*) FILTER (WHERE status='error'), 'rejected', coalesce(sum(rejected),0),
           'duplicates', coalesce(sum(duplicates),0)) FROM ingestion_runs r WHERE r.source_id=s.id AND r.started_at > now()-interval '24 hours')::jsonb AS day
        FROM sources s LEFT JOIN source_health h ON h.source_id=s.id ORDER BY s.category, s.name""")
    return {"sources": [dict(r) for r in rows],
            "open_takedowns": await p.fetchval("SELECT count(*) FROM takedown_requests WHERE status='open'")}


@router.get("/sources/{source_id}/runs")
async def runs(request: Request, _: Actor, source_id: str, limit: Annotated[int, Query(ge=1, le=200)] = 50, errors_only: bool = False):
    rows = await request.app.state.pool.fetch("""SELECT * FROM ingestion_runs WHERE source_id=$1 AND (NOT $3 OR status='error')
        ORDER BY started_at DESC LIMIT $2""", source_id, limit, errors_only)
    return {"runs": [dict(r) for r in rows]}


class SourcePatch(BaseModel):
    enabled: bool | None = None
    interval_sec: Annotated[int | None, Field(ge=1, le=90 * 86400)] = None


@router.patch("/sources/{source_id}")
async def patch_source(request: Request, actor: Actor, source_id: str, body: SourcePatch):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        s = await conn.fetchrow("SELECT enabled, interval_sec, min_interval_sec FROM sources WHERE id=$1 FOR UPDATE", source_id)
        if not s:
            raise HTTPException(404, "Source not found")
        if body.interval_sec is not None and body.interval_sec < s["min_interval_sec"]:
            raise HTTPException(422, f"The provider's terms allow no less than {s['min_interval_sec']} seconds")
        enabled = s["enabled"] if body.enabled is None else body.enabled
        interval = body.interval_sec or s["interval_sec"]
        await conn.execute("UPDATE sources SET enabled=$2, interval_sec=$3, updated_at=now() WHERE id=$1", source_id, enabled, interval)
        if body.interval_sec:
            # Reschedule from the last run, so a shorter interval cannot be used to fetch too early.
            await conn.execute("""UPDATE source_health SET next_run_at = greatest(now(), coalesce(last_attempt_at, now()) + make_interval(secs => $2))
                WHERE source_id=$1 AND state='healthy'""", source_id, float(interval))
        await audit(conn, actor, "source.updated", source_id, before=dict(s), after={"enabled": enabled, "interval_sec": interval})
    await _flush(request)
    return {"id": source_id, "enabled": enabled, "interval_sec": interval}


@router.post("/sources/{source_id}/retry", summary="Lift quarantine and run as soon as the provider's limits allow")
async def retry(request: Request, actor: Actor, source_id: str):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow("""UPDATE source_health h SET consecutive_failures=0, quarantined_at=NULL,
            state=CASE WHEN h.state='quarantined' THEN 'degraded' ELSE h.state END,
            next_run_at=greatest(now(), coalesce(h.last_attempt_at + make_interval(secs => s.min_interval_sec), now()))
            FROM sources s WHERE s.id=h.source_id AND h.source_id=$1 RETURNING h.next_run_at""", source_id)
        if not row:
            raise HTTPException(404, "Source not found")
        await audit(conn, actor, "source.retry", source_id, next_run_at=row["next_run_at"].isoformat())
    return {"id": source_id, "next_run_at": row["next_run_at"]}


class NewSource(BaseModel):
    """An approved GeoJSON point feed."""
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")]
    name: Annotated[str, Field(min_length=2, max_length=120)]
    organization: Annotated[str, Field(min_length=2, max_length=120)]
    category: str
    subcategory: str
    api_endpoint: Annotated[str, Field(max_length=500)]
    source_type: Literal["snapshot", "track", "static_location"] = "static_location"
    name_field: Annotated[str, Field(max_length=100)]
    id_field: Annotated[str | None, Field(max_length=100)] = None
    time_field: Annotated[str | None, Field(max_length=100)] = None
    heading_field: Annotated[str | None, Field(max_length=100)] = None
    image_field: Annotated[str | None, Field(max_length=100)] = None
    image_hosts: Annotated[list[str], Field(max_length=5)] = []
    license_name: Annotated[str, Field(min_length=2, max_length=160)]
    license_tier: Literal["public_domain", "open_attribution", "open_share_alike", "restricted"]
    terms_url: Annotated[str, Field(max_length=500, pattern=r"^https://")]
    attribution_text: Annotated[str, Field(min_length=2, max_length=300)]
    attribution_url: Annotated[str, Field(max_length=500, pattern=r"^https://")]
    media_policy: Literal["none", "link_only", "proxy", "direct"] = "none"
    redistribution: bool
    interval_sec: Annotated[int, Field(ge=60, le=90 * 86400)] = 3600
    min_interval_sec: Annotated[int, Field(ge=60, le=90 * 86400)] = 300
    approval_basis: Annotated[str, Field(min_length=20, max_length=2000, description="Which terms were read and what they permit.")]

    @field_validator("image_hosts")
    @classmethod
    def hosts(cls, v):
        for h in v:
            check_new_host(h)
        return [h.lower() for h in v]

    @model_validator(mode="after")
    def consistent(self):
        if self.subcategory not in CATEGORIES.get(self.category, {}).get("subcategories", {}):
            raise ValueError("unknown category or subcategory")
        if self.interval_sec < self.min_interval_sec:
            raise ValueError("interval_sec is below min_interval_sec")
        if not self.redistribution:
            raise ValueError("a source that forbids redistribution cannot be shown here")
        check_new_host(urlsplit(self.api_endpoint).hostname or "")
        try:
            check_url(self.api_endpoint, {(urlsplit(self.api_endpoint).hostname or "").lower()})
        except BlockedRequest as exc:
            raise ValueError(str(exc)) from exc
        return self


def check_new_host(host: str) -> None:
    host = host.lower()
    try:
        is_public_ip(host)
        raise ValueError("use a host name, not an IP address")
    except ValueError as exc:
        if "use a host name" in str(exc):
            raise
    labels = host.split(".")
    if len(labels) < 2 or not all(x and x.replace("-", "").isalnum() for x in labels) or labels[-1] in {"local", "internal", "localhost", "lan", "home", "arpa"}:
        raise ValueError("not a public host name")


@router.post("/sources", status_code=201)
async def add_source(request: Request, actor: Actor, body: NewSource):
    host = urlsplit(body.api_endpoint).hostname.lower()
    cfg = body.model_dump(include={"subcategory", "source_type", "name_field", "id_field", "time_field", "heading_field", "image_field"}, exclude_none=True)
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        if await conn.fetchval("SELECT 1 FROM blocklist WHERE (kind='source' AND value=$1) OR (kind='host' AND value = ANY($2::text[]))", body.id, [host, *body.image_hosts]):
            raise HTTPException(409, "This source or host is on the blocklist")
        if await conn.fetchval("SELECT 1 FROM sources WHERE id=$1", body.id):
            raise HTTPException(409, "A source with this id exists")
        await conn.execute("""INSERT INTO sources (id, name, organization, adapter, category, api_endpoint, license_name, license_url, license_tier, terms_url,
            attribution_text, attribution_url, redistribution, media_policy, allowed_hosts, interval_sec, min_interval_sec, data_format, managed, config)
            VALUES ($1,$2,$3,'geojson',$4,$5,$6,$7,$8,$7,$9,$10,$11,$12,$13,$14,$15,'GeoJSON',false,$16)""",
                           body.id, body.name, body.organization, body.category, body.api_endpoint, body.license_name, body.terms_url, body.license_tier,
                           body.attribution_text, body.attribution_url, body.redistribution, body.media_policy, sorted({host, *body.image_hosts}),
                           body.interval_sec, body.min_interval_sec, cfg)
        await conn.execute("INSERT INTO source_health (source_id) VALUES ($1)", body.id)
        await conn.execute("INSERT INTO source_reviews (source_id, name, decision, basis, terms_url, reviewer) VALUES ($1,$2,$3,$4,$5,$6)", body.id, body.name,
                           "approved_metadata_only" if body.media_policy in ("none", "link_only") else "approved", body.approval_basis, body.terms_url, actor)
        await audit(conn, actor, "source.added", body.id, endpoint=body.api_endpoint, license=body.license_name)
    await _flush(request)
    return {"id": body.id}


async def remove(conn, actor: str, source_id: str, reason: str) -> None:
    s = await conn.fetchrow("SELECT name, terms_url FROM sources WHERE id=$1", source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    await conn.execute("INSERT INTO blocklist (kind, value, reason, created_by) VALUES ('source',$1,$2,$3) ON CONFLICT DO NOTHING", source_id, reason, actor)
    await conn.execute("""INSERT INTO source_reviews (source_id, name, decision, basis, terms_url, reviewer) VALUES ($1,$2,'removed',$3,$4,$5)
        ON CONFLICT DO NOTHING""", source_id, s["name"], reason, s["terms_url"], actor)
    await conn.execute("DELETE FROM sources WHERE id=$1", source_id)
    await audit(conn, actor, "source.removed", source_id, reason=reason)


@router.delete("/sources/{source_id}", summary="Delete a source and all its data, and keep it from returning")
async def delete_source(request: Request, actor: Actor, source_id: str, reason: Annotated[str, Query(min_length=5, max_length=1000)]):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        await remove(conn, actor, source_id, reason)
    await _flush(request)
    return {"removed": source_id}


class Block(BaseModel):
    kind: Literal["observation", "source", "host"]
    value: Annotated[str, Field(min_length=2, max_length=200)]
    reason: Annotated[str, Field(min_length=5, max_length=1000)]


async def apply_block(conn, actor: str, kind: str, value: str, reason: str) -> None:
    await conn.execute("INSERT INTO blocklist (kind, value, reason, created_by) VALUES ($1,$2,$3,$4) ON CONFLICT (kind, value) DO NOTHING", kind, value, reason, actor)
    if kind == "observation":
        await conn.execute("UPDATE observations SET availability_status='removed', updated_at=now() WHERE id=$1", value)
        await conn.execute("DELETE FROM track_points WHERE observation_id=$1", value)
    elif kind == "source":
        await conn.execute("UPDATE sources SET enabled=false WHERE id=$1", value)
        await conn.execute("UPDATE observations SET availability_status='removed', updated_at=now() WHERE source_id=$1", value)
    else:
        await conn.execute("UPDATE sources SET enabled=false, allowed_hosts=array_remove(allowed_hosts, $1) WHERE $1 = ANY(allowed_hosts)", value)
    await audit(conn, actor, "blocklist.added", value, kind=kind, reason=reason)


@router.get("/blocklist")
async def blocklist(request: Request, _: Actor):
    return {"entries": [dict(r) for r in await request.app.state.pool.fetch("SELECT * FROM blocklist ORDER BY created_at DESC LIMIT 500")]}


@router.post("/blocklist", status_code=201)
async def block(request: Request, actor: Actor, body: Block):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        await apply_block(conn, actor, body.kind, body.value, body.reason)
    await _flush(request)
    return {"blocked": body.value}


@router.delete("/blocklist/{entry_id}")
async def unblock(request: Request, actor: Actor, entry_id: int):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        e = await conn.fetchrow("DELETE FROM blocklist WHERE id=$1 RETURNING kind, value", entry_id)
        if not e:
            raise HTTPException(404, "Entry not found")
        # Records return to the map with the next successful run, not from old data.
        if e["kind"] in ("observation", "source"):
            col = "id" if e["kind"] == "observation" else "source_id"
            await conn.execute(f"UPDATE observations SET availability_status='unavailable' WHERE {col}=$1 AND availability_status='removed'", e["value"])
        await audit(conn, actor, "blocklist.removed", e["value"], kind=e["kind"])
    await _flush(request)
    return {"removed": entry_id}


@router.get("/takedowns")
async def takedowns(request: Request, _: Actor):
    return {"requests": [dict(r) for r in await request.app.state.pool.fetch("SELECT * FROM takedown_requests ORDER BY (status='open') DESC, created_at DESC LIMIT 200")]}


class Resolution(BaseModel):
    decision: Literal["accepted", "declined"]
    resolution: Annotated[str, Field(min_length=5, max_length=1000)]


@router.post("/takedowns/{request_id}")
async def resolve(request: Request, actor: Actor, request_id: int, body: Resolution):
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        t = await conn.fetchrow("""UPDATE takedown_requests SET status=$2, resolution=$3, resolved_at=now() WHERE id=$1 AND status='open'
            RETURNING observation_id, source_id""", request_id, body.decision, body.resolution)
        if not t:
            raise HTTPException(404, "No open request with this id")
        if body.decision == "accepted":
            if t["observation_id"]:
                await apply_block(conn, actor, "observation", t["observation_id"], f"Takedown {request_id}")
            else:
                await apply_block(conn, actor, "source", t["source_id"], f"Takedown {request_id}")
        await audit(conn, actor, f"takedown.{body.decision}", t["observation_id"] or t["source_id"], request=request_id)
    await _flush(request)
    return {"id": request_id, "status": body.decision}


@router.get("/audit")
async def audit_entries(request: Request, _: Actor, limit: Annotated[int, Query(ge=1, le=500)] = 100, before: int | None = None):
    return {"entries": [dict(r) for r in await request.app.state.pool.fetch(
        "SELECT * FROM audit_log WHERE ($2::bigint IS NULL OR id < $2) ORDER BY id DESC LIMIT $1", limit, before)]}
