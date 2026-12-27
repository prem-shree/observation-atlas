#!/usr/bin/env bash
# Dump the database to backups/, keep the newest $KEEP (default 14). For cron: 17 3 * * * /path/infrastructure/scripts/backup.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p backups && umask 077
out="backups/atlas-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T db pg_dump -U atlas -Fc atlas > "$out.partial"
# A dump is kept only if pg_restore can read its table of contents.
docker compose exec -T db pg_restore --list < "$out.partial" > /dev/null
mv "$out.partial" "$out"
ls -1t backups/atlas-*.dump | tail -n +$(( ${KEEP:-14} + 1 )) | xargs -r rm --
echo "$out"
