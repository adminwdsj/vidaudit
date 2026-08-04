# 场景标记长文本流式传输生产修复

## 改动时间

- 2026-08-04 09:00 CST

## 改动目的 / 背景

编剧流式补丁部署到 `192.168.5.51:4100` 后，使用原任务文本创建等价正式任务 `fe530bedbcfd41b3b8f8bf90a1b019ef`。任务尚未到编剧阶段，就在更靠前的场景标记阶段 `step_00_05_scene_tag` 暴露了相同的传输问题。

请求记录显示每次输入约为 16 KB，并且明确使用 `stream: false`。连续 4 次请求分别在约 61 秒后被上游主动断开，错误均为 `Remote end closed connection without response`。这说明失败原因不是模型名称失效，而是长文本请求继续使用非流式传输，撞上了上游约 60 秒的连接边界。

为避免继续空耗重试，已取消该任务并保留完整请求记录，然后按同一根因修复场景标记阶段。

## 修改文件

- `VidAudit/lib/llm_client.py`：模型连接层，把场景标记纳入默认流式传输，并提供独立停顿上限。
- `VidAudit/tests/test_translate_short_response_guardrails.py`：补充场景标记默认流式的自动测试。
- `VidAudit/model-settings.json`：把稳定预设说明更新为四个长文本阶段强制流式。
- `VidAudit/docs/changes/2026-08-03-1811-production-model-routing-recovery.md`：更新主模型恢复文档的长文本口径。
- `VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`：本独立变更记录。
- `VidAudit/docs/AGENT_CHANGELOG.md`：追加本次生产补丁摘要。

## 具体改动

- `step_00_05_scene_tag` 默认强制流式传输。
- 新增 `VIDAUDIT_SCENE_TAG_FORCE_STREAM`，允许排障时单独关闭场景标记流式策略。
- 新增 `VIDAUDIT_SCENE_TAG_STREAM_STALL_SEC`，场景标记流式停顿上限默认 240 秒。
- 编剧、评分和提炼原有的独立流式策略保持不变。
- 数据分析等没有出现同类证据的阶段继续沿用原传输方式，不扩大改动范围。

## 验证方式与结果

- 生产复现：同一 `step_00_05_scene_tag` 请求连续 4 次非流式失败，输入约 16 KB，每次均在约 61 秒断开。
- 修复前：新增断言明确失败，证明场景标记尚未启用流式。
- 最小修复后：新增断言通过，编辑器诊断无新增错误。
- 本地与正式机模型保护测试均为 `11/11 PASS`，固定回归均为 `4/4 PASS`；6 个部署文件的 SHA-256 校验值逐个一致。
- 同文本正式验收任务 `584e4e73c1dd4721ab95d37e9e31e1f7` 完整完成，状态 `completed`、进度 `100%`、前端资源同步成功。
- 场景标记：`gpt-5.6-sol`，`stream: true`，第一次调用 132.933 秒完成；成功越过原先约 61 秒的固定断线点。
- 编剧：`gpt-5.6-luna`，`stream: true`，第一次调用 67.035 秒完成。
- 评分：`mimo-v2.5-pro`，两次请求均为流式；第一次 195.479 秒传输成功但缺标题优化板块，第二次 139.956 秒通过结构检查。
- 提炼：`gpt-5.6-terra`，`stream: true`，第一次调用 74.882 秒完成。
- 正式报告 `txt_7818b3535c7f_090757` 的主报告、摘要、元数据、耗时文件和详情页均返回 `HTTP 200`，结构为 `triangle_v2`，评分 `B / 7.08`，没有降级标记。

## 部署情况

- 主要提交 `367b75d` 与提交号补记 `8008ce7` 已推送到 `github/main`。
- 正式机更新前已备份到 `/Users/macminim4/srv/vidaudit/backups/scene-tag-stream-20260804-090527-before-8008ce7.tgz`。
- 代码与配置已同步到 `192.168.5.51`，`com.vidaudit.server` 已重启并由新进程运行，`4100` 首页返回 `HTTP 200`，错误日志无关键异常。
- 真实任务完成后发现任务详情仍沿用运行早期缓存的产物状态，导致完整任务误显示“产物不完整、可重跑”；该展示层问题另见 `VidAudit/docs/changes/2026-08-04-0922-completed-task-artifact-status-fix.md`。

## 后续注意事项

- 不要把场景标记恢复成非流式，除非使用同等级真实长输入证明上游传输已稳定。
- 如果流式请求返回明确的模型不存在，应直接切备用模型；偶发网络瞬断只保留有限重试。
- 不记录 API Key 或登录密码。
- 本次主要提交：`367b75d`。
