import csv
from datetime import UTC, datetime

from atlas_core import jsonx
from atlas_core.net import UpstreamError

from ..model import Observation, num, parse_time
from . import adapter

KT, INHG = 0.514444, 33.8639


def temp_label(t: float | None) -> str | None:
    return f"{round(t)}°" if t is not None else None


def drop_none(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


@adapter("awc_metar", complete=False, expire_after=6 * 3600, history=True)
async def metar(ctx):
    raw = (await ctx.gunzip("https://aviationweather.gov/data/cache/metars.cache.csv.gz")).decode("utf-8", "replace")
    names = {s["icaoId"]: s for s in jsonx.loads(await ctx.cached(
        "stations", 86400, lambda: ctx.gunzip("https://aviationweather.gov/data/cache/stations.cache.json.gz"))) if s.get("icaoId")}
    lines = raw.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("raw_text,")), None)
    if start is None:
        raise UpstreamError("METAR cache has no header row")
    out = []
    for r in csv.DictReader(lines[start:]):
        # sky_cover repeats in the header, so DictReader cannot represent cloud layers; the raw report keeps them.
        t, sid = num(r["temp_c"]), r["station_id"]
        st = names.get(sid, {})
        wdir, wspd, gust = num(r["wind_dir_degrees"]), num(r["wind_speed_kt"]), num(r["wind_gust_kt"])
        alt = num(r["altim_in_hg"])
        data = drop_none({
            "temperature_c": t, "dewpoint_c": num(r["dewpoint_c"]), "wind_direction": wdir,
            "wind_speed_ms": wspd * KT if wspd is not None else None, "wind_gust_ms": gust * KT if gust else None,
            "pressure_hpa": round(alt * INHG, 1) if alt else None, "visibility_mi": r["visibility_statute_mi"] or None,
            "weather": r["wx_string"] or None, "flight_category": r["flight_category"] or None})
        out.append(Observation(
            sid, "track", "weather", "airport", st.get("site") or sid, num(r["latitude"]), num(r["longitude"]),
            altitude=num(r["elevation_m"]), observed_at=parse_time(r["observation_time"]), refresh_interval_sec=3600,
            attribution_url=f"https://aviationweather.gov/data/metar/?id={sid}", codes=[sid], value_label=temp_label(t),
            metadata={"station": sid, "country": st.get("country"), "raw": r["raw_text"], "readings": data}))
    return out


@adapter("ndbc_obs", complete=False, expire_after=12 * 3600, history=True)
async def ndbc(ctx):
    async def stations() -> bytes:
        import defusedxml.ElementTree as ET
        root = ET.fromstring((await ctx.fetch("https://www.ndbc.noaa.gov/activestations.xml")).body)
        return jsonx.dumps({s.get("id").upper(): [s.get("name"), s.get("owner"), s.get("type")] for s in root.iter("station")})

    meta = jsonx.loads(await ctx.cached("stations", 86400, stations))
    lines = (await ctx.text("https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt")).splitlines()
    if not lines or not lines[0].startswith("#STN"):
        raise UpstreamError("unexpected NDBC header")
    header = lines[0].lstrip("#").split()
    # In this format MM is the month column, mm the minute column, and MM as a value means missing.
    out = []
    for line in lines[2:]:
        v = dict(zip(header, line.split(), strict=False))
        if len(v) < len(header):
            continue
        g = lambda k, v=v: num(v[k]) if v[k] != "MM" else None  # noqa: E731
        name, owner, kind = meta.get(v["STN"].upper(), [None, None, None])
        air, water = g("ATMP"), g("WTMP")
        data = drop_none({"temperature_c": air, "water_temperature_c": water, "dewpoint_c": g("DEWP"), "wind_direction": g("WDIR"),
                          "wind_speed_ms": g("WSPD"), "wind_gust_ms": g("GST"), "wave_height_m": g("WVHT"),
                          "wave_period_s": g("DPD"), "pressure_hpa": g("PRES")})
        out.append(Observation(
            v["STN"], "track", "weather", "marine", name or f"Station {v['STN']}", num(v["LAT"]), num(v["LON"]),
            observed_at=datetime(int(v["YYYY"]), int(v["MM"]), int(v["DD"]), int(v["hh"]), int(v["mm"]), tzinfo=UTC),
            refresh_interval_sec=3600, attribution_url=f"https://www.ndbc.noaa.gov/station_page.php?station={v['STN'].lower()}",
            codes=[v["STN"]], value_label=temp_label(air if air is not None else water),
            metadata={"station": v["STN"], "operator": owner, "platform": kind, "readings": data}))
    return out
