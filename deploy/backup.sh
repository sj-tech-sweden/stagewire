#!/usr/bin/env sh
# Back up a self-hosted Stagewire: the database (pg_dump, custom format) and the uploaded files
# (plot images, report letterheads). Run it from this folder, e.g. nightly from cron:
#
#   0 3 * * * cd /opt/stagewire && ./backup.sh /var/backups/stagewire >> backup.log 2>&1
#
# and always before an update (the API migrates the database as it starts). Backups older than
# KEEP_DAYS (default 14) are deleted. Copy the folder off the machine too: a backup on the same disk
# does not survive the disk. Restoring is described in docs/self-hosting.md.
set -eu

out="${1:-./backups}"
keep_days="${KEEP_DAYS:-14}"
stamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"

docker compose exec -T db pg_dump -U stagewire -d stagewire -Fc > "$out/stagewire-db-$stamp.dump"
docker compose exec -T api tar -C /app/uploads -czf - . > "$out/stagewire-uploads-$stamp.tar.gz"

# a dump that came out empty means the database was not reached: fail loudly
[ -s "$out/stagewire-db-$stamp.dump" ] || { echo "database dump is empty" >&2; exit 1; }

find "$out" -name 'stagewire-*' -type f -mtime +"$keep_days" -delete
echo "backup written: $out/stagewire-db-$stamp.dump, $out/stagewire-uploads-$stamp.tar.gz"
