import csv
import io

from ..model import Observation, num
from . import adapter

FUELS = {"Hydro": "hydro", "Wind": "wind", "Solar": "solar", "Nuclear": "nuclear", "Coal": "fossil", "Gas": "fossil", "Oil": "fossil",
         "Petcoke": "fossil"}


@adapter("wri_power_plants")
async def plants(ctx):
    text = await ctx.text(ctx.source["api_endpoint"], conditional=True)
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        mw = num(r["capacity_mw"])
        out.append(Observation(
            r["gppd_idnr"], "static_location", "infrastructure", FUELS.get(r["primary_fuel"], "other_power"), r["name"],
            num(r["latitude"]), num(r["longitude"]), attribution_url="https://github.com/wri/global-power-plant-database",
            metadata={"capacity_mw": round(mw, 1) if mw is not None else None, "primary_fuel": r["primary_fuel"], "country": r["country_long"],
                      "owner": r["owner"] or None, "commissioned": int(y) if (y := num(r["commissioning_year"])) else None,
                      "original_source": r["source"] or None, "data_vintage": "2021 release"}))
    return out


@adapter("ourairports_navaids")
async def navaids(ctx):
    text = await ctx.text("https://davidmegginson.github.io/ourairports-data/navaids.csv", conditional=True)
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        khz, elev = num(r["frequency_khz"]), num(r["elevation_ft"])
        out.append(Observation(
            r["id"], "static_location", "infrastructure", "navaid", f"{r['name']} {r['type']}", num(r["latitude_deg"]), num(r["longitude_deg"]),
            altitude=elev * 0.3048 if elev is not None else None, attribution_url="https://ourairports.com/navaids/",
            codes=[r["ident"]], metadata={"ident": r["ident"], "navaid_type": r["type"], "country": r["iso_country"],
                                          "frequency": f"{khz / 1000:g} MHz" if khz and khz >= 10000 else f"{khz:g} kHz" if khz else None,
                                          "associated_airport": r["associated_airport"] or None}))
    return out
