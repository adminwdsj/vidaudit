# VidAudit Agent 变更记录

这个文件用于记录 **AI agent 在 VidAudit 仓库中的每次实际改动**。

## 记录规则

每次改动后追加一条，建议使用下面模板：

```markdown
## 2026-03-29 23:20 CST
- 目的：一句话说明为什么改
- 文件：`a.py`、`b.md`
- 验证：`pytest ...` / `regression_check.py` / `HTTP 200`
- 提交：`<commit hash>`
```

---

## 2026-12-05 21:35 CST
- 目的：仓库公开前的补漏：清掉归档区残留的两处真实密钥，并给仓库根目录补一份公开说明，方便 Grok for Builders 审核方快速看懂项目。
- 文件：`archived-legacy/audit-web/model-settings.json`、`archived-legacy/guidelines/06-session-handoff.md`、`README.md`、`VidAudit/docs/changes/2026-12-05-2135-public-repo-prep.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：归档区三个端点密钥改环境变量占位符；交接文档里的 czyd 密钥改为指向环境变量；新增根目录 README，写明管线结构、Grok/xAI 接入位置与评测计划、目录与运行方式。
- 验证：全仓密钥扫描确认归档区已清除，主线与 SkillForge settings 均为占位符；重新跑 Grok guardrail 测试通过。历史提交里的旧密钥未改写历史，建议网关侧轮换。
- 独立文档：`VidAudit/docs/changes/2026-12-05-2135-public-repo-prep.md`
- 提交：`<pending>`

## 2026-12-05 21:13 CST
- 目的：为申请 Grok for Builders 做准备：把仓库里写死的第三方中转站密钥改成环境变量占位符，并接入 xAI 官方接口端点配置（Grok 还没有真正调用，等 API Key 就位）。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/serve_settings.py`、`VidAudit/model-settings.json`、`SkillForge/model-settings.json`、`VidAudit/.env.example`、`VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py`、`VidAudit/docs/changes/2026-12-05-2113-grok-xai-endpoint-and-secret-placeholders.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：新增 `resolve_api_key_placeholder()`，settings 里写 `${VAR}` 占位符时自动从环境变量/`.env` 取真实值，占位符未配置返回空串；新增 `XAI_API_BASE_URL` 与 xAI 直连路由策略（不排队、不冷却、非流式、`min_timeout=0`），只认官方地址或端点名 `xai`/`xai-official`/`grok`；`resolve_endpoint` 与后台保存校验 `_validate_model_refs` 统一走占位符解析；主线 mcfan 密钥、SkillForge 三个中转站密钥全部改占位符，`.env.example` 补密钥填写说明。未切换任何 stage 主模型，避免动线上口径。
- 验证：`python3 -m py_compile` 两个改动文件均通过，`serve_settings` 可正常导入；新增测试脚本与 pytest 均 5/5 PASS；相关旧测试 25 条全部通过（login 测试连跑 3 次稳定）；全量回归前后对比：改动后 12 failed + 2 errors 与改动前完全一致（均依赖未入库本地数据），只多了本次 5 条新测试全部转通过。未改 prompt，未跑 regression_check。
- 独立文档：`VidAudit/docs/changes/2026-12-05-2113-grok-xai-endpoint-and-secret-placeholders.md`
- 提交：`43f203c`

## 2026-08-04 09:22 CST
- 目的：修复正式验收任务已经 `completed / 100%` 且报告文件齐全，却因沿用运行早期旧摘要而误显示“产物不完整、可重跑”的状态问题。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`、`VidAudit/docs/changes/2026-08-04-0922-completed-task-artifact-status-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：完成任务的公开状态改为重新读取当前实际产物，并让 `artifact_incomplete` 与 `can_retry_pipeline` 使用同一份最新摘要计算；运行中和失败任务的原策略保持不变。
- 验证：生产任务 `584e4e73c1dd4721ab95d37e9e31e1f7` 明确复现字段矛盾；修复前新增测试明确失败。修复后本地与正式机相关测试均 `20/20 PASS`、固定回归均 `4/4 PASS`，部署文件校验值一致；正式服务重启后原任务显示 `artifact_incomplete: false`、`can_retry_pipeline: false`，任务中心健康状态为 `ok`，`4100` 返回 `HTTP 200` 且错误日志无关键异常。
- 独立文档：`VidAudit/docs/changes/2026-08-04-0922-completed-task-artifact-status-fix.md`
- 提交：`fe15369`

## 2026-08-04 09:00 CST
- 目的：修复编剧流式补丁部署后，等价正式任务 `fe530bedbcfd41b3b8f8bf90a1b019ef` 在更靠前的场景标记阶段仍因约 16 KB 长输入使用非流式请求而连续断线的问题。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/model-settings.json`、`VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`、`VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：将 `step_00_05_scene_tag` 场景标记加入默认流式名单，增加独立的 `VIDAUDIT_SCENE_TAG_FORCE_STREAM` 和 `VIDAUDIT_SCENE_TAG_STREAM_STALL_SEC` 开关；编剧、评分、提炼原有流式策略保持不变。
- 验证：生产请求记录明确显示 `stream: false`，同一阶段连续 4 次均在约 61 秒后断开；修复前新增自动测试明确失败。修复后本地与正式机模型保护测试均 `11/11`、固定回归均 `4/4 PASS`；同文本正式任务 `584e4e73c1dd4721ab95d37e9e31e1f7` 完整完成，场景标记 / 编剧 / 评分 / 提炼均明确使用流式，耗时分别为 132.933 秒、67.035 秒、139.956 秒（通过结构检查的评分尝试）和 74.882 秒；报告页与核心产物均 `HTTP 200`，无降级标记。
- 独立文档：`VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`
- 提交：`367b75d`

## 2026-08-03 18:42 CST
- 目的：修复新模型路由部署后，真实任务 `780d27911b8444929e31383c9664576b` 在编剧阶段仍因 24 KB 长输入使用非流式请求而连续断线的问题。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/model-settings.json`、`VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`、`VidAudit/docs/changes/2026-08-03-1842-story-stream-transport-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：将 `step_01_01_story` 编剧长报告加入默认流式名单，增加独立的 `VIDAUDIT_STORY_FORCE_STREAM` 和 `VIDAUDIT_STORY_STREAM_STALL_SEC` 开关；保留数据分析等短阶段的原传输方式不变。
- 验证：修复前自动测试明确失败；生产实跑同一编剧请求非流式连续出现远端断开、HTTP 408 和 SSL EOF；修复后模型保护测试 `11 passed`、固定回归 `4/4 PASS`、Python 语法、编辑器诊断和 `git diff --check` 通过。远端真实任务流式重跑结果见本轮最终部署验证。
- 独立文档：`VidAudit/docs/changes/2026-08-03-1842-story-stream-transport-fix.md`
- 提交：`824fd85`

## 2026-08-03 18:11 CST
- 目的：修复 `192.168.5.51:4100` 正式服务仍调用已下线或不稳定模型的问题；按当天真实 API 探活、封面多模态验证和 36 KB 生产材料压测结果重排各阶段模型，并让旧降级任务可按新模型重新跑完整管线。
- 文件：`VidAudit/model-settings.json`、`VidAudit/lib/llm_client.py`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/lib/whisper_stt.py`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/audit-web-astro/public/reports/-7AhPzV6yi8.*`、`VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：移除 `gpt-5.5`、`gpt-5.4`、`Claude-O-48` 等失效运行路径；评分改用 `mimo-v2.5-pro` 且强制流式，提炼改用 `gpt-5.6-terra` 且强制流式，其他阶段按 `gpt-5.6-sol / gpt-5.6-luna / gemini-3-flash` 分工并配置实测备用模型；模型已下线时立即切备用；清除供应商返回的 Thinking 折叠块；恢复被历史 502 降级结果覆盖的固定回归样本整套 `triangle_v2` 产物。未修改冻结中的 `DEFAULT_COVER_MODE`。
- 验证：生产 `POST /api/validate-settings` 返回 `HTTP 200` 且模型引用有效；真实封面候选均跑通；`mimo-v2.5-pro` 流式完成真实 36 KB 评分输入并通过结构校验；模型保护测试 `11 passed`；固定回归 `4/4 PASS`；Python 语法、JSON 格式、编辑器诊断和 `git diff --check` 通过。全量 Python 测试为 `105 passed`，另有 2 个既有前端模块解析失败和 2 个预览服务启动超时/连接重置错误，与本次模型路由无关。
- 独立文档：`VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`
- 提交：`16aa1e0`

## 2026-07-10 11:20 CST
- 目的：修复英文原文保真后，中英文 SRT 导出断句/时间轴不一致的问题；典型样本 `mr4Ecbh7XpU` 的英文为 382 条原文轨，中文仍复用旧的 872 条细分轨，并混入 `<详情>`、`思考中`、`正在润色带时间戳的字幕行` 等模型过程内容。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：新增中文字幕按当前英文时间轴自动合并/重排逻辑，清理模型思考/润色过程行；已有 `.zh.txt` 若时间戳签名与当前 `.en.txt` 不一致，不再直接复用，会先尝试合并对齐，失败才重新生成；前端资产同步阶段也会在英文原文覆盖后同步校正 `.zh.txt`，避免旧缓存继续导出错位 SRT。
- 验证：本地 `python3 -m py_compile lib/translate_subtitles.py lib/pipeline_guard.py scripts/build_frontend_assets.py tests/test_translate_short_response_guardrails.py` 通过；本地使用用户提供的两个 SRT 验证，中文从 872 条自动合并为英文一致的 382 条，且污染内容已清理；本地 `cd audit-web-astro && npm run build` 通过，构建前同步发现并修正 23 个同类中文时间轴错位资产。远端部署与验证见本轮会话最终结果。
- 提交：待用户确认提交

## 2026-07-09 18:20 CST
- 目的：继续修复“英文原文仍会被改词”的残留路径。根因是后端生成链路已优先保真 `default-only.txt`，但报告详情页/英文 SRT 导出仍可能直接读取历史 `.en.txt`，且前端资产同步时旧机器英译缓存会继续污染页面。
- 文件：`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/ingest.py`、`VidAudit/tests/test_frontend_source_subtitle_preservation.py`、`VidAudit/tests/test_source_subtitle_preservation.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 修复：报告详情页 `subtitleEn` 改为优先读取已确认英文的 `default-only.txt`；英文字幕下载/STT 阶段写入 `{vid}.default-only.source.json` 记录真实语言；后端和前端均优先信任该语言标记，明确非英文时不会被启发式误判覆盖；前端资源同步会用英文原文覆盖 stale `.en.txt`，防止 `get/stuff` 继续显示成 `caught/thing`；构建时同步 sidecar 到 reports。
- 验证：本地 `python3 -m py_compile lib/translate_subtitles.py lib/pipeline_guard.py scripts/build_frontend_assets.py ingest.py` 通过；本地 `pytest tests/test_translate_short_response_guardrails.py tests/test_source_subtitle_preservation.py tests/test_subtitle_export_preservation.py tests/test_frontend_source_subtitle_preservation.py` 通过（13 passed）；本地 `cd audit-web-astro && npm run build` 通过。已备份并同步到 `192.168.5.51:4100`；远端 `py_compile` 与同组 `pytest` 通过（13 passed）；远端 `scripts/build_frontend_assets.py` 覆盖 26 个当前报告英文原文资产；额外修复生产缓存中 6 个不在当前报告集但已确认英文源的 stale `.en.txt`，最终确认 `32/32` 个英文源缓存 `.en.txt` 与 `default-only.txt` 完全一致；远端 Astro build 通过并重启 `com.vidaudit.server`；`/` 与 `/reports/manifest.json` 返回 `HTTP 200`；部署后 `server.err.log` 近段 `Traceback`、`SyntaxError`、`NameError`、`ImportError`、`UNEXPECTED_EOF`、`BrokenPipeError`、`ConnectionResetError` marker 均为 0。
- 提交：待用户确认提交

## 2026-07-09 14:15 CST
- 目的：继续修复英文字幕保真问题，关闭英文原文轨自动换行/拆行；后端不再默认把英文长字幕拆成多条新时间戳行，前端导出英文 SRT 时也不再按 42 字符自动折行。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/tests/test_subtitle_export_preservation.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile lib/translate_subtitles.py tests/test_translate_short_response_guardrails.py tests/test_subtitle_export_preservation.py` 通过；本地保真脚本验证英文长行仍保持原始 3 行，不生成 `[00:03]`、`[00:05]` 等自动拆分时间戳；本地 `cd audit-web-astro && npm run build` 通过。已备份并同步到 `192.168.5.51:4100`，远端 `py_compile` 与 `pytest tests/test_translate_short_response_guardrails.py tests/test_subtitle_export_preservation.py tests/test_source_subtitle_preservation.py` 通过（8 passed）；远端 Astro build 通过并重启 `com.vidaudit.server`；`/` 与 `/reports/manifest.json` 返回 `HTTP 200`；部署后 `server.err.log` 近段 `Traceback`、`SyntaxError`、`NameError`、`ImportError`、`UNEXPECTED_EOF`、`BrokenPipeError`、`ConnectionResetError` marker 均为 0。
- 提交：待用户确认提交

