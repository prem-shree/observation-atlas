"""SGP4 propagation. Results are model estimates, not measurements."""

import math
from datetime import UTC, datetime, timedelta

from sgp4 import omm
from sgp4.api import Satrec, jday

A = 6378.137
E2 = 6.69437999014e-3
MAX_ELEMENT_AGE = timedelta(days=14)


def satrec(fields: dict) -> Satrec:
    sat = Satrec()
    omm.initialize(sat, {k: str(v) for k, v in fields.items()})
    return sat


def _gmst(jd: float) -> float:
    t = (jd - 2451545.0) / 36525.0
    sec = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t * t - 6.2e-6 * t**3
    return math.radians((sec % 86400) / 240.0)


def position(sat: Satrec, when: datetime) -> tuple[float, float, float, float] | None:
    """(lat, lon, altitude_km, speed_km_s) or None when the model rejects the epoch."""
    when = when.astimezone(UTC)
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
    err, r, v = sat.sgp4(jd, fr)
    if err or any(math.isnan(c) for c in r):
        return None
    theta = _gmst(jd + fr)
    x = r[0] * math.cos(theta) + r[1] * math.sin(theta)
    y = -r[0] * math.sin(theta) + r[1] * math.cos(theta)
    z = r[2]
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - E2))
    n = A
    for _ in range(5):
        n = A / math.sqrt(1 - E2 * math.sin(lat) ** 2)
        lat = math.atan2(z + E2 * n * math.sin(lat), p)
    alt = p / math.cos(lat) - n if abs(lat) < math.radians(89) else abs(z) / abs(math.sin(lat)) - n * (1 - E2)
    lon = (math.degrees(math.atan2(y, x)) + 540) % 360 - 180
    return math.degrees(lat), lon, alt, math.sqrt(sum(c * c for c in v))


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a, b, d = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    return math.degrees(math.atan2(math.sin(d) * math.cos(b),
                                   math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))) % 360


def ground_track(sat: Satrec, centre: datetime, before_min: int, after_min: int, step_sec: int = 60) -> list[dict]:
    points = []
    for s in range(-before_min * 60, after_min * 60 + 1, step_sec):
        t = centre + timedelta(seconds=s)
        if pos := position(sat, t):
            points.append({"observed_at": t, "latitude": pos[0], "longitude": pos[1],
                           "altitude": pos[2] * 1000, "speed": pos[3] * 1000, "heading": None})
    for a, b in zip(points, points[1:], strict=False):
        a["heading"] = bearing(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    return points
