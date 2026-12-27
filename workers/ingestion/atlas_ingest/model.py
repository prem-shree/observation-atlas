"""The normalised observation every adapter produces, and its validation."""

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from atlas_core.registry import CATEGORIES

ID_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
FUTURE_TOLERANCE = timedelta(minutes=10)
SOURCE_TYPES = {"stream", "snapshot", "track", "static_location"}


class Invalid(ValueError):
    pass


@dataclass
class Observation:
    native_id: str
    source_type: str
    category: str
    subcategory: str
    name: str
    latitude: float
    longitude: float
    heading: float | None = None
    altitude: float | None = None  # metres
    observed_at: datetime | None = None
    refresh_interval_sec: int | None = None
    attribution_url: str | None = None
    availability_status: str = "available"
    codes: list[str] = field(default_factory=list)
    value_label: str | None = None
    metadata: dict = field(default_factory=dict)
    speed: float | None = None  # metres per second, recorded on tracks


def clean_id(value) -> str:
    return ID_UNSAFE.sub("-", str(value)).strip("-")[:120]


def clean_text(value, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", CONTROL.sub(" ", str(value or ""))).strip()[:limit]


def num(value) -> float | None:
    """A finite float, or None for blanks, sentinels and junk."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def parse_time(value) -> datetime | None:
    """ISO 8601, or epoch seconds / milliseconds, to aware UTC. Naive text is not guessed at."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, UTC)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(UTC) if dt.tzinfo else None


_POINTS = {"N": 0, "NNE": 22.5, "NE": 45, "ENE": 67.5, "E": 90, "ESE": 112.5, "SE": 135, "SSE": 157.5,
           "S": 180, "SSW": 202.5, "SW": 225, "WSW": 247.5, "W": 270, "WNW": 292.5, "NW": 315, "NNW": 337.5}


def compass(value) -> float | None:
    """'North', 'Northbound', 'NW', 'N-W' to degrees; None when it is not a plain direction."""
    text = re.sub(r"[^a-z]", "", str(value or "").lower())
    text = text.removesuffix("bound").removesuffix("erly")
    for word, letter in (("north", "n"), ("south", "s"), ("east", "e"), ("west", "w")):
        text = text.replace(word, letter)
    return _POINTS.get(text.upper())


def validate(o: Observation, now: datetime) -> Observation:
    o.native_id = clean_id(o.native_id)
    if not o.native_id:
        raise Invalid("missing id")
    if o.source_type not in SOURCE_TYPES:
        raise Invalid("unknown source type")
    if o.subcategory not in CATEGORIES.get(o.category, {}).get("subcategories", {}):
        raise Invalid("unknown category")
    lat, lon = num(o.latitude), num(o.longitude)
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 360:
        raise Invalid("bad coordinates")
    if lat == 0 and lon == 0:
        raise Invalid("null island")
    o.latitude, o.longitude = lat, (lon + 540) % 360 - 180 if abs(lon) > 180 else lon
    o.name = clean_text(o.name) or o.native_id
    heading = num(o.heading)
    o.heading = heading % 360 if heading is not None and 0 <= heading <= 360 else None
    o.altitude = num(o.altitude)
    if o.observed_at is not None:
        if o.observed_at.tzinfo is None:
            raise Invalid("timestamp without zone")
        o.observed_at = o.observed_at.astimezone(UTC)
        if o.observed_at > now + FUTURE_TOLERANCE:
            raise Invalid("timestamp in the future")
    if o.source_type == "track" and o.observed_at is None:
        raise Invalid("track without timestamp")
    o.codes = list(dict.fromkeys(c.strip().upper() for c in o.codes if c and c.strip()))[:8]
    return o