## 2026-07-09 12:25 CST
- 目的：修复英文原文字幕被同义改写的问题，例如 `stuff` 被改成 `thing`、`get` 被改成 `caught`；当 `default-only.txt` 已是英文原文时，强制作为保真源使用，不再交给模型重译英文。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/tests/test_translate_short_response_guardrails.py`、`VidAudit/tests/test_source_subtitle_preservation.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile lib/translate_subtitles.py lib/pipeline_guard.py tests/test_translate_short_response_guardrails.py tests/test_source_subtitle_preservation.py` 通过；本地保真脚本验证 `default-only.txt` 中 `get my stuff` 会覆盖旧坏 `.en.txt`，且不会继续使用 `caught my thing`。本地 `cd audit-web-astro && npm run build` 通过。已备份并同步到 `192.168.5.51:4100`，远端 `py_compile` 与 `pytest tests/test_translate_short_response_guardrails.py tests/test_source_subtitle_preservation.py` 通过（6 passed）；远端 Astro build 通过并重启 `com.vidaudit.server`；`/` 与 `/reports/manifest.json` 返回 `HTTP 200`；部署后 `server.err.log` 近段 `Traceback`、`SyntaxError`、`NameError`、`ImportError`、`UNEXPECTED_EOF`、`BrokenPipeError`、`ConnectionResetError` marker 均为 0。
- 提交：待用户确认提交

## 2026-07-01 10:35 CST
- 目的：按推荐继续优化任务中心，把旧失败从“隐藏历史”升级为可手动“一键归档”的非破坏性保留策略；归档后任务仍可查询，但不再干扰日常视图和健康判断。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查本轮相关文件无新增报错；本地 `python3 -m py_compile serve_settings.py` 通过；本地 `cd audit-web-astro && npm run build` 通过。已备份并同步到 `192.168.5.51:4100`，远端 `py_compile` 与 Astro build 通过并重启 `com.vidaudit.server`；`/`、`/reports/manifest.json` 返回 `HTTP 200`；鉴权访问 `/api/tasks/summary` 返回 `health: ok`、`active: 0`、`needs_attention: 0`、`history: 21`、`done: 31`、`archived: 0`；`POST /api/tasks/archive` 空 ID 验证返回 `archived: 0`；部署后 `server.err.log` 近段关键错误 marker 均为 0。远端 `regression_check.py` 仍提示既有样本 `-7AhPzV6yi8` 为历史降级报告，和本次任务中心归档改动无关。
- 提交：待用户确认提交

## 2026-06-30 09:21 CST
- 目的：继续优化任务中心日常使用体验，默认收起历史失败/历史降级，新增“日常视图、进行中、需处理、已收口、历史、全部”筛选，减少历史噪音挤占最近任务列表。
- 文件：`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `TaskDrawer.svelte` 无新增报错；本地 `cd audit-web-astro && npm run build` 通过。已备份并同步 `TaskDrawer.svelte` 到 `192.168.5.51:4100`，远端 Astro build 成功并重启 `com.vidaudit.server`；`/`、`/reports/manifest.json` 返回 `HTTP 200`；鉴权访问 `/api/tasks/summary` 返回 `health: ok`、`active: 0`、`needs_attention: 0`、`history: 21`、`done: 29`；部署后 `server.err.log` 近段关键错误 marker 均为 0。
- 提交：待用户确认提交

## 2026-06-29 16:16 CST
- 目的：继续优化整体使用体验，把后端 `/api/tasks/summary` 健康摘要接入任务中心；打开“最近任务”时直接显示当前稳定/忙碌/需处理状态、分类计数和优先处理项，减少每次靠看日志判断服务是否稳定。
- 文件：`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查相关前端文件无新增报错；项目无 `npm run check` 脚本；本地 `cd audit-web-astro && npm run build` 通过。已同步 3 个前端文件到 `192.168.5.51:4100`，远端 Astro build 成功并重启 `com.vidaudit.server`；`/`、`/reports/manifest.json` 返回 `HTTP 200`；鉴权访问 `/api/tasks/summary` 返回 `health: ok`、`active: 0`、`needs_attention: 0`、`history: 21`、`done: 29`；部署后 `server.err.log` 近段关键错误 marker 均为 0。
- 提交：待用户确认提交

## 2026-06-29 15:14 CST
- 目的：优化 4100 服务整体使用体验，减少“分析老是有杂七杂八问题”的误判；将任务失败/降级按当前任务、需要处理、历史失败、已收口分层展示，并把底层模型/字幕/视频抓取错误转换为可执行的人话提示。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/task-guidance.ts`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile serve_settings.py` 通过；`ReadLints` 无新增报错；`cd audit-web-astro && npm run build` 通过。已同步小补丁到 `192.168.5.51:4100`，远端 `py_compile`、Astro build、`launchctl kickstart` 均成功；`/`、`/reports/manifest.json`、`/api/session/me` 均返回 `HTTP 200`；鉴权访问 `/api/tasks/summary` 返回 `health: ok`、`active: 0`、`needs_attention: 0`、`history: 21`、`done: 29`；重启后 `server.err.log` 近段无错误 marker。
- 提交：待用户确认提交

## 2026-06-29 10:28 CST
- 目的：根据 `192.168.5.51:4100` 最近日志，确认当前没有卡住任务，并把浏览器/SSE 长连接断开导致的 `Network is unreachable` / `Request timed out` 噪音从服务错误日志中降噪，避免误判为业务失败。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile serve_settings.py` 通过，`ReadLints` 无新增报错；已同步小补丁到 `192.168.5.51`，远端 `py_compile` 通过，`com.vidaudit.server` 已重启，`/`、`/reports/manifest.json`、`/api/session/me` 均返回 `HTTP 200`，任务队列无 running/queued/retry_scheduled。
- 提交：待用户确认提交

## 2026-06-27 18:28 CST
- 目的：根据服务器最新日志修复文本任务在 `Step 00.05` 因模型网关 `HTTP 524` / 远端断连而卡住的问题，并清理备份服务每小时刷不存在脚本错误的日志噪音。
- 文件：`VidAudit/pipeline.py`、`VidAudit/bin/backup-to-gdrive.sh`、`VidAudit/docs/changes/2026-06-27-1828-server-log-stability-fixes.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `ReadLints` 检查 `pipeline.py` 无新增报错；待部署后执行 `python3 -m py_compile pipeline.py`、备份脚本试运行、服务重启和最新文本任务重跑验证。
- 提交：待用户确认提交

## 2026-06-23 10:56 CST
- 目的：修复 `txt_...` 文本/文档任务被视频字幕时间戳规则误判，导致报错“缺少默认语言字幕：xxx.en.txt / xxx.default-only.txt 均不存在”的问题。
- 文件：`VidAudit/lib/pipeline_guard.py`、`VidAudit/pipeline.py`、`VidAudit/docs/changes/2026-06-23-1056-text-task-no-timestamp-subtitle-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile lib/pipeline_guard.py pipeline.py` 通过；`ReadLints` 无新增报错；服务器针对 `txt_5656ff7a2664_094346` 输出 `VERIFY_DEFAULT_EXISTS True`、`VERIFY_ZH_EXISTS True`、`VERIFY_DEFAULT_VALID_TEXT_TASK True`、`VERIFY_LOAD_ANALYSIS_OK zh txt_5656ff7a2664_094346.zh.txt 756`；服务已重启。
- 提交：待用户确认提交

## 2026-06-23 10:40 CST
- 目的：修复原视频无字幕时任务入口过早生成“缺少字幕/转写”降级报告的问题；如果系统已经或随后生成英文/中文字幕，应等待字幕并继续完整 AI 分析。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/pipeline.py`、`VidAudit/docs/changes/2026-06-23-1040-wait-generated-subtitles-before-analysis.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile serve_settings.py pipeline.py` 通过；`ReadLints` 无新增报错；服务器验证 `VERIFY_ZH_EXISTS True`、`VERIFY_ZH_BYPASS_OK True`，日志显示 `已存在可用中文字幕，直接进入分析`；服务已重启；ngrok 外网返回 `HTTP/2 200`。
- 提交：待用户确认提交

## 2026-06-23 10:14 CST
- 目的：修复/缓解外网用户通过 ngrok 提交任务时 `yt-dlp` 经常超时的问题，提高 YouTube 元数据、字幕和 STT 音频下载链路稳定性。
- 文件：`VidAudit/ingest.py`、`VidAudit/docs/changes/2026-06-23-1014-ytdlp-ngrok-timeout-stability.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile ingest.py` 通过；`ReadLints` 无新增报错；服务器部署后输出 `VERIFY_YTDLP_ARGS ['--force-ipv4', '--socket-timeout', '20', '--retries', '5', '--fragment-retries', '5', '--retry-sleep', 'linear=2::8', '--no-check-certificates']`；服务器 `fetch_meta('dQw4w9WgXcQ')` 输出 `VERIFY_FETCH_META_OK True 213`；服务重启后 ngrok 外网返回 `HTTP/2 200`。
- 提交：待用户确认提交

## 2026-06-22 13:46 CST
- 目的：回应用户“要翻译准确，并且中英文字幕对得上”的要求，将对齐中文字幕从“自然改写优先”调整为“准确忠实优先”。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/docs/changes/2026-06-22-1346-accurate-aligned-subtitle-translation.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：服务器强制重新生成 `rE9itjErtxM.zh.txt`；输出 `VERIFY_ZH_COUNT 286`、`VERIFY_EN_COUNT 286`、`VERIFY_TS_EQUAL True`、`VERIFY_ENGLISH_NAMES_LEFT 0`；关键样例确认 `I had no idea` 等信息不再漏译；Astro build 成功；`com.vidaudit.server` 已重启；本地 `rE9itjErtxM.zh.srt` 已同步。
- 提交：待用户确认提交

## 2026-06-22 12:10 CST
- 目的：在保持中英文 SRT 时间轴完全一致的前提下，修复 `rE9itjErtxM` 中文字幕偏直译、口语感不足、术语不自然的问题。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/docs/changes/2026-06-22-1210-aligned-zh-translation-quality.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile lib/translate_subtitles.py` 通过；服务器重新生成对齐版中文，输出 `VERIFY_ZH_COUNT 286`、`VERIFY_EN_COUNT 286`、`VERIFY_TS_EQUAL True`；明显直译词检查 `VERIFY_BAD_WORD_伙计 0`、`VERIFY_BAD_WORD_进度条 0`；半截句扫描 `VERIFY_SUSPICIOUS_COUNT 0`；Astro build 成功；`com.vidaudit.server` 已重启。
- 提交：待用户确认提交

## 2026-06-22 11:18 CST
- 目的：修复中英文 SRT 导入剪映后字幕轨道对不上的问题。根因是此前只对英文字幕做了更细断句和时间点重排，导致英文 286 行、中文 239 行，时间戳从第 2 条开始错位。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/docs/changes/2026-06-22-1118-bilingual-srt-timeline-alignment.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile lib/translate_subtitles.py lib/pipeline_guard.py` 通过；服务器使用 `translate_english_to_chinese_aligned` 以 `rE9itjErtxM.en.txt` 为主时间轴重生成中文，输出 `VERIFY_ZH_COUNT 286`、`VERIFY_EN_COUNT 286`、`VERIFY_TS_EQUAL True`；Astro build 成功；报告 HTML 同时包含中文和英文字幕；`com.vidaudit.server` 已重启。
- 提交：待用户确认提交

## 2026-06-18 17:59 CST
- 目的：修复 `rE9itjErtxM.en.srt` 英文字幕断句过长的问题，避免 10～17 秒内容挤在同一条 SRT 中，同时让导出文本自动按行宽换行。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/docs/changes/2026-06-18-1759-english-srt-line-breaks.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile lib/translate_subtitles.py` 通过；`ReadLints` 检查 `SubtitlePanel.svelte` 无新增报错；服务器对 `rE9itjErtxM.en.txt` 执行断句后处理，英文字幕从 128 行优化为 286 行，首段已拆为 `[00:00]`、`[00:02]`、`[00:05]`、`[00:07]`、`[00:10]` 多条；Astro build 成功；构建 HTML 包含 `rE9itjErtxM.en.srt` 和“导出英文 SRT”；`com.vidaudit.server` 已重启。
- 提交：待用户确认提交

## 2026-06-18 17:34 CST
- 目的：按用户要求把报告页 SRT 导出固定为“中文 SRT + 英文 SRT”，不再导出原文 SRT；对于葡语等非英文源字幕，先生成真正英文 `.en.txt`，避免把源语言冒充英文。
- 文件：`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/changes/2026-06-18-1734-fixed-english-chinese-srt-export.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查相关前端文件无新增报错；`python3 -m py_compile lib/translate_subtitles.py lib/pipeline_guard.py` 通过；服务器为 `rE9itjErtxM` 从葡语 `default-only.txt` 分 3 块生成真正英文 `rE9itjErtxM.en.txt`（11142 字符）；Astro build 成功；构建 HTML 包含“导出中文 SRT”和“导出英文 SRT”，不包含“导出原文 SRT”，包含 `rE9itjErtxM.en.srt` 且不包含 `rE9itjErtxM.source.srt`；`com.vidaudit.server` 已重启。
- 提交：待用户确认提交

