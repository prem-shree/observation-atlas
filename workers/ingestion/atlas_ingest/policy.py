"""Retry, circuit-breaker and quarantine policy. Pure functions, so the rules can be tested directly."""

import random
from dataclasses import dataclass

RETRY_LIMIT = 2              # immediate retries inside one run, for transient errors only
DEGRADED_AFTER = 1
QUARANTINE_AFTER = 8         # consecutive failed runs
BASE_BACKOFF = 30.0
MAX_BACKOFF = 3600.0
RECOVERY_PROBE = 6 * 3600.0  # a quarantined source gets one trial run this often
TRANSIENT = {None, 408, 500, 502, 503, 504}


@dataclass(frozen=True)
class Decision:
    state: str
    delay: float


def backoff(failures: int, rng=random.random) -> float:
    """Exponential with jitter in [0.5, 1.0] of the nominal delay, so sources do not retry in step."""
    return min(BASE_BACKOFF * 2 ** max(failures - 1, 0), MAX_BACKOFF) * (0.5 + rng() / 2)


def after_failure(failures: int, interval: float, retry_after: float | None = None, rng=random.random) -> Decision:
    if failures >= QUARANTINE_AFTER:
        return Decision("quarantined", max(RECOVERY_PROBE, retry_after or 0))
    # Never retry sooner than the provider asked, and never faster than the backoff for slow feeds.
    delay = max(backoff(failures, rng), retry_after or 0)
    if not retry_after:
        delay = min(delay, max(interval, BASE_BACKOFF))
    return Decision("degraded", delay)


def should_retry(status: int | None, attempt: int) -> bool:
    return attempt < RETRY_LIMIT and status in TRANSIENT
