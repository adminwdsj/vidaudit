# 4100 生产模型路由恢复

## 改动时间

- 2026-08-03 18:11 CST

## 改动目的 / 背景

`192.168.5.51:4100` 的正式服务仍在使用已经下线或不稳定的模型，导致任务在长报告阶段反复重试，最终生成降级报告。真实任务 `780d27911b8444929e31383c9664576b` 已因旧模型故障收口为 `completed_degraded`，需要在新路由部署后重新跑完整管线。

本次目标是根据当天真实 API 探活和生产材料压测结果，替换失效模型，并补上长报告传输保护、失效模型快速切换和思考过程清洗。

## 修改文件

- `VidAudit/model-settings.json`：各处理阶段实际使用哪一个模型的总配置。
- `VidAudit/lib/llm_client.py`：负责调用模型、流式传输、失败重试和备用模型切换的底层连接层。
- `VidAudit/lib/translate_subtitles.py`：字幕翻译默认模型和不同模型对应的提示词目录。
- `VidAudit/lib/pipeline_guard.py`：管线读取字幕和补齐中文字幕时使用的默认模型。
- `VidAudit/lib/whisper_stt.py`：语音识别备用聊天模型列表。
- `VidAudit/tests/test_translate_short_response_guardrails.py`：模型响应清洗、长报告流式策略和失效模型快速切换测试。
- `VidAudit/audit-web-astro/public/reports/-7AhPzV6yi8.*`：恢复被历史 `HTTP 502` 降级结果覆盖的固定回归样本整套正式产物。
- `VidAudit/docs/AGENT_CHANGELOG.md`：本次总变更摘要。
- `VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`：本独立变更记录。

## 具体改动

### 1. 重新分配各阶段模型

- 字幕翻译、场景标记、视觉预检、审计和高光计算：`gpt-5.6-sol`，备用 `gpt-5.6-luna`。
- 前提、编剧、数据分析和诊断：`gpt-5.6-luna`，备用 `gpt-5.6-sol`。
- 评分：`mimo-v2.5-pro`，备用 `gpt-5.6-terra`、`gpt-5.6-luna`。
- 长报告提炼：`gpt-5.6-terra`，备用 `gpt-5.6-luna`。
- 封面：`gemini-3-flash`，备用 `gemini-3.6-flash-high`、`gpt-5.6-luna`。
- 清除运行默认值和旧兜底链中仍会绕回 `gpt-5.5`、`gpt-5.4`、`Claude-O-48` 的路径。
- 未修改冻结中的 `DEFAULT_COVER_MODE`。

### 2. 加固长文本请求

- 场景标记、编剧、评分和提炼阶段默认强制使用流式传输，避免大输入、长输出在约 60 秒处被上游断开。
- 保留各阶段独立环境变量开关，可在生产排障时单独关闭或调整流式停顿上限。
- 首次生产重跑发现编剧阶段同一份 24 KB 输入连续 4 次非流式断线或超时，因此追加 `VIDAUDIT_STORY_FORCE_STREAM` 和 `VIDAUDIT_STORY_STREAM_STALL_SEC`，具体见 `VidAudit/docs/changes/2026-08-03-1842-story-stream-transport-fix.md`。
- 编剧修复部署后的等价任务又在更靠前的场景标记阶段暴露同类问题：约 16 KB 输入连续 4 次均在约 61 秒被断开，因此追加 `VIDAUDIT_SCENE_TAG_FORCE_STREAM` 和 `VIDAUDIT_SCENE_TAG_STREAM_STALL_SEC`，具体见 `VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`。

### 3. 避免失效模型原地空耗

- 读取上游 HTTP 错误正文。
- 识别 `unknown provider`、`model not found`、`usage balance exhausted` 等不可恢复错误后，立即切换下一个备用模型，不再对同一个已下线模型重复等待和重试。

### 4. 清理模型思考过程

- 同时清理 `<think>...</think>` 和供应商返回的 `<details><summary>Thinking</summary>...</details>` 内容。
- 最终报告和前端只保留正式回答，不展示模型内部草稿。

### 5. 恢复固定回归样本

- 样本 `-7AhPzV6yi8` 曾在 2026-06-11 的模型网关故障中被覆盖成降级占位报告。
- 将主报告、阶段报告、评分摘要和耗时指标统一恢复到同一套完整 `triangle_v2` 正式结果。
- 保留现行任务归属字段，删除错误的降级标记；原始字幕不改动。

## 验证方式与结果

- 最小文字探活：拟用主模型均能返回有效结果；明确下线或余额耗尽的旧模型已剔除。
- 真实封面验证：`gemini-3-flash`、`gemini-3.6-flash-high` 均完成多模态封面分析。
- 真实大评分材料：`mimo-v2.5-pro` 非流式会断开；改为流式后用约 36 KB 真实输入完成 6191 字输出，并通过评分结构校验。
- 生产配置只校验接口：`POST /api/validate-settings` 返回 `HTTP 200`、配置有效、模型引用有效。
- 模型请求保护测试：`11 passed`。
- 固定回归：`4/4 PASS`，四个样本均为 `triangle_v2`。
- Python 语法、JSON 格式、编辑器诊断和 `git diff --check`：通过。
- 全量 Python 测试观察：`105 passed`；另有 2 个失败和 2 个浏览器启动错误，来自既有前端测试环境的 Node 模块扩展名解析、预览服务 30 秒超时和一次退出连接重置，与本次模型路由改动无关。

## 部署情况

- 待提交并推送 `github/main` 后，备份并同步到 `192.168.5.51` 的正式代码副本。
- 部署后将执行远端模型保护测试、固定回归、服务重启、HTTP 健康检查，并重新运行任务 `780d27911b8444929e31383c9664576b` 的完整管线。

## 后续注意事项

- 场景标记、编剧、评分和提炼在真实长文本任务中都已暴露或验证为长传输阶段，不要随意恢复为非流式请求。
- 如果上游再次返回“模型不存在”，应直接走备用模型，不应反复重试原模型。
- API Key 和登录密码只用于运行时鉴权，不写入本变更文档、日志摘要或回复。
- 本次主要提交：`16aa1e0`。
