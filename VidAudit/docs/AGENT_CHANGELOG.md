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

## 2026-03-30 13:15 CST
- 目的：收紧评分阈值并同步修正历史报告口径，解决评级通胀，同时和前端当前读取的评分字段保持一致。
- 文件：`.gitignore`、`VidAudit/lib/score_grading.py`、`VidAudit/pipeline.py`、`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/scripts/build_frontend_assets.py`、`VidAudit/scripts/regrade_existing_reports.py`、`VidAudit/scripts/score_drift_report.py`、`VidAudit/tests/test_score_v7.py`、`VidAudit/tests/test_frontend_smoke.py`、`VidAudit/data/benchmarks.json`、`VidAudit/data/prompt_fingerprints.json`、`VidAudit/data/cover_benchmarks.json`、`VidAudit/audit-web-astro/public/reports/*.report.md`、`VidAudit/audit-web-astro/public/reports/*.report_summary.json`、`VidAudit/audit-web-astro/public/reports/manifest.json`、`VidAudit/audit-web-astro/public/reports/patterns.json`、`docs/.sub_cache_v1_archive/*.report.md`、`docs/.sub_cache_v1_archive/*.report_summary.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python -m pytest VidAudit/tests` 37 项全部通过；`VIDAUDIT_CACHE_DIR=VidAudit/audit-web-astro/public/reports python VidAudit/scripts/regression_check.py` 为 `4/4 PASS`；`npm run build` 通过；`pytest VidAudit/tests/test_frontend_smoke.py` 通过；已检查前端读取 `manifest.json`、`score`、`weighted`、`final_score_v7`、`grade_v7` 的链路。
- 提交：`fe4039a`

## 2026-03-31 15:05 PST
- 目的：补齐批量重算脚本与主流程的门槛封顶口径，并把 PR 收窄到前端实际使用产物，避免历史归档噪音干扰评审。
- 文件：`VidAudit/scripts/regrade_existing_reports.py`、`VidAudit/tests/test_regrade_existing_reports.py`、`docs/.sub_cache_v1_archive/*.report.md`、`docs/.sub_cache_v1_archive/*.report_summary.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`python -m pytest VidAudit/tests/test_regrade_existing_reports.py VidAudit/tests/test_score_v7.py VidAudit/tests/test_frontend_smoke.py -q` 通过；`python VidAudit/scripts/regrade_existing_reports.py` 结果为 `DONE summaries=0 reports=0`；`python -m pytest VidAudit/tests` 41 项全部通过。
- 提交：待本次提交后补充
