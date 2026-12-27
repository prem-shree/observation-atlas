"""Adapters against trimmed copies of real provider responses."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from atlas_core import jsonx
from atlas_core.net import UpstreamError
from atlas_core.registry import SOURCES_BY_ID
from atlas_ingest.adapters import ADAPTERS
from atlas_ingest.adapters.generic import parse_geojson
from atlas_ingest.model import Invalid, Observation, clean_id, compass, parse_time, validate
from atlas_ingest.runner import normalise

FIX = Path(__file__).parents[1] / "fixtures"
NOW = datetime(2026, 12, 27, 7, 20, tzinfo=UTC)


class FakeContext:
    def __init__(self, source_id, routes):
        self.source = SOURCES_BY_ID[source_id].row()
        self.config, self.now, self.routes, self.urls = self.source["config"], NOW, routes, []

    async def text(self, url, **_):
        self.urls.append(url)
        body = next((v for k, v in self.routes.items() if k in url), None)
        if body is None:
            raise UpstreamError(f"no route for {url}", 404)
        return body if isinstance(body, str) else json.dumps(body)

    async def json(self, url, **_):
        return jsonx.loads(await self.text(url))

    async def fetch(self, url, **_):
        text = await self.text(url)
        return type("R", (), {"body": text.encode()})

    async def gunzip(self, url, **_):
        return (await self.text(url)).encode()

    async def cached(self, name, ttl, load):
        return await load()


async def run(source_id, **routes):
    items = await ADAPTERS[SOURCES_BY_ID[source_id].adapter].fetch(FakeContext(source_id, {k: read(v) for k, v in routes.items()}))
    good, rejected, dupes = normalise(items, set(), source_id, NOW)
    return good, rejected, dupes


def read(v):
    return (FIX / v).read_text() if isinstance(v, str) and (FIX / v).suffix and (FIX / v).exists() else v


async def test_tfl():
    good, bad, _ = await run("tfl_jamcams", JamCam="tfl_jamcams.json")
    assert len(good) == 3 and not bad
    o = good[0]
    assert (o.native_id, o.name, o.heading) == ("JamCams_00002.00865", "A406 Billet Upass E", 270)
    assert o.observed_at is None  # the feed's `modified` is a metadata time, not a capture time
    assert [m["kind"] for m in o.metadata["media"]] == ["snapshot", "mp4"]


async def test_caltrans_all_districts_or_nothing():
    good, _, dupes = await run("caltrans_cctv", cctvStatus="caltrans_d07.json")
    assert len(good) == 36 and dupes == 0
    assert good[0].source_type == "stream" and good[0].name == "I-110: (196) Avenue 26 Off Ramp" and good[0].observed_at is None
    with pytest.raises(UpstreamError, match="11 of 12"):
        await run("caltrans_cctv", cctvStatusD07="caltrans_d07.json")


async def test_lta_keeps_the_provider_time():
    good, _, _ = await run("lta_traffic_images", **{"traffic-images": "lta.json"})
    assert good and all(o.observed_at.utcoffset() == timedelta(0) for o in good)
    assert good[0].observed_at == datetime(2026, 12, 27, 7, 11, 20, tzinfo=UTC)


async def test_ais_sentinels_become_missing():
    doc = json.loads(read("ais_locations.json"))
    doc["features"][0]["properties"] |= {"heading": 511, "cog": 360, "sog": 102.3}
    good, _, _ = await run("digitraffic_ais", vessels="ais_vessels.json", locations=doc)
    assert len(good) == 4
    assert good[0].heading is None and good[0].speed is None and good[0].metadata["course"] is None


async def test_readsb():
    good, _, _ = await run("adsb_lol", v2="readsb.json")
    o = good[0]
    assert o.native_id == "407f8d" and o.altitude == pytest.approx(37750 * 0.3048) and o.speed == pytest.approx(566.2 * 0.514444) and "G-DRTX" in o.codes
    assert o.observed_at <= NOW


async def test_metar():
    good, _, _ = await run("awc_metar", **{"metars.cache": "metars.csv", "stations.cache": [{"icaoId": "KUYF", "site": "Madison Cnty", "country": "US"}]})
    o = next(x for x in good if x.native_id == "KUYF")
    assert o.name == "Madison Cnty" and o.value_label == "0°" and o.metadata["readings"]["pressure_hpa"] == pytest.approx(1022.7, abs=0.1)
    assert o.observed_at == datetime(2026, 12, 27, 7, 15, tzinfo=UTC)


async def test_ndbc_month_minute_and_missing_values():
    good, _, _ = await run("ndbc_obs", latest_obs="ndbc_latest.txt", activestations='<stations><station id="22101" name="Seogwipo" owner="KMA" type="buoy"/></stations>')
    o = next(x for x in good if x.native_id == "22101")
    assert o.observed_at == datetime(2026, 12, 27, 6, 0, tzinfo=UTC) and o.name == "Seogwipo"
    assert "dewpoint_c" not in o.metadata["readings"] and o.metadata["readings"]["wave_height_m"] == 1.0


async def test_buoycam_time_from_filename():
    good, _, _ = await run("ndbc_buoycam", buoycams="buoycams.json")
    assert good[0].observed_at == datetime(2026, 12, 27, 6, 10, tzinfo=UTC)


async def test_partner_volcano_cameras_are_not_relayed():
    good, _, _ = await run("usgs_ashcam", webcams="ashcam.json")
    by = {o.metadata["operator"]: o for o in good}
    assert len(good) == 2 and all(m["kind"] == "link" for m in by["Partner camera"].metadata["media"]) and by["USGS"].metadata["media"][0]["kind"] == "snapshot"


async def test_hong_kong():
    good, _, _ = await run("hk_td_snapshots", Traffic_Camera="hk_cameras.xml")
    assert [o.native_id for o in good] == ["H429F", "H210F"] and good[0].name == "Aberdeen Praya Road near Fish Market"


async def test_xml_entity_bombs_are_refused():
    from defusedxml.common import DefusedXmlException
    with pytest.raises(DefusedXmlException):
        await run("hk_td_snapshots", Traffic_Camera='<!DOCTYPE x [<!ENTITY a "aa">]><image-list>&a;</image-list>')


async def test_celestrak():
    good, _, _ = await run("celestrak_gp", **{"gp.php": "omm.csv"})
    assert len(good) == 2 and all(o.category == "satellite" and o.metadata["omm"] for o in good)
    with pytest.raises(UpstreamError):
        await run("celestrak_gp", **{"gp.php": "Invalid query"})


def obs(**kw):
    return Observation(**({"native_id": "a", "source_type": "track", "category": "maritime", "subcategory": "cargo", "name": "A", "latitude": 1, "longitude": 2, "observed_at": NOW} | kw))


@pytest.mark.parametrize("change", [{"latitude": 91}, {"latitude": float("nan")}, {"longitude": 400}, {"latitude": 0, "longitude": 0}, {"latitude": None}, {"native_id": "//"}, {"category": "nope"},
                                    {"observed_at": NOW + timedelta(hours=1)}, {"observed_at": datetime(2026, 1, 1)}, {"observed_at": None}, {"source_type": "x"}])  # noqa: DTZ001
def test_validation_rejects(change):
    with pytest.raises(Invalid):
        validate(obs(**change), NOW)


def test_validation_normalises():
    o = validate(obs(native_id="a b/../c", longitude=190, heading=360, name=" A\x00\n B ", codes=["ab", "AB", "", None]), NOW)
    assert (o.native_id, o.longitude, o.heading, o.name, o.codes) == ("a-b-..-c", -170, 0, "A B", ["AB"])


def test_duplicates_keep_the_newest():
    items = [obs(name="old", observed_at=NOW - timedelta(minutes=5)), obs(name="new"), obs(name="older", observed_at=NOW - timedelta(minutes=9)), obs(native_id="b"), obs(native_id="c", latitude=99)]
    good, bad, dupes = normalise(items, {"src:b"}, "src", NOW)
    assert [o.name for o in good] == ["new"] and dupes == 2 and bad == {"bad coordinates": 1}


def test_helpers():
    assert [compass(x) for x in ("Northbound", "South East", "W", "N-W", "Lane 2", None)] == [0, 135, 270, 315, None, None]
    assert parse_time("2026-01-01T00:00:00") is None  # no zone: refuse to guess
    assert parse_time(1798355675807) == parse_time(1798355675.807)
    assert clean_id("a:b c") == "a-b-c"


def test_generic_geojson():
    src = {"config": {"subcategory": "urban", "source_type": "snapshot", "name_field": "info.title", "image_field": "img", "time_field": "t"}, "category": "traffic_camera", "media_policy": "proxy", "interval_sec": 60, "attribution_url": "https://x.org"}
    doc = {"features": [{"id": 1, "geometry": {"type": "Point", "coordinates": [1, 2]}, "properties": {"info": {"title": "Main St"}, "img": "https://x.org/1.jpg", "t": "2026-01-01T00:00:00Z"}},
                        {"id": 2, "geometry": {"type": "LineString", "coordinates": [[1, 2], [3, 4]]}, "properties": {}},
                        {"id": 3, "geometry": {"type": "Point", "coordinates": [1, 2]}, "properties": {"img": "javascript:alert(1)"}}]}
    out = parse_geojson(doc, src)
    assert [o.name for o in out] == ["Main St", "3"] and out[0].metadata["media"][0]["url"] == "https://x.org/1.jpg" and out[1].metadata["media"] == []
    with pytest.raises(UpstreamError):
        parse_geojson([], src)
