# P2 发布前检查清单

> 目标：上线前最小可用检查，保证链路可观测、可回滚。

## 1) 环境与依赖
- Rust toolchain 可用（cargo 可运行）
- python3 可用
- yt-dlp 可用（元数据/热力图）
- .env 已配置（LLM_BASE_URL/LLM_API_KEY/数据库/端口）

## 2) 服务健康
- 后端健康：`GET /health` -> 200
- 前端可访问：`http://127.0.0.1:4100/`

## 3) 核心链路（最短路径）
- `POST /api/ingest` 入队成功
- `GET /api/jobs/stages` 能看到 queued -> running -> completed
- `GET /api/reports` 能列出新报告
- `GET /api/reports/:id` 能返回详情

## 4) 关键降级与失败
- invalid model 返回 400（白名单生效）
- empty text 返回 400（text_required）
- LLM 不可用：记录日志并可观测（system_logs）

## 5) Gate 校验（离线脚本）
- `translation_regression.py` 通过 Gate A
- `audit_regression.py` 通过 Gate B

## 6) 回滚与备份
- `audit-api-rust/data/audit.db` 备份可用
- 可停服 -> 回滚文件/数据库 -> 重启