## 2026-06-18 16:57 CST
- 目的：修复无英文字幕视频中，葡萄牙语等源语言字幕被复制成 `.en.txt` 并在页面上显示为“英文 SRT”，以及中文字幕缺失时回退源语言导致“中文 SRT”也可能导出葡语的问题。
- 文件：`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/docs/changes/2026-06-18-1657-subtitle-language-export-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查相关前端/脚本文件无新增报错；服务器核对 `rE9itjErtxM.zh.txt` 已是中文、`default-only.txt` 为葡语原文；部署后 Astro build 成功，构建 HTML 已包含“导出原文 SRT”、不再包含“导出英文 SRT”，文件名包含 `rE9itjErtxM.source.srt`、不再包含 `rE9itjErtxM.en.srt`；`data/reports` 与 `public/reports` 中假 `.en.txt` 已删除；`com.vidaudit.server` 已按正确服务名重启。
- 提交：待用户确认提交

## 2026-06-18 16:42 CST
- 目的：修复 `rE9itjErtxM` 已经通过本地 Whisper 解出葡语字幕，但报告页右侧仍显示旧坏字幕 `[00:00] 想想看。` 的问题。根因是旧报告/旧翻译指标仍基于 24 字坏源字幕和 12 字坏中文字幕，且前端读取 `.zh.txt` 无效时不会回退到 `.default-only.txt`。
- 文件：`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/docs/changes/2026-06-18-1642-stale-report-subtitle-fallback.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `report.ts` 无新增报错；服务器已同步 `rE9itjErtxM.default-only.txt`/`.en.txt` 到 `data/reports`，删除旧 `translation_metrics.json` 和坏 `.zh.txt`；重新构建 Astro 成功；验证生成 HTML 包含新葡语字幕 `Pai, há graças`。随后将翻译全文阈值改为可配置并默认降低，强制分块重翻 `rE9itjErtxM`，最终 `rE9itjErtxM.zh.txt` 生成成功（8700 字节），`translation_metrics.json` 重新生成，Astro 重新构建并重启服务。
- 提交：待用户确认提交

## 2026-06-18 16:07 CST
- 目的：解决 YouTube 无字幕的葡萄牙语视频无法解字幕的问题，并把无字幕 STT 能力扩展为多语言兜底。服务器实测用户提供的普通 chat 模型在当前网关下无法真正读取音频，因此新增本地 `whisper.cpp` 多语言转写作为最后兜底。
- 文件：`VidAudit/lib/whisper_stt.py`、`VidAudit/docs/changes/2026-06-18-1607-multilingual-local-whisper-stt.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile lib/whisper_stt.py` 通过；服务器安装 `whisper-cpp` 并下载 `ggml-tiny.bin`；实测 `rE9itjErtxM.audio.mp3` 通过本地 Whisper 输出葡语字幕 `16757` 字、`151` 段，`is_valid_subtitle_text(..., min_chars=120, min_timestamp_hits=3)` 返回 `True`，并写入 `~/srv/vidaudit/data/cache/rE9itjErtxM.default-only.txt`。
- 提交：待用户确认提交

## 2026-06-18 15:35 CST
- 目的：修复新分析字幕“没有了”的问题。根因是 `rE9itjErtxM` 的 STT 兜底返回了 24 字占位文本 `[00:00] think> / <chinese>`，旧逻辑只检查文件存在和 `len >= 20`，导致 12 字中文缓存被当作有效字幕长期复用。
- 文件：`VidAudit/lib/pipeline_guard.py`、`VidAudit/ingest.py`、`VidAudit/pipeline.py`、`VidAudit/docs/changes/2026-06-18-1535-subtitle-validity-stt-guard.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile ingest.py pipeline.py lib/pipeline_guard.py` 通过；`[00:00] think>\n<chinese>` 和 `[00:00] 想想看。` 均被判无效；服务器已同步并重启，清理 `rE9itjErtxM` 的 12/24 字坏字幕缓存和报告坏字幕资产；重新入库时 24 字 STT 占位文本被拒绝，不再写回缓存；第二轮服务器验证显示英文 STT 无效后会继续自动语言/分段兜底。
- 提交：待用户确认提交

## 2026-06-18 15:05 CST
- 目的：继续排查服务器最新不稳定问题，发现当前主要根因是 mcfan 网关在 `44–46KB` 评分/主编大请求和约 `93KB` vision 请求下频繁 `Remote end closed` / `UNEXPECTED_EOF`，因此新增稳定压缩模式，降低大阶段 payload。
- 文件：`VidAudit/pipeline.py`、`VidAudit/lib/cover_analysis.py`、`VidAudit/lib/llm_client.py`、`VidAudit/prompts/step-01-06-scoring/stable_short.md`、`VidAudit/docs/changes/2026-06-18-1505-payload-stability-hardening.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile pipeline.py lib/cover_analysis.py lib/llm_client.py` 通过；本地评分 user 输入约 `19KB`；服务器端验证 `SERVER_SCORING_KB 19`、`SERVER_VISION_URL_PAYLOAD_KB 0`、候选链仍为 `gpt-5.5@mcfan → gpt-5.4@mcfan`；真实 `16KB` 网关探针 `gpt-5.5@mcfan` 2.84 秒返回 `OK`；追加短评分提示后，服务器验证评分完整 payload 从约 `35KB` 降到 `22–23KB`，输出 `SERVER_SHORT_SCORING_OK`；短提示补齐校验器要求的“问题认知归因 / 可复用认知 / 标题优化”结构，避免内容重试。
- 提交：待用户确认提交

## 2026-06-17 17:44 CST
- 目的：排查并修复新分析大量显示“模型网关不可用，已生成降级报告”的问题。根因是 endpoint 级冷却误伤 `gpt-5.5@mcfan` 主模型，导致后续阶段跳过 5.5 被迫走更不稳定的 5.4；同时字幕/STT 类失败也被统一包装成“模型网关不可用”。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/serve_settings.py`、`VidAudit/model-settings.json`、`VidAudit/docs/changes/2026-06-17-1744-degraded-report-gateway-root-cause.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：服务器日志确认配置已是 5.5→5.4 且坏 endpoint 已移除；本地 py_compile 通过；降级原因分类验证通过；网关自动重试 final_action 已从 degrade 改为 fail，避免把网关临时失败伪装成“已完成降级报告”。
- 提交：待用户确认提交

## 2026-06-17 11:31 CST
- 目的：按服务器实际出口测试 API 地址池和模型稳定性，发现 `gpt-5.5@mcfan` 连续 6/6 成功而 `gpt-5.4@mcfan` 仅 3/6 成功，`cursor2api` 与 `czyd` 不可用；据此将全阶段主链改为 `gpt-5.5@mcfan`，`gpt-5.4@mcfan` 作为兜底。
- 文件：`VidAudit/model-settings.json`、`VidAudit/lib/llm_client.py`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/lib/pipeline_guard.py`、`VidAudit/docs/changes/2026-06-17-1131-api-pool-stability-routing.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：服务器精简稳定性测试显示 `gpt-5.5@mcfan` 成功率 100%（6/6），`gpt-5.4@mcfan` 成功率 50%（3/6），`cursor2api`/`czyd` 0%；本地候选链检查所有阶段均为 `gpt-5.5@mcfan` → `gpt-5.4@mcfan`，无旧 5.2 或不可达 endpoint；服务器端 `translate_subtitle` 默认模型已确认为 `gpt-5.5`。
- 提交：待用户确认提交

## 2026-06-17 11:07 CST
- 目的：根据服务器最新任务日志继续加固稳定性，针对 `UNEXPECTED_EOF_WHILE_READING`、`Remote end closed`、`HTTP 502`、STT 空文本/超时，以及 600+ 行长字幕翻译反复从头失败问题，增加模型短重试、默认非流式、缩短冷却、增强 Whisper 兜底，并加入翻译分块断点续翻。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/lib/whisper_stt.py`、`VidAudit/ingest.py`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/docs/changes/2026-06-17-1107-stability-hardening.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile lib/llm_client.py lib/whisper_stt.py ingest.py lib/translate_subtitles.py` 通过；本地模型策略检查确认仍只走 `gpt-5.4@mcfan` / `gpt-5.5@mcfan`；`ReadLints` 无新增报错。
- 提交：待用户确认提交

## 2026-06-17 10:50 CST
- 目的：根据服务器近期分析日志中 `No route to host` 错误，禁用旧 5.2 和不可达网关路由，统一改为 `gpt-5.4@mcfan` 主链、`gpt-5.5@mcfan` 兜底，避免自动路由反复撞旧候选。
- 文件：`VidAudit/model-settings.json`、`VidAudit/lib/llm_client.py`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/docs/changes/2026-06-17-1050-disable-gpt52-czyd-route.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile lib/llm_client.py lib/translate_subtitles.py` 通过；`python3 -m json.tool model-settings.json` 通过；本地 `get_stage_candidates` 检查所有阶段无旧 5.2、不可达网关候选；`ReadLints` 无新增报错。
- 提交：待用户确认提交

## 2026-06-17 10:46 CST
- 目的：修复最近任务“点了像没反应”的体验问题，在已完成且产物完整的任务右侧直接补上“打开报告”入口，任务卡片主区域继续用于查看日志。
- 文件：`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/docs/changes/2026-06-17-1046-recent-task-open-report.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `TaskDrawer.svelte` 无新增报错；本地 `cd audit-web-astro && npm run build` 通过。
- 提交：待用户确认提交

## 2026-06-17 09:57 CST
- 目的：修复英文/原文字幕链接因只有 `default-only.txt` 而访问 `.en.txt` 404 的问题，并在报告详情页补上英文 SRT 导出能力。
- 文件：`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/changes/2026-06-17-0957-english-subtitle-srt-export.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `SubtitlePanel.svelte`、`src/pages/r/[vid].astro`、`src/lib/report.ts` 无新增报错；本地 `cd audit-web-astro && python3 ../scripts/build_frontend_assets.py && npm run build` 通过；构建产物中已同步 `.default-only.txt` 并生成 `.en.txt` 字幕资产。
- 提交：待用户确认提交

## 2026-06-16 11:24 CST
- 目的：在报告详情页新增中文字幕导出 SRT 功能，方便把当前中文台本交给剪辑、配音或字幕工具继续使用。
- 文件：`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/changes/2026-06-16-1124-subtitle-srt-export.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `SubtitlePanel.svelte` 和 `src/pages/r/[vid].astro` 无新增报错；本地 `cd audit-web-astro && npm run build` 通过。
- 提交：待用户确认提交

## 2026-06-16 09:46 CST
- 目的：修复横向对比矩阵因视频标题/header 高度不一致导致行错位，避免“时长”行视觉上显示成播放量。
- 文件：`VidAudit/audit-web-astro/src/islands/ComparePanel.svelte`、`VidAudit/docs/changes/2026-06-16-0946-compare-matrix-row-alignment.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `ComparePanel.svelte` 无新增报错；本地 `cd audit-web-astro && npm run build` 通过。
- 提交：待用户确认提交

## 2026-06-16 09:39 CST
- 目的：优化 `Video unavailable` 的错误包装，避免把视频不可用/VID 输错误导成“STT 兜底失败”，并在提示中提醒检查数字 `1` 与字母 `l/j`、数字 `0` 与字母 `O` 混淆。
- 文件：`VidAudit/pipeline.py`、`VidAudit/docs/changes/2026-06-16-0939-video-unavailable-error-message.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile pipeline.py` 通过；`ReadLints` 检查 `pipeline.py` 无新增报错；服务器已同步并重启，验证 `_looks_like_video_unavailable_error()` 对 `XB-OzNEGj10: Video unavailable` 返回 `True`，输出中文错误为“视频不可用，无法入库分析”。
- 提交：待用户确认提交

## 2026-06-16 09:36 CST
- 目的：修复 STT 兜底重新入库时 `yt-dlp` 在 `launchd` 服务环境里找不到 JavaScript runtime，导致 YouTube 元数据/音频下载前失败的问题；同时确认用户日志中的 `XB-OzNEGj10` 本身是不可用/疑似输错 VID。
- 文件：`VidAudit/ingest.py`、`VidAudit/docs/changes/2026-06-16-0936-ytdlp-js-runtime-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile ingest.py` 通过；`ReadLints` 检查 `ingest.py` 无新增报错；服务器已同步并重启，`ingest._yt_dlp_js_runtime_args()` 返回 `['--js-runtimes', 'node:/opt/homebrew/bin/node']`；服务器验证 `XB-OzNEGj10` 不再出现 runtime 报错而是 `Video unavailable`，相似正确 VID `XB-OzNEG1j0` 可正常 `FETCH_META_OK`。
- 提交：待用户确认提交

## 2026-06-15 18:29 CST
- 目的：补齐任务去重、停止和删除能力，避免同一视频/同一文本反复排队，并让已经开始的分析任务可以安全停止，最近任务记录也可以删除。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/task-guidance.ts`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/docs/changes/2026-06-15-1829-task-dedupe-cancel-delete.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：本地 `python3 -m py_compile serve_settings.py` 通过；`ReadLints` 检查本轮修改文件无新增报错；本地 `cd audit-web-astro && npm run build` 通过；服务器已同步并构建通过，接口实测重复提交同一 VID 返回同一 `task_id` 且 `reused=true`，`POST /api/tasks/{id}/cancel` 返回 `cancelled`，`DELETE /api/tasks/{id}` 返回 `ok=true`。
- 提交：待用户确认提交

