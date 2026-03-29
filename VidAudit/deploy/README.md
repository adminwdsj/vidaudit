# VidAudit 生产部署配置

本目录包含 macminim4 生产环境部署所需的脚本和配置。

## 文件说明

| 文件 | 用途 | 部署位置 |
|------|------|----------|
| `deploy.sh` | 一键更新脚本 | `~/srv/vidaudit/bin/deploy.sh` |
| `backup-to-gdrive.sh` | Google Drive 每日备份 | `~/srv/vidaudit/bin/backup-to-gdrive.sh` |
| `com.vidaudit.server.plist` | launchd 服务守护 | `~/Library/LaunchAgents/` |
| `com.vidaudit.backup.plist` | launchd 每日备份定时 | `~/Library/LaunchAgents/` |

## macminim4 目录结构

```
~/srv/vidaudit/
├── code/     ← git clone（可删可重拉）
├── data/     ← 持久数据（Google Drive 备份）
│   ├── db/audit.db
│   ├── cache/
│   └── logs/
├── etc/      ← 密钥配置
│   └── .env
└── bin/      ← 运维脚本
    ├── deploy.sh
    └── backup-to-gdrive.sh
```

## 环境变量

| 变量 | 作用 | 示例 |
|------|------|------|
| `VIDAUDIT_CACHE_DIR` | 报告/缓存存放路径 | `/Users/macminim4/srv/vidaudit/data/cache` |
| `VIDAUDIT_DB_PATH` | SQLite 数据库路径 | `/Users/macminim4/srv/vidaudit/data/db/audit.db` |
| `VIDAUDIT_ENV_FILE` | 额外 .env 文件路径 | `/Users/macminim4/srv/vidaudit/etc/.env` |
| `PORT` | HTTP 服务端口 | `25400` |

不设这些变量时，代码走默认路径（本地开发模式），零影响。
