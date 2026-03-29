# 仓库清理审计与执行计划

## 目标

在不破坏 `VidAudit/` 主线运行的前提下，分阶段清理缓存、重复配置、无引用脚本和历史归档噪音，并把“可直接删 / 需迁移后删 / 当前应保留”三类边界写清楚，避免后续误删。

## 当前执行结果（已完成）

### 第一阶段：低风险收口

已完成：
- 删除根目录 `...` 空文件
- 删除根目录 `.pytest_cache/`
- 删除 `VidAudit/.pytest_cache/`
- 将根目录 `pytest.ini` 迁移到 `VidAudit/pytest.ini`
- 从仓库根目录重新跑 `python3 -m pytest VidAudit/tests`，结果 `37 passed`

### 第二阶段：低风险脚本清理

已完成删除：
- `VidAudit/scripts/build_meta_manifest.py`
- `VidAudit/scripts/build_report_manifest.py`

删除后验证：
- `python3 -m pytest VidAudit/tests` 通过
- `python3 VidAudit/scripts/regression_check.py` 通过

### 第三阶段：translate prompt 去依赖化

已完成：
- 将 `translate` prompt 迁回 `VidAudit/prompts/translate/`
- `VidAudit/lib/translate_subtitles.py` 已改为读取新主线路径
- `VidAudit/scripts/build_prompt_manifest.py` 已改为读取新主线路径

验证结果：
- `python3 VidAudit/scripts/build_prompt_manifest.py` 可正常生成 `model-manifest.json`
- 当前 `model-manifest.json` 仅表达 `translate/` 目录下的可用模板，不再假装表达整条 V2 链路的“全模型支持表”
- `python3 -m pytest VidAudit/tests` 通过
- `python3 VidAudit/scripts/regression_check.py` 通过

### 第四阶段：主线命名收口与低风险垃圾清理

已完成：
- `pipeline.py` 对外落盘字段统一为 `audit_* / highlight_cal_* / distill_*` 新口径
- 前端读取层改为“新字段优先 + 旧字段兼容回退”，避免历史报告立刻失效
- `run_pipeline()` 返回字段统一为 `distill_scoring_mode / distill_compare_paths`
- `pipeline.py` 内部旧命名继续收口：`_normalize_step3_report` 改为 `_normalize_distill_report`，`step3_ops_mode` 改为 `distill_scoring_mode`
- `pipeline.py` 中残留的无用局部壳子已删除（如未使用的中间变量、重复 `_resolve_models()` 调用）
- `serve_settings.py` 中只读不写、实际永远为假的 `_pipeline_running` 状态残片已删除，并将对应 API 文案改为真实口径

本轮明确保留：
- 前端类型与读取层仍保留 `step3_* / grade_fix_* / highlight_calibration_*` 的兼容字段，仅用于读取历史产物
- `audit-web-astro/public/reports/` 下旧静态报告不手改；后续如需同步，一律通过重新生成产物完成
- `serve_settings.py` / `pipeline.py` / `llm_client.py` 的结构性重构继续延后，不在维护态主动拆主梁

验证结果：
- `"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest VidAudit/tests --tb=no -q` → `37 passed`
- `python3 VidAudit/scripts/prompt_fingerprint.py` → `OK prompt 指纹未变化（13 files）`
- `python3 VidAudit/scripts/regression_check.py` → `4/4 PASS`
- `npm run build`（`VidAudit/audit-web-astro/`）通过
- `"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -c "import pipeline, serve_settings"` 通过

## 当前边界判断

补充口径：封面分析不是可有可无的旁支，而是当前主线的重要组成部分；因此凡是承载封面 prompt、规则、回测与重跑能力的资产，都按受保护项处理。

### 一、主线必留

这些目录/文件属于当前主线运行边界，不应清理：

