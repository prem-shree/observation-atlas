import logging
import time
import uuid
from contextlib import asynccontextmanager

from atlas_core.config import get_settings
from atlas_core.db import create_pool, create_redis
from atlas_core.logging import setup_logging
from atlas_core.net import GuardedClient
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from .routes import admin, media, meta, observations, search
from .security import SECURITY_HEADERS

log = logging.getLogger("atlas.api")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    app.state.pool = await create_pool()
    app.state.redis = create_redis()
    app.state.http = GuardedClient()
    yield
    await app.state.http.aclose()
    await app.state.redis.aclose()
    await app.state.pool.close()


app = FastAPI(
    title="Observation Atlas API", version="1.0.0", lifespan=lifespan,
    description="Public observations with provenance. Positions carry a `freshness` value; satellite positions are SGP4 estimates.",
    docs_url="/api/docs" if settings.docs_enabled else None, redoc_url=None,
    openapi_url="/api/openapi.json" if settings.docs_enabled else None,
)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
if settings.cors_list:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.middleware("http")
async def observe(request: Request, call_next):
    rid, start = uuid.uuid4().hex[:12], time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"f": {"request_id": rid, "path": request.url.path}})
        response = JSONResponse({"detail": "Internal error", "request_id": rid}, 500)
    ms = (time.perf_counter() - start) * 1000
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    response.headers["X-Request-ID"] = rid
    if not request.url.path.startswith("/api/docs"):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    # Query strings can hold a searched location, so only the path is logged.
    log.info("request", extra={"f": {"request_id": rid, "method": request.method, "path": request.url.path,
                                     "status": response.status_code, "ms": round(ms, 1)}})
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    return JSONResponse({"detail": [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]}, 422)


for module in (observations, search, meta, media, admin):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/api/v1/{path:path}", include_in_schema=False)
async def missing(path: str):
    raise HTTPException(404, "No such endpoint")
