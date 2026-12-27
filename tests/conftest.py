"""Integration tests use their own database and Redis index, and are skipped when neither is reachable."""

import os

import asyncpg
import pytest

ADMIN = "test-admin-token-0123456789abcdef"
BASE = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql://atlas:atlas@localhost:5432/atlas")
TEST_DB = f"{BASE.rsplit('/', 1)[0]}/atlas_test"
os.environ.update(DATABASE_URL=TEST_DB, REDIS_URL=os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/9"),
                  ADMIN_TOKEN=ADMIN, LOG_LEVEL="ERROR", TRUSTED_PROXIES="127.0.0.1")


@pytest.fixture(scope="session")
async def database():
    try:
        conn = await asyncpg.connect(BASE, timeout=3)
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no test database: {exc}")
    await conn.execute("DROP DATABASE IF EXISTS atlas_test WITH (FORCE)")
    await conn.execute("CREATE DATABASE atlas_test")
    await conn.close()
    from atlas_core.migrate import main
    await main()
    return TEST_DB


@pytest.fixture(scope="session")
async def pool(database):
    from atlas_core.db import create_pool
    p = await create_pool()
    yield p
    await p.close()


@pytest.fixture
async def redis():
    from atlas_core.db import create_redis
    r = create_redis()
    await r.flushdb()
    yield r
    await r.aclose()
