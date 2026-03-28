# VidAudit MAINLINE STATUS

这份文档只回答一件事：`VidAudit` 当前哪些能力属于稳定主线，哪些仍是实验，哪些已经冻结。

## 当前主线（默认启用）

以下能力已经进入稳定主线：

- `premise`（前提解剖）
- `diagnosis`（诊断阶段）
- `scoring`（评分阶段）
- `distill`（主编顾问汇总）
- `v7 score`（V7 评分）
- `predictions`（对赌预测）
- `benchmark`（标杆注入）
- `cover v10.5`（固定写法：展示名 `v10.5`；命令行参数值 `v10_5`）
- 前端消费链路（`audit-web-astro/`）
- 服务任务链路（`serve_settings.py`）

## 当前实验（不默认启用）

以下内容仍属于实验，不进入常规主线基线：

- `cover v11b`
- 任何未来更复杂的封面双阶段方案
- 任何尚未完成 A/B 验证的大版本 prompt 升级

实验能力的处理原则：

- 不作为默认值
- 不混入日常主线回归
- 需要单独验证后再决定是否升级

## 当前冻结 / 不再维护

以下内容当前不再作为主项目继续开发：

- `archived-legacy/`
- 仓库根目录 `docs/v1-archive/`（历史资料归档区）
- 老版 pipeline 目录结构

处理原则：

- 只读参考
- 不再继续加功能
- 不再作为主线运行入口

## 当前默认配置

- 主项目目录：`VidAudit/`
- 主后端入口：`VidAudit/pipeline.py`
- 主服务入口：`VidAudit/serve_settings.py`
- 主前端入口：`VidAudit/audit-web-astro/`
- 默认封面模式：展示名 `v10.5`；命令行参数值 `v10_5`
- 显式回退开关：`--cover-mode v10`

## 主线判断口径

如果以后有人要判断某项能力是不是主线，按下面这个口径：

1. 是否默认启用
2. 是否进入 README / RUNBOOK / RELEASE_CHECKLIST
3. 是否纳入日常回归基线
4. 是否已经完成验证，而不是只停留在实验结论

只要这 4 条不满足，就先按实验能力处理。
