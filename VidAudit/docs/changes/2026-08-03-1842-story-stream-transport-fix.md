# 编剧长报告流式传输修复

## 改动时间

- 2026-08-03 18:42 CST

## 改动目的 / 背景

新模型路由首次部署到 `192.168.5.51:4100` 后，重新运行任务 `780d27911b8444929e31383c9664576b`。旧的 `gpt-5.5` 下线错误已经消失，但编剧阶段 `step_01_01_story` 对同一份约 24 KB 真实输入仍使用非流式传输，连续出现：

- 第 1 次：约 61 秒后远端主动断开。
- 第 2 次：约 45 秒后 `HTTP 408`。
- 第 3 次：SSL `UNEXPECTED_EOF`。
- 第 4 次：约 61 秒后再次远端主动断开。
- 第 5 次开始后，人工取消任务，避免继续空耗到第 8 次重试。

这说明模型名称已经可用，但编剧长报告与评分、提炼一样，存在长响应传输超时问题，不能继续依赖非流式重试碰运气。

## 修改文件

- `VidAudit/lib/llm_client.py`：模型连接层，将编剧阶段纳入默认流式传输。
- `VidAudit/tests/test_translate_short_response_guardrails.py`：补充编剧阶段默认流式的回归断言。
- `VidAudit/model-settings.json`：把配置说明更新为编剧、评分、提炼三类长报告均强制流式。
- `VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`：更新主变更文档的最终长报告口径。
- `VidAudit/docs/AGENT_CHANGELOG.md`：追加本次生产实跑补丁摘要。
- `VidAudit/docs/changes/2026-08-03-1842-story-stream-transport-fix.md`：本独立变更记录。

## 具体改动

- `step_01_01_story` 默认强制流式传输。
- 新增 `VIDAUDIT_STORY_FORCE_STREAM`，允许排障时单独关闭编剧流式策略。
- 新增 `VIDAUDIT_STORY_STREAM_STALL_SEC`，编剧流式停顿上限默认 240 秒。
- 评分继续使用 `VIDAUDIT_SCORING_FORCE_STREAM` / `VIDAUDIT_SCORING_STREAM_STALL_SEC`。
- 提炼继续使用 `VIDAUDIT_DISTILL_FORCE_STREAM` / `VIDAUDIT_DISTILL_STREAM_STALL_SEC`。
- 数据分析等短阶段不强制流式，避免扩大改动范围。

## 验证方式与结果

- 修复前：`test_long_report_stages_force_streaming_by_default` 明确失败，证明编剧阶段尚未启用流式。
- 修复后：`VidAudit/tests/test_translate_short_response_guardrails.py` 为 `11 passed`。
- 固定回归：`4/4 PASS`，四个样本均为 `triangle_v2`。
- `python -m py_compile`、编辑器诊断、`git diff --check`：通过。
- 生产真实任务：待部署后重新运行并持续监控，必须确认编剧请求记录为 `stream: true`，且任务越过原卡点。

## 部署情况

- 待提交并推送 `github/main` 后，备份并定向同步到 `192.168.5.51`。
- 远端测试通过后重启 `com.vidaudit.server`，再重跑原任务。

## 后续注意事项

- 如果流式请求也出现明确的模型不存在，应直接切备用模型；如果只是偶发网络瞬断，保留有限重试。
- 不要把编剧阶段恢复成非流式，除非用同等级真实长输入证明上游传输已稳定。
- 不记录 API Key 或登录密码。
- 本次主要提交：`824fd85`。
