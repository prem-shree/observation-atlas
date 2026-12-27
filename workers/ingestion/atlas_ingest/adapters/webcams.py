import re
from datetime import UTC, datetime

from ..model import Observation, parse_time
from . import adapter
from .cameras import snapshot


@adapter("ndbc_buoycam")
async def buoycam(ctx):
    out = []
    for b in await ctx.json("https://www.ndbc.noaa.gov/buoycams.php"):
        img, when = b.get("img"), None
        if img and (m := re.search(r"_(\d{4})_(\d\d)_(\d\d)_(\d\d)(\d\d)\.jpg$", img)):
            when = datetime(*map(int, m.groups()), tzinfo=UTC)
        out.append(Observation(
            b["id"], "snapshot", "webcam", "ocean", b["name"], b["lat"], b["lng"], observed_at=when, refresh_interval_sec=3600,
            attribution_url=f"https://www.ndbc.noaa.gov/station_page.php?station={b['id']}", codes=[str(b["id"])],
            availability_status="available" if img else "offline",
            metadata={"station": b["id"], "view": "Panorama from the buoy", "media":
                      [snapshot(f"https://www.ndbc.noaa.gov/images/buoycam/{img}", 3600, "Panorama")] if img else []}))
    return out


@adapter("usgs_ashcam")
async def ashcam(ctx):
    out = []
    for w in (await ctx.json("https://volcview.wr.usgs.gov/ashcam-api/webcamApi/webcams"))["webcams"]:
        if w["webcamName"].startswith("x_") or w.get("hasImages") != "Y":
            continue
        partner = w.get("faaInd") == "Y" or bool(w.get("externalUrl"))
        link = str(w.get("externalUrl") or "").replace("http://", "https://")
        media = ([{"kind": "link", "url": link, "label": "View at the camera operator"}] if partner and link.startswith("https://")
                 else [] if partner else [snapshot(w["currentImageUrl"], 900)])
        out.append(Observation(
            w["webcamCode"], "snapshot", "webcam", "volcano", w["webcamName"], w["latitude"], w["longitude"],
            heading=w.get("bearingDeg"), altitude=w.get("elevationM"), observed_at=parse_time(w.get("lastImageTimestamp")),
            refresh_interval_sec=1800, attribution_url="https://volcview.wr.usgs.gov/ashcam-api/",
            metadata={"volcano": w.get("vName"), "volcano_number": w.get("vnum"),
                      "operator": "Partner camera" if partner else "USGS", "media": media}))
    return out