## 2026-04-09 15:30 CST
- 目的：落地 Hermes × Legacy Frontend 的 M0 实施计划，明确 maizen 试点下 Hermes 如何复用老管线的 step/模型分配，防止后续执行偏离，供新会话 GPT 按文档顺序执行。
- 文件：`VidAudit/docs/HERMES_M0_PLAN.md`（新增）、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：纯文档新增，无需测试；规则要求的 `regression_check.py` 本次未触发 prompt 变更，跳过。
- 提交：`bcc4db1`

## 2026-04-09 09:00 CST
- 目的：把本机 / 局域网访问从“手填 token”升级成正式登录入口，补齐管理员密码 + Session Cookie 鉴权、前端登录引导、Mac mini 配置说明和最小回归，减少日常使用门槛，同时保留旧 token 给脚本和兼容调试。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/tests/test_serve_settings_paths.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/islands/LoginPanel.svelte`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/islands/OpsMonitor.svelte`、`VidAudit/audit-web-astro/src/islands/SettingsPanel.svelte`、`VidAudit/audit-web-astro/src/pages/login.astro`、`VidAudit/.env.example`、`VidAudit/deploy/README.md`、`VidAudit/docs/RUNBOOK.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_serve_settings_paths.py" -q` 为 `5 passed`；`cd VidAudit/audit-web-astro && npm run build` 通过；`ReadLints` 检查本轮相关前端 / 测试 / 文档文件无新增报错。
- 提交：待用户确认提交

## 2026-04-06 19:01 CST
- 目的：归档上次会话遗留的历史跑批产物、报告索引和评分方案文档，先把工作树噪音收口，避免后续源码清理被旧产物干扰。
- 文件：`AGENTS.md`、`VidAudit/audit-web-astro/public/reports/`（含 `manifest.json`、`patterns.json`）、`VidAudit/docs/SCORING_UNIFICATION_PLAN.md`、`VidAudit/docs/bench_scoring_results.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/regression_check.py` 4/4 PASS
- 提交：`849843b`

## 2026-04-07 14:16 CST
- 目的：把任务中心表单输入框从“几乎贴在背景里”调成一眼可辨，避免提交视频/文本任务时输入区域不明显；同时继续补做本地烟测，确认提单、报告页和原始文本链路仍然正常。
- 文件：`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `TaskDrawer.svelte` 无新增报错；`cd VidAudit/audit-web-astro && npm run build` 通过；浏览器实测任务抽屉内视频/文本输入框可见性提升；前端抽屉手动提单样本 `txt_d6e331b96173_132613` 已完成并可打开报告页；`curl -sS -D - http://127.0.0.1:4100/reports/txt_d6e331b96173_132613.report.md -o /dev/null` 与 `...zh.txt` 实测仍返回 `charset=utf-8`。
- 提交：待本次提交后补充

## 2026-04-07 10:57 CST
- 目的：把报告站原始文本入口统一成稳定 UTF-8 口径，不再只修“阶段结果”；同时把前端 `preview` 改为走现成的 `serve_settings.py` 静态服务链，避免 Astro 默认预览对 `.md/.txt` 响应头不带 charset 导致再次乱码。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/package.json`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/islands/TimestampLinkBinder.svelte`、`VidAudit/tests/test_serve_settings_paths.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_serve_settings_paths.py" -q` 为 `3 passed`；`cd VidAudit/audit-web-astro && npm run build` 通过；`curl -I http://127.0.0.1:4100/reports/2C6omXxIcyE.report.md` 与 `...zh.txt` 实测返回 `Content-type: ...; charset=utf-8`；`ReadLints` 对本次相关文件无新增报错。
- 提交：待本次提交后补充

## 2026-04-07 16:10 CST
- 目的：把详情页顶部大块空白改成真正有用的二级导航索引，补上“返回报告列表 + 页面层级 + 工作页切换”，同时去掉主内容被顶栏重复让位造成的浪费空间。
- 文件：`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/layouts/Base.astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查上述前端文件无新增报错；`cd VidAudit/audit-web-astro && npm run build` 通过；浏览器实测详情页已显示“返回报告列表 / 报告列表 / 当前页”索引条，点击“返回报告列表”可回到 `/#report-workbench`；`/compare` 页也已显示同一套顶部层级导航。
- 提交：待本次提交后补充

## 2026-04-07 16:18 CST
- 目的：按用户反馈，把“故事速览 / 故事线×观众体验 / 延伸参考”三块的标题和模块内正文整体放大一档，提升长时间阅读时的人眼舒适度。
- 文件：`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `VidAudit/audit-web-astro/src/styles/global.css` 无新增报错；`cd VidAudit/audit-web-astro && npm run build` 通过；浏览器截图复核这三块模块的标题、正文、列表和表格字级已同步放大。
- 提交：待本次提交后补充

## 2026-04-07 16:28 CST
- 目的：继续按用户反馈优化“故事速览”阅读感，把正文再放大一点，并在渲染层自动拆成多段，避免长句全挤成一坨难读。
- 文件：`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/styles/global.css` 无新增报错；`cd VidAudit/audit-web-astro && npm run build` 通过；构建产物确认 `故事速览` 已从单段变成多段；浏览器截图复核分段与字级调整已生效。
- 提交：待本次提交后补充

## 2026-04-06 23:39 CST
- 目的：把详情页阅读顺序改回更符合直觉的“先判断、再点开视频字幕、再读正文”，同时补上顶部封面位、封面评级、正文 H2 导航和全文时间戳跳播，减少用户来回找播放器的成本。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/islands/VideoPlayer.svelte`、`VidAudit/audit-web-astro/src/islands/TimestampLinkBinder.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`cd VidAudit/audit-web-astro && npm run build` 通过；`ReadLints` 检查本轮相关 Astro / TS / Svelte 文件无新增报错；Svelte MCP `svelte-autofixer` 对 `VideoPlayer.svelte` 与 `TimestampLinkBinder.svelte` 已清到无 issue / 无 suggestion；浏览器实测 `detail-media-player` 已前移到正文前，正文时间戳点击后会回到播放器区域且播放器重新进入可视区。
- 提交：`fc42fb1`

## 2026-04-06 19:08 CST
- 目的：删除已经迁走逻辑的空壳兼容脚本，以及被代码显式排除的两份废弃封面 prompt，减少维护面和误引用风险。
- 文件：`VidAudit/scripts/rerun_cover_coder.py`、`VidAudit/prompts/cover/analyst_generic_v9.md`、`VidAudit/prompts/cover/training_analysis.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/regression_check.py` 4/4 PASS
- 提交：`ad0aa3a`

## 2026-04-06 19:18 CST
- 目的：把封面模式归一、原子写 JSON、视频 ID 提取、`safe_float`、`match_dim` 这几处重复实现收编到公共模块，顺手删掉 `pipeline.py` 里的伪私有别名，减少同一逻辑多份漂移。
- 文件：`VidAudit/lib/common_utils.py`、`VidAudit/lib/llm_client.py`、`VidAudit/lib/cover_analysis.py`、`VidAudit/pipeline.py`、`VidAudit/ingest.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/regression_check.py` 4/4 PASS；`python3 -m pytest VidAudit/tests/ -q` 失败（当前环境缺少 `pytest` 模块，仓库已配置 `VidAudit/pytest.ini` 与 `VidAudit/requirements.txt` 但未安装依赖）；`ReadLints` 检查上述 5 个源码文件无新增报错
- 提交：`cd7452e`

## 2026-04-06 19:23 CST
- 目的：清理 4 个 bench 脚本里的硬编码 key、无用导入和口径不一致问题，统一 `elapsed_sec` 字段，并修复封面对比脚本的模型名还原 bug，确保仅重建 HTML 时也能稳定加载。
- 文件：`VidAudit/scripts/bench_all_stages.py`、`VidAudit/scripts/bench_cover_compare.py`、`VidAudit/scripts/bench_scoring_compare.py`、`VidAudit/scripts/bench_scoring_models.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/bench_cover_compare.py --regen-html` 通过；`python3 VidAudit/scripts/bench_all_stages.py --regen-html` 通过；`python3 -m py_compile VidAudit/scripts/bench_all_stages.py VidAudit/scripts/bench_cover_compare.py VidAudit/scripts/bench_scoring_compare.py VidAudit/scripts/bench_scoring_models.py` 通过；`ReadLints` 检查 4 个 bench 脚本无新增报错
- 提交：`cf25aa8`

## 2026-04-06 02:30 CST
- 目的：封面分析 prompt 补充"权衡取舍"和"情境悬念"两条核心原则，纠正模型机械扣分问题（典型反例：AAGWvtVi-yA 因"缺少怪物实体"被扣分、ALZ7CtFHNwo 没识别出"两人站一个方块"的生存悬念）。同时确认 Gemini-3-Flash 继续做 cover 主链，fallback 从 Gemini-CS-46/gpt-5.4 改为 MiMo-V2-Omni。
- 文件：`VidAudit/prompts/cover/analyst_minecraft.md`（版本升到 v10c）、`VidAudit/prompts/cover/analyst_generic_v10.md`（版本升到 v10c）、`VidAudit/model-settings.json`（cover.fallbacks 改为 MiMo-V2-Omni，preset A 同步）
- 验证：`regression_check.py` 4/4 PASS（-7AhPzV6yi8 A 7.71 / Dh5VQs0G37o A 7.6 / as_aJ40JyWQ B 6.4 / txt_790cb1269b38_194422 A 8.07）
- 提交：`a0af3fa`

## 2026-04-07 20:55 CST
- 目的：修掉任务日志接口在并发 worker 下互相串味的问题，避免一个任务的 `print` 输出被写进另一个任务的 `/api/tasks/{id}/logs`；同时补回归测试，锁死这个并发污染场景。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_task_status_guardrails.py" -q -k isolates_logs_between_concurrent_tasks` 先红后绿；`./.venv/bin/python -m pytest "VidAudit/tests/test_task_status_guardrails.py" "VidAudit/tests/test_serve_settings_paths.py" -q` 为 `11 passed`；`ReadLints` 对 `VidAudit/serve_settings.py` 与 `VidAudit/tests/test_task_status_guardrails.py` 无新增报错。
- 提交：`d2b1c3e`

---

## 2026-03-29 23:20 CST
- 目的：建立 macminim4 生产部署能力，并把代码与数据目录解耦，支持核心项目独立部署、定时备份和长期维护。
- 文件：`VidAudit/lib/common_utils.py`、`VidAudit/lib/db.py`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/scripts/regression_check.py`、`VidAudit/deploy/deploy.sh`、`VidAudit/deploy/backup-to-gdrive.sh`、`VidAudit/deploy/com.vidaudit.server.plist`、`VidAudit/deploy/com.vidaudit.backup.plist`、`VidAudit/deploy/README.md`、`VidAudit/docs/RUNBOOK.md`、`VidAudit/README.md`
- 验证：本地 `pytest` 通过；macminim4 上 `regression_check.py` 为 `4/4 PASS`；`http://localhost:25888/` 返回 `HTTP 200`；Google Drive 共享云端硬盘备份成功。
- 提交：待本次提交后补充

## 2026-03-29 23:20 CST
- 目的：建立项目级永久规则，要求以后所有 agent 每次改动都要写变更记录，并提交推送到 GitHub。
- 文件：`.cursor/rules/vidaudit-change-record-and-github.mdc`、`VidAudit/docs/AGENT_CHANGELOG.md`、`VidAudit/docs/RUNBOOK.md`、`VidAudit/README.md`
- 验证：规则文件已创建；README 与 RUNBOOK 已加入入口说明。
- 提交：待本次提交后补充

## 2026-03-30 11:34 CST
- 目的：修复报告列表搜索和视图切换失效问题，并把搜索工具栏改得更紧凑，减少占高。
- 文件：`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器实测搜索 `MrBeast` / `Maizen` / `txt` 可实时筛选；列表/卡片视图切换恢复正常；工具栏高度明显收紧。
- 提交：`3604268`

## 2026-03-30 11:45 CST
- 目的：提升报告详情页正文的阅读层次，让标题、重点、引用和正文更容易扫读，更适合长时间阅读。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器实测 `/r/2C6omXxIcyE/` 正文层次明显增强，阅读容器留白更舒展，未出现新增报错。
- 提交：`fca61d6`

## 2026-03-30 11:58 CST
- 目的：继续精修正文细节，把评分区中文化，并让建议段更像清晰的块状清单，进一步统一整页气质。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器实测评分区顶部已中文化；建议段比之前更利落，块状感更强。
- 提交：`21a1fdd`

## 2026-03-30 12:22 CST
- 目的：把建议段进一步改成四格卡片，并修复右侧章节导航点击后高亮不跟随的问题，顺便输出页面截图供确认。
- 文件：`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器实测建议段已改成更明显的四格块状布局；章节导航点击后高亮跟随恢复正常；已生成截图 `report-detail-fullpage.png`。
- 提交：`c2e8c23`

