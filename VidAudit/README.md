# VidAudit

VidAudit 是一个面向 YouTube 内容审计的 V2 管线项目，包含后端分析管线、报告落盘、前端报告展示，以及前提解剖、诊断、评分、主编蒸馏等完整链路。

## 稳定主线约定

- 当前稳定主线只认 `VidAudit/`。
- `archived-legacy/` 只作历史参考，不再作为主项目继续开发。
- 仓库根目录 `docs/v1-archive/` 是历史资料归档区，只读参考，不作为当前主线文档入口。
- 当前默认封面分析模式的固定写法是：展示名：`v10.5`；命令行参数值：`v10_5`。
- 如果你要保守回退，显式传 `--cover-mode v10` 就行。
- `v11b` 继续留在实验分支观察，不进入默认主流程。
- 本地服务任务接口也支持传 `cover_mode`，不传时同样默认走 `v10.5`。
- 主线 / 实验 / 冻结边界，以 `VidAudit/docs/MAINLINE_STATUS.md` 为准。

## 当前能力

- 前提解剖（`premise`）
- 诊断阶段（`diagnosis`）
- 评分阶段（`scoring`）
- V7 新评分公式（与当前主评分双轨记录）
- 对赌预测（`predictions`）
- 标杆参考（`benchmarks`）
- 前端详情页展示（评分与预测、阶段结果、正文报告）

## 目录结构

```text
VidAudit/
├── pipeline.py                 # 主后端入口
├── serve_settings.py           # 本地服务 / 任务接口入口
├── ingest.py                   # YouTube 入料
├── lib/                        # 后端核心模块
├── prompts/                    # 各阶段 prompt
├── data/                       # benchmark / sqlite 等数据
├── docs/.sub_cache/            # 报告与阶段产物缓存
├── scripts/                    # 构建与同步脚本
├── tests/                      # 单测
└── audit-web-astro/            # 前端展示层
```

## 主入口

- 跑管线：`VidAudit/pipeline.py`
- 跑服务：`VidAudit/serve_settings.py`
- 同步前端产物：`VidAudit/scripts/build_frontend_assets.py`
- 前端项目：`VidAudit/audit-web-astro/`

## 最常用命令

```bash
# 安装 Python 依赖
pip install -r "VidAudit/requirements.txt"

# 跑单个视频（默认封面模式：v10.5）
python3 "VidAudit/pipeline.py" -7AhPzV6yi8

# 如需保守回退到 v10
python3 "VidAudit/pipeline.py" -7AhPzV6yi8 --cover-mode v10

# 跑批量视频
python3 "VidAudit/pipeline.py" --file urls.txt

# 启动本地服务（默认 4100）
python3 "VidAudit/serve_settings.py"

# 同步前端产物
python3 "VidAudit/scripts/build_frontend_assets.py"

# 跑测试（直接脚本方式）
python3 "VidAudit/tests/test_score_v7.py"
python3 "VidAudit/tests/test_predictions_parse.py"
python3 "VidAudit/tests/test_benchmark_store.py"
```

## 维护规则

- 新开发只在 `VidAudit/` 下进行。
- `archived-legacy/` 只做历史参考，不再接受新功能开发。
- 不要再回老目录加新功能。
- 阶段命名统一使用：
  - 目录：`step-00-09-premise`
  - 代码 key：`step_00_09_premise`
  - 阶段产物：`{vid}.step-00-09-premise.md`

## 下一步怎么找

- 要看“具体怎么跑”：看 `VidAudit/docs/RUNBOOK.md`
- 要看 macminim4 生产部署与运维：看 `VidAudit/docs/RUNBOOK.md` 里的“macminim4 生产运维”章节
- 要看 agent 每次改动记录：看 `VidAudit/docs/AGENT_CHANGELOG.md`
- 要做发布前自检：看 `VidAudit/docs/RELEASE_CHECKLIST.md`
- 要看主线 / 实验 / 冻结边界：看 `VidAudit/docs/MAINLINE_STATUS.md`
- 要看迁移边界：看仓库根目录 `VIDAUDIT-MIGRATION.md`