- `VidAudit/pipeline.py`
- `VidAudit/serve_settings.py`
- `VidAudit/ingest.py`
- `VidAudit/lib/`
- `VidAudit/model-settings.json`
- `VidAudit/prompts/step-xx-xx-*/`
- `VidAudit/prompts/translate/`
- `VidAudit/prompts/cover/`（封面专项核心目录；既服务当前主线封面链路，也作为未来独立封面分析板块的基础资产，禁止按历史遗留误删）
- `VidAudit/audit-web-astro/`
- `VidAudit/scripts/build_frontend_assets.py`
- `VidAudit/scripts/build_patterns_db.py`
- `VidAudit/scripts/regression_check.py`
- `VidAudit/scripts/prompt_fingerprint.py`
- `VidAudit/scripts/heatmap_calibrate.py`
- `VidAudit/scripts/score_drift_report.py`
- `VidAudit/docs/.sub_cache/`（当前主线缓存与阶段产物）
- `VidAudit/audit-web-astro/public/reports/`（当前前端消费的报告副本）

### 二、当前已不再需要，可删除

已删除：
- `...`
- `.pytest_cache/`
- `VidAudit/.pytest_cache/`
- `VidAudit/scripts/build_meta_manifest.py`
- `VidAudit/scripts/build_report_manifest.py`
- 根目录 `pytest.ini`

### 三、可保留但不属于主线自动链路的手动工具

这些脚本当前不属于主线自动运行入口，但仍有人工评测/实验价值，暂不建议删除：

- `VidAudit/scripts/cover_ab_backtest.py`（封面能力演进的核心实验基建，永久保留）
- `VidAudit/scripts/rerun_cover_coder.py`（封面能力演进的核心实验基建，永久保留）
- `VidAudit/scripts/build_prompt_manifest.py`

### 四、历史归档 / 知识库（当前不建议直接动）

这些项目如果删除，不会直接影响主线运行，但会改变历史资料保留策略，因此先保持不动：

- `docs/training-archive-2026-03.tar.gz`
- `docs/.sub_cache_v1_archive/`
- `docs/v1-archive/`
- `archived-legacy/`

## 第四阶段建议：大体积历史资料处理原则

### 1. `docs/training-archive-2026-03.tar.gz`

判断：
- 这是当前仓库里非常大的历史训练归档文件
- 删除它可以降低当前分支内容噪音
- 但不能减少 Git 历史体积

建议：
- 如果团队确认不再需要在主仓库里保留这个压缩包，可执行 `git rm`
- 如果只是想保留参考，但不放在主仓库里，可先移出仓库再提交删除

### 2. `docs/.sub_cache_v1_archive/` 与 `docs/v1-archive/`

判断：
- 都是 V1 历史报告和历史文档资料
- 不影响当前主线运行
- 但仍有知识库参考价值

建议：
- 当前先保留
- 如果后续决定做“仓库瘦身版本”，可打包导出后再从仓库中移除

### 3. `archived-legacy/`

判断：
- 当前文档口径仍然明确它是“只读参考”
- 不是垃圾目录，而是有意保留的旧实现区

建议：
- 不作为本轮清理对象
- 如果未来要删，应先统一修改 `README`、`MAINLINE_STATUS`、`NEXT_PHASE_PLAN` 等文档口径，再做删除

## 推荐的后续顺序

```mermaid
flowchart TD
start[当前状态] --> holdArchives[保留历史归档区]
holdArchives --> continueMainline[保持主线可运行]
continueMainline --> optionalShrink[后续再决策大体积瘦身]
optionalShrink --> historyDecision[单独评估是否清理 archivedLegacy 与 trainingArchive]
```

## 当前结论

到当前为止，这轮清理已经完成了可确认的低风险与中低风险收口，主线仍然稳定：

- 主线新产物已切到 `audit / highlight_cal / distill` 这套命名口径
- 历史报告仍可通过前端兼容层继续读取
- `"/Users/mac/Code/001-Web/ai剧本审计/VidAudit/.venv/bin/python" -m pytest VidAudit/tests --tb=no -q` 通过
- `python3 VidAudit/scripts/prompt_fingerprint.py` 通过
- `python3 VidAudit/scripts/regression_check.py` 通过
- `npm run build`（`VidAudit/audit-web-astro/`）通过

后续如要继续清理，重点已经不是“删垃圾”，而是三座大屎山的触发式重构边界管理：
- `serve_settings.py`：暂不拆路由/框架迁移
- `pipeline.py`：暂不拆阶段编排器
- `llm_client.py`：暂不统一重试架构
