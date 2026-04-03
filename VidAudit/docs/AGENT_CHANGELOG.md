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
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest VidAudit/tests/test_prompt_pipeline_guardrails.py -q` 为 `6 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" VidAudit/scripts/regression_check.py` 为 `4/4 PASS`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" VidAudit/scripts/prompt_fingerprint.py --update && ".../.venv/bin/python" VidAudit/scripts/prompt_fingerprint.py` 通过；`cd VidAudit/audit-web-astro && npm run build` 通过；相关文件 `ReadLints` 无报错。
- 提交：`f561064`

## 2026-04-01 07:44 PST
- 目的：修复文本模式仍沿用旧六维评分导致 `L1` 不落盘的问题，并把 5 份历史缺 `L1` 报告重新跑通回填到前端报告目录，避免线上继续看到缺项旧产物。
- 文件：`VidAudit/pipeline.py`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/prompts/step-03-01-distill/distiller.md`、`VidAudit/scripts/regression_check.py`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/deploy/deploy.sh`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/public/reports/` 下 `2C6omXxIcyE`、`KQNhcBShnFA`、`txt_5b0026a1525f_192504`、`txt_790cb1269b38_194422`、`txt_7f929c873d58_190808`、`txt_9fe011950538_013112` 相关产物与 `manifest.json` / `patterns.json`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_prompt_pipeline_guardrails.py" "VidAudit/tests/test_deploy_script.py" "VidAudit/tests/test_score_v7.py" "VidAudit/tests/test_scoring_context_parse.py" -q` 为 `30 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" "VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；`cd "VidAudit/audit-web-astro" && npm run build` 通过；批量补跑 `2C6omXxIcyE`、`KQNhcBShnFA`、`txt_7f929c873d58_190808`、`txt_5b0026a1525f_192504`、`txt_9fe011950538_013112` 为 `成功 5 / 失败 0`，源报告已补齐 `scores.L1 / final_score_v7 / grade_v7`，并已按当前主线口径同步前端报告产物。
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
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `13 passed`；`ReadLints` 对 `VidAudit/pipeline.py` 与 `VidAudit/tests/test_prompt_pipeline_guardrails.py` 无报错；当前 bench50 运行命令已确认是显式 `-j 2`，本轮因已进入最后 1 个视频未做中途打断，后续新批跑将默认按 5 并发。
- 提交：`77544a2`

