#!/usr/bin/env bash
# Replace the current database with a backup: restore.sh backups/atlas-....dump
set -euo pipefail
cd "$(dirname "$0")/../.."
file=${1:?usage: restore.sh <dump file>}
[ -s "$file" ] || { echo "no such backup: $file" >&2; exit 1; }
if [ "${ATLAS_CONFIRM:-}" != yes ]; then read -rp "This replaces the current database with $file. Type yes: " a; [ "$a" = yes ] || exit 1; fi
docker compose stop api worker
docker compose exec -T db dropdb -U atlas --force --if-exists atlas
docker compose exec -T db createdb -U atlas atlas
docker compose exec -T db pg_restore -U atlas -d atlas --no-owner --exit-on-error < "$file"
docker compose up -d api worker
