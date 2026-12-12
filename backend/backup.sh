#!/usr/bin/env bash
# SpendSmart nightly MySQL backup (Phase 7, user decision 2026-12-12).
#
# Usage: ./backup.sh [backup_dir] [keep_n]
# Env:   DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD (or a defaults file)
# Cron:  0 2 * * *  /path/to/backend/backup.sh /var/backups/spendsmart 7
#
# Produces: spendsmart-YYYYmmddTHHMMSSZ.sql.gz + .sha256 manifest, keeps
# the newest KEEP_N backups. Restore rehearsal steps live in
# docs/ENVIRONMENT_SETUP.md ("Recovery rehearsal").
set -euo pipefail

BACKUP_DIR="${1:-${BACKUP_DIR:-./backups}}"
KEEP_N="${2:-${BACKUP_KEEP:-7}}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
DB_NAME="${DB_NAME:?Set DB_NAME}"
DB_USER="${DB_USER:?Set DB_USER (least-privilege backup user)}"
export MYSQL_PWD="${DB_PASSWORD:?Set DB_PASSWORD}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/spendsmart-$STAMP.sql.gz"

mysqldump --host="$DB_HOST" --port="$DB_PORT" --user="$DB_USER" \
  --single-transaction --quick --routines --triggers \
  --result-file=- "$DB_NAME" | gzip -9 > "$OUT"

# Integrity manifest (sha256 of the archive itself).
sha256sum "$OUT" | awk '{print $1}' > "$OUT.sha256"
echo "backup written: $OUT ($(du -h "$OUT" | cut -f1))"

# Rotation: keep the newest KEEP_N .sql.gz files (manifest files follow).
mapfile -t FILES < <(ls -t "$BACKUP_DIR"/spendsmart-*.sql.gz 2>/dev/null || true)
if [ "${#FILES[@]}" -gt "$KEEP_N" ]; then
  for OLD in "${FILES[@]:$KEEP_N}"; do
    rm -f "$OLD" "$OLD.sha256"
    echo "rotated out: $OLD"
  done
fi