## 2026-03-30 12:48 CST
- 目的：彻底修复 `themeInitScript is not defined` 前端报错，并把 4100 服务切回当前仓库版本，避免继续读取旧 worktree 的静态产物。
- 文件：`VidAudit/audit-web-astro/src/layouts/Base.astro`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；构建产物中不再输出字面量 `{themeInitScript}`；浏览器控制台错误数为 0；已生成修复后截图 `report-detail-fixed-fullpage.png`。
- 提交：`ee0fb2a`

## 2026-03-30 13:22 CST
- 目的：继续修复高影响前端交互问题，补上移动端章节导航入口、字幕点击跳播和更准确的字幕高亮跟随。
- 文件：`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器实测窄屏已出现可用章节导航入口；字幕点击可跳播；字幕高亮改为按开始/结束区间命中。
- 提交：`3612372`

## 2026-03-30 13:58 CST
- 目的：继续收尾剩余前端问题，提升字幕跟随顺滑度、补上任务面板未授权时的友好引导，并缓解移动端顶栏拥挤。
- 文件：`VidAudit/audit-web-astro/src/lib/player-time.ts`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器复核字幕跟随实现已更顺、未授权引导逻辑已接入、窄屏顶栏更省空间。
- 提交：`706c846`

## 2026-03-30 14:11 CST
- 目的：做最后一轮前端统一，继续清理浅色模式下残留的深色硬编码，并让卡片、导航、字幕面板和章节目录的视觉语言更一致。
- 文件：`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；浏览器复核显示浅色模式下大面积深黑违和感已明显减少，组件边框/背景/高亮风格更统一。
- 提交：`45b6702`

## 2026-03-30 14:32 CST
- 目的：做最后一刀视觉微调，继续压低播放器区、热力条和详情页标签里残留的偏黑偏紫细节，并生成最终展示截图。
- 文件：`VidAudit/audit-web-astro/src/islands/VideoPlayer.svelte`、`VidAudit/audit-web-astro/src/islands/HeatmapBar.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；已生成最终截图 `report-detail-final-polish-real.png`；浏览器打开详情页时控制台无错误，仅剩 YouTube iframe 的外部 warning。
- 提交：`682b699`

## 2026-03-30 17:56 CST
- 目的：修复章节目录点击后被旧 hash 锁住的问题，让目录在短暂点击锁定后恢复随滚动自动跟随。
- 文件：`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；Svelte autofixer 无 issue；`ReadLints` 无报错；无头浏览器实测点击 TOC 后继续滚动，高亮会从旧章节切换到后续章节；页面控制台无错误。
- 提交：`d275970`

## 2026-03-30 21:40 CST
- 目的：修复字幕自动跟随会把整页一起拉动的问题，保证播放时只滚字幕面板，不影响正在阅读的报告正文。
- 文件：`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；`ReadLints` 无报错；Svelte autofixer 仅提示现有 `$effect` 可复查、无阻断 issue；无头浏览器实测页面先停在 `scrollY=2600` 时，字幕容器滚到 `scrollTop=867` 后整页仍保持 `scrollY=2600` 不变。
- 提交：`f8abff9`

## 2026-03-30 22:50 PST
- 目的：修复字幕跟随回归失效问题，把播放器共享状态改成可订阅的 store，保证字幕和热力条都能持续收到播放时间更新。
- 文件：`VidAudit/audit-web-astro/src/lib/player-time.ts`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/HeatmapBar.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 无报错；`npm run build` 通过；Svelte autofixer 对 `SubtitlePanel.svelte` 仅建议未来可把 `bind:this` 改成 attachment、无阻断 issue；对 `HeatmapBar.svelte` 仅提示既有 a11y 警告；无头浏览器在当前仓库 4322 开发预览中实测 `seek12 -> seek48 -> seek95` 时字幕高亮从 `5 -> 24 -> 49` 持续前进，字幕容器 `scrollTop` 从 `426 -> 1097 -> 1905` 持续变化，同时整页保持 `scrollY=2600` 不变。
- 提交：`a52ce5b`

## 2026-03-30 23:37 PST
- 目的：修复字幕跟随在播放初期滚动过深的问题，避免 12 秒附近就把 20 秒前的字幕提前挤出可视区。
- 文件：`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 无报错；`npm run build` 通过；Svelte autofixer 无阻断 issue；无头浏览器实测 `seek12 -> seek48 -> seek95` 时整页始终保持 `scrollY=700` 不变，12 秒时高亮为 `00:12` 且首条可见字幕仍为 `00:00`，后续 48 秒与 95 秒时字幕面板继续正常跟随。
- 提交：`e35f986`

## 2026-03-31 00:48 PST
- 目的：让详情页跟上最新评分校准与模型链路展示，同时彻底修复建议区右侧空白和故事线未按双层表格结构渲染的问题。
- 文件：`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对 `markdown.ts` / `r/[vid].astro` / `global.css` 无报错；`npm run build` 通过；直接检查 `dist/r/-7AhPzV6yi8/index.html` 已包含 `评分、校准与预测`、`本条报告使用的关键管线节点`、`tl-item__row--meta` 和建议卡片内的 `预期效果`；`dist/r/txt_790cb1269b38_194422/index.html` 中 `S10-S34` 与 `S35-S65` 已拆成独立卡片；`dist/r/txt_7f929c873d58_190808/index.html` 中旧格式 `观众状态` 已被正确吸收到观众列；实际请求 `http://127.0.0.1:4100/r/-7AhPzV6yi8/` 与重启后的 `http://127.0.0.1:4321/r/-7AhPzV6yi8/` 均返回新结构；已确认旧 worktree 占用的 4321 预览已清理并切回当前仓库版本。
- 提交：`e907853`

## 2026-03-31 14:42 PST
- 目的：整理主工作区，只保留真正需要进仓库的规则、计划文档和长期记忆，并把本地配置/截图/状态文件排除出版本控制。
- 文件：`.gitignore`、`.cursor/rules/background-test-reporting.mdc`、`.cursor/rules/vidaudit-maintenance-standby.mdc`、`AGENTS.md`、`VidAudit/docs/FRONTEND_REDESIGN_PLAN.md`、`VidAudit/docs/GRADING_CALIBRATION_PLAN.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`git status --short` 已收敛为规则/文档类文件；已人工核对规则文件、计划文档与 `AGENTS.md` 内容；本次无运行时代码改动，不需要额外测试。
- 提交：`30d3fd1`

## 2026-03-31 16:16 PST
- 目的：把“台词引导力”从隐含扣分规则升级成可讲解、可展示、会进总分的独立 L1 维度，避免培训时前后端口径不一致。
- 文件：`VidAudit/lib/score_grading.py`、`VidAudit/pipeline.py`、`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/scripts/regression_check.py`、`VidAudit/tests/test_score_v7.py`、`VidAudit/tests/test_scoring_context_parse.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/plans/2026-03-30-dialogue-guidance-dimension.md`、`VidAudit/audit-web-astro/public/reports/` 下 3 个回归样本的报告产物与 `manifest.json` / `patterns.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_score_v7.py" "VidAudit/tests/test_scoring_context_parse.py" "VidAudit/tests/test_predictions_parse.py" "VidAudit/tests/test_frontend_smoke.py"` 为 `19 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；前端相关文件 `ReadLints` 无报错。
- 提交：`050f1d7`

## 2026-03-31 19:30 PST
- 目的：修复详情页总评区重复展示的问题，并把生产环境的报告目录改成可从环境变量读取，避免运行时产物写脏代码仓库导致部署卡住；同时补记评分培训相关的用户偏好记忆。
- 文件：`AGENTS.md`、`VidAudit/audit-web-astro/src/lib/manifest.ts`、`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/scripts/build_patterns_db.py`、`VidAudit/serve_settings.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/tests/test_build_frontend_assets_paths.py`、`VidAudit/tests/test_serve_settings_paths.py`、`VidAudit/docs/RUNBOOK.md`、`VidAudit/deploy/README.md`、`VidAudit/deploy/com.vidaudit.server.plist`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_score_v7.py" "VidAudit/tests/test_scoring_context_parse.py" "VidAudit/tests/test_predictions_parse.py" "VidAudit/tests/test_frontend_smoke.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `21 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`2a37594`

## 2026-03-31 20:00 PST
- 目的：修复生产部署时脚本从命令行直跑会因 `lib` 导包路径缺失而中断的问题，避免 `deploy.sh` 在同步前端产物阶段直接失败。
- 文件：`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/scripts/build_patterns_db.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `5 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`45b2514`

## 2026-03-31 20:12 PST
- 目的：修复生产机未安装 `uv` 时 `deploy.sh` 直接中断的问题，让部署脚本能自动回退到 `python3 -m pip`，避免环境差异导致无法更新线上服务。
- 文件：`VidAudit/deploy/deploy.sh`、`VidAudit/tests/test_deploy_script.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_deploy_script.py"` 为 `2 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `5 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`d28b0ca`

## 2026-03-31 20:20 PST
- 目的：继续修复生产部署链路，在缺少 `uv` 且虚拟环境里连 `pip` 都不存在时，先自动执行 `ensurepip` 再安装依赖，避免线上脚本在依赖阶段继续中断。
- 文件：`VidAudit/deploy/deploy.sh`、`VidAudit/tests/test_deploy_script.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_deploy_script.py"` 为 `3 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `5 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`4850329`

## 2026-03-31 20:33 PST
- 目的：继续修复生产部署的前端阶段，为 launchd 环境补上 Homebrew 的 `npm` 查找路径，并在前端构建后显式切回 `VidAudit` 根目录，避免 `npm` 找不到和构建失败后后续命令路径跑偏。
- 文件：`VidAudit/deploy/deploy.sh`、`VidAudit/tests/test_deploy_script.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_deploy_script.py"` 为 `5 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `5 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`3e185d1`

## 2026-03-31 20:43 PST
- 目的：修复生产部署最后卡在 `regression_check.py` 的问题，把仓库里已验证通过的 4 个固定回归样本产物先同步回缓存目录，避免线上继续拿旧缓存报 `scores.L1` 缺失。
- 文件：`VidAudit/deploy/deploy.sh`、`VidAudit/tests/test_deploy_script.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_deploy_script.py"` 为 `6 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_serve_settings_paths.py"` 为 `5 passed`；`./.venv/bin/python "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；相关文件 `ReadLints` 无报错。
- 提交：`054479d`

## 2026-04-01 02:04 PST
- 目的：按统一评分方案彻底清理 `_v7` 双轨残留，更新详情页与暗色主题口径，并让 worktree 在缺少 `data`、缓存产物和前端依赖时也能回退到主仓现成资源，避免验证反复被环境差异卡住。
- 文件：`VidAudit/lib/score_grading.py`、`VidAudit/pipeline.py`、`VidAudit/lib/benchmark_store.py`、`VidAudit/lib/cover_benchmark_store.py`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/scripts/build_patterns_db.py`、`VidAudit/scripts/prompt_fingerprint.py`、`VidAudit/scripts/regression_check.py`、`VidAudit/scripts/score_drift_report.py`、`VidAudit/tests/test_score_v7.py`、`VidAudit/tests/test_build_frontend_assets_paths.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/audit-web-astro/src/components/KpiBar.astro`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/public/reports/` 同步产物（含既有样本清理结果与 `KQNhcBShnFA` 新同步报告）、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次新增/修改脚本与测试文件无报错；`./.venv/bin/python -m pytest "tests/test_build_frontend_assets_paths.py" -q` 为 `7 passed`；`./.venv/bin/python -m pytest "tests/test_benchmark_store.py" "tests/test_cover_benchmark_store.py" -q` 为 `15 passed`；`./.venv/bin/python -m pytest "tests/test_frontend_smoke.py" -q` 为 `1 passed`；`./.venv/bin/python -m pytest -q` 为 `49 passed`；`./.venv/bin/python "scripts/regression_check.py"` 为 `4/4 PASS`；`./.venv/bin/python "scripts/score_drift_report.py"` 已正常输出当前统一评分分布。
- 提交：`9870a41`

## 2026-04-01 06:01 PST
- 目的：修复详情页总评维度表重复重叠、把新任务提交强制锁到最新主线提示词/管线，并把 bench50 历史结果稳定回填到任务列表，避免旧 prompt、占位 prompt 和历史 benchmark 数据继续干扰线上口径。
- 文件：`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/lib/translate_subtitles.py`、`VidAudit/scripts/prompt_fingerprint.py`、`VidAudit/serve_settings.py`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"VidAudit/.venv/bin/python" -m pytest VidAudit/tests/test_prompt_pipeline_guardrails.py -q` 为 `6 passed`；`"VidAudit/.venv/bin/python" VidAudit/scripts/regression_check.py` 为 `4/4 PASS`；`"VidAudit/.venv/bin/python" VidAudit/scripts/prompt_fingerprint.py --update && ".../.venv/bin/python" VidAudit/scripts/prompt_fingerprint.py` 通过；`cd VidAudit/audit-web-astro && npm run build` 通过；相关文件 `ReadLints` 无报错。
- 提交：`f561064`

