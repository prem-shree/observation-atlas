import csv
import io
from datetime import UTC, datetime

from atlas_core.net import UpstreamError
from atlas_core.orbits import bearing, position, satrec

from ..model import Observation
from . import adapter

GROUP_SUB = {"stations": "station", "weather": "weather_sat", "gps-ops": "navigation", "galileo": "navigation",
             "resource": "earth_obs", "visual": "bright"}


def observe(fields: dict, sub: str, now: datetime) -> Observation | None:
    sat = satrec(fields)
    pos, ahead = position(sat, now), position(sat, datetime.fromtimestamp(now.timestamp() + 10, UTC))
    if not pos or not ahead:
        return None
    epoch = datetime.fromisoformat(fields["EPOCH"]).replace(tzinfo=UTC)
    motion = float(fields["MEAN_MOTION"])
    return Observation(
        fields["NORAD_CAT_ID"], "track", "satellite", sub, fields["OBJECT_NAME"], pos[0], pos[1],
        heading=bearing(pos[0], pos[1], ahead[0], ahead[1]), altitude=pos[2] * 1000, observed_at=now, refresh_interval_sec=20,
        attribution_url=f"https://celestrak.org/satcat/table-satcat.php?CATNR={fields['NORAD_CAT_ID']}", speed=pos[3] * 1000,
        codes=[fields["NORAD_CAT_ID"], fields["OBJECT_ID"]], metadata={
            "norad_id": int(fields["NORAD_CAT_ID"]), "international_designator": fields["OBJECT_ID"], "speed_ms": pos[3] * 1000,
            "inclination_deg": float(fields["INCLINATION"]), "period_min": round(1440 / motion, 2),
            "elements_epoch": epoch.isoformat(), "omm": fields})


@adapter("celestrak_gp")
async def celestrak(ctx):
    out: dict[str, Observation] = {}
    for group in ctx.config.get("groups", ["stations"]):
        text = await ctx.text(f"https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=csv")
        if not text.startswith("OBJECT_NAME,"):
            raise UpstreamError(f"unexpected CelesTrak response for {group}: {text[:80]!r}")
        for row in csv.DictReader(io.StringIO(text)):
            if row["NORAD_CAT_ID"] not in out and (o := observe(row, GROUP_SUB.get(group, "bright"), ctx.now)):
                out[row["NORAD_CAT_ID"]] = o
    return list(out.values())
