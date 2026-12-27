import asyncio
import re

import defusedxml.ElementTree as ET
from atlas_core.net import UpstreamError

from ..model import Observation, clean_text, compass, num, parse_time
from . import adapter


def snapshot(url: str, refresh: int, label: str = "Snapshot", **extra) -> dict:
    return {"kind": "snapshot", "url": url, "label": label, "refresh_sec": refresh, **extra}


@adapter("tfl_jamcams")
async def tfl(ctx):
    out = []
    for p in await ctx.json("https://api.tfl.gov.uk/Place/Type/JamCam"):
        props = {a["key"]: a["value"] for a in p.get("additionalProperties", [])}
        media = []
        if props.get("imageUrl"):
            media.append(snapshot(props["imageUrl"], 300))
        if props.get("videoUrl"):
            media.append({"kind": "mp4", "url": props["videoUrl"], "label": "Recent clip", "refresh_sec": 300})
        out.append(Observation(
            p["id"], "snapshot", "traffic_camera", "urban", p["commonName"], p["lat"], p["lon"],
            heading=compass(props.get("view")), refresh_interval_sec=300, attribution_url="https://tfl.gov.uk/traffic/status/",
            availability_status="available" if props.get("available") == "true" else "offline",
            metadata={"view": props.get("view"), "locality": "London, United Kingdom", "media": media}))
    return out


@adapter("caltrans_cctv")
async def caltrans(ctx):
    async def district(n: int):
        return n, await ctx.json(f"https://cwwp2.dot.ca.gov/data/d{n}/cctv/cctvStatusD{n:02d}.json")

    results = await asyncio.gather(*(district(n) for n in range(1, 13)), return_exceptions=True)
    failed = [r for r in results if isinstance(r, BaseException)]
    if failed:
        # A partial run must not mark the missing districts' cameras as withdrawn.
        raise UpstreamError(f"{len(failed)} of 12 districts failed: {failed[0]}", getattr(failed[0], "status", None))
    out = []
    for n, doc in results:
        for item in doc.get("data", []):
            c = item["cctv"]
            loc, img = c["location"], c["imageData"]
            minutes = num(img["static"].get("currentImageUpdateFrequency")) or 5
            refresh = int(max(minutes, 1) * 60)
            media = []
            stream = img.get("streamingVideoURL") or ""
            if stream.startswith("https://wzmedia.dot.ca.gov/"):
                media.append({"kind": "hls", "url": stream, "label": "Live stream"})
            still = img["static"].get("currentImageURL") or ""
            if still.startswith("https://"):
                media.append(snapshot(still, refresh))
            out.append(Observation(
                f"d{n}-{c['index']}", "stream" if media and media[0]["kind"] == "hls" else "snapshot",
                "traffic_camera", "highway", re.sub(r"\s+:\s+", ": ", re.sub(r"\s+--\s+", ", ", loc["locationName"])), loc["latitude"], loc["longitude"],
                heading=compass(loc.get("direction")),
                altitude=(e * 0.3048 if (e := num(loc.get("elevation"))) else None),
                refresh_interval_sec=refresh, attribution_url="https://cwwp2.dot.ca.gov/vm/iframemap.htm",
                availability_status="available" if c.get("inService") == "true" else "offline",
                metadata={"route": loc.get("route"), "county": loc.get("county"), "near": loc.get("nearbyPlace"),
                          "district": n, "direction": loc.get("direction"), "locality": "California, United States",
                          "media": media}))
    return out


@adapter("lta_traffic_images")
async def lta(ctx):
    doc = await ctx.json("https://api.data.gov.sg/v1/transport/traffic-images")
    items = doc.get("items") or []
    if not items or "cameras" not in items[0]:
        raise UpstreamError("feed contained no cameras")
    return [Observation(
        c["camera_id"], "snapshot", "traffic_camera", "highway", f"Expressway camera {c['camera_id']}",
        c["location"]["latitude"], c["location"]["longitude"], observed_at=parse_time(c["timestamp"]),
        refresh_interval_sec=300, attribution_url="https://onemotoring.lta.gov.sg/content/onemotoring/home/driving/traffic_information/traffic-cameras.html",
        codes=[c["camera_id"]], metadata={"locality": "Singapore", "media": [snapshot(c["image"], 120)]})
        for c in items[0]["cameras"]]


@adapter("digitraffic_weathercam")
async def weathercam(ctx):
    base = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
    stations = await ctx.json(base)
    times = {p["id"]: p.get("measuredTime") for s in (await ctx.json(f"{base}/data"))["stations"] for p in s["presets"]}
    out = []
    for f in stations["features"]:
        p, (lon, lat, *_) = f["properties"], f["geometry"]["coordinates"]
        presets = [x["id"] for x in p.get("presets", []) if x.get("inCollection")]
        if not presets:
            continue
        seen = [t for t in (parse_time(times.get(x)) for x in presets) if t]
        road, _, place = p["name"].replace("_", " ").partition(" ")
        kind, number = road.rstrip("0123456789"), road.lstrip("abcdefghijklmnopqrstuvwxyz")
        # Digitraffic prefixes: vt main road, kt trunk road, st regional road, yt connecting road.
        name = f"Road {number}, {place}" if kind in {"vt", "kt", "st", "yt"} and place else p["name"].replace("_", " ")
        out.append(Observation(
            f["id"], "snapshot", "traffic_camera", "road_weather", name, lat, lon, observed_at=max(seen, default=None),
            refresh_interval_sec=600, attribution_url="https://liikennetilanne.fintraffic.fi/", codes=[f["id"]],
            availability_status="available" if p.get("collectionStatus") == "GATHERING" else "offline",
            metadata={"locality": "Finland", "station": p["name"], "media": [
                snapshot(f"https://weathercam.digitraffic.fi/{x}.jpg", 600, f"View {i + 1}", observed_at=times.get(x))
                for i, x in enumerate(presets)]}))
    return out


@adapter("hk_td_snapshots")
async def hongkong(ctx):
    res = await ctx.fetch("https://static.data.gov.hk/td/traffic-snapshot-images/code/Traffic_Camera_Locations_En.xml")
    out = []
    for img in ET.fromstring(res.body).iter("image"):
        v = {c.tag: (c.text or "").strip() for c in img}
        out.append(Observation(
            v["key"], "snapshot", "traffic_camera", "urban", v["description"].rsplit(" [", 1)[0], num(v["latitude"]),
            num(v["longitude"]), refresh_interval_sec=120, attribution_url="https://traffic.td.gov.hk/", codes=[v["key"]],
            metadata={"locality": f"{v.get('district')}, Hong Kong", "media": [snapshot(v["url"], 120)]}))
    return out


@adapter("nsw_live_traffic")
async def nsw(ctx):
    doc = await ctx.json("https://data.livetraffic.com/cameras/traffic-cam.json")
    out = []
    for f in doc["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
        out.append(Observation(
            f["id"], "snapshot", "traffic_camera", "urban" if str(p.get("region", "")).startswith("SYD") else "highway",
            p["title"], lat, lon, heading=compass(p.get("direction")), attribution_url="https://www.livetraffic.com/traffic-cameras",
            metadata={"view": clean_text(p.get("view"), 300), "locality": "New South Wales, Australia",
                      "media": [{"kind": "link", "url": "https://www.livetraffic.com/traffic-cameras", "label": "View at Live Traffic NSW"}]}))
    return out
