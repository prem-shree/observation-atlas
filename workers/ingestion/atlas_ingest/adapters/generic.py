"""GeoJSON point feeds approved by an administrator. The field mapping lives in sources.config."""

from atlas_core.net import UpstreamError

from ..model import Observation, clean_text, compass, num, parse_time
from . import adapter


def dig(obj, path: str | None):
    for key in (path or "").split("."):
        if not key or not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def parse_geojson(doc: dict, source: dict) -> list[Observation]:
    cfg = source["config"]
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise UpstreamError("response is not a GeoJSON FeatureCollection")
    out = []
    for f in doc["features"]:
        geom, props = f.get("geometry") or {}, f.get("properties") or {}
        if geom.get("type") != "Point":
            continue
        native = f.get("id") if f.get("id") is not None else dig(props, cfg.get("id_field"))
        if native is None:
            continue
        lon, lat = geom["coordinates"][:2]
        raw = dig(props, cfg.get("heading_field"))
        image = str(dig(props, cfg.get("image_field")) or "")
        media = []
        if source["media_policy"] in ("proxy", "direct") and image.startswith("https://"):
            media = [{"kind": "snapshot", "url": image, "label": "Snapshot", "refresh_sec": source["interval_sec"]}]
        out.append(Observation(
            native, cfg.get("source_type", "static_location"), source["category"], cfg["subcategory"],
            clean_text(dig(props, cfg.get("name_field"))) or str(native), lat, lon,
            heading=num(raw) if num(raw) is not None else compass(raw), observed_at=parse_time(dig(props, cfg.get("time_field"))),
            refresh_interval_sec=source["interval_sec"], attribution_url=source["attribution_url"], metadata={"media": media}))
    return out


@adapter("geojson")
async def geojson(ctx):
    return parse_geojson(await ctx.json(ctx.source["api_endpoint"], max_bytes=32 << 20), ctx.source)
