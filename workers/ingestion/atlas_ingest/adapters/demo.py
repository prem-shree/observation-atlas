"""Synthetic records for offline demonstrations. Availability is always `demo`, never `available`."""

import math
from datetime import timedelta

from ..model import Observation
from . import adapter


@adapter("demo")
async def demo(ctx):
    out = [Observation(f"camera-{i}", "snapshot", "webcam", "ocean", f"DEMO camera {i}", lat, lon, availability_status="demo",
                       metadata={"notice": "Synthetic demonstration record. Not a real camera."})
           for i, (lat, lon) in enumerate([(48.4, -8.0), (36.0, -30.0), (-20.0, 80.0)], 1)]
    for i in range(6):
        a = i * math.pi / 3
        out.append(Observation(
            f"vessel-{i}", "track", "maritime", "vessel", f"DEMO vessel {i}", 30 + 6 * math.sin(a), -40 + 8 * math.cos(a),
            heading=(90 - math.degrees(a)) % 360, observed_at=ctx.now - timedelta(minutes=i), availability_status="demo",
            metadata={"notice": "Synthetic demonstration record. Not a real vessel."}))
    return out
