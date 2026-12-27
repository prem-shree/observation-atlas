# Architecture

```
browser ── nginx ─┬─ web (Next.js)
   │              └─ api (FastAPI) ─┬─ PostgreSQL + PostGIS
   │                                └─ Redis
   │                worker ─────────┴── provider feeds
   └── map tiles, NASA imagery, and video from Caltrans and TfL
```

## Decisions

**One Python image, two processes.** The API and the worker share models and the guarded HTTP client, so they ship together and start with different commands. Media relaying is a module of the API, not a separate worker, because it answers requests and has no background work.

**The admin console is a route, not an app.** `/admin` uses the same components as the map. The API authorizes every admin call, so splitting it out would not add security.

**Clustering happens in SQL.** Each record stores its position on the web-mercator unit square. Grouping by grid cell is then plain arithmetic. Fewer than 400 matches, or zoom 13.5 and closer, returns individual records. The browser never receives the full data set.

**GeoJSON instead of vector tiles.** Replies stay below about 220 kB (roughly a fifth of that compressed), filters change often, and moving objects make tiles go stale within seconds. Past a few million records, tiles with `ST_AsMVT` would be the better choice.

**Satellites bypass clustering.** There are a few hundred, spread over the whole globe. The worker stores new positions every 15 seconds. For replay, the API computes them for the requested moment.

**History is what this deployment recorded.** `track_points` holds positions of aircraft and ships and readings of weather stations, for 48 hours by default. Gaps are drawn as gaps. Cameras are never archived.

## Freshness

| Value | Meaning |
|---|---|
| `current` | Provider timestamp within 2.5 reporting intervals |
| `delayed` | Within 8 intervals |
| `stale` | Older |
| `on_view` | The feed gives no capture time; it is read from the image when opened |
| `estimated` | Computed satellite position |
| `reference` | Fixed location |
| `historical` | Recorded position shown in replay |
| `demo` | Synthetic |

Only the provider's own timestamp counts. The time at which a feed was fetched is stored separately as `last_seen`.

## Ingestion

The scheduler claims due sources with `FOR UPDATE SKIP LOCKED`, and a Redis lock prevents overlapping runs, so more workers can be added with `docker compose up -d --scale worker=3`.

Each run fetches, validates, removes duplicates, stores everything in one transaction and writes a row to `ingestion_runs`. Late reports never overwrite newer ones.

| Situation | Behaviour |
|---|---|
| Timeout or 5xx | Two quick retries within the run |
| Failed run | Next run delayed 30 s, 60 s, 120 s and so on up to an hour, with jitter |
| `Retry-After` from the provider | Always respected |
| 8 failures in a row | Quarantine: one trial run every 6 hours until it succeeds |
| Empty reply from a complete feed | Counts as a failure; existing records stay |
| One Caltrans district fails | The run fails, so the other districts are not marked as withdrawn |

## Adding an adapter

1. Read the provider's terms. Add a `Source` to `registry.py` with the license, limits, exact allowed hosts and the basis for approval.
2. Write an async function in `atlas_ingest/adapters/` that returns `Observation` objects, decorated with `@adapter("name")`. Use only `ctx` for HTTP: it applies the allowlist, spacing and daily budget.
3. Set `complete=True` if each reply holds the whole feed. Set `expire_after` for things that move. Set `history=True` only if the license allows storage.
4. Add a trimmed real response to `tests/fixtures` and a test.
5. Run `python scripts/build_source_docs.py`.

## Performance

Measured with `scripts/loadtest.py` on 4 cores that also ran the database, API, web server and the load generator, with 134,652 records:

| | |
|---|---|
| Uncached whole-world view | 120-130 ms |
| Uncached city view | 3-7 ms |
| 24 clients without pause for 12 s | 212 requests/s, median 27 ms, 95th percentile 401 ms |

Identical requests share a 10-second cache entry, and identical requests that arrive together share one query.