## 2026-04-01 07:44 PST
- 目的：修复文本模式仍沿用旧六维评分导致 `L1` 不落盘的问题，并把 5 份历史缺 `L1` 报告重新跑通回填到前端报告目录，避免线上继续看到缺项旧产物。
- 文件：`VidAudit/pipeline.py`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/prompts/step-03-01-distill/distiller.md`、`VidAudit/scripts/regression_check.py`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/deploy/deploy.sh`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/public/reports/` 下 `2C6omXxIcyE`、`KQNhcBShnFA`、`txt_5b0026a1525f_192504`、`txt_790cb1269b38_194422`、`txt_7f929c873d58_190808`、`txt_9fe011950538_013112` 相关产物与 `manifest.json` / `patterns.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_prompt_pipeline_guardrails.py" "VidAudit/tests/test_deploy_script.py" "VidAudit/tests/test_score_v7.py" "VidAudit/tests/test_scoring_context_parse.py" -q` 为 `30 passed`；`"VidAudit/.venv/bin/python" "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；`cd "VidAudit/audit-web-astro" && npm run build` 通过；批量补跑 `2C6omXxIcyE`、`KQNhcBShnFA`、`txt_7f929c873d58_190808`、`txt_5b0026a1525f_192504`、`txt_9fe011950538_013112` 为 `成功 5 / 失败 0`，源报告已补齐 `scores.L1 / final_score_v7 / grade_v7`，并已按当前主线口径同步前端报告产物。
- 提交：`5e03047`

## 2026-04-01 09:48 PST
- 目的：把报告首页、列表和详情页一起改成更像“阅读入口”而不是“数据台账”，让用户第一次进来就能看懂价值、快速决定先读哪份报告，并顺手补齐主题默认值与旧样式变量口径，避免浅色阅读模式下局部样式发空。
- 文件：`VidAudit/audit-web-astro/src/pages/index.astro`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ThemeToggle.svelte`、`VidAudit/audit-web-astro/src/lib/format.ts`、`VidAudit/audit-web-astro/src/lib/report-list.ts`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/layouts/Base.astro`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/docs/plans/2026-03-31-product-reading-upgrade.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次相关前端文件无报错；Svelte 官方 `svelte-autofixer` 对 `ReportList.svelte`、`ReportRowSvelte.svelte`、`ReportCardSvelte.svelte`、`ThemeToggle.svelte` 均为无 issue / 无 suggestion；`cd "VidAudit/audit-web-astro" && npm run build` 通过。
- 提交：`1524553`

## 2026-04-01 10:47 PST
- 目的：把第二步阅读链路补完整，让用户提交任务后知道下一步该做什么，读完单篇报告后也能顺手进入横向对比；同时修正对比入口口径，避免只预填 1 个样本时还误导成“已经能直接对比”。
- 文件：`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/islands/ComparePanel.svelte`、`VidAudit/audit-web-astro/src/lib/report-list.ts`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/pages/index.astro`、`VidAudit/audit-web-astro/src/pages/compare.astro`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/docs/plans/2026-03-31-product-reading-upgrade.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次相关前端文件无报错；`cd "VidAudit/audit-web-astro" && npm run build` 通过；`TaskDrawer.svelte` 与 `ComparePanel.svelte` 已通过 Svelte 专用编辑流程校验，均为无 issue / 无 suggestion。
- 提交：`88795e5`

## 2026-04-01 19:03 PST
- 目的：把正式管线里已经停用的 `Claude-S46-F / Claude-S45-F` 清出主配置，统一切到 `Claude-S-46`，并把 `yt-dlp` 更新检查改成服务启动后的后台日检，避免每次批跑前手动试抓、也避免再次因为本地版本过旧才在批跑时暴露问题；同时补记一条高信号工程偏好与报告目录事实到 `AGENTS.md`，减少后续 agent 再走回头路。
- 文件：`AGENTS.md`、`VidAudit/model-settings.json`、`VidAudit/serve_settings.py`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"./.venv/bin/python" -m pytest "VidAudit/tests/test_prompt_pipeline_guardrails.py" "VidAudit/tests/test_serve_settings_paths.py" -q` 为 `13 passed`；`ReadLints` 对 `VidAudit/serve_settings.py` 与 `VidAudit/tests/test_prompt_pipeline_guardrails.py` 无报错；`"./.venv/bin/python" -c "from lib.llm_client import load_model_settings, get_stage_candidates; import json; load_model_settings(force=True); stages=['scene_tag','distill','highlight_cal']; print(json.dumps({k:[c['model'] for c in get_stage_candidates(k)] for k in stages}, ensure_ascii=False))"` 输出 `scene_tag / distill / highlight_cal` 均以 `Claude-S-46` 为主；bench50 正式批跑重启后启动日志已确认三处模型均为 `Claude-S-46`，当前进度为 `成功 4 / 失败 0 / 进行中第 6 个`。
- 提交：`ad26cba`

## 2026-04-02 00:42 PST
- 目的：把审计流水线默认并发从 2 提到 5，避免后续 bench 和批跑任务在没显式传参时仍被旧默认值卡慢。
- 文件：`VidAudit/pipeline.py`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `13 passed`；`ReadLints` 对 `VidAudit/pipeline.py` 与 `VidAudit/tests/test_prompt_pipeline_guardrails.py` 无报错；当前 bench50 运行命令已确认是显式 `-j 2`，本轮因已进入最后 1 个视频未做中途打断，后续新批跑将默认按 5 并发。
- 提交：`77544a2`

## 2026-04-02 02:15 PST
- 目的：修复视频封面分析失败会被静默吞成空串、导致报告看似成功但缺封面评分的问题，同时统一 `v10_5` 封面指标读取口径，避免 `cover_model / pipeline_used_models.cover` 继续读错 key；并补跑 `Pe9O9dJ0deM` 验证修复生效。
- 文件：`VidAudit/lib/cover_analysis.py`、`VidAudit/pipeline.py`、`VidAudit/tests/test_cover_failure_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_cover_failure_guardrails.py" "VidAudit/tests/test_cover_prompt_modes.py" "VidAudit/tests/test_cover_benchmark_store.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `34 passed`；`ReadLints` 对 `VidAudit/lib/cover_analysis.py`、`VidAudit/pipeline.py`、`VidAudit/tests/test_cover_failure_guardrails.py` 无报错；重新补跑 `Pe9O9dJ0deM` 后，本地生成的 `step-01-03-cover.md`、`report_summary.json` 与前端同步产物里 `cover_grade` 均恢复为 `S`；当前 `cover_grade` 为空的仅剩 4 个 `txt_*` 文本样本，属于正常无封面场景。
- 提交：`dbef000`

## 2026-04-02 03:15 PST
- 目的：收紧任务完成判定，避免“正文有了但摘要/元数据/封面阶段结果没齐”时前台仍显示成功；同时保留失败阶段并把中文超时报错识别为可重试，减少 bench 类瞬时失败被误判成不可重试的情况。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/pipeline.py`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/task-guidance.ts`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/tests/test_task_guidance_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"VidAudit/.venv/bin/python" -m pytest "tests/test_task_status_guardrails.py" "tests/test_task_guidance_entrypoints.py" "tests/test_cover_failure_guardrails.py" "tests/test_cover_prompt_modes.py" "tests/test_cover_benchmark_store.py" "tests/test_build_frontend_assets_paths.py" "tests/test_prompt_pipeline_guardrails.py" "tests/test_serve_settings_paths.py" -q` 为 `40 passed`；`ReadLints` 对本次相关 Python / TS / Svelte 文件无报错；`cd "VidAudit/audit-web-astro" && npm run build` 通过；`TaskDrawer.svelte` 已做 Svelte 专项校验，未发现新增明显问题。
- 提交：`11abd0c`

## 2026-04-02 13:20 PST
- 目的：在已提示「缺件」的前提下，区分「只重试同步」与「同一任务 ID 完整重跑管线」；修正此前「缓存缺件仍给重试同步」的误导；补齐 `POST /api/tasks/{id}/retry-pipeline`、队列去重，并修复 `retry-sync` 仍调用已删除的 `_verify_synced_report_exists` 的问题；前端任务抽屉与列表提供「重新分析」入口。按阶段单独重跑仍依赖未来管线能力，当前仅支持整条管线重跑。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/task-guidance.ts`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/tests/test_task_guidance_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`VidAudit/.venv/bin/python -m pytest tests/test_task_status_guardrails.py tests/test_task_guidance_entrypoints.py -q` 为 `6 passed`；`cd VidAudit/audit-web-astro && npm run build` 通过。
- 提交：`80534d0`

## 2026-04-02 14:14 PST
- 目的：更新持续学习记忆，把高信号的长期口径沉淀回 `AGENTS.md`：补齐评分整改必须统一主口径、阶段计划应自动审计衔接、正式重跑 bench50 必须用官方历史样本源，以及 `yt-dlp` 改为后台日检这几条稳定记忆；同时刷新增量 transcript 索引，避免后续 agent 重复处理旧转录或继续走回头路。
- 文件：`AGENTS.md`、`.cursor/hooks/state/continual-learning-index.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：已人工核对本轮仅处理索引中新增或 mtime 变新的 2 份 parent transcript；`AGENTS.md` 已按高信号去重，仅补充官方 bench50 样本源与 `yt-dlp` 日检这 2 条稳定工作区事实；`ReadLints` 对 `AGENTS.md` 无报错；增量 transcript 索引已刷新到最新 mtime。
- 提交：`3f99d9e`

## 2026-04-02 14:32 PST
- 目的：刷新持续学习 transcript 增量索引，把新增的 subagent transcript mtime 收口进索引，同时确认本轮没有新增高信号记忆，不改 `AGENTS.md`。
- 文件：`.cursor/hooks/state/continual-learning-index.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：已校验刷新后索引 `tracked=340 / actual=340 / new_or_updated=0 / missing=0`；人工复核本轮增量 transcript 未发现需新增到 `AGENTS.md` 的长期记忆。
- 提交：`91c2411`

## 2026-04-03 02:23 PST
- 目的：继续按增量规则刷新持续学习记忆，本轮补记用户对 `L1/台词引导力` 的稳定评分口径，并同步收口新增 parent/subagent transcript 的索引时间戳。
- 文件：`AGENTS.md`、`.cursor/hooks/state/continual-learning-index.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：已按索引增量人工复核 2 份 parent transcript 及其新增/更新 subagent transcript；确认仅新增 1 条高信号用户偏好；已校验当前增量集合为 `new=8 / updated=2 / removed=0`，索引时间戳已同步到最新值。
- 提交：`c4f7332`

## 2026-04-03 03:05 PST
- 目的：把报告详情页重构成桌面端阅读器，统一首屏资料条、顶部导航、内容评分卡和右下角悬浮播放器，避免边看视频边读报告时来回跳，顺手补齐频道/视频链接与七维理由展示。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/islands/VideoPlayer.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/lib/player-time.ts`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次前端改动文件无报错；Svelte 官方 `svelte-autofixer` 对 `VideoPlayer.svelte` 与 `ChapterNav.svelte` 均为无 issue / 无 suggestion；`cd VidAudit/audit-web-astro && npm run build` 两次均通过；`npm run preview -- --host 127.0.0.1 --port 4321` 后，用 Playwright 打开 `http://127.0.0.1:4321/r/dcrZM1w2CQs` 验证阅读器首屏结构可正常渲染，console 为 `0 errors / 0 warnings`。
- 提交：`537705f`

## 2026-04-03 03:54 PST
- 目的：按用户新增口径把详情页进一步收紧成硬朗直角风，去掉报告详情页主区域的圆角，压缩内容评分卡占位，缩小正文左右留白，并把故事线、热点校准、架构说明统一成稳定表格格式，避免页面看起来松散、正文结构不稳、生成格式前后不一致。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/prompts/step-03-01-distill/distiller.md`、`VidAudit/prompts/step-03-07-highlight-calibration/common.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本轮相关前端与 prompt 文件无报错；Svelte 官方 `svelte-autofixer` 对 `VideoPlayer.svelte` 与 `ChapterNav.svelte` 继续为无 issue / 无 suggestion；`cd VidAudit/audit-web-astro && npm run build` 通过；`python3 VidAudit/scripts/regression_check.py` 结果为固定样本 `4/4 PASS`。
- 提交：`da3db73`

