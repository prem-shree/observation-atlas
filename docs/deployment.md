# Deployment

## Go live

1. Set `POSTGRES_PASSWORD` and `ADMIN_TOKEN` in `.env`. Keep the file private (`chmod 600 .env`).
2. Put a TLS proxy in front of port 8080. The stack speaks plain HTTP and listens on 127.0.0.1 only. A complete Caddyfile:

   ```
   atlas.example.org {
     reverse_proxy 127.0.0.1:8080
   }
   ```

3. **Pass on the client address.** nginx replaces `X-Forwarded-For` with the address it sees, which would now be the TLS proxy, so all visitors would share one rate limit. Add these lines inside `server { }` in `infrastructure/nginx/nginx.conf`, with the address Docker shows for the proxy:

   ```
   set_real_ip_from 172.16.0.0/12;
   real_ip_header X-Forwarded-For;
   ```

4. Enable the HSTS header, also in `nginx.conf`.
5. Read the terms of each source against your own use. OpenFreeMap's public tile server has no uptime guarantee; host your own for a busy site.
6. Change `USER_AGENT` for the worker and API to something that identifies your deployment.

## Update

```bash
infrastructure/scripts/backup.sh
```
```bash
docker compose up -d --build --wait
```

Migrations run before the API and worker start. A migration that changed after it was applied stops the start with an error.

## Back up and restore

`infrastructure/scripts/backup.sh` writes a dump to `backups/`, checks that it can be read and keeps the newest 14. Copy the dumps to another machine. For a nightly backup, add to cron:

```
17 3 * * * /path/to/observation-atlas/infrastructure/scripts/backup.sh
```

```bash
infrastructure/scripts/restore.sh backups/atlas-20260101T031700Z.dump
```

A restore replaces the current database and asks first. Feeds refill on their own, so the parts worth backing up are recorded history, admin settings, the blocklist and the audit log.

## Watch

- `GET /api/v1/health` answers 503 when the database is down, and `degraded` when the cache or worker is.
- `/admin` shows state, latency, errors and the next run for each source.
- All services log JSON lines: `docker compose logs -f worker`

| Symptom | Check |
|---|---|
| A source is quarantined | Its last error in `/admin`. After fixing the cause, use "Lift quarantine and retry" |
| No basemap, only a coastline | The browser cannot reach `tiles.openfreemap.org` |
| Everyone gets 429 | Step 3 above |
| Video fails, stills work | The browser must reach the operator's stream host directly |

## Scale

- `WEB_CONCURRENCY` sets the number of API processes (2 by default).
- `docker compose up -d --scale worker=3` is safe. Rate limits and budgets are shared through Redis.
- History grows fastest. Adjust `TRACK_RETENTION_HOURS`.

## Behind a TLS-inspecting proxy

Put its certificate in `infrastructure/docker/certs/` as a `.crt` file, set `OUTBOUND_HTTPS_PROXY`, and build with `--build-arg HTTPS_PROXY=...`.
