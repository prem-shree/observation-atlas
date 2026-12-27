from datetime import UTC, datetime, timedelta

import pytest
from atlas_api.routes.media import sniff
from atlas_api.routes.search import parse_coordinates
from atlas_core.freshness import freshness
from atlas_core.logging import redact
from atlas_core.orbits import ground_track, position, satrec
from atlas_core.registry import CATEGORIES, SOURCES
from atlas_ingest import policy
from atlas_ingest.adapters import ADAPTERS

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize("age,expected", [(0, "current"), (24 * 60, "current"), (26 * 60, "delayed"), (79 * 60, "delayed"), (81 * 60, "stale"), (86400, "stale")])
def test_old_data_is_never_called_current(age, expected):
    assert freshness("snapshot", "traffic_camera", NOW - timedelta(seconds=age), 600, now=NOW) == expected


def test_freshness_special_cases():
    assert freshness("track", "satellite", NOW, 20, now=NOW) == "estimated"
    assert freshness("static_location", "aviation", None, None, now=NOW) == "reference"
    assert freshness("stream", "traffic_camera", None, 300, now=NOW) == "on_view"
    assert freshness("track", "maritime", NOW, 60, "demo", now=NOW) == "demo"


def test_backoff_grows_and_is_capped():
    delays = [policy.backoff(n, rng=lambda: 1) for n in range(1, 12)]
    assert delays[:4] == [30, 60, 120, 240] and max(delays) == policy.MAX_BACKOFF
    assert policy.backoff(3, rng=lambda: 0) == 60  # jitter never drops below half


def test_failures_lead_to_quarantine_then_slow_probes():
    assert policy.after_failure(1, 600).state == "degraded"
    d = policy.after_failure(policy.QUARANTINE_AFTER, 60)
    assert d.state == "quarantined" and d.delay == policy.RECOVERY_PROBE


def test_provider_retry_after_wins():
    assert policy.after_failure(1, 60, retry_after=5000).delay == 5000


def test_only_transient_errors_retry_at_once():
    assert policy.should_retry(503, 0) and not policy.should_retry(429, 0) and not policy.should_retry(404, 0) and not policy.should_retry(503, policy.RETRY_LIMIT)


@pytest.mark.parametrize("q,want", [("51.5, -0.12", (51.5, -0.12)), ("51.5 -0.12", (51.5, -0.12)), ("33.86 S, 151.21 E", (-33.86, 151.21)), ("40°26'46\"N 79°58'56\"W", (40.4461, -79.9822)),
                                    ("91, 0", None), ("0, 181", None), ("london", None), ("12", None)])
def test_coordinate_search(q, want):
    got = parse_coordinates(q)
    assert (got is None) if want is None else got == pytest.approx(want, abs=1e-3)


def test_media_type_comes_from_bytes():
    assert sniff(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff(b"<svg onload=alert(1)>") is None and sniff(b"<html>") is None and sniff(b"") is None


def test_logs_redact_secrets():
    assert "hunter2" not in redact("GET /x?api_key=hunter2&y=1 token: hunter2")


def test_orbit_matches_reference():
    """The SGP4 verification case for satellite 5 (Vallado 2006), as OMM fields, propagated to epoch."""
    sat = satrec({"OBJECT_NAME": "VANGUARD 1", "OBJECT_ID": "1958-002B", "EPOCH": "2000-06-27T18:50:19.733568", "MEAN_MOTION": 10.82419157, "ECCENTRICITY": 0.1859667, "INCLINATION": 34.2682,
                  "RA_OF_ASC_NODE": 348.7242, "ARG_OF_PERICENTER": 331.7664, "MEAN_ANOMALY": 19.3264, "EPHEMERIS_TYPE": 0, "CLASSIFICATION_TYPE": "U", "NORAD_CAT_ID": 5, "ELEMENT_SET_NO": 475,
                  "REV_AT_EPOCH": 41366, "BSTAR": 2.8098e-05, "MEAN_MOTION_DOT": 2.3e-07, "MEAN_MOTION_DDOT": 0})
    t = datetime(2000, 6, 27, 18, 50, 19, 733568, tzinfo=UTC)
    lat, lon, alt, speed = position(sat, t)
    # Published TEME state at epoch: r = (7022.465, -1400.083, 0.040) km, v = (1.894, 6.406, 4.535) km/s.
    assert abs(lat) < 0.01 and alt == pytest.approx((7022.465**2 + 1400.083**2) ** 0.5 - 6378.137, abs=0.1) and speed == pytest.approx(8.0739, abs=0.001)
    assert -180 <= lon <= 180
    pts = ground_track(sat, t, 10, 10)
    assert len(pts) == 21 and all(0 <= p["heading"] < 360 for p in pts[:-1])


def test_registry_is_complete():
    for s in SOURCES:
        assert s.adapter in ADAPTERS and s.category in CATEGORIES and s.review and s.terms_url.startswith("https://") and s.allowed_hosts
        assert s.interval_sec >= s.min_interval_sec
        assert s.redistribution or not s.enabled, f"{s.id} forbids redistribution but is on"
        if ADAPTERS[s.adapter].history:
            assert s.license_tier != "restricted" or not s.enabled
