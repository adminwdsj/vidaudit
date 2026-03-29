#!/bin/bash
# VidAudit Google Drive 自动备份脚本（每小时执行）
# 位置：~/srv/vidaudit/bin/backup-to-gdrive.sh
set -euo pipefail

SRV="$HOME/srv/vidaudit"
LOG_FILE="$SRV/data/logs/backup.log"
BACKUP_DIR="/Users/macminim4/Library/CloudStorage/GoogleDrive-huangzhen920@gmail.com/共享云端硬盘/PH-Max/VidAudit"
DATE=$(date +%Y-%m-%d)

mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/cache"

# SQLite 安全备份
if [ -f "$SRV/data/db/audit.db" ]; then
    sqlite3 "$SRV/data/db/audit.db" ".backup '$BACKUP_DIR/db/audit.db'"
    cp "$BACKUP_DIR/db/audit.db" "$BACKUP_DIR/db/audit-$DATE.db"
    find "$BACKUP_DIR/db" -name "audit-*.db" -mtime +7 -delete
    echo "[$(date)] DB backup OK (audit-$DATE.db)" >> "$LOG_FILE"
else
    echo "[$(date)] WARN: audit.db 不存在，跳过" >> "$LOG_FILE"
fi

# 报告缓存增量同步
if [ -d "$SRV/data/cache" ]; then
    rsync -a --delete "$SRV/data/cache/" "$BACKUP_DIR/cache/"
    CACHE_COUNT=$(find "$SRV/data/cache" -name "*.report.md" 2>/dev/null | wc -l | tr -d " ")
    echo "[$(date)] Cache sync OK ($CACHE_COUNT reports)" >> "$LOG_FILE"
fi

echo "[$(date)] Backup completed" >> "$LOG_FILE"
