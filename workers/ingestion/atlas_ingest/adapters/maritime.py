from datetime import timedelta

from ..model import Observation, num, parse_time
from . import adapter

KT = 0.514444
NAV_STATUS = {0: "Under way using engine", 1: "At anchor", 2: "Not under command", 3: "Restricted manoeuvrability",
              4: "Constrained by draught", 5: "Moored", 6: "Aground", 7: "Engaged in fishing", 8: "Under way sailing"}


def ship_class(code: int | None) -> tuple[str, str]:
    c = code or 0
    if 60 <= c <= 69:
        return "passenger", "Passenger"
    if 70 <= c <= 79:
        return "cargo", "Cargo"
    if 80 <= c <= 89:
        return "tanker", "Tanker"
    return "vessel", {30: "Fishing", 31: "Towing", 32: "Towing", 33: "Dredging", 35: "Military", 50: "Pilot vessel",
                      51: "Search and rescue", 52: "Tug", 53: "Port tender", 55: "Law enforcement"}.get(
                          c, "High-speed craft" if 40 <= c <= 49 else "Other")


@adapter("digitraffic_ais", complete=False, expire_after=1800, history=True)
async def ais(ctx):
    vessels = {v["mmsi"]: v for v in await ctx.json("https://meri.digitraffic.fi/api/ais/v1/vessels")}
    since = int((ctx.now - timedelta(minutes=30)).timestamp() * 1000)
    doc = await ctx.json(f"https://meri.digitraffic.fi/api/ais/v1/locations?from={since}")
    out = []
    for f in doc["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
        v = vessels.get(f["mmsi"], {})
        sub, kind = ship_class(v.get("shipType"))
        # AIS sentinels: heading 511, course 360 and speed 102.3 mean "not available".
        course = p["cog"] if num(p.get("cog")) is not None and p["cog"] < 360 else None
        sog = p["sog"] if num(p.get("sog")) is not None and p["sog"] < 102 else None
        length = (v.get("referencePointA") or 0) + (v.get("referencePointB") or 0)
        out.append(Observation(
            f["mmsi"], "track", "maritime", sub, v.get("name") or f"MMSI {f['mmsi']}", lat, lon,
            heading=p["heading"] if p.get("heading", 511) < 360 else course, observed_at=parse_time(p["timestampExternal"]),
            refresh_interval_sec=180, attribution_url="https://www.digitraffic.fi/en/marine-traffic/",
            speed=sog * KT if sog is not None else None, codes=[str(f["mmsi"]), str(v.get("imo") or ""), v.get("callSign") or ""],
            metadata={"mmsi": f["mmsi"], "imo": v.get("imo") or None, "callsign": v.get("callSign") or None, "ship_type": kind,
                      "speed_ms": sog * KT if sog is not None else None, "course": course,
                      "navigation_status": NAV_STATUS.get(p.get("navStat")), "destination": v.get("destination") or None,
                      "draught_m": v["draught"] / 10 if v.get("draught") else None, "length_m": length or None}))
    return out


@adapter("natural_earth_ports")
async def ports(ctx):
    doc = await ctx.json(ctx.source["api_endpoint"], conditional=True)
    out = []
    for f in doc["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
        site = str(p.get("website") or "").strip()
        out.append(Observation(p["ne_id"], "static_location", "maritime", "port", f"Port of {p['name']}", lat, lon,
                               attribution_url="https://www.naturalearthdata.com/downloads/10m-cultural-vectors/ports/",
                               metadata={"website_as_published": site or None, "scale_rank": p.get("scalerank")}))
    return out