## 2026-04-02 02:15 PST
- 目的：修复视频封面分析失败会被静默吞成空串、导致报告看似成功但缺封面评分的问题，同时统一 `v10_5` 封面指标读取口径，避免 `cover_model / pipeline_used_models.cover` 继续读错 key；并补跑 `Pe9O9dJ0deM` 验证修复生效。
- 文件：`VidAudit/lib/cover_analysis.py`、`VidAudit/pipeline.py`、`VidAudit/tests/test_cover_failure_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "VidAudit/tests/test_cover_failure_guardrails.py" "VidAudit/tests/test_cover_prompt_modes.py" "VidAudit/tests/test_cover_benchmark_store.py" "VidAudit/tests/test_build_frontend_assets_paths.py" "VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `34 passed`；`ReadLints` 对 `VidAudit/lib/cover_analysis.py`、`VidAudit/pipeline.py`、`VidAudit/tests/test_cover_failure_guardrails.py` 无报错；重新补跑 `Pe9O9dJ0deM` 后，本地生成的 `step-01-03-cover.md`、`report_summary.json` 与前端同步产物里 `cover_grade` 均恢复为 `S`；当前 `cover_grade` 为空的仅剩 4 个 `txt_*` 文本样本，属于正常无封面场景。
- 提交：`dbef000`

## 2026-04-02 03:15 PST
- 目的：收紧任务完成判定，避免“正文有了但摘要/元数据/封面阶段结果没齐”时前台仍显示成功；同时保留失败阶段并把中文超时报错识别为可重试，减少 bench 类瞬时失败被误判成不可重试的情况。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/pipeline.py`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/lib/task-guidance.ts`、`VidAudit/tests/test_task_status_guardrails.py`、`VidAudit/tests/test_task_guidance_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "tests/test_task_status_guardrails.py" "tests/test_task_guidance_entrypoints.py" "tests/test_cover_failure_guardrails.py" "tests/test_cover_prompt_modes.py" "tests/test_cover_benchmark_store.py" "tests/test_build_frontend_assets_paths.py" "tests/test_prompt_pipeline_guardrails.py" "tests/test_serve_settings_paths.py" -q` 为 `40 passed`；`ReadLints` 对本次相关 Python / TS / Svelte 文件无报错；`cd "VidAudit/audit-web-astro" && npm run build` 通过；`TaskDrawer.svelte` 已做 Svelte 专项校验，未发现新增明显问题。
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

## 2026-04-02 17:02 PST
- 目的：落地学习副链一期最小骨架：把任务系统补成 `task + attempt + stage_run + artifact_ref + active_version` 控制面，给报告与产物挂上 attempt 血缘；同时新增学习服务骨架，支持抽取 active attempt 特征、导入市场信号、运行影子学习周期与第一版治理门禁；顺手修复 worktree 场景下 `prompt_fingerprint.py` 无法回退读取主仓基线的问题。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/pipeline.py`、`VidAudit/lib/db.py`、`VidAudit/scripts/prompt_fingerprint.py`、`VidAudit/scripts/extract_learning_features.py`、`VidAudit/scripts/import_market_signals.py`、`VidAudit/scripts/run_learning_governance.py`、`VidAudit/scripts/run_learning_shadow_cycle.py`、`VidAudit/services/learning/__init__.py`、`VidAudit/services/learning/feature_extractor.py`、`VidAudit/services/learning/market_signals.py`、`VidAudit/services/learning/governance.py`、`VidAudit/services/learning/service.py`、`VidAudit/audit-web-astro/src/lib/report-types.ts`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/tests/test_db_control_plane.py`、`VidAudit/tests/test_learning_feature_extractor.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_task_status_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_serve_settings_paths.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `34 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`ReadLints` 对本次新增/改动的 Python、TS、Svelte 文件无报错。
- 提交：`3186b21`

## 2026-04-02 17:16 PST
- 目的：把学习副链真正接到服务壳上：新增市场信号导入/查询、active attempt 查询、特征快照查询、proposal 查询，以及影子学习周期与治理门禁的 HTTP 入口；同时补充端到端 API 集成测试，确保这套学习侧接口能在独立服务层跑通，不影响主链回归与前端构建。
- 文件：`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_task_status_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_serve_settings_paths.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `35 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`ReadLints` 对本次新增/改动的 Python、TS 文件无报错。
- 提交：`79d179c`

## 2026-04-02 17:31 PST
- 目的：把市场信号接入从“能写入”收紧成可长期使用的标准契约：统一 `source/window` 归一化、百分比与比例值换算、错误收集与导入统计，并让影子学习周期显式按市场窗口消费；同时把这套规则同步到 HTTP API、前端 SDK 和测试，确保以后接真实业务数据时不再靠隐式约定。
- 文件：`VidAudit/lib/db.py`、`VidAudit/services/learning/market_signals.py`、`VidAudit/services/learning/feature_extractor.py`、`VidAudit/services/learning/service.py`、`VidAudit/serve_settings.py`、`VidAudit/scripts/import_market_signals.py`、`VidAudit/scripts/run_learning_shadow_cycle.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/tests/test_market_signal_contract.py`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/tests/test_learning_feature_extractor.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_market_signal_contract.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_task_status_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_serve_settings_paths.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `37 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`ReadLints` 对本次新增/改动的 Python、TS 文件无报错。
- 提交：`cb38e16`

## 2026-04-02 18:14 PST
- 目的：把前端主要界面的圆角统一改成直角，先用全局 radius token 清零，再扫掉报告列表、详情页、浮层卡片、对比面板、章节导航、热力条等还残留的硬编码圆角，让整体视觉语言统一成更硬朗的直角体系。
- 文件：`VidAudit/audit-web-astro/src/styles/global.css`、`VidAudit/audit-web-astro/src/pages/index.astro`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`、`VidAudit/audit-web-astro/src/islands/SettingsPanel.svelte`、`VidAudit/audit-web-astro/src/islands/StageResults.svelte`、`VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`、`VidAudit/audit-web-astro/src/islands/ThemeToggle.svelte`、`VidAudit/audit-web-astro/src/islands/VideoPlayer.svelte`、`VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/ReportList.svelte`、`VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`、`VidAudit/audit-web-astro/src/islands/HeatmapBar.svelte`、`VidAudit/audit-web-astro/src/islands/DetailFloatCard.svelte`、`VidAudit/audit-web-astro/src/islands/ComparePanel.svelte`、`VidAudit/audit-web-astro/src/islands/ChapterNav.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次涉及的 CSS / Astro / Svelte 文件无报错；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过。
- 提交：`2bdd44c`

