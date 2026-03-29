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

## 2026-03-30 02:30 CST
- 目的：把 VidAudit 前端从“只看报告的原型”升级为“任务与报告混合工作台”，补齐固定分类筛选、任务持久化、柔和暗色主题、详情目录增强，以及删除/回收站/批量重跑治理能力。
- 文件：`VidAudit/audit-web-astro/src/pages/index.astro`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/components/Nav.astro`、`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/islands/TaskFeedCard.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/lib/manifest.ts`、`VidAudit/audit-web-astro/src/lib/report-list.ts`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/feed-state.svelte.ts`、`VidAudit/audit-web-astro/src/lib/task-feed.svelte.ts`、`VidAudit/audit-web-astro/src/lib/taxonomy.ts`、`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/lib/content_taxonomy.py`、`VidAudit/lib/report_storage.py`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/serve_settings.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/tests/test_content_taxonomy.py`、`VidAudit/tests/test_report_storage.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`npm run build` 通过；`python3 scripts/build_frontend_assets.py` 成功生成 8 条 manifest；`".venv/bin/python" -m pytest "tests/test_frontend_smoke.py" -q -s` 通过；`".venv/bin/python" -m pytest "tests/test_content_taxonomy.py" "tests/test_report_storage.py" -q` 通过。
- 提交：`75d5584c6b422f835d0ceb68d9758a6f4be34ab8`