## 2026-04-04 04:08 CST
- 目的：统一七维评分主链路到 `compute_score_v7` 这一套加法口径，清掉 prompt / pipeline / anchor / 数据库存储里的旧乘法和旧六维残留，并批量回灌历史报告产物，避免历史任务继续沿着错口径往下漂；同时顺手收口详情页里七维拆解证据展示与视频标题自适应，并把“桌面端优先、禁止圆角”这两条长期前端偏好补记到 `AGENTS.md`。
- 文件：`AGENTS.md`、`VidAudit/lib/score_grading.py`、`VidAudit/pipeline.py`、`VidAudit/lib/db.py`、`VidAudit/lib/anchor_scores.py`、`VidAudit/scripts/reinject_v7_scores.py`、`VidAudit/prompts/step-01-02-data/common.md`、`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/tests/test_scoring_context_parse.py`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/islands/VideoPlayer.svelte`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/public/reports/manifest.json`、`VidAudit/audit-web-astro/public/reports/patterns.json`、`VidAudit/audit-web-astro/public/reports/` 下本轮回灌改写的 `report.md` / `report_summary.json` / `step-03-01-distill.md` / `step-03-05-grade-fix.md` 产物、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/regression_check.py` 为 `4/4 PASS`；`"VidAudit/.venv/bin/python" -m pytest "tests/test_scoring_context_parse.py" "tests/test_prompt_pipeline_guardrails.py" -q` 为 `37 passed`；`cd "VidAudit/audit-web-astro" && npm run build` 通过；抽样核对 `9WCMxmnMInQ` 与 `txt_790cb1269b38_194422` 的 `report.md` / `report_summary.json` / SQLite `videos` 行后，七维分数、`final_score=weighted` 与 `grade` 已一致。
- 提交：`a92e1d1`

## 2026-04-05 15:30 CST
- 目的：重构七维评分 prompt 的维度校准规则——核心改动是让评分站在目标受众视角而非成人效率观。主要解决 Maizen 等少儿内容的 L1/R1 被系统性压低的问题。
- 改动范围：
  - **通用受众校准原则**（新增）：在评分规则最开头加入"所有维度共享"的受众校准段落，明确少儿内容的重复/节奏/台词密度标准和成人不同
  - **G1（前奏吸附力）**：加入少儿内容开场"角色关系建立"环节不扣分的说明
  - **B1（内容回报力）**：冷区锚点分短视频/长视频两套标准，长视频放宽；少儿受众的"过程型回报"被认可
  - **L1（台词引导力）**：核心定义从"承担推进任务"改为"关键节点有没有把观众领过去"；三种段落类型（建立段/动作段/转折段）各有不同的台词职责标准；五档校准锚点；L1/R1 边界明确切割
  - **R1（节奏控制力）**：区分"功能性安静段"和"无效冷区"；评分按"回收效率"而非机械冷区时长
  - **M1（沉浸拉力）**：明确 M1 评全片层面核心驱动力，局部安静段归 R1
- 文件：`VidAudit/prompts/step-01-06-scoring/common.md`（视频模式 prompt v4）、`VidAudit/prompts/step-01-06-scoring/common_text.md`（文本模式 prompt v8）、`VidAudit/audit-web-astro/src/lib/report.ts`（前端 hint 文案同步）、`VidAudit/pipeline.py`（L1 别名新增"台词领路"）、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python -m pytest VidAudit/tests/test_score_v7.py VidAudit/tests/test_scoring_context_parse.py VidAudit/tests/test_prompt_pipeline_guardrails.py -v` 为 `30 passed`；`python VidAudit/scripts/regression_check.py` 为 `4/4 PASS`
- 提交：`8747b08`

## 2026-04-05 20:26 — 清理 Gemini-3-Flash-F 模型 + 项目文件夹改名

**目的**：Gemini-3-Flash-F 端点已永久下线，全部替换为 Gemini-3-Flash；项目文件夹从中文名 `ai剧本审计` 改为 `vidaudit` 以避免 Cursor Shell 编码错误。

**修改文件**：
- `VidAudit/model-settings.json`：24 处 `Gemini-3-Flash-F` → `Gemini-3-Flash`
- `VidAudit/lib/llm_client.py`：删除 `_is_cursor2api_gemini_free()` 函数及 `get_llm_call_policy` 中的 free_gemini 分支
- `VidAudit/tests/test_prompt_pipeline_guardrails.py`：删除 `-F` 模型断言
- `VidAudit/data/prompt_fingerprints.json`：更新 base 路径
- `.claude/settings.local.json`：更新 bash 白名单路径
- `.venv/pyvenv.cfg` + `VidAudit/.venv/pyvenv.cfg`：更新 venv 创建路径记录

**验证**：
- 31/31 pytest 通过
- 回归 4/4 PASS

**commit**: 6d8eedc

## 2026-04-05 20:40 CST — 全盘审计整改：路径修正 + 文档去漂移 + 死代码清理 + 迁移脚本归档

**目的**：按全盘审计报告执行维护型整改，收口历史残留，不动主线结构。

**改动明细**：
- **文档口径修正**：
  - `RUNBOOK.md`：删除第266行旧 agent 规则描述（已有正式 `.cursor/rules/` 规则替代）
  - `RELEASE_CHECKLIST.md`：`final_score_v7` / `grade_v7` / `V7 参考评级` 改为当前统一口径 `weighted` / `grade` / 七维评分
  - `CLEANUP_AUDIT_PLAN.md`：3处旧绝对路径替换为相对路径
  - `AGENT_CHANGELOG.md`：9处旧绝对路径替换为相对路径
- **死代码清理**：确认并提交 3 个无引用前端组件的删除（`ChapterRail.astro`、`ReportCard.astro`、`DetailFloatCard.svelte`）
- **.gitignore 加固**：修正 `audit-web-astro/dist/` 和 `node_modules/` 路径匹配规则
- **迁移脚本归档**：`reinject_v7_scores.py` 移至 `scripts/migrations/`
- **已确认无需处理**：
  - `.claude/settings.local.json` 旧路径已在上轮改名时修正
  - `manifest.ts` 已有 `hasReportMarkdown` 过滤保护

**文件**：`.gitignore`、`VidAudit/docs/RUNBOOK.md`、`VidAudit/docs/RELEASE_CHECKLIST.md`、`VidAudit/docs/CLEANUP_AUDIT_PLAN.md`、`VidAudit/docs/AGENT_CHANGELOG.md`、`VidAudit/audit-web-astro/src/components/ChapterRail.astro`（删除）、`VidAudit/audit-web-astro/src/components/ReportCard.astro`（删除）、`VidAudit/audit-web-astro/src/islands/DetailFloatCard.svelte`（删除）、`VidAudit/scripts/reinject_v7_scores.py`（移至 `migrations/`）

**验证**：`pytest VidAudit/tests` 为 `81 passed`；`npm run build` 通过；无 lint 报错

**commit**：`4588505`

## 2026-04-05 21:20 CST — 代码质量整改：评分维度统一注册表 + 重复代码消除 + prompt 外迁

**目的**：按代码审计发现的5类质量问题执行整改，提升可维护性，不改业务逻辑。

**改动明细**：

1. **新建 `lib/scoring_dims.py`——评分维度统一注册表**
   - 维度 key、中文 label、别名映射、hook_window_sec 函数一次性定义
   - 替换了 `score_grading.py`、`pipeline.py`、`anchor_scores.py`、`regression_check.py` 共 5 处散落硬编码

2. **`safe_float` 统一到 `common_utils.py`**
   - 用 db.py 的 NaN-safe 版本作为标准实现
   - 删除了 `pipeline.py`、`score_grading.py`、`db.py` 各自的 `_safe_float` 定义
   - `regression_check.py` 的 `_is_number` 简化为 `safe_float(value) is not None`

3. **`anchor_scores.py` 拆分 + 魔法数字常量化**
   - 141 行巨函数 `compute_anchor_scores` 拆为 `_compute_g1`、`_compute_b1`、`_compute_r1`、`_max_cold_streak` 四个纯函数
   - 20+ 个裸数字提取为命名常量（`G1_STRONG`、`COLD_THRESHOLD`、`HIGH_VIEW_50M` 等）
   - 文本 fallback 和无数据 fallback 拆为独立函数

4. **`hook_window_sec` 去重**
   - `pipeline.py` 和 `anchor_scores.py` 各自的 if/elif/else 三段替换为 `scoring_dims.hook_window_sec()`

5. **硬编码 prompt 外迁**
   - `_default_audit_prompt()` 的 25 行硬编码 → `prompts/step-03-03-audit/common.md`
   - 亮点校准兜底 prompt 删除（`step-03-07-highlight-calibration/common.md` 已存在，无需 fallback）

**文件**：`VidAudit/lib/scoring_dims.py`（新建）、`VidAudit/lib/common_utils.py`、`VidAudit/lib/score_grading.py`、`VidAudit/lib/anchor_scores.py`、`VidAudit/lib/db.py`、`VidAudit/pipeline.py`、`VidAudit/scripts/regression_check.py`、`VidAudit/prompts/step-03-03-audit/common.md`（新建）、`VidAudit/data/prompt_fingerprints.json`

**验证**：`pytest VidAudit/tests` 为 `81 passed`；`regression_check.py` 为 `4/4 PASS`；`npm run build` 通过；`prompt_fingerprint.py --update` 已同步新增 prompt

**commit**：`46c330c`

## 2026-04-06 01:17 CST
- 目的：补齐 `/ops` 运行监控页与请求级追踪链路，让后台任务能直接看到 request 明细、日志联动和“批量重跑当前列表”入口，并把这两块补成自动化验证，避免只靠肉眼联调。
- 文件：`VidAudit/lib/llm_client.py`、`VidAudit/pipeline.py`、`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/islands/OpsMonitor.svelte`、`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/pages/ops.astro`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 -m py_compile "/Users/mac/Code/001-Web/vidaudit/VidAudit/serve_settings.py" "/Users/mac/Code/001-Web/vidaudit/VidAudit/lib/llm_client.py" "/Users/mac/Code/001-Web/vidaudit/VidAudit/pipeline.py"` 通过；`cd VidAudit/audit-web-astro && npm run build` 通过；`./.venv/bin/python -m pytest "VidAudit/tests/test_task_status_guardrails.py" -q` 为 `7 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_frontend_smoke.py" -q` 为 `2 passed`；相关文件 `ReadLints` 无报错。
- 提交：`c4854e5`

## 2026-04-06 02:10 CST
- 目的：把 `/ops` 改名为 `/monitor`，让页面路由和文案对非技术用户更直白。旧 `/ops` 保留为自动跳转，不会断掉历史链接。
- 文件：`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/pages/ops.astro`、`VidAudit/audit-web-astro/src/pages/monitor.astro`（新建）、`VidAudit/audit-web-astro/src/islands/OpsMonitor.svelte`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过（14 页含 `/monitor` 和 `/ops` 跳转页）；`./.venv/bin/python -m pytest "VidAudit/tests/test_frontend_smoke.py" -q` 为 `2 passed`；相关文件 `ReadLints` 无报错。
- 提交：`c7d1482`

## 2026-04-06 02:23 CST
- 目的：把运行监控页里残留的英文标签（running / queued / failed / completed / request / logs / prompt / response / error / usage / attempt 等）统一翻成中文人话，让整页看起来像产品而不是工程后台。
- 文件：`VidAudit/audit-web-astro/src/islands/OpsMonitor.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；`./.venv/bin/python -m pytest "VidAudit/tests/test_frontend_smoke.py" -q` 为 `2 passed`；`ReadLints` 无报错。
- 提交：`af11c8d`

## 2026-04-06 03:03 CST
- 目的：修复文本任务评分阶段被固定 1500 字最小长度误判"返回过短"的问题。文本任务信息量天然少于视频，不该共用同一个硬字数阈值；改为文本任务只靠结构校验（`_validate_scoring_output`），不再硬卡字数。
- 文件：`VidAudit/pipeline.py`、`VidAudit/tests/test_scoring_min_length_guardrails.py`（新建）、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`pytest VidAudit/tests/test_scoring_min_length_guardrails.py` 为 `1 passed`；`ReadLints` 无报错。
- 提交：`1efabd2`

## 2026-04-06 03:34 CST
- 目的：按最新口径重排管线模型配置：翻译与评分改用 `kimi-k2.5-turbo`，前提解剖 / 视觉预检 / 内容诊断改用 `qwen3.6-plus`，并把除封面外所有 `Gemini-3-Flash` 从当前配置和预设里移除，避免它继续出现在正文分析链路里。
- 文件：`VidAudit/model-settings.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3` 读取 `model-settings.json` 成功；`current` 阶段中除 `cover` 外不再出现 `Gemini-3-Flash`；`ReadLints` 无报错。
- 提交：`9d8a865`

## 2026-04-06 04:18 CST
- 目的：放宽 `_validate_scoring_output` 结构校验函数的关键词匹配，避免新模型（kimi-k2.5-turbo 等）因标题写法微差而被全部判失败。视频模式增加「问题分析」「问题归因」「交接卡」「总编」等同义词，文本模式也同步补了惯用关键词。
- 文件：`VidAudit/pipeline.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`py_compile` 通过
- 提交：`e5d75c3`

## 2026-04-06 11:50 CST
- 目的：修复监控页面布局留白过多问题——外壳容器从 page-container(1400px) 换成 monitor-shell(2200px)，所有子面板加 align-content:start / align-items:start，内容贴顶紧凑填满。
- 文件：`VidAudit/audit-web-astro/src/islands/OpsMonitor.svelte`、`VidAudit/audit-web-astro/src/pages/monitor.astro`
- 验证：npm run build 成功，build_frontend_assets 产物同步完成
- 提交：`4a4355d`

## 2026-04-06 12:50 CST
- 目的：评分环节模型改为 glm-5-TX。基于 53 次调用的 benchmark 对比（hunyuan-2.0-instruct-TX 66.7% / glm-5-TX 100% / kimi-k2.5-TX 76.9%），glm-5-TX 格式通过率最高、零失败。
- 文件：`VidAudit/model-settings.json`、`VidAudit/scripts/bench_scoring_models.py`（新增）
- 验证：58 份报告结构完整性检查 58/58 全通过；各阶段产物均非空且平均字数合理
- 提交：`b55a4d8`

