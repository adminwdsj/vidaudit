# VidAudit RELEASE CHECKLIST

发布、演示、交付前，按这份清单走。

> 2026-03-28 维护态实测说明：
> - 本清单已按当前稳定主线补跑一轮。
> - `tests/test_frontend_smoke.py` 依赖前端静态产物；要先同步 `public/reports`，再执行前端 build，最后再跑全量 `pytest`。
> - 当前前端没有单独的 benchmark 卡片，相关内容按“正文报告是否正常渲染”验收。

## 后端检查

- [x] `python3 "VidAudit/pipeline.py" -7AhPzV6yi8` 能跑通
- [x] 默认运行结果里的 `cover_mode` 是 `v10_5`
- [x] `python3 "VidAudit/pipeline.py" -7AhPzV6yi8 --cover-mode v10` 能显式回退
- [x] `report.md` / `report_summary.json` 正常生成
- [x] `predictions` / `final_score_v7` / `grade_v7` 存在（视频样本）
- [x] `benchmark` 匹配 / 注入逻辑能正常生成参考块

## 测试检查

- [x] `python3 "VidAudit/tests/test_score_v7.py"` 通过（10 个 case）
- [x] `python3 "VidAudit/tests/test_predictions_parse.py"` 通过（4 个 case）
- [x] `python3 "VidAudit/tests/test_benchmark_store.py"` 通过（10 个 case）
- [x] 先执行 `python3 "VidAudit/scripts/build_frontend_assets.py"` 与 `npm --prefix "VidAudit/audit-web-astro" run build`，再跑 `python3 -m pytest "VidAudit/tests"` 一次性通过（当前实测 `37 passed`）

## 前端检查

- [x] `python3 "VidAudit/scripts/build_frontend_assets.py"` 执行成功
- [x] 详情页能看到 `评分与预测`
- [x] 详情页能看到 `V7 参考评级`
- [x] StageResults 能看到 `前提解剖 / 诊断阶段 / 评分阶段`
- [x] 详情页正文报告渲染正常（`总评总览 / 快速定位 / 延伸参考` 等）

## 服务检查

- [x] `python3 "VidAudit/serve_settings.py"` 可启动
- [x] 本地默认端口 `4100` 正常
- [x] 视频任务接口可创建任务，并能跑到 `completed`
- [x] 文本任务接口可创建任务，并能跑到 `completed`
- [x] 不传 `cover_mode` 时默认走 `v10.5`
- [x] 传 `cover_mode=v10` 时可正常回退
- [x] `artifact_summary` 返回正常

## 样本回归检查

固定回归样本（4 个，不可替换；以 `VidAudit/scripts/regression_check.py` 当前校验口径为准）：

- [x] `-7AhPzV6yi8`（强前提对抗视频）
- [x] `Dh5VQs0G37o`（猎奇禁忌视频）
- [x] `as_aJ40JyWQ`（常规竞技视频）
- [x] `txt_9fe011950538_013112`（固定文本样本）

## 数据链路检查

- [x] `docs/.sub_cache/` 里有最新阶段产物
- [x] `audit-web-astro/public/reports/` 已同步
- [x] `manifest.json` 已更新
- [x] `report_summary.json` 里的 `architecture` 为 `triangle_v2`

## 交接检查

- [x] `VidAudit/README.md` 存在且入口清楚
- [x] `VidAudit/docs/RUNBOOK.md` 存在且命令可执行
- [x] `VidAudit/docs/MAINLINE_STATUS.md` 已新增并写清边界
- [x] 文档里明确稳定主线默认是 `v10.5`
- [x] 文档里明确 `--cover-mode v10` 是回退开关
- [x] 文档里明确 `v11b` 仍是实验分支
- [x] 文档里明确主线 / 实验 / 冻结边界
- [x] 新同事不需要口头解释也能找到入口
- [x] 明确 `VidAudit/` 是唯一主项目
- [x] 明确 `archived-legacy/` 只读参考，不再开发
