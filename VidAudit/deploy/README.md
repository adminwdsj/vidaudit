# VidAudit 生产部署配置

本目录包含 macminim4 生产环境部署所需的脚本和配置。

## 文件说明

| 文件 | 用途 | 部署位置 |
|------|------|----------|
| `deploy.sh` | 一键更新脚本 | `~/srv/vidaudit/bin/deploy.sh` |
| `backup-to-gdrive.sh` | Google Drive 每小时备份 | `~/srv/vidaudit/bin/backup-to-gdrive.sh` |
| `com.vidaudit.server.plist` | launchd 服务守护 | `~/Library/LaunchAgents/` |
| `com.vidaudit.backup.plist` | launchd 每小时备份定时 | `~/Library/LaunchAgents/` |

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
| `REPORTS_DIR` | 前端运行时报告目录 | `/Users/macminim4/srv/vidaudit/data/reports` |
| `VIDAUDIT_DB_PATH` | SQLite 数据库路径 | `/Users/macminim4/srv/vidaudit/data/db/audit.db` |
| `VIDAUDIT_ENV_FILE` | 额外 .env 文件路径 | `/Users/macminim4/srv/vidaudit/etc/.env` |
| `PORT` | HTTP 服务端口 | `25888` |
| `AUDIT_ADMIN_PASSWORD` | 管理员网页登录密码 | `your-admin-password` |
| `AUDIT_SESSION_SECRET` | Session Cookie 签名密钥 | `replace-with-long-random-secret` |
| `AUDIT_SESSION_MAX_AGE` | 会话有效期秒数，可选，默认 7 天 | `604800` |
| `AUDIT_SESSION_SECURE` | 仅在 HTTPS 下启用 Secure Cookie，可选 | `false` |
| `AUDIT_BEARER_TOKEN` | 兼容旧 token 的后门入口，可选 | `legacy-debug-token` |

不设这些变量时，代码走默认路径（本地开发模式），零影响。

## Mac mini 登录配置（推荐口径）

生产 `.env` 文件位置：

- `/Users/macminim4/srv/vidaudit/etc/.env`

最小推荐配置：

```env
YOUTUBE_API_KEY=你的真实 key
AUDIT_ADMIN_PASSWORD=你自己的管理员密码
AUDIT_SESSION_SECRET=换成你自己的长随机字符串
AUDIT_SESSION_MAX_AGE=604800
AUDIT_SESSION_SECURE=false
AUDIT_BEARER_TOKEN=可留可不留，给脚本或临时调试用
VIDAUDIT_CACHE_DIR=/Users/macminim4/srv/vidaudit/data/cache
REPORTS_DIR=/Users/macminim4/srv/vidaudit/data/reports
VIDAUDIT_DB_PATH=/Users/macminim4/srv/vidaudit/data/db/audit.db
PORT=25888
```

配置好以后：

1. 重启服务：`launchctl kickstart -k gui/$(id -u)/com.vidaudit.server`
2. 打开：`http://<macmini-ip>:25888/login`
3. 输入 `AUDIT_ADMIN_PASSWORD`
4. 登录后再去首页、运行监控、系统设置

如果你还在同一台机器上本地访问，也可以直接打开：

- `http://localhost:25888/login`

## 当前生产口径（2026-03-29）

- 生产端口：`25888`
- 首页入口：`http://localhost:25888/`
- Google Drive 备份路径：`/Users/macminim4/Library/CloudStorage/GoogleDrive-huangzhen920@gmail.com/共享云端硬盘/PH-Max/VidAudit`
- 备份频率：每 `1` 小时一次
