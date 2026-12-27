from datetime import UTC, datetime, timedelta

import httpx
import pytest
from atlas_core.net import Fetched

from tests.conftest import ADMIN

AUTH = {"Authorization": f"Bearer {ADMIN}"}
NOW = datetime.now(UTC).replace(microsecond=0)
WORLD = "-180,-85,180,85"


@pytest.fixture(scope="session")
async def app(pool):
    from atlas_api.main import app
    rows = [(f"ourairports:{i}", "ourairports", "static_location", "aviation", "large_airport" if i < 5 else "small_airport", f"Field {i}", 50 + (i % 40) * 0.01, 10 + (i // 40) * 0.01, None, []) for i in range(1000)]
    rows += [("ourairports:jfk", "ourairports", "static_location", "aviation", "large_airport", "John F. Kennedy International Airport", 40.64, -73.78, None, ["JFK", "KJFK"]),
             ("natural_earth_ports:fiji", "natural_earth_ports", "static_location", "maritime", "port", "Port of Suva", -18.1, 178.4, None, []),
             ("natural_earth_ports:samoa", "natural_earth_ports", "static_location", "maritime", "port", "Port of Apia", -13.8, -171.8, None, []),
             ("digitraffic_ais:1", "digitraffic_ais", "track", "maritime", "cargo", "MV Test", 60.2, 25.0, NOW - timedelta(minutes=1), ["230000001"])]
    await pool.execute("DELETE FROM observations")
    await pool.executemany("""INSERT INTO observations (id, source_id, source_type, category, subcategory, name, latitude, longitude, observed_at, codes, last_seen, refresh_interval_sec, license_tier)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,now(),60,'public_domain')""", rows)
    media = [{"kind": "snapshot", "url": "https://weathercam.digitraffic.fi/C1.jpg", "label": "View 1", "refresh_sec": 600}]
    await pool.execute("""INSERT INTO observations (id, source_id, source_type, category, subcategory, name, latitude, longitude, last_seen, license_tier, metadata)
        VALUES ('digitraffic_weathercam:C1','digitraffic_weathercam','snapshot','traffic_camera','road_weather','Cam',61,24,now(),'open_attribution',$1),
               ('nsw_live_traffic:n1','nsw_live_traffic','snapshot','traffic_camera','urban','Link cam',-33,151,now(),'open_attribution',$2)""",
                       {"media": media}, {"media": [{"kind": "link", "url": "https://www.livetraffic.com/", "label": "Open"}, {"kind": "snapshot", "url": "https://x.y/z.jpg", "label": "no"}]})
    await pool.executemany("INSERT INTO track_points (observation_id, observed_at, latitude, longitude) VALUES ('digitraffic_ais:1',$1,$2,25)",
                           [(NOW - timedelta(minutes=m), 60 + m / 1000) for m in (1, 10, 20, 30)])
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def http(app, redis):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app, client=("127.0.0.1", 1)), base_url="http://t/api/v1") as c:
        yield c


async def view(http, **p):
    r = await http.get("/observations/viewport", params={"bbox": WORLD, "zoom": 2} | p)
    assert r.status_code == 200, r.text
    return r.json()


async def test_clusters_account_for_every_record(http):
    d = await view(http, categories="aviation,maritime")
    assert d["meta"]["clustered"] and d["meta"]["total"] == 1004
    assert sum(f["properties"].get("count", 1) for f in d["features"]) == 1004
    c = max(d["features"], key=lambda f: f["properties"].get("count", 1))["properties"]
    assert sum(c["mix"].values()) == c["count"] >= 999


async def test_individual_points_when_zoomed_in(http):
    d = await view(http, bbox="9.99,49.99,10.05,50.05", zoom=14, categories="aviation")
    assert not d["meta"]["clustered"] and d["meta"]["total"] == len(d["features"]) > 5 and d["features"][0]["properties"]["freshness"] == "reference"


async def test_filters(http):
    assert (await view(http, categories="aviation", hidden="aviation.small_airport"))["meta"]["total"] == 6
    assert (await view(http, sources="natural_earth_ports"))["meta"]["total"] == 2
    assert (await view(http, since=(NOW - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")))["meta"]["total"] == 1
    assert (await view(http, categories=""))["features"] == []


async def test_antimeridian_view(http):
    for box in ("170,-30,-165,0", "170,-30,195,0", "-190,-30,-165,0"):
        names = {f["properties"]["name"] for f in (await view(http, bbox=box, zoom=4))["features"]}
        assert names == {"Port of Suva", "Port of Apia"}, box


async def test_replay_uses_recorded_positions_only(http):
    d = await view(http, categories="maritime,traffic_camera", at=(NOW - timedelta(minutes=15)).isoformat().replace("+00:00", "Z"))
    ship = next(f for f in d["features"] if f["id"] == "digitraffic_ais:1")
    assert ship["geometry"]["coordinates"][1] == 60.02 and ship["properties"]["freshness"] == "historical"
    assert d["meta"]["no_history"] == ["traffic_camera"] and "traffic_camera" not in d["meta"]["counts"]
    before = await view(http, categories="maritime", at=(NOW - timedelta(minutes=45)).isoformat().replace("+00:00", "Z"))
    assert "digitraffic_ais:1" not in {f["id"] for f in before["features"]}


@pytest.mark.parametrize("p", [{"bbox": "1,2,3"}, {"bbox": "a,b,c,d"}, {"bbox": "0,10,5,5"}, {"bbox": "nan,0,1,1"}, {"bbox": "0,0,inf,1"}, {"zoom": 99}, {"categories": "aviation,'; DROP TABLE observations;--"},
                               {"since": "2026-01-01T00:00:00"}, {"at": "2999-01-01T00:00:00Z"}, {"at": "2001-01-01T00:00:00Z"}, {"limit": 100000}])
async def test_bad_input_is_422(http, p):
    r = await http.get("/observations/viewport", params={"bbox": WORLD, "zoom": 2} | p)
    assert r.status_code == 422, r.text


async def test_sql_in_free_text_is_just_text(http, pool):
    for q in ("'; DROP TABLE observations; --", "%", "_%_", "\\", "a' OR '1'='1"):
        assert (await http.get("/search", params={"q": q})).status_code == 200
    assert (await http.get("/observations/viewport", params={"bbox": WORLD, "sources": "x' OR 1=1 --"})).json()["meta"]["total"] == 0
    assert await pool.fetchval("SELECT count(*) FROM observations") > 1000


async def test_pagination_visits_each_record_once(http):
    seen, cursor = [], None
    while True:
        d = (await http.get("/observations", params={"categories": "aviation", "limit": 400} | ({"cursor": cursor} if cursor else {}))).json()
        seen += [f["id"] for f in d["features"]]
        cursor = d["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 1001


async def test_detail_track_and_search(http):
    d = (await http.get("/observations/digitraffic_ais:1")).json()
    assert d["freshness"] == "current" and d["source"]["license_name"] == "CC BY 4.0" and d["source"]["attribution_text"]
    t = (await http.get("/tracks/digitraffic_ais:1")).json()
    assert t["kind"] == "recorded" and [p["latitude"] for p in t["points"]] == [60.03, 60.02, 60.01, 60.001]
    assert (await http.get("/tracks/ourairports:1")).status_code == 404 and (await http.get("/observations/nope:1")).status_code == 404
    names = [r["name"] for r in (await http.get("/search", params={"q": "jfk"})).json()["results"]]
    assert names[0] == "John F. Kennedy International Airport"
    kinds = [r["kind"] for r in (await http.get("/search", params={"q": "france"})).json()["results"]]
    assert kinds[0] == "country"


async def test_metadata_endpoints(http):
    s = (await http.get("/sources")).json()
    assert len(s["sources"]) >= 16 and all(x["license_name"] and x["attribution_text"] for x in s["sources"]) and s["not_included"]
    assert "allowed_hosts" not in s["sources"][0] and "config" not in s["sources"][0]
    assert {c["id"] for c in (await http.get("/categories")).json()["categories"]} >= {"aviation", "satellite"}
    assert (await http.get("/statistics")).json()["observations"] > 1000 and (await http.get("/timeline")).json()["categories"]["maritime"]
    assert (await http.get("/health")).json()["checks"]["database"] == "ok" and (await http.get("/nothing")).status_code == 404


async def test_media_proxy(app, http, monkeypatch):
    calls = []

    async def fake(url, allowed, **kw):
        calls.append((url, tuple(allowed)))
        return Fetched(200, body[0], httpx.Headers({"last-modified": "Sun, 27 Dec 2026 07:00:00 GMT", "content-type": "text/html"}), url, 1)
    monkeypatch.setattr(app.state.http, "request", fake)
    body = [b"\xff\xd8\xff\xe0data"]
    for _ in range(3):
        r = await http.get("/media/digitraffic_weathercam:C1/0")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.headers["x-captured-at"].startswith("2026-12-27T07:00")
    assert calls == [("https://weathercam.digitraffic.fi/C1.jpg", ("tie.digitraffic.fi", "weathercam.digitraffic.fi"))]  # cached after the first
    detail = (await http.get("/observations/digitraffic_weathercam:C1")).json()
    assert detail["media"][0]["src"] == "/api/v1/media/digitraffic_weathercam:C1/0"
    assert (await http.get("/media/digitraffic_weathercam:C1/5")).status_code == 404 and (await http.get("/media/digitraffic_weathercam:C1/-1")).status_code == 404


async def test_media_refuses_non_images_and_backs_off(app, http, monkeypatch):
    calls = []

    async def html(url, allowed, **kw):
        calls.append(url)
        return Fetched(200, b"<html><script>", httpx.Headers({"content-type": "image/jpeg"}), url, 1)
    monkeypatch.setattr(app.state.http, "request", html)
    for _ in range(3):
        r = await http.get("/media/digitraffic_weathercam:C1/0")
        assert r.status_code == 502 and int(r.headers["retry-after"]) >= 15
    assert len(calls) == 1


async def test_link_only_sources_are_never_relayed(http):
    media = (await http.get("/observations/nsw_live_traffic:n1")).json()["media"]
    assert [m["delivery"] for m in media] == ["link"]
    assert (await http.get("/media/nsw_live_traffic:n1/1")).status_code == 404


async def test_admin_needs_the_token(http):
    assert (await http.get("/admin/overview")).status_code == 401
    for bad in ("Bearer wrong", f"Basic {ADMIN}", "Bearer ", f"Bearer {ADMIN}x", "Bearer é"):
        assert (await http.get("/admin/overview", headers={b"Authorization": bad.encode()})).status_code == 401
    assert (await http.get("/admin/overview", headers=AUTH)).status_code == 200


async def test_admin_token_guessing_is_throttled(http):
    codes = [(await http.get("/admin/overview", headers={"Authorization": f"Bearer {i}"})).status_code for i in range(15)]
    assert codes[0] == 401 and codes[-1] == 429


async def test_admin_respects_provider_limits(http, pool):
    r = await http.patch("/admin/sources/celestrak_gp", headers=AUTH, json={"interval_sec": 60})
    assert r.status_code == 422 and "7200" in r.text
    assert (await http.patch("/admin/sources/celestrak_gp", headers=AUTH, json={"interval_sec": 10800, "enabled": False})).status_code == 200
    await pool.execute("UPDATE source_health SET last_attempt_at=now(), state='quarantined' WHERE source_id='celestrak_gp'")
    r = (await http.post("/admin/sources/celestrak_gp/retry", headers=AUTH)).json()
    assert datetime.fromisoformat(r["next_run_at"]) > datetime.now(UTC) + timedelta(seconds=7000)
    log = (await http.get("/admin/audit", headers=AUTH)).json()["entries"]
    assert log[0]["action"] == "source.retry" and log[1]["details"]["after"] == {"enabled": False, "interval_sec": 10800}


NEW = {"id": "city_cams", "name": "City cams", "organization": "City", "category": "traffic_camera", "subcategory": "urban", "api_endpoint": "https://data.city.example.org/cams.geojson", "name_field": "title",
       "license_name": "CC BY 4.0", "license_tier": "open_attribution", "terms_url": "https://city.example.org/terms", "attribution_text": "City", "attribution_url": "https://city.example.org/",
       "redistribution": True, "approval_basis": "Terms page read; section 2 allows public display."}


@pytest.mark.parametrize("change", [{"api_endpoint": "http://data.city.example.org/"}, {"api_endpoint": "https://127.0.0.1/"}, {"api_endpoint": "https://localhost/"}, {"api_endpoint": "https://redis:6379/"}, {"api_endpoint": "https://db.internal/"},
                                    {"api_endpoint": "https://[::1]/"}, {"api_endpoint": "https://2130706433/"}, {"image_hosts": ["10.0.0.1"]}, {"redistribution": False}, {"approval_basis": "ok"}, {"subcategory": "x"}, {"interval_sec": 60}])
async def test_unsafe_sources_are_refused(http, change):
    assert (await http.post("/admin/sources", headers=AUTH, json=NEW | change)).status_code == 422


async def test_source_lifecycle(http, pool):
    assert (await http.post("/admin/sources", headers=AUTH, json=NEW)).status_code == 201
    assert (await http.post("/admin/sources", headers=AUTH, json=NEW)).status_code == 409
    assert (await http.get("/sources/city_cams")).json()["reviews"][0]["basis"] == NEW["approval_basis"]
    assert (await http.delete("/admin/sources/city_cams", headers=AUTH, params={"reason": "Operator asked"})).status_code == 200
    assert (await http.get("/sources/city_cams")).status_code == 404
    assert (await http.post("/admin/sources", headers=AUTH, json=NEW)).status_code == 409  # blocked from returning


async def test_takedown_removes_and_keeps_removed(http, pool):
    body = {"observation_id": "natural_earth_ports:samoa", "contact": "owner@example.org", "reason": "Please remove this location."}
    rid = (await http.post("/takedown", json=body)).json()["id"]
    assert (await http.get("/observations/natural_earth_ports:samoa")).status_code == 200
    assert (await http.post(f"/admin/takedowns/{rid}", headers=AUTH, json={"decision": "accepted", "resolution": "Valid request"})).status_code == 200
    assert (await http.get("/observations/natural_earth_ports:samoa")).status_code == 404
    assert (await view(http, sources="natural_earth_ports"))["meta"]["total"] == 1
    entry = next(e for e in (await http.get("/admin/blocklist", headers=AUTH)).json()["entries"] if e["value"] == body["observation_id"])
    assert (await http.delete(f"/admin/blocklist/{entry['id']}", headers=AUTH)).status_code == 200
    assert (await http.get("/observations/natural_earth_ports:samoa")).json()["availability_status"] == "unavailable"
    await pool.execute("UPDATE observations SET availability_status='available' WHERE id='natural_earth_ports:samoa'")
    assert (await http.post("/takedown", json={"contact": "abc", "reason": "no target named here"})).status_code == 422


async def test_rate_limit_then_ban(http, monkeypatch):
    from atlas_api.security import get_settings
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 5)
    codes = [(await http.get("/health")).status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and codes[-1] == 429
    # A forged X-Forwarded-For from an untrusted peer does not reset the counter.
    from atlas_api.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app, client=("203.0.113.9", 1)), base_url="http://t/api/v1") as c:
        codes = [(await c.get("/health", headers={"X-Forwarded-For": f"198.51.100.{i}"})).status_code for i in range(8)]
    assert codes[-1] == 429


async def test_security_headers_and_error_shape(http):
    r = await http.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff" and "default-src 'none'" in r.headers["content-security-policy"] and r.headers["x-request-id"]
    assert "access-control-allow-origin" not in (await http.get("/health", headers={"Origin": "https://evil.example"})).headers


async def test_reads_survive_a_cache_outage(app, http):
    from redis.exceptions import ConnectionError as Down

    class Dead:
        def __getattr__(self, _):
            async def fail(*a, **k):
                raise Down("down")
            return fail
    real, app.state.redis = app.state.redis, Dead()
    try:
        assert (await view(http, categories="maritime"))["meta"]["total"] >= 2
        assert (await http.get("/health")).json()["status"] == "degraded"
    finally:
        app.state.redis = real
