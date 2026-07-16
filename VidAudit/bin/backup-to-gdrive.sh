#!/usr/bin/env bash
set -euo pipefail

ROOT="${VIDAUDIT_ROOT:-$HOME/srv/vidaudit}"
DATA_DIR="$ROOT/data"
BACKUP_DIR="$DATA_DIR/backups"
LOG_PREFIX="[vidaudit-backup]"
STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="$BACKUP_DIR/vidaudit-cache-db-$STAMP.tar.gz"

mkdir -p "$BACKUP_DIR"

if [[ ! -d "$DATA_DIR" ]]; then
  echo "$LOG_PREFIX skip: data dir not found: $DATA_DIR"
  exit 0
fi

tar -czf "$ARCHIVE" \
  -C "$DATA_DIR" \
  --exclude='backups' \
  --exclude='cache/*.audio.mp3' \
  --exclude='cache/*.audio.wav' \
  --exclude='cache/*.whisper16k.wav' \
  --exclude='cache/*audio_chunks*' \
  cache db reports logs 2>/dev/null || {
    rm -f "$ARCHIVE"
    echo "$LOG_PREFIX backup failed"
    exit 1
  }

find "$BACKUP_DIR" -type f -name 'vidaudit-cache-db-*.tar.gz' -mtime +7 -delete 2>/dev/null || true

echo "$LOG_PREFIX created $ARCHIVE"
