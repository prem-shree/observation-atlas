"""How old is an observation allowed to look?

`current` / `delayed` / `stale` describe data with a provider timestamp.
`reference` is fixed infrastructure, `estimated` is a computed position,
`on_view` means the feed gives no capture time until its media is opened.
"""

from datetime import UTC, datetime


def freshness(source_type: str, category: str, observed_at: datetime | None, refresh_sec: int | None,
              availability: str = "available", now: datetime | None = None) -> str:
    if availability == "demo":
        return "demo"
    if category == "satellite":
        return "estimated"
    if source_type == "static_location":
        return "reference"
    if observed_at is None:
        return "on_view"
    age = ((now or datetime.now(UTC)) - observed_at).total_seconds()
    interval = max(refresh_sec or 600, 60)
    if age <= interval * 2.5:
        return "current"
    return "delayed" if age <= interval * 8 else "stale"
