# AI 剧本审计系统 SOP（端到端运行手册）

> 最后更新：2026-02-15
> 
> 目的：给“无需看源码也能跑通”的同学一份**可直接照做**的操作手册，覆盖：启动、导入、查看、失败处理、Whisper 可选配置、常见排障。

---

## 0. 你会得到什么

- **输入**：YouTube 视频链接（或直接文本）。
- **输出**：审计报告（含结构化结论、证据与修复建议、封面分析、字幕/翻译视图、任务阶段与日志）。

流水线阶段（简化）：
- S1 元数据 → S2 字幕获取 → S4 翻译 → S5 审计分析 → S6 封面分析 → S7 前端展示

---

## 1. 依赖与环境

### 1.1 必备工具

- Rust：`cargo`
- Python3：用于字幕脚本/静态页面
- `yt-dlp`：拉取视频信息（后端使用）
- `ffmpeg`：音频处理（Whisper 路径可能用到）
- SQLite：查看/验证数据（可选，但强烈建议）

### 1.2 配置文件

后端目录：`audit-api-rust/`
- 复制并填写：`.env.example` → `.env`
- 关键项：
  - `APP_PORT=10001`
  - `DATABASE_URL=sqlite://data/audit.db?mode=rwc`
  - `LLM_BASE_URL`、`LLM_API_KEY`（不要写入文档/截图/日志）

### 1.3 Whisper（可选，严格开关）

> **S2-FIX 已落地**：无字幕且 Whisper 不可用时，任务必须 **直接失败**，禁止生成误导报告。

启用 Whisper 需要同时满足：
- `WHISPER_BASE_URL` 已设置
- 且 `WHISPER_API_KEYS`（或兼容项 `WHISPER_API_KEY`）非空

推荐（Groq OpenAI 兼容）：
- `WHISPER_BASE_URL=https://api.groq.com/openai/v1`
- `WHISPER_API_KEYS=key1,key2,key3`（逗号分隔，后端 round-robin 轮询）
- `WHISPER_MODEL=whisper-large-v3-turbo`

安全建议：
- 不要把 key 放进仓库；出现泄漏立即轮换/作废。

---

## 2. 启动服务（本地）

### 2.1 启动后端 API + worker

在项目根目录执行：

```bash
cd audit-api-rust
cargo run --bin audit_api_rust
```

验证：

```bash
curl -sS http://127.0.0.1:10001/health
```

期望：返回 `{"ok":true,...}`。

### 2.2 启动前端（默认 Astro）

```bash
bash scripts/start_web_astro.sh
```

浏览器打开：
- `http://127.0.0.1:4100/`
- `http://127.0.0.1:4100/r/7ahP8Mt8sFA`

如果要回退旧前端：

```bash
bash scripts/start_web_legacy.sh
```

启动后建议立即做一次健康检查：

```bash
python3 scripts/check_web_runtime.py
```

---

## 3. 导入与跑任务

### 3.1 批量导入（推荐用前端）

在新前端首页：
- 点击右上角「任务面板」
- 选择「视频链接」或「文本内容」
- 提交后到「最近任务」查看进度与日志

### 3.2 用 curl 导入（可选）

```bash
curl -sS -X POST http://127.0.0.1:10001/api/ingest \
  -H 'Content-Type: application/json' \
  -d '{
    "created_by": "local",
    "video_urls": ["https://www.youtube.com/watch?v=xxxxxxx"],
    "model": "gemini-3-pro-high"
  }'
```

---

## 4. 观察与验收

### 4.1 任务阶段看板（S2-FIX / 失败原因 / 重试）

前端「任务看板」应满足：
- 能看到任务 `Running / Done / Failed` 统计
- failed 任务显示 **明确 error_message**
- completed 任务可点击进入对应报告详情（✅ 已修复：使用 `report_id` 跳转）

接口侧（调试用）：
- `GET /api/jobs/stages`

### 4.2 报告列表（S7）

前端「报告列表」：
- 展示卡片列表、关键字段（决策/评分/封面评分/翻译状态等）
- 点击「查看详情」进入详情页

接口侧：
- `GET /api/reports`

### 4.3 报告详情（S5/S6/S4）

前端「报告详情」应可见：
- 审计结论与模块化内容（含 evidence/fix 结构）
- 字幕/翻译视图（中英文切换）
- 封面分析区块

接口侧：
- `GET /api/reports/{report_id}`

---

## 5. 关键 SOP 校验点（按阶段）

### 5.1 S2：字幕获取（强制 fail-fast）

判定规则：
- **无字幕 + Whisper 未启用** → job 必须 `failed`，并写 `error_message`
- failed job **不允许生成 report**（DB 需为 0）

DB 快速验证（Python）：

```bash
python3 - <<'PY'
import sqlite3
con=sqlite3.connect('audit-api-rust/data/audit.db')
cur=con.cursor()
cur.execute("SELECT COUNT(*) FROM video_reports vr JOIN video_jobs vj ON vr.job_id=vj.id WHERE vj.status='failed'")
print('failed_jobs_with_report', cur.fetchone()[0])
con.close()
PY
```

### 5.2 S3：内容分类（持久化到 translation_meta）

核对方法（示例）：
- 从 `GET /api/reports/{report_id}` 中找到 `translation_meta_json`（或 DB 的 `translation_meta_json` 字段）
- 里面应包含可核对的分类信息（例如 classification 结果）

### 5.3 S4：翻译完整性

建议检查：
- `translation_status` 为 `succeeded/completed`
- `translation_quality_score` 合理
- 详情页中文字幕不应明显被截断（前端已有“长度 < 20%”警告）

### 5.4 S5：审计 JSON 完整性

建议检查：
- `summary_json` 必须是合法 JSON
- Phase1/Phase2（如有）结构字段齐全，不应出现空对象/损坏 JSON

### 5.5 S6：封面分析

建议检查：
- `cover_analysis_json` 为合法 JSON
- 详情页封面区块可展示（overall_score 等）
- 默认封面评分模型应为 `Gemini-3-Flash`（当前项目约定：它是最适合封面评分的模型）
- 若后续调整封面模型，必须先做专项对比验证，再决定是否替换默认值

---

## 6. 常见问题与排障

### 6.1 jobs 看板点击 completed 任务出现 404

- **现象**：请求 `GET /api/reports/{job_id}` 404。
- **原因**：历史前端曾把 `job_id` 当 `report_id`。
- **修复**：已在 2026-02-15 修复（`/api/jobs/stages` 返回 `report_id`，前端用 `report_id` 跳转）。
- **你需要做的**：浏览器 **强制刷新（hard reload）**，确保加载到最新 `app.html`。

### 6.2 Whisper 相关失败

- 若未配置 `WHISPER_BASE_URL` + `WHISPER_API_KEYS`：无字幕视频会 **直接失败**（符合预期）。
- 若已配置但报 401/404：检查 base_url 是否为 OpenAI 兼容路径、模型名是否正确。

### 6.3 任务卡住/很慢

- 看 `GET /api/jobs/stages` 停在哪个阶段
- 看 `GET /api/logs?job_id=...` 最后一条日志
- 注意：外部 LLM/Whisper 延迟会拉长阶段耗时

---

## 7. 最小验收清单（建议每次发版都过一遍）

- [ ] `/health` 正常
- [ ] 任意 1 个正常字幕视频能跑到 `completed` 并生成 report
- [ ] 任意 1 个无字幕视频在 Whisper 未启用时 **failed + 有 error_message + 无 report**
- [ ] 前端：报告列表可打开详情；任务看板 completed 卡片可跳详情；failed 卡片展示失败原因

