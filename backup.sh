#!/usr/bin/env sh
# Back up the database and the media files into ./backups (keep .env safe separately).
# Daily at 3 AM:  crontab -e  then add:  0 3 * * * cd /path/to/Social-Media-Automation && ./backup.sh
set -e
cd "$(dirname "$0")"
mkdir -p backups
stamp=$(date +%Y%m%d-%H%M)
docker compose exec -T db pg_dump -U studio -d studio | gzip > "backups/db-$stamp.sql.gz"
docker compose run --rm --no-deps -T --entrypoint tar -v "$PWD/backups:/backups" api czf "/backups/media-$stamp.tgz" -C /data/media .
# keep the last 14 of each
ls -1t backups/db-*.sql.gz 2>/dev/null | tail -n +15 | xargs -r rm --
ls -1t backups/media-*.tgz 2>/dev/null | tail -n +15 | xargs -r rm --
echo "Backup saved: backups/db-$stamp.sql.gz and backups/media-$stamp.tgz"
