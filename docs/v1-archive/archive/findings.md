# 代码审计清单（现状与问题）

## 1. 后端 audit-api-rust

### 死代码 / 未使用
- **models/types.rs**: `ReportCard`、`ReportVariant` 仅定义，handlers 使用 `json!` 与 Row，未引用这两类结构体。
- **models/state.rs** + **core/config.rs**: `redis_url` 已加载但队列实现为 DB 轮询（infra/queue.rs），未使用 Redis。
- **core/config.rs**: `host`、`port` 从环境变量加载并写入 Settings，但 `main.rs` 绑定地址时直接读 `APP_HOST`/`APP_PORT`，未使用 `settings.host`/`settings.port`。

### 重复 / 可收敛
- **handlers.rs**: `extract_video_id` 与 Python 脚本 `to_video_id` 逻辑重复（URL/ID 解析），可保留后端实现，脚本独立即可。
- **handlers.rs**: `report_detail` 中 20+ 个 `r.try_get(...)` 可考虑用单一结构体或宏收敛，保持 API 契约即可。
- **handlers.rs**: `translate_text` 与 worker 内 `translate_subtitle_to` 均为 LLM 翻译，可抽共用 client/request 逻辑（本阶段仅收敛常量与类型，不做大重构）。

### 配置与常量
- 默认端口：config 默认 8787，前端默认 10001，需统一或文档说明（保持前端 10001、后端可配置）。
- `subtitle_script_path` 默认 `../skills/mc-rbx-script-audit/scripts/fetch_transcript.py`，与仓库相对路径一致。

---

## 2. 前端 audit-web/app.html

### 死代码 / 未使用
- **renderScoreNum**: 已定义，仅 `renderDimensionRow` 内用内联 `score/10` 渲染，未调用 `renderScoreNum`，可删。
- **formatText**: 存在重复 `.replace(/\n/g, '<br>')` 两次，保留一处即可。

### 可拆分与结构
- 单文件约 700+ 行：建议按「配置与状态」「适配层」「工具函数」「渲染块（列表/详情/导入/任务/审核/日志）」「初始化」分块注释，便于维护。
- **formatText / formatEvidence / formatRichText**: 三者均做 `**x**` → `<strong>` 与换行，可统一为单一实现（formatEvidence 多 `\"` 替换），避免重复。

### 样式
- 未发现明显未使用 class；`.section` 与 `.module-section` 用途清晰。

---

## 3. 脚本 skills/mc-rbx-script-audit/scripts/fetch_transcript.py

### 冗余与噪声
- 成功时打印 `OK: {path}`、`strategy: ...`、`langs: ...`，可合并为一行或仅保留路径，减少日志噪声。
- 兜底顺序 A→B/C→D 清晰，无需删减；`pick_best_vtt` 与 `read_vtt_to_text` 逻辑独立，可保留。

### 路径
- 脚本仅依赖当前工作目录与 `work_dir`（输出目录），无硬编码冗余路径；`skills/mc-rbx-script-audit-personal-backup` 为备份目录，计划范围为主脚本，不删备份。

---

## 4. API 契约（不破坏）

- **GET** `/api/reports`：`items[]` 含 id, video_id, title, channel, duration_sec, thumbnail_url, view_count, like_count, comment_count, upload_date, confidence_score, decision, created_at, overall_score, channel_avatar_url。
- **GET** `/api/reports/:id`：含 heatmap, transcript_text, transcript_en, transcript_zh, subtitle_lang, cover_analysis, summary, variants 等。
- **POST** `/api/ingest`、`/api/audit-text`、`/api/jobs/:id/retry`、`/api/reports/:id/review`、`/api/reports/compare`、`/api/reports/:id/refresh-metadata`、`/api/analyze-cover`：请求/响应字段保持与前端一致。

---

## 5. 自检结果（执行后补）

- **cargo build**：dev + release 通过。
- **API 冒烟**：`GET /health`、`GET /api/reports`、`POST /api/ingest`、`GET /api/reports/:id` 返回符合预期（200/404）。
- **前端**：`app.html` 已移除死代码与重复逻辑；建议本地用浏览器打开 `audit-web/app.html` 做一次「报告列表 → 报告详情 → 字幕/热力」交互确认。
