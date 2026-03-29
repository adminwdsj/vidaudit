#!/bin/bash
# VidAudit Google Drive 自动备份脚本
# 位置：~/srv/vidaudit/bin/backup-to-gdrive.sh
# 由 launchd 每日凌晨 3 点执行
set -euo pipefail

SRV="$HOME/srv/vidaudit"
LOG_FILE="$SRV/data/logs/backup.log"

# Google Drive 挂载路径（请按实际修改）
# macOS 上 Google Drive Desktop 通常挂载在：
# ~/Library/CloudStorage/GoogleDrive-<email>/My Drive/
GDRIVE_BASE="$HOME/Library/CloudStorage"
GDRIVE_DIR=$(find "$GDRIVE_BASE" -maxdepth 1 -name "GoogleDrive-*" -type d 2>/dev/null | head -1)

if [ -z "$GDRIVE_DIR" ]; then
    echo "[$(date)] ERROR: 未找到 Google Drive 挂载目录" >> "$LOG_FILE"
    exit 1
fi

BACKUP_DIR="$GDRIVE_DIR/My Drive/.vidaudit-backup"
DATE=$(date +%Y-%m-%d)

mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/cache"

# SQLite 安全备份（使用 sqlite3 .backup 命令，避免写入时损坏）
if [ -f "$SRV/data/db/audit.db" ]; then
    sqlite3 "$SRV/data/db/audit.db" ".backup '$BACKUP_DIR/db/audit.db'"
    cp "$BACKUP_DIR/db/audit.db" "$BACKUP_DIR/db/audit-$DATE.db"
    # 只保留最近 7 天的历史快照
    find "$BACKUP_DIR/db" -name "audit-*.db" -mtime +7 -delete
    echo "[$(date)] DB backup OK (audit-$DATE.db)" >> "$LOG_FILE"
else
    echo "[$(date)] WARN: audit.db 不存在，跳过 DB 备份" >> "$LOG_FILE"
fi

# 报告缓存增量同步
if [ -d "$SRV/data/cache" ]; then
    rsync -a --delete "$SRV/data/cache/" "$BACKUP_DIR/cache/"
    CACHE_COUNT=$(find "$SRV/data/cache" -name "*.report.md" 2>/dev/null | wc -l | tr -d ' ')
    echo "[$(date)] Cache sync OK ($CACHE_COUNT reports)" >> "$LOG_FILE"
fi

echo "[$(date)] Backup completed" >> "$LOG_FILE"
