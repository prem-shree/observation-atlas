import csv
import io
import time
from datetime import timedelta

from atlas_core.config import get_settings
from atlas_core.net import UpstreamError

from ..model import Observation, num, parse_time
from . import adapter

FT, KT = 0.3048, 0.514444
TYPES = {"large_airport", "medium_airport", "small_airport", "seaplane_base", "heliport"}


@adapter("ourairports")
async def airports(ctx):
    text = await ctx.text("https://davidmegginson.github.io/ourairports-data/airports.csv", conditional=True)
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if r["type"] not in TYPES:  # closed fields and balloonports are left out
            continue
        elev = num(r["elevation_ft"])
        out.append(Observation(
            r["id"], "static_location", "aviation", r["type"], r["name"], num(r["latitude_deg"]), num(r["longitude_deg"]),
            altitude=elev * FT if elev is not None else None, attribution_url=f"https://ourairports.com/airports/{r['ident']}/",
            codes=[r.get("iata_code"), r.get("icao_code"), r.get("gps_code"), r["ident"]], value_label=r.get("iata_code") or None,
            metadata={"iata": r.get("iata_code") or None, "icao": r.get("icao_code") or r["ident"], "municipality": r["municipality"] or None,
                      "country": r["iso_country"], "scheduled_service": r["scheduled_service"] == "yes",
                      "website": r.get("home_link") if str(r.get("home_link")).startswith("https://") else None}))
    return out


def aircraft(hexid, callsign, lat, lon, when, *, track, alt_m, speed, ground, extra) -> Observation:
    label = (callsign or "").strip()
    return Observation(
        hexid, "track", "aviation", "aircraft", label or extra.get("registration") or hexid.upper(), lat, lon, heading=track,
        altitude=0 if ground else alt_m, observed_at=when, speed=speed, codes=[hexid, label, extra.get("registration") or ""],
        value_label=label or None, metadata={"icao24": hexid, "callsign": label or None, "on_ground": ground,
                                             "speed_ms": speed, **{k: v for k, v in extra.items() if v is not None}})


def parse_readsb(doc: dict, refresh: int) -> list[Observation]:
    now = parse_time(doc["now"])
    out = []
    for a in doc.get("ac") or []:
        if a.get("lat") is None or a["hex"].startswith("~"):  # ~ marks non-ICAO addresses
            continue
        ground = a.get("alt_baro") == "ground"
        alt, gs = num(a.get("alt_geom") or a.get("alt_baro")), num(a.get("gs"))
        o = aircraft(a["hex"], a.get("flight"), a["lat"], a["lon"], now - timedelta(seconds=num(a.get("seen_pos")) or 0),
                     track=a.get("track") if a.get("track") is not None else a.get("true_heading"),
                     alt_m=alt * FT if alt is not None else None, speed=gs * KT if gs is not None else None, ground=ground,
                     extra={"registration": a.get("r"), "aircraft_type": a.get("t"), "squawk": a.get("squawk"),
                            "position_source": a.get("type")})
        o.refresh_interval_sec = refresh
        out.append(o)
    return out


@adapter("adsb_lol", complete=False, expire_after=1200, history=True)
async def adsb_lol(ctx):
    """One configured region per run, in turn, so the keyless daily quota lasts the day."""
    cfg = get_settings()
    hubs = [tuple(float(x) for x in h.split(",")) for h in cfg.adsb_hubs.split(";") if h.strip()]
    interval = ctx.source["interval_sec"]
    lat, lon, dist = hubs[int(time.time() // interval) % len(hubs)]
    headers = {"x-api-key": cfg.adsb_lol_api_key} if cfg.adsb_lol_api_key else None
    doc = await ctx.json(f"https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{min(int(dist), 250)}", headers=headers)
    return parse_readsb(doc, interval * len(hubs))


@adapter("opensky", complete=False, expire_after=1200, history=True)
async def opensky(ctx):
    cfg = get_settings()
    token = await ctx.json(
        "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token", method="POST",
        data={"grant_type": "client_credentials", "client_id": cfg.opensky_client_id, "client_secret": cfg.opensky_client_secret})
    if "access_token" not in token:
        raise UpstreamError("OpenSky did not return an access token", 401)
    doc = await ctx.json("https://opensky-network.org/api/states/all",
                         headers={"Authorization": f"Bearer {token['access_token']}"})
    out = []
    for s in doc.get("states") or []:
        if s[5] is None or s[6] is None or not s[3]:
            continue
        o = aircraft(s[0], s[1], s[6], s[5], parse_time(s[3]), track=s[10], alt_m=s[13] if s[13] is not None else s[7],
                     speed=s[9], ground=bool(s[8]), extra={"origin_country": s[2], "squawk": s[14]})
        o.refresh_interval_sec = ctx.source["interval_sec"]
        out.append(o)
    return out