## 2026-04-02 18:52 PST
- 目的：把历史“按关键词扫 YouTube 视频”的能力按新架构接回主仓：新增官方 YouTube Data API v3 的 discovery collector、关键词发现脚本、discovery 运行/候选索引表，以及 discovery HTTP/API 入口；同时让发现出来的样本能按 `task_kind=learning` 低优先级入学习队列，闲时自动分析学习，而不污染业务任务优先级。
- 文件：`VidAudit/lib/db.py`、`VidAudit/lib/youtube_data_api.py`、`VidAudit/services/discovery/__init__.py`、`VidAudit/services/discovery/service.py`、`VidAudit/serve_settings.py`、`VidAudit/scripts/run_keyword_discovery.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/tests/test_discovery_service.py`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_discovery_service.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_market_signal_contract.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_task_status_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_serve_settings_paths.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `39 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`ReadLints` 对本次新增/改动的 Python、TS 文件无报错。
- 提交：`a9cacde`

## 2026-04-02 19:07 PST
- 目的：把 discovery 从“手动触发”再推进到“自动巡航”：新增关键词池配置文件、discovery 状态文件、闲时自动巡航线程、手动 run-once 入口与配置 API，让系统在没有业务任务压力时能自己扫关键词、挑样本、低优先级送进 learning 队列持续学习。
- 文件：`VidAudit/config/discovery_keywords.json`、`VidAudit/serve_settings.py`、`VidAudit/scripts/run_auto_discovery_once.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/tests/test_auto_discovery_watchdog.py`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_auto_discovery_watchdog.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_discovery_service.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_market_signal_contract.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_task_status_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_serve_settings_paths.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_build_frontend_assets_paths.py" -q` 为 `41 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`ReadLints` 对本次新增/改动的 Python、TS 文件无报错。
- 提交：`52440d7`

## 2026-04-02 20:07 PST
- 目的：给 discovery 补一个真正可用的管理页，直接挂到系统设置里：可查看当前自动巡航配置与状态、编辑关键词池和节奏参数、手动触发 run once，并查看最近 discovery run 与候选样本，方便后续把这套学习巡航真正运营起来。
- 文件：`VidAudit/audit-web-astro/src/pages/settings.astro`、`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对 `DiscoverySettingsPanel.svelte`、`settings.astro`、`api.ts` 无报错；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`DiscoverySettingsPanel.svelte` 已通过 Svelte 专项校验。
- 提交：`46fa29b`

## 2026-04-03 00:31 PST
- 目的：把最近的 learning 任务链也挂进 discovery 管理页里，让你在同一个页面里直接看到 discovery 候选之后哪些任务已经排队、运行、完成或失败，形成“发现 → 入队 → 分析”的可观察闭环。
- 文件：`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对 `DiscoverySettingsPanel.svelte`、`settings.astro`、`api.ts` 无报错；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`DiscoverySettingsPanel.svelte` 已通过 Svelte 专项校验。
- 提交：`39b5d14`

## 2026-04-03 00:57 PST
- 目的：修正故事线×观众体验里“观众：—”经常空着的问题：一方面在 distiller prompt 里强制普通段补全观众状态，另一方面在前端 markdown 解析里给旧报告加保守兜底，不让阅读时大量出现空白；同时把“台词引导力”文案进一步收口到你的口径——强调观众不看画面、只听台词也能知道画面正在发生什么，但又不能啰嗦解释。
- 文件：`VidAudit/audit-web-astro/src/lib/markdown.ts`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/prompts/step-03-01-distill/distiller.md`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次相关前端与 prompt 文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_score_v7.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_scoring_context_parse.py" -q` 为 `28 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过。
- 提交：`667c9e0`

## 2026-04-03 01:05 PST
- 目的：继续把 L1 做得更像“判例库”而不是抽象定义：给视频和文本评分 prompt 都补上高分/中档/低分例子，让模型更容易理解“闭眼听也能跟上画面、但又不能啰嗦”的具体边界，减少后续再把施工讲解误判成高引导力。
- 文件：`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次 prompt 与测试文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `14 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`。
- 提交：`6126959`

## 2026-04-03 01:29 PST
- 目的：给 L1 补一个真正可沉淀到学习副链里的小型金标样本入口：新增 `l1_gold_samples.json` 配置、同步脚本、学习服务读取与同步逻辑，以及 API/SDK 查询入口，让后面做人工标注、对比评测和影子学习时，不用再靠 prompt 里的例子硬扛。
- 文件：`VidAudit/config/l1_gold_samples.json`、`VidAudit/services/learning/l1_gold.py`、`VidAudit/scripts/sync_l1_gold_samples.py`、`VidAudit/lib/db.py`、`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/tests/test_l1_gold_samples.py`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/tests/test_script_entrypoints.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次新增/改动的 Python、TS 文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_gold_samples.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_script_entrypoints.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_market_signal_contract.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_db_control_plane.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `29 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过。
- 提交：`0a53471`

