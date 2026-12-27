# Observation Atlas

A full-screen map of public observations: traffic cameras, webcams, aircraft, ships, weather stations, satellites and infrastructure. Every record shows its source, its license and how old it is.

About 134,000 records from 17 public feeds load on first start. No API keys are needed.

## Start

You need Docker with Compose, about 2 GB of memory and internet access.

```bash
cp .env.example .env
```

Set `POSTGRES_PASSWORD` in `.env`. To use the admin console, also set `ADMIN_TOKEN` to 24 characters or more. `openssl rand -hex 32` makes a good value for either.

```bash
docker compose up -d --build --wait
```

Open <http://localhost:8080>. The map fills within about 15 seconds. The admin console is at `/admin` and the API reference at `/api/docs`.

Without internet access, the Atlas still starts, with a bundled copy of about 6,400 airports and ports on a simple coastline. Those records carry the date of the copy.

## What each layer shows

| Layer | Sources | What to know |
|---|---|---|
| Traffic cameras | Caltrans, TfL, Fintraffic, Hong Kong, Singapore, NSW | Live video for Caltrans, short clips for TfL, stills elsewhere. NSW is link-only. |
| Public webcams | NOAA BuoyCAMs, USGS volcano cameras | Partner-run volcano cameras are link-only. |
| Aviation | OurAirports, adsb.lol | Aircraft cover three 250-nautical-mile regions, each sampled about every 9 minutes, because the keyless quota is 500 requests a day. |
| Maritime | Fintraffic AIS, Natural Earth ports | Ships cover the Baltic near Finland. No open global AIS feed permits redistribution. |
| Weather | NOAA METAR, NOAA buoys | Global |
| Satellites | CelesTrak | Positions are computed with SGP4, never measured, and are labelled that way. |
| Infrastructure | WRI power plants, OurAirports navaids | The power plant data is a 2021 release. |

`docs/data-sources.md` lists the terms, limits and approval basis for each source, and the sources that were reviewed and left out.

## Common changes

**More aircraft.** Get a free adsb.lol key and set `ADSB_LOL_API_KEY`. Change regions with `ADSB_HUBS`. Then lower the interval in `/admin`. The source also has a fixed budget of 500 requests a day (`daily_budget` in the registry), so raise that to match your key.

**OpenSky.** Set `OPENSKY_CLIENT_ID` and `OPENSKY_CLIENT_SECRET`, confirm that OpenSky's terms fit your use, then turn the source on in `/admin`. This adapter was written from OpenSky's documentation and has not run against the live service.

**Another feed.** GeoJSON point feeds can be added in `/admin` under "Add a source". Other formats need an adapter: see `docs/architecture.md`.

**Demonstration records.** `SEED_DEMO=true` adds a few synthetic objects, each named and labelled DEMO.

## Develop

```bash
uv venv .venv --python 3.13 && uv pip install -p .venv/bin/python -e '.[dev]'
```
```bash
docker run -d --name atlas-dev-db -e POSTGRES_USER=atlas -e POSTGRES_PASSWORD=atlas -p 127.0.0.1:5432:5432 postgis/postgis:16-3.4 && docker run -d --name atlas-dev-redis -p 127.0.0.1:6379:6379 redis:7-alpine
```
```bash
scripts/dev.sh
```
```bash
cd apps/web && npm ci && npm run dev
```

The web app is then on port 3000 and the API on port 8000.

| Check | Command |
|---|---|
| Backend tests (they create and drop a database named `atlas_test`) | `.venv/bin/pytest` |
| Lint | `.venv/bin/ruff check .` |
| Frontend tests | `cd apps/web && npm test` |
| Browser tests (build with `NEXT_PUBLIC_TEST_HOOKS=1`; needs Playwright) | `node tests/e2e.cjs http://127.0.0.1:3000` |
| Load test | `.venv/bin/python scripts/loadtest.py` |

## Layout

```
apps/api            FastAPI service: queries, media relay, administration
apps/web            Next.js application: the map, and the admin console at /admin
workers/ingestion   Scheduler, runner and one adapter per provider
packages/core       Shared by both: guarded HTTP client, source registry, SGP4, migrations
database            SQL migrations and bundled seeds
infrastructure      Dockerfiles, nginx, backup and restore
docs                Architecture, API, data sources, deployment, security
```

More: [architecture](docs/architecture.md), [API](docs/api.md), [data sources](docs/data-sources.md), [deployment](docs/deployment.md), [security](docs/security.md).
