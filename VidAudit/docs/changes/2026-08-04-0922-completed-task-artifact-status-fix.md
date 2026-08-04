# 已完成任务产物状态误报修复

## 改动时间

- 2026-08-04 09:22 CST

## 改动目的 / 背景

正式验收任务 `584e4e73c1dd4721ab95d37e9e31e1f7` 已完整完成，主报告、摘要、元数据、耗时文件和详情页均存在并能打开，但任务详情接口仍返回：

- `artifact_incomplete: true`
- `can_retry_pipeline: true`

这会让页面把一个已经成功收口的任务误显示成“产物不完整、可以重跑”，容易诱导重复执行。

## 根因

`artifact_summary` 是根据缓存目录中的实际文件推导出来的状态，但 `_build_task_public_fields` 优先复用了任务运行早期保存的旧摘要。任务开始时报告尚未生成，因此旧摘要全为 `false`；任务完成后虽然文件已经齐全，状态计算仍继续使用旧值。

详情接口会重新读取一份最新摘要，但只覆盖了返回体中的 `artifact_summary`，没有同步重算 `artifact_incomplete` 和 `can_retry_pipeline`，于是三个字段互相矛盾。

## 修改文件

- `VidAudit/serve_settings.py`：任务服务；完成任务的公开状态一律基于当前实际文件重新计算，并让“是否可重跑”使用同一份最新摘要。
- `VidAudit/tests/test_task_status_guardrails.py`：补充完成任务持有旧摘要时的回归测试。
- `VidAudit/docs/changes/2026-08-04-0900-scene-tag-stream-production-fix.md`：补记流式正式验收结果与该展示层问题。
- `VidAudit/docs/changes/2026-08-04-0922-completed-task-artifact-status-fix.md`：本独立变更记录。
- `VidAudit/docs/AGENT_CHANGELOG.md`：追加本次修复摘要。

## 具体改动

- 当任务状态为 `completed` 时，不再信任任务对象里缓存的旧 `artifact_summary`，而是从当前缓存目录重新读取主报告、摘要、元数据、耗时文件和阶段结果。
- `artifact_incomplete` 与 `can_retry_pipeline` 使用同一份最新摘要计算，避免公开字段互相矛盾。
- 运行中和失败任务仍保留原有缓存优先策略，避免改变现有失败重试判断范围。

## 验证方式与结果

- 生产复现：任务状态 `completed / 100%`，`report_ready / summary_ready / meta_ready / pipeline_metrics_ready` 均为 `true`，但旧接口同时返回 `artifact_incomplete: true` 与 `can_retry_pipeline: true`。
- 修复前新增测试明确失败：实际四类核心文件已存在，公开状态仍读取旧的 `false` 摘要。
- 最小修复后新增测试通过；本地与正式机的任务状态、模型保护测试合计均为 `20/20 PASS`，Python 语法检查和编辑器诊断通过。
- 本地与正式机固定回归均为 `4/4 PASS`；5 个部署文件的 SHA-256 校验值逐个一致。
- 正式服务重启后，原任务 `584e4e73c1dd4721ab95d37e9e31e1f7` 复核结果为：`completed / 100%`、`artifact_incomplete: false`、`can_retry_pipeline: false`、`can_retry_sync: false`，主报告、摘要、元数据和耗时文件均识别为就绪。
- 正式任务中心返回健康状态 `ok`，提示“当前没有运行中任务，也没有新的失败需要处理”。

## 部署情况

- 主要提交 `fe15369` 与提交号补记 `3d4b926` 已推送到 `github/main`。
- 正式机更新前已备份到 `/Users/macminim4/srv/vidaudit/backups/artifact-status-20260804-094226-before-3d4b926.tgz`。
- 代码、测试和变更记录已同步到 `192.168.5.51`，`com.vidaudit.server` 已重启；`4100` 首页返回 `HTTP 200`，错误日志无关键异常。

## 后续注意事项

- 任何从文件系统推导的公开状态都应在完成态读取当前事实，不应长期依赖运行中缓存。
- 不修改报告内容、评分口径、模型路由或冻结中的 `DEFAULT_COVER_MODE`。
- 本次主要提交：`fe15369`。