## 2026-04-03 01:51 PST
- 目的：把 L1 金标样本也挂到 discovery/learning 管理页里，让这套 L1 小型金标入口从“后台可用”升级成“前台可管”：现在能在同一页查看样本列表，并手动点按钮同步到学习索引层，后续加样本和校准会顺手很多。
- 文件：`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对 `DiscoverySettingsPanel.svelte` 与 `api.ts` 无报错；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`DiscoverySettingsPanel.svelte` 已通过 Svelte 专项校验。
- 提交：`3857c9f`

## 2026-04-03 02:08 PST
- 目的：让 learning sidecar 开始真正利用 L1 金标样本：在特征抽取里补上台词引导信号快照，并在影子学习里新增 `l1_gold_mismatch` 专项提案，用来专门发现“L1 打高了但像施工讲解”或“L1 打低了但其实有强引导”的样本，作为后续 L1 校准入口。
- 文件：`VidAudit/services/learning/feature_extractor.py`、`VidAudit/services/learning/service.py`、`VidAudit/tests/test_learning_feature_extractor.py`、`VidAudit/tests/test_l1_shadow_learning.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次新增/改动的 Python 文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_shadow_learning.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_feature_extractor.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_gold_samples.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `18 passed`。
- 提交：`bfbe0bd`

## 2026-04-03 03:04 PST
- 目的：把 L1 专项提案也挂到管理页里，并补一个手动触发 learning shadow cycle 的入口，这样你在同一个 discovery/learning 管理台里就能直接看到 `l1_gold_mismatch` 提案、对应摘要和参考金标样本，不用再去后台查库。
- 文件：`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对 `DiscoverySettingsPanel.svelte` 与 `api.ts` 无报错；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`DiscoverySettingsPanel.svelte` 已通过 Svelte 专项校验。
- 提交：`928bbc6`

## 2026-04-03 03:24 PST
- 目的：给 L1 专项提案补最小人工复核闭环：支持在管理页里直接对 `l1_gold_mismatch` 提案做“同意 / 驳回 / 备注”，并把复核状态写回 learning proposal 本身，方便后续继续把人工判断沉淀回学习副链。
- 文件：`VidAudit/lib/db.py`、`VidAudit/serve_settings.py`、`VidAudit/audit-web-astro/src/lib/api.ts`、`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/tests/test_learning_proposal_review.py`、`VidAudit/tests/test_learning_api_integration.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次新增/改动的 Python、TS、Svelte 文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_proposal_review.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_shadow_learning.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_gold_samples.py" -q` 为 `4 passed`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过；`DiscoverySettingsPanel.svelte` 已通过 Svelte 专项校验。
- 提交：`9d25241`

## 2026-04-03 03:39 PST
- 目的：把 L1 提案的人工复核结果真正反哺回学习链路：现在 proposal review 会额外沉淀为 `proposal_review` 学习信号，后续 L1 专项影子学习会读取这些历史 accepted/rejected 结果，自动调整同类 proposal 的置信度和说明，减少误报时继续高置信度重复输出。
- 文件：`VidAudit/lib/db.py`、`VidAudit/services/learning/service.py`、`VidAudit/tests/test_learning_proposal_review.py`、`VidAudit/tests/test_l1_shadow_learning.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次新增/改动的 Python 文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_proposal_review.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_shadow_learning.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_l1_gold_samples.py" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_learning_api_integration.py" -q` 为 `4 passed`。
- 提交：`0594c12`

## 2026-04-04 03:15 CST
- 目的：继续收口 L1 台词引导力口径，把“推动剧情”改成“像说明书一样提示前后信息、降低理解门槛”，同时把这套口径接到 discovery 管理页：L1 提案现在会显示历史同意/驳回与失配方向，并兼容后端返回 `payload_json` 字符串，避免前端看不到反馈回流数据。
- 文件：`VidAudit/prompts/step-01-06-scoring/common.md`、`VidAudit/prompts/step-01-06-scoring/common_text.md`、`VidAudit/audit-web-astro/src/pages/r/[vid].astro`、`VidAudit/audit-web-astro/src/islands/DiscoverySettingsPanel.svelte`、`VidAudit/tests/test_prompt_pipeline_guardrails.py`、`VidAudit/docs/AGENT_CHANGELOG.md`
- 验证：`ReadLints` 对本次改动文件无报错；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/tests/test_prompt_pipeline_guardrails.py" -q` 为 `14 passed`；`"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/scripts/regression_check.py"` 为 `4/4 PASS`；`cd "/Users/mac/.config/superpowers/worktrees/ai剧本审计/learning-sidecar-architecture/VidAudit/audit-web-astro" && npm run build` 通过。
- 提交：`ddeee77`