## 2026-04-06 13:25 CST
- 目的：清理 5 个文本任务（从 manifest/tasks.json/SQLite 全部移除）；新增 110 个视频到 manifest（50 Minecraft + 50 Roblox + 10 MSA.official），总数从 53 → 163。
- 文件：`VidAudit/audit-web-astro/public/reports/manifest.json`、`VidAudit/docs/.sub_cache/tasks.json`、`VidAudit/data/audit.db`
- 验证：manifest 读取 163 条，分类正确（existing 53 / minecraft 50 / roblox 50 / msa 10）
- 提交：`09f3108`

## 2026-04-06 14:30 CST
- 目的：评分环节切换到 MiMo-V2-Omni。5 样本对比 benchmark 显示：MiMo 和 glm-5-TX 都 5/5 通过格式校验，但 MiMo 平均 55s 对 glm 的 206s（快 4 倍），输出 5645 字对 4149 字（多 36%），内容说理更展开。glm-5-TX 降为 fallback。
- 文件：`VidAudit/model-settings.json`（current + presets A/B 的 scoring 三处同步）、`VidAudit/scripts/bench_scoring_compare.py`（新增 bench 脚本+HTML 对比页，产物输出到 `docs/bench_compare/`，已加 .gitignore）、`.gitignore`
- 验证：bench_scoring_compare.py 5 样本 × 2 模型 = 10 调用全部通过；JSON 语法校验通过，三处 scoring 字段一致；未改 prompt，无需 regression_check
- 提交：`f0aeddd`

## 2026-04-06 17:00 CST
- 目的：管线模型大重组——按用户指定切为 MiMo/Qwen 双主链，互为 fallback，温度统一降到 0.2
  - premise / data / visual_pre / diagnosis → qwen3.6-plus（MiMo 兜底）
  - story / scoring / distill / scene_tag / highlight_cal → MiMo-V2-Omni（qwen3.6 兜底）
  - cover 保持 Gemini-3-Flash（封面 bench 已跑，等用户决策是否切换）
  - pipeline.py 全部环节 temperature 从 0.3~0.6 统一降到 0.2
  - cover_analysis.py temperature 从 0.4~0.6 统一降到 0.2
  - 新增 bench_cover_compare.py：7 样本封面 vision 对比（qwen3.6 vs MiMo），14/14 通过，MiMo 平均 33s vs qwen 161s
  - bench_all_stages.py 新增 --vids 参数，支持指定 vid 跑 bench
  - build_html 过滤无 MiMo 数据的样本，避免页面显示
- 文件：`VidAudit/model-settings.json`、`VidAudit/pipeline.py`、`VidAudit/lib/cover_analysis.py`、`VidAudit/scripts/bench_all_stages.py`、`VidAudit/scripts/bench_cover_compare.py`
- 验证：bench_cover_compare.py 14/14 通过；JSON 语法校验通过；未改 prompt，无需 regression_check
- 提交：`5bb334e`

## 2026-04-06 18:00 CST
- 目的：扩大封面对比样本到 25 个，加上 MiMo-V2-Pro 第三个模型对比
- 改动：
  - bench_cover_compare.py：
    - MODELS 改为动态列表，支持任意模型组合
    - 新增 `_find_vids` 动态取前 N 个有封面基线的样本（默认 25）
    - 新增 `_merge_existing_cover_results` 从已有 `.md` 文件和 `_cover_results.json` 合并已有结果，跳过重复调用
    - `build_html` 支持动态模型列，display_models 会把数据里出现的所有模型都保留（例如保留第一轮 qwen 的 7 个结果）
    - grid 从固定 3 列改为 auto-fit，适配多模型
    - 并发默认从 4 提升到 6
  - MODELS 最终配置：`MiMo-V2-Omni` + `MiMo-V2-Pro`（qwen 中途被用户叫停，保留已有 7 个样本的 qwen 数据做参考）
- 跑完数据：
  - MiMo-V2-Omni：28/28 通过，平均 43.6s / 2477 字
  - MiMo-V2-Pro： 25/25 通过，平均 57.0s / 2399 字
  - qwen3.6-plus： 7/7 通过，平均 161.2s / 2525 字（仅第一批）
  - Gemini-3-Flash：25 个基线
- 文件：`VidAudit/scripts/bench_cover_compare.py`、`VidAudit/docs/bench_compare/cover_compare.html`、`VidAudit/docs/bench_compare/_cover_results.json`、新增 46 个 `*__cover__*.md`
- 验证：60/60 LLM 调用通过，HTML 正常生成；未改 prompt，无需 regression_check
- 提交：`29d04e8`

## 2026-04-06 19:30 CST
- 目的：修正封面 prompt 的两条核心判定口径——情绪冲击/红线判定不能"刻舟求剑只看表情"
- 用户反馈：J75GuCvhLAE（百万村民方阵）、ALZ7CtFHNwo（空岛家庭）、AAGWvtVi-yA（巨型脚印）三个视频，三个模型都把"角色没夸张表情"判为"表情/情绪过平"红线，把"画面没正在发生的动作"判为"只有场景没有事件"红线。但实际上：
  - 整齐有气势的方阵本身就是情绪
  - 巨物压迫感、规模感+代入感都是情绪
  - 场景如果足够叙事（事件链/剧情事件点/让观众想"接下来"），就不算只有场景
  - 眼前一亮、有吸引力的画面就是好封面，不要硬找缺点扣分
- 改动 `prompts/cover/analyst_minecraft.md`（v10b）和 `prompts/cover/analyst_generic_v10.md`：
  - 「情绪冲击」维度：明确情绪来源不限于人脸表情——规模感、巨物压迫、危险氛围、代入感都算
  - 「表情/情绪过平」红线：判定标准从"有角色但情绪非常弱"改为"画面整体无法调动观众任何情绪"，明确说"整齐方阵本身就是情绪"
  - 「只有场景没有事件」红线：判定标准明确"场景如果足够叙事就不算"，整齐方阵/体型差/数量差/对比关系都暗示了事件
  - 总原则补充两条：「眼前一亮就是好封面」+「不要刻舟求剑式扣分」
- 文件：`VidAudit/prompts/cover/analyst_minecraft.md`、`VidAudit/prompts/cover/analyst_generic_v10.md`
- 验证：`regression_check.py` 4/4 PASS（指纹变化已捕获）
- 提交：`f90689e`

## 2026-04-06 19:32 CST
- 目的：把 Roblox 封面 prompt 补齐到 v10c，清掉 `red_lines.json` 里未使用的 `ui_overload_ratio` 死字段，并把 `cover_analysis.py` 里的缩略图 URL 抽成常量、给静默异常补 warning 日志，减少口径漂移和后续排查盲区。
- 文件：`VidAudit/prompts/cover/analyst_roblox.md`、`VidAudit/prompts/cover/red_lines.json`、`VidAudit/lib/cover_analysis.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python3 VidAudit/scripts/regression_check.py` 4/4 PASS；`python3 -m py_compile VidAudit/lib/cover_analysis.py` 通过；`ReadLints` 检查 `VidAudit/lib/cover_analysis.py` 无新增报错；在 `VidAudit/` 主目录内搜索 `ui_overload_ratio` 已无引用
- 提交：`c6f40ce`

## 2026-04-06 21:40 CST
- 目的：按“轻收缩版双层阅读”收缩前端默认信息层，首页、报告列表和详情页都改成先给判断入口，次要信息改为手动展开，减少首屏信息噪音。
- 文件：`VidAudit/audit-web-astro/src/pages/index.astro`、`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查相关 Astro / Svelte / TS 文件无报错；`plugin-svelte-svelte` 的 `svelte-autofixer` 检查 `ReportList.svelte`、`ReportCardSvelte.svelte`、`ReportRowSvelte.svelte` 均无问题；`cd VidAudit/audit-web-astro && npm run build` 连续两次通过；浏览器快照已确认首页与详情页默认层级收缩生效，详情页导航仅保留稳定可达的顶层区块。
- 提交：`4ba82d6`

## 2026-04-06 22:57 CST
- 目的：按用户反馈把详情页七维拆解改回表格口径，恢复理由与证据的信息密度，并把正文精读从整块折叠改回默认展开的主阅读轨，只保留补充材料折叠。
- 文件：`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/lib/report.ts`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/lib/report.ts` 无报错；`cd VidAudit/audit-web-astro && npm run build` 通过；浏览器快照确认详情页已显示七维表格，正文精读已回到默认展开主阅读轨，补充材料保留按需折叠。
- 提交：`0288b5e`

## 2026-04-07 19:02 CST
- 目的：修复生产环境通过任务队列提交 YouTube 视频时，`ingest.py` 没有读取 `VIDAUDIT_CACHE_DIR`，导致字幕和元数据写回 `docs/.sub_cache`，而主服务却从 `data/cache` 继续读，最终在 Step 00.01 误报“缺少默认语言字幕”。
- 文件：`VidAudit/ingest.py`、`VidAudit/tests/test_build_frontend_assets_paths.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`./.venv/bin/python -m pytest "VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `8 passed`；`./.venv/bin/python -m pytest "VidAudit/tests/test_script_entrypoints.py" "VidAudit/tests/test_serve_settings_paths.py" -q` 为 `5 passed`；相关文件 `ReadLints` 无报错。
- 提交：`9921cad`

## 2026-04-08 21:43 CST
- 目的：补齐报告列表卡片视图的卡片样式，让首页工作台切到卡片模式后能直接看到完整的缩略图、判断信息和关键指标，不再像半成品。
- 文件：`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 检查 `VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte` 无报错；`cd VidAudit/audit-web-astro && npm run build` 通过。
- 提交：`待提交`

## 2026-06-15 17:25 CST
- 目的：按用户要求，之后每次实际改动都生成独立 `.md` 改动文档，避免改动记录遗漏。
- 文件：`.cursor/rules/vidaudit-change-record-and-github.mdc`、`VidAudit/docs/changes/2026-06-15-1725-change-doc-rule.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 独立改动文档：`VidAudit/docs/changes/2026-06-15-1725-change-doc-rule.md`
- 验证：已创建 `VidAudit/docs/changes/` 目录；已写入独立改动文档；已更新项目持久规则。
- 提交：`待提交`

## 2026-06-15 17:34 CST
- 目的：检查并修复服务器 STT 兜底链路，解决服务器代码版本落后、媒体工具路径缺失导致的缺字幕转写不稳定问题。
- 文件：`VidAudit/ingest.py`、`VidAudit/serve_settings.py`、`VidAudit/lib/whisper_stt.py`、`VidAudit/docs/changes/2026-06-15-1734-stt-fallback-server-fix.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 独立改动文档：`VidAudit/docs/changes/2026-06-15-1734-stt-fallback-server-fix.md`
- 验证：本地与服务器 `py_compile` 均通过；服务器工具路径解析为 `/opt/homebrew/bin/yt-dlp`、`/opt/homebrew/bin/ffmpeg`、`/opt/homebrew/bin/ffprobe`；服务器 STT 实测输出 `[00:00] 你好，这是语音识别测试。`；服务健康检查返回 `HTTP 200`。
- 提交：`待提交`

## 2026-06-15 17:50 CST
- 目的：修复报告列表“最新”不按实际报告生成时间排序的问题，并精细化优化列表/卡片视觉体验。
- 文件：`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/report-list.ts`、`VidAudit/audit-web-astro/src/lib/format.ts`、`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/docs/changes/2026-06-15-1750-report-list-latest-first-ux.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 独立改动文档：`VidAudit/docs/changes/2026-06-15-1750-report-list-latest-first-ux.md`
- 验证：本地 `py_compile`、前端 lints、`npm run build` 通过；服务器 `/opt/homebrew/bin/python3 -m py_compile` 与 `/opt/homebrew/bin/npm run build` 通过；`/reports/manifest.json` 运行时 26/26 条含 `report_generated_at`；服务健康检查返回 `HTTP 200`。
- 提交：`待提交`

## 2026-06-15 18:12 CST
- 目的：修复每次更新/重新构建后，报告列表可见但刚生成报告详情页 `/r/{vid}/` 打开 404 的问题。
- 根因：运行时报告列表读取服务器真实 `REPORTS_DIR`，但 Astro 构建阶段的 `manifest.ts` 未读取服务器 `.env`，导致 `getStaticPaths()` 可能仍从默认 `public/reports` 生成静态路由，新 VID 没有对应 `index.html`。
- 文件：`VidAudit/audit-web-astro/src/lib/manifest.ts`、`VidAudit/docs/changes/2026-06-15-1812-report-detail-404-after-update.md`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 独立改动文档：`VidAudit/docs/changes/2026-06-15-1812-report-detail-404-after-update.md`
- 验证：本地 `ReadLints` 无报错，`npm run build` 通过；服务器重新构建后 `REPORTS_DIR=/Users/macminim4/srv/vidaudit/data/reports`，最新 VID `TKx67tVDckE` 的静态详情页存在，访问 `/r/TKx67tVDckE/` 返回 `HTTP 200`。
- 提交：`待提交`
