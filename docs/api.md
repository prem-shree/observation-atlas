# API

Base path `/api/v1`. Interactive reference: `/api/docs`. Schema: `/api/openapi.json`.

| Endpoint | Returns |
|---|---|
| `GET /observations/viewport` | Clusters or records for a map view (GeoJSON) |
| `GET /observations` | Paged records (GeoJSON); follow `next_cursor` |
| `GET /observations/{id}` | One record with source, license and media |
| `GET /tracks/{id}` | Recorded track, or a computed orbit (`kind: estimated`) |
| `GET /timeline` | Where recorded history exists |
| `GET /search?q=` | Places, coordinates, codes, names, sources |
| `GET /categories`, `/sources`, `/sources/{id}`, `/statistics`, `/health` | Metadata and status |
| `GET /media/{id}/{index}` | A relayed snapshot. `X-Captured-At` holds the provider's time |
| `POST /takedown` | A removal request |
| `/admin/*` | Administration; needs `Authorization: Bearer <ADMIN_TOKEN>` |

## Viewport parameters

| Parameter | Notes |
|---|---|
| `bbox` | `west,south,east,north`, required. West may exceed east across the antimeridian |
| `zoom` | 0-24, sets the cluster size |
| `categories` | Comma separated; default all |
| `hidden` | `category.subcategory` pairs to leave out |
| `sources` | Source ids |
| `since`, `until` | Filter by observation time. A time zone is required |
| `at` | Replay as of this time, within the retention period |
| `cluster=false`, `limit` | Individual records, up to 2,000 by default |

```bash
curl 'http://localhost:8080/api/v1/observations/viewport?bbox=24,59,26,61&zoom=9&categories=maritime'
```

`meta.counts` gives totals per category, `meta.truncated` says whether the list was cut short, and `meta.no_history` lists categories that cannot be replayed.

## Errors

Errors are `{"detail": ...}`. 422 names the invalid field. 429 carries `Retry-After`: 300 requests a minute per client, 120 for media, 180 for search. Exceeding a limit in five separate minutes within ten leads to a ten-minute ban.
