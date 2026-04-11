# Hermes × Legacy Frontend —— M0 实施计划

**状态**：Draft / 待执行
**试点频道**：`maizen`
**目标里程碑**：M0（内核验证）
**执行方**：后续会开新会话让 GPT 按本文件从头执行，因此本文件必须自包含、可独立理解。

---

## 0. 背景与目的

### 0.1 当前问题

- 现有 `pipeline.py` 把视频分析的所有环节（翻译 → 分镜 → 前提 → 数据 → 视觉预检 → 诊断 → 评分 → 主编顾问 → 审校）硬编码成固定 DAG，换一个频道、换一种内容类型，只能靠改 prompt + 全量回归。
- 评分维度（G1/G2/B1/L1/R1/M1/M2）和加权公式（`lib/score_grading.py::compute_score_v7`）写死在代码里，不同频道没法有自己的强调重点。
- 经验沉淀靠 `scripts/build_patterns_db.py` 用正则从 `report.md` 抠关键词，粒度粗、不可迭代。

### 0.2 M0 的定位

**M0 只做一件事：在不动前端、不动任务系统、不动数据采集的前提下，用 Hermes 内核替换掉 `maizen` 这一个频道的"分析大脑"，并证明它的质量不劣于老管线。**

- ✅ **保留**：前端（Astro + Svelte）、任务队列（`serve_settings.py` 的 `_task_queue`）、SSE 进度、`yt-dlp` 采集、`lib/heatmap.py`、`lib/anchor_scores.py`、`model-settings.json`、`llm_client.py`。
- 🔁 **新增**：`hermes/` 子包（contracts / runner / skill registry / legacy adapter / shadow eval）。
- ❌ **不在 M0 范围**：
    - 新前端 / chat 接口 / 动态维度渲染
    - 统一 Job 引擎
    - 多频道 skill 自动路由
    - 评估闸门的完整工作流
    - 报告 schema 2.x 迁移
    - 老模块下线（`benchmark_store.py`、`pipeline_guard.py`、`score_grading.py` 继续并存）

### 0.3 M0 的硬约束（Contracts）

这四条写在最前面，任何实现不得违反：

- **C-1 模型分配权归属**：Hermes 的每个 step 必须声明 `role`，`role` 必须是 `model-settings.json` 已定义的 stage key（`translate / scene_tag / premise / story / data / visual_pre / diagnosis / scoring / distill / audit / highlight_cal / cover` 之一）。模型选择、fallback、温度一律由 `llm_client.get_stage_candidates(stage_key)` 决定，**skill YAML 里严禁出现具体模型名**。
- **C-2 Step 复用下限**：M0 的 pilot skill 至少保留 `translate / scene_tag / premise / diagnosis / scoring / distill` 这 6 个 LLM step；非 LLM 的 heatmap/anchor/冷区检测直接复用 `lib/heatmap.py` 和 `lib/anchor_scores.py`，不得走 LLM。
- **C-3 Prompt 覆写白名单**：skill 只允许覆写 `scoring / diagnosis / distill` 这三步的 prompt；其它 step 的 prompt 依然读 `VidAudit/prompts/<step>/`，Hermes 不得私自改动或绕过。
- **C-4 质量底线**：shadow 评测中，Hermes 对 `maizen` holdout 样本的评分 MAE ≤ 老管线 + 0.3；主编顾问可读性人工盲评不低于老管线；热力图锚点一致性 100%。不达标就不上 canary，不下线老管线。

---

## 1. 总体架构

```
┌─────────────────────────────────────────────┐
│  前端 Astro + Svelte（不动）                 │
│  读 report.md / report_summary.json          │
└────────────────┬────────────────────────────┘
                 │ HTTP
┌────────────────▼────────────────────────────┐
│  serve_settings.py 任务队列（不动）          │
│  /api/analyze → _task_queue → worker         │
└────────────────┬────────────────────────────┘
                 │ 视频任务
┌────────────────▼────────────────────────────┐
│  ingest.py 数据采集（不动）                  │
│  yt-dlp + subtitles + heatmap + meta         │
└────────────────┬────────────────────────────┘
                 │ 采集完成
┌────────────────▼────────────────────────────┐
│  【新】hermes_dispatcher                     │
│  - 判断频道是否在 pilot 列表（仅 maizen）    │
│  - 是 → HermesRunner                         │
│  - 否 → 老 pipeline.run_stages（不变）       │
└─────┬───────────────────────┬───────────────┘
      │                       │
┌─────▼──────────┐  ┌─────────▼──────────────┐
│ 老 pipeline    │  │  HermesRunner          │
│ （非 maizen）  │  │  1. 加载 skill.yaml    │
│                │  │  2. 按 skill.pipeline  │
│                │  │     逐个 step 执行     │
│                │  │  3. 每 step 通过       │
│                │  │     role → llm_client  │
│                │  │     get_stage_candidates│
│                │  │  4. 产出 CanonicalResult│
└─────┬──────────┘  └─────────┬──────────────┘
      │                       │
      │                  ┌────▼────────────┐
      │                  │ LegacyAdapter   │
      │                  │ CanonicalResult │
      │                  │ → report.md     │
      │                  │ → report_summary│
      │                  │   .json         │
      │                  └────┬────────────┘
      │                       │
┌─────▼───────────────────────▼───────────────┐
│  docs/.sub_cache/<vid>/ 产物目录（不动）     │
│  前端读这里                                   │
└─────────────────────────────────────────────┘
```

**一句话**：Hermes 是一个"可配置的 pipeline 执行器"，skill 是它的"配方"，配方只规定 step 顺序、role、prompt 覆写，不规定模型。

---

## 2. 核心概念

### 2.1 Role / Stage Key

Hermes 的 `step.role` 直接映射到 `model-settings.json` 的 stage key。Skill 不得自创 role。

现有可用 role（取自 `VidAudit/model-settings.json`）：

| role           | 语义                 | 典型用途                                   |
|----------------|----------------------|--------------------------------------------|
| `translate`    | 字幕翻译             | 英译中等                                   |
| `scene_tag`    | 分镜标注             | 给字幕/时间段打镜头类型                    |
| `premise`      | 前提 / 选题诊断      | 提炼视频主旨、目标观众                     |
| `story`        | 故事结构分析         | 起承转合、三幕式、主线副线                 |
| `data`         | 数据/元信息整理      | 把 meta + heatmap 归一化成 prompt 输入     |
| `visual_pre`   | 视觉预检             | 画面质量、构图                             |
| `diagnosis`    | 诊断                 | 节奏、钩子、冷区原因                       |
| `scoring`      | 评分                 | 给维度打分 + 证据                          |
| `distill`      | 主编顾问             | 提炼改进建议、总编点评                     |
| `audit`        | 审校                 | 最终校对                                   |
| `highlight_cal`| 高光校准             | 热门片段识别                               |
| `cover`        | 封面分析             | 封面视觉评估                               |

### 2.2 Skill

Skill 是一个目录，M0 只有一张：`skills/maizen/`。

```
skills/
└── maizen/
    ├── skill.yaml              # runtime 配置
    ├── prompts/                # 允许覆写的 prompt
    │   ├── scoring.md
    │   ├── diagnosis.md
    │   └── distill.md
    └── README.md               # 人类说明
```

### 2.3 CanonicalResult

Hermes 执行完 pipeline 后产出的**唯一内部 schema**，作为 LegacyAdapter 的输入。**所有频道、所有 skill 统一用这个结构**，是 M1+ 扩展的地基。

```python
# 伪代码
@dataclass
class CanonicalStep:
    key: str               # step key, e.g. "scoring"
    role: str              # model-settings stage key
    status: str            # "ok" | "fallback" | "skipped" | "error"
    model_used: str        # 实际跑的模型名（llm_client 返回）
    duration_ms: int
    output: dict           # step 的结构化产物
    raw_text: str | None   # 原始 LLM 文本
    error: str | None

@dataclass
class CanonicalResult:
    schema_version: str = "hermes.v1"
    vid: str
    skill_id: str
    skill_version: str
    channel: str
    created_at: str
    steps: list[CanonicalStep]
    dimensions: dict[str, DimScore]   # 评分维度（字典，key 是维度代码）
    total_score: float | None
    grade: str | None
    distill_markdown: str             # 主编顾问正文
    legacy_compat: LegacyCompatBlock  # 为老前端留的兜底字段
```

### 2.4 LegacyCompatBlock

专门给老前端喂数据的兼容块。M0 必须**完整**实现 7 维映射，否则前端会崩。

```python
@dataclass
class LegacyCompatBlock:
    # 必须覆盖老前端 ReportScoreBreakdown 的 7 个维度
    G1: float | None
    G2: float | None
    B1: float | None
    L1: float | None
    R1: float | None
    M1: float | None
    M2: float | None
    final_score: float | None
    grade: str | None
    # 给 parseOverviewScoreRows 用的表格行
    score_rows: list[dict]  # {dim, score, evidence, comment}
```

---

## 3. 目录与文件结构

```
VidAudit/
├── hermes/                          # 【新】Hermes 子包
│   ├── __init__.py
│   ├── contracts.py                 # CanonicalResult / CanonicalStep / LegacyCompatBlock
│   ├── skill_registry.py            # 加载 skills/*/skill.yaml，按频道返回 skill
│   ├── runner.py                    # HermesRunner 主类
│   ├── step_executor.py             # 单个 step 执行（统一走 llm_client）
│   ├── legacy_adapter.py            # CanonicalResult → report.md / report_summary.json
│   ├── shadow_eval.py               # shadow 模式下的老管线 vs Hermes 对比
│   └── dispatcher.py                # 入口：决定这条视频走 Hermes 还是老 pipeline
│
├── skills/                          # 【新】skill 仓库
│   └── maizen/
│       ├── skill.yaml
│       ├── prompts/
│       │   ├── scoring.md
│       │   ├── diagnosis.md
│       │   └── distill.md
│       └── README.md
│
├── scripts/
│   └── eval_hermes_vs_pipeline.py   # 【新】holdout 批量评测脚本
│
├── tests/
│   ├── test_hermes_contracts.py     # 【新】
│   ├── test_hermes_skill_registry.py# 【新】
│   ├── test_hermes_runner.py        # 【新】
│   └── test_legacy_adapter.py       # 【新】
│
├── pipeline.py                      # 不动（老管线继续工作）
├── ingest.py                        # 不动
├── serve_settings.py                # 改 1 处：在调用 pipeline 前插一层 dispatcher
├── lib/                             # 不动（llm_client / heatmap / anchor_scores 直接复用）
├── model-settings.json              # 不动
└── docs/
    └── HERMES_M0_PLAN.md            # 本文件
```

---

## 4. skill.yaml 规范（M0 版）

**目的**：runtime 执行配置。极简，够 M0 用，不预留 M1+ 字段。

```yaml
# skills/maizen/skill.yaml
meta:
  id: maizen                         # skill 唯一 ID
  version: 0.1.0                     # 语义化版本
  channel_match:                     # 匹配规则
    channels: ["maizen"]             # 精确匹配频道名（小写）
  description: "Maizen Minecraft 解说频道 pilot skill"
  status: draft                      # draft / shadow / canary / active

pipeline:
  - step: translate
    role: translate                  # → model-settings.translate
  - step: scene_tag
    role: scene_tag
  - step: premise
    role: premise
  - step: heatmap_anchor             # 非 LLM 计算 step（下面 engine 区分）
    engine: lib.anchor_scores.compute_anchor_scores
  - step: diagnosis
    role: diagnosis
    prompt_ref: prompts/diagnosis.md # 覆写，相对 skill 目录
  - step: scoring
    role: scoring
    prompt_ref: prompts/scoring.md
  - step: distill
    role: distill
    prompt_ref: prompts/distill.md

scoring:
  # M0 硬编码 7 维度 + 老 V7 加权（保持和老前端完全一致）
  dimensions: ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
  owner: backend                     # backend / llm
  formula: score_v7                  # 走 lib/score_grading.compute_score_v7
  # M0 明确：scoring prompt 返回 7 个维度分数 + 证据，总分由 backend 算

legacy_compat:
  # M0 必须为 true，生成 report.md / report_summary.json
  enabled: true
  report_md_template: default_v7     # 用老管线一样的 markdown 模板
```

**字段约定**：

- `pipeline[*].step`：步骤唯一 key，仅用于日志和 CanonicalStep.key。
- `pipeline[*].role`：必须是 `model-settings.json` 已有 stage key，或特殊值 `engine`。
- `pipeline[*].engine`：非 LLM step 专用，指向一个可导入的 Python 函数。
- `pipeline[*].prompt_ref`：相对 skill 目录的 prompt 文件。若不填，走 `VidAudit/prompts/<step>/` 老 prompt。
- **禁止** 出现 `model:` `endpoint:` `temperature:` 等字段，模型一律由 `llm_client` 决定。

---

## 5. 文件与模块实现约定

### 5.1 `hermes/contracts.py`

- 用 `dataclass` + `from __future__ import annotations`。
- 提供 `CanonicalResult.to_dict()` / `from_dict()`，用于写入 `docs/.sub_cache/<vid>/hermes_result.json`。
- 明确 `LegacyCompatBlock` 是 M0 的兜底层，后续 M2 会下线。
- **不依赖** `pipeline.py` / `serve_settings.py` 的任何东西。
- 单元测试：`tests/test_hermes_contracts.py` 验证 round-trip。

### 5.2 `hermes/skill_registry.py`

- 启动时扫描 `VidAudit/skills/*/skill.yaml`，缓存到内存。
- 对外只暴露两个函数：
    - `load_skill(skill_id: str) -> SkillDefinition`
    - `find_skill_for_channel(channel: str) -> SkillDefinition | None`
- `SkillDefinition` 里必须做 schema 校验：
    - `meta.id` / `meta.version` / `pipeline` 必填
    - `pipeline[*].role` 必须在允许列表里（M0 = 上述 role 表 + `engine`）
    - 禁止出现 `model` / `endpoint` / `temperature` 字段 → 抛异常
- 不匹配时返回 `None`，让 dispatcher 走老 pipeline。

### 5.3 `hermes/step_executor.py`

- `run_llm_step(step, context) -> CanonicalStep`：
    1. 读 prompt：优先 `step.prompt_ref` → skill 目录；否则 `load_prompt(step.role)`。
    2. 组装 user message：复用 `pipeline.py::_build_data_user_msg` 的思路（M0 先直接 import 这个函数，别重写）。
    3. 调 `llm_client.llm_chat(stage_key=step.role, ...)`，**不传 model 名**，让 llm_client 按 stage 查表。
    4. 解析输出，填进 `CanonicalStep.output`。
- `run_engine_step(step, context) -> CanonicalStep`：
    1. 按 `step.engine` 字符串 importlib 动态导入函数。
    2. 调用 `fn(context)`，返回值塞进 `CanonicalStep.output`。
    3. M0 白名单：只允许 `lib.anchor_scores.*`、`lib.heatmap.*`。其它一律拒绝（防注入）。
- 每一步都要记录 `duration_ms` 和 `model_used`。

### 5.4 `hermes/runner.py`

- `class HermesRunner`：
    - 构造入参：`skill: SkillDefinition`, `vid: str`, `channel: str`, `work_dir: Path`。
    - `run() -> CanonicalResult`：
        1. 按 `skill.pipeline` 顺序执行每一步。
        2. 每步失败：记 `status="error"`，**但不中断**（除非是 `translate` / `scene_tag` 这种前置 step，失败就退化成老 pipeline，整条视频走老路）。
        3. 所有 LLM step 跑完后，进入 "scoring finalize"：
            - 如果 `skill.scoring.owner == "backend"`，调 `lib/score_grading.compute_score_v7` 用 scoring step 的 output 算总分和 grade。
        4. 把结果整合成 `CanonicalResult`，写入 `docs/.sub_cache/<vid>/hermes_result.json`。
- **日志约定**：每步开始/结束都打 `[hermes] vid=<vid> skill=<id> step=<key> role=<role> model=<m> status=<s> dur=<ms>`，方便 shadow 对比。

### 5.5 `hermes/legacy_adapter.py`

- `canonical_to_report_md(result: CanonicalResult) -> str`：生成和老管线同构的 markdown。M0 先照抄老 `pipeline.py::render_report_md` 的模板，数据源换成 `result.dimensions` 和 `result.distill_markdown`。
- `canonical_to_report_summary(result: CanonicalResult) -> dict`：生成老 `report_summary.json`。必须包含老前端 `report.ts::parseReportSummary` 读到的所有字段。
- **验证点**：老前端任何页面（列表 / 详情 / 评分卡片 / 主编顾问）在 Hermes 产物上**不报错 + 字段不缺**。写一个 `tests/test_legacy_adapter.py`，对 `CanonicalResult` fixture 生成后，调用前端 parser 的 TypeScript 实现——在 Python 侧用 `rg` + 人肉比对，列出老 parser 依赖的字段清单，逐项断言。
- 字段兜底：若 `result.dimensions` 缺某个老维度，用 `None` 填充 + `legacy_compat.missing_dims` 记录，**不得抛异常**。

### 5.6 `hermes/shadow_eval.py`

- 模式：shadow 模式下，视频先走老 pipeline 产出最终报告（不变），然后**异步**再跑一次 HermesRunner，结果只写 `docs/.sub_cache/<vid>/hermes_shadow/`，**不影响前端**。
- 每次 shadow 跑完写一条 `docs/.sub_cache/hermes_shadow_log.jsonl`：
    ```json
    {"vid": "...", "skill": "maizen", "hermes_score": 72.5, "legacy_score": 74.1,
     "mae_dim": {"G1": 0.3, "B1": 0.5, ...}, "duration_ms": 43000, "status": "ok"}
    ```
- 作为 `eval_hermes_vs_pipeline.py` 的数据源。

### 5.7 `hermes/dispatcher.py`

- 唯一入口：`run_analysis(vid, channel, meta) -> AnalysisResult`。
- 决策逻辑：
    1. 读环境变量 `HERMES_MODE`（`off` / `shadow` / `canary`），默认 `off`。
    2. 读 `HERMES_PILOT_CHANNELS`，默认 `maizen`。
    3. 若 `channel` 不在 pilot → 走老 pipeline。
    4. `off` → 老 pipeline。
    5. `shadow` → 老 pipeline 跑完后，异步 dispatch HermesRunner，前端用老结果。
    6. `canary` → HermesRunner 跑主流程，失败 fallback 到老 pipeline。老 pipeline 产物依然保留一份到 `.legacy_backup/`。
- **M0 默认 shadow**，canary 不在 M0 范围，但代码路径要留好。

### 5.8 `serve_settings.py` 改动

- **只改一处**：视频任务 worker 里，当前直接调 `pipeline.run_stages(...)` 的地方，改成 `hermes.dispatcher.run_analysis(...)`。
- dispatcher 内部自己决定走哪条路，worker 完全感知不到 Hermes 的存在。
- SSE / 任务状态 / 日志完全不变。

### 5.9 `scripts/eval_hermes_vs_pipeline.py`

- CLI：`python3 scripts/eval_hermes_vs_pipeline.py --channel maizen --limit 20`
- 输入：固定 holdout 视频列表（写死在 `scripts/hermes_holdout.json`，M0 手动收集 10~15 条 maizen 真实视频 ID）。
- 输出：
    - `docs/bench_compare/hermes_vs_pipeline_<date>.md`：逐条对比表（老总分 / Hermes 总分 / 维度差 / 耗时差 / 失败率）
    - `docs/bench_compare/hermes_vs_pipeline_<date>.json`：原始数据
- 指标（M0 达标线）：
    - **评分 MAE**：`mean(|hermes_score - legacy_score|) ≤ 3.0`（百分制）
    - **维度一致性**：7 个维度平均差 `≤ 0.4`（5 分制）
    - **热力图锚点一致性**：`100%`（因为非 LLM，必须完全相同）
    - **失败率**：Hermes 主流程失败率 `≤ 5%`
    - **耗时**：Hermes 总耗时 `≤ 老 pipeline × 1.2`

---

## 6. 实施任务拆解（Task 1 ~ Task 7）

**约定**：每个任务是一次独立 commit。按顺序做，后一个依赖前一个。每个任务结束都要跑"任务验证"并把结果贴到 `AGENT_CHANGELOG.md`。

---

### Task 1：契约层（hermes/contracts.py）

**做什么**：
- 新建 `VidAudit/hermes/__init__.py`
- 新建 `VidAudit/hermes/contracts.py`，定义 `CanonicalStep` / `CanonicalResult` / `LegacyCompatBlock` / `SkillDefinition` / `SkillPipelineStep` 的 dataclass。
- 每个 dataclass 提供 `to_dict()` / `from_dict()`。
- `CanonicalResult.schema_version` 固定为 `"hermes.v1"`。

**为什么先做**：
- 所有后续模块都依赖这些类型，先钉死契约，后面人照着填。
- 零外部依赖，能独立测试。

**验证点**：
- 新建 `tests/test_hermes_contracts.py`：
    - 构造一个完整 `CanonicalResult` → `to_dict()` → `from_dict()` round-trip 结果相等。
    - `LegacyCompatBlock` 允许所有维度为 `None`，不抛异常。
- `python3 -m pytest VidAudit/tests/test_hermes_contracts.py -q`

**风险**：
- 字段命名以后想改会很痛 → 本任务必须严格对着第 2.3、2.4 节的字段表，一字不差。

---

### Task 2：Skill Registry（hermes/skill_registry.py + skills/maizen/）

**做什么**：
- 新建 `VidAudit/skills/maizen/skill.yaml`，严格按第 4 节模板。
- 新建三份 prompt：
    - `VidAudit/skills/maizen/prompts/scoring.md`：**直接复制** `VidAudit/prompts/step-01-06-scoring/` 下现役 prompt 的内容（注意是哪个 model 变体要看 model-settings 里 scoring 当前指向的模型，M0 对齐 MiMo-V2-Omni），再在最顶部加一段 Maizen 频道特化说明（"这是 Minecraft Mikey & JJ 角色解说频道，评分时特别关注兄弟互动桥段和房屋建造节奏"）。
    - `VidAudit/skills/maizen/prompts/diagnosis.md`：同理复制 `step-01-05-diagnosis` 的 prompt 再加特化段。
    - `VidAudit/skills/maizen/prompts/distill.md`：同理复制 `step-03-01-distill` 的 prompt 再加特化段。
- 新建 `VidAudit/skills/maizen/README.md`：简述 skill 的用途、维护人、回归方式。
- 新建 `VidAudit/hermes/skill_registry.py`：实现 `load_skill`、`find_skill_for_channel`、schema 校验。

**为什么**：
- 第一次把 skill 实物化。先把 maizen 做出来，才能让 runner 有配方可跑。

**验证点**：
- `tests/test_hermes_skill_registry.py`：
    - 加载 `maizen` 成功，所有 role 合法。
    - 手造一个带 `model:` 字段的 skill.yaml fixture，加载时抛 `ValueError`。
    - 手造一个 role 非法的 fixture，加载时抛 `ValueError`。
    - `find_skill_for_channel("maizen")` 返回这个 skill；`find_skill_for_channel("some_other")` 返回 `None`。
- prompt 文件存在性检查（`prompt_ref` 指向的文件必须存在）。

**风险**：
- 复制老 prompt 时版本错乱 → 先用 `rg -n "scoring"` 找到 `pipeline.py` 里实际 `load_prompt("scoring", ...)` 读的是哪个文件，照那个复制。
- 频道名大小写 → skill_registry 里统一 `channel.lower().strip()` 做匹配。

---

### Task 3：Step Executor（hermes/step_executor.py）

**做什么**：
- 新建 `VidAudit/hermes/step_executor.py`：
    - `run_llm_step(step, context, skill) -> CanonicalStep`
    - `run_engine_step(step, context) -> CanonicalStep`
- LLM step 必须通过 `llm_client` 的 stage key 拿模型，**禁止**出现任何硬编码模型字符串。
- engine step 白名单 = `{"lib.anchor_scores.compute_anchor_scores", "lib.heatmap.build_heatmap_summary"}`，不在名单内拒绝。

**为什么**：
- 执行器是 runner 的基建。先把"一步怎么跑"封装清楚，runner 只负责编排。

**验证点**：
- `tests/test_hermes_step_executor.py`：
    - mock `llm_client.llm_chat`，验证调用时 `stage_key` 等于 `step.role`，**没有**传 model 名。
    - mock 一个 engine 函数，验证能被动态导入并调用。
    - 非白名单 engine 被拒绝（抛 `ValueError`）。

**风险**：
- `llm_client.llm_chat` 现有接口可能不支持"只传 stage_key，不传 model" → 任务开始前先 `rg "def llm_chat" VidAudit/lib/llm_client.py` 确认签名；如果不支持，**增加一个薄封装** `llm_chat_by_stage(stage_key, messages, ...)`，内部查 `get_stage_candidates(stage_key)` 后再调 `llm_chat`。不要改 `llm_chat` 本体。

---

### Task 4：Runner（hermes/runner.py）

**做什么**：
- 新建 `VidAudit/hermes/runner.py`：
    - `class HermesRunner`：按 skill.pipeline 顺序执行 step，失败处理按第 5.4 节规则。
    - scoring finalize：调 `lib.score_grading.compute_score_v7`。
    - 产出 `CanonicalResult` 并写 `docs/.sub_cache/<vid>/hermes_result.json`。

**为什么**：
- runner 串起 contracts + skill + executor，是 M0 的核心。

**验证点**：
- `tests/test_hermes_runner.py`：
    - 用 mock step executor，跑一个 3 步 fake pipeline，验证产物 step 数量、顺序、status 正确。
    - 模拟 scoring step 返回 7 个维度分，验证 `compute_score_v7` 被调用、`total_score` / `grade` 被正确填入 `CanonicalResult`。
    - 模拟 `diagnosis` step 抛异常，验证 runner 不中断、`CanonicalStep.status == "error"`。
- 能实跑一条 maizen 真视频的 `scene_tag` step（其它 step 可以先 mock），产物落到 `.sub_cache/<vid>/hermes_result.json`。

**风险**：
- `_build_data_user_msg` 这类 pipeline 内部函数是私有的，直接 import 会耦合 → M0 允许耦合，在 contracts.py 里注释清楚"M1 要剥离"。不要为了解耦在 M0 重写。

---

### Task 5：Legacy Adapter（hermes/legacy_adapter.py）

**做什么**：
- 新建 `VidAudit/hermes/legacy_adapter.py`：
    - `canonical_to_report_md(result) -> str`
    - `canonical_to_report_summary(result) -> dict`
- **执行前**，先跑一次审计：
    - `rg "report_summary" VidAudit/audit-web-astro/src/lib/report.ts` 列出老前端读了哪些字段。
    - 把这些字段做成一张表写在 `hermes/legacy_adapter.py` 顶部注释里，作为"不能少的字段清单"。
- 生成老 markdown 时，模板直接复用 `pipeline.py::render_report_md`（如果存在），或抄一份到 legacy_adapter 里；**不要新发明格式**。

**为什么**：
- 这步决定 Hermes 产物能不能给老前端吃。字段少一个都会前端崩或者显示空白。

**验证点**：
- `tests/test_legacy_adapter.py`：
    - 构造一个完整 `CanonicalResult` fixture，生成 `report_summary` 后，手工断言老前端读的每个字段都存在（不为 `KeyError`，数值合法）。
    - 构造一个维度缺失的 fixture（比如 `L1 = None`），生成后字段存在且为 `null`/`None`，前端 parser 逻辑上能安全 fallback。
- **人工验证**：把生成的 `report.md` 拷到任意老视频的 `.sub_cache/<vid>/` 覆盖掉，前端刷新，确认详情页能正常打开（这步必做，自动化兜不住）。

**风险**：
- 老 `report.md` 模板可能有很多隐藏依赖（emoji、图标、冷区段落等） → 先找一条线上现成的 `report.md`，逐段对比结构。
- `R1` 在老 7 维里语义模糊 → M0 直接把新 scoring step 返回的 `R1` 值原样透传，不做映射。

---

### Task 6：Dispatcher + serve_settings.py 接入

**做什么**：
- 新建 `VidAudit/hermes/dispatcher.py`：第 5.7 节逻辑。
- 新建 `VidAudit/hermes/shadow_eval.py`：第 5.6 节逻辑。
- 改 `VidAudit/serve_settings.py`：找到视频任务 worker 里调 `pipeline.run_stages` 的那一处，换成 `from hermes.dispatcher import run_analysis; run_analysis(...)`。
- 环境变量：
    - `HERMES_MODE=off|shadow|canary`，默认 `off`
    - `HERMES_PILOT_CHANNELS=maizen`（逗号分隔）

**为什么**：
- 把 Hermes 接进真任务系统，但默认 `off`，上线零风险。

**验证点**：
- `HERMES_MODE=off`：提任意视频任务，行为和当前完全一致（老 pipeline 跑，前端一致）。对照一条 maizen 视频的 `report.md`，字节一致。
- `HERMES_MODE=shadow`：提一条 maizen 视频任务，老 pipeline 正常跑完、前端正常显示，同时 `.sub_cache/<vid>/hermes_shadow/hermes_result.json` 和 `docs/.sub_cache/hermes_shadow_log.jsonl` 有新纪录。
- `HERMES_MODE=shadow` 下提一条非 maizen 频道的视频，Hermes **不触发**（日志里没有 `[hermes]` 记录）。

**风险**：
- serve_settings.py 内任务 worker 里其实不止一处调 pipeline（可能有 text 任务、retry-sync 等）→ 先 `rg "run_stages\|pipeline\.run" VidAudit/serve_settings.py` 列全，逐处判断哪些要走 dispatcher（只视频任务走）。
- shadow 模式的异步执行别阻塞主任务 → 用 `threading.Thread(daemon=True)` 或丢 `_task_queue` 的低优先级子任务，M0 建议直接起 daemon thread，简单。

---

### Task 7：Holdout 评测脚本 + 首次跑批

**做什么**：
- 新建 `VidAudit/scripts/hermes_holdout.json`：手动收集 10~15 条 maizen 真实视频 ID（从最近 3 个月发布的里挑，覆盖长/短、高热/低热）。
- 新建 `VidAudit/scripts/eval_hermes_vs_pipeline.py`：
    - 读 holdout.json
    - 对每条视频，拿老 `.sub_cache/<vid>/report_summary.json` 作为 "legacy 基线"（如果本地没有，先用老 pipeline 跑一次）
    - 读 shadow 产物 `.sub_cache/<vid>/hermes_shadow/hermes_result.json` 作为 "hermes 结果"
    - 计算第 5.9 节的五项指标，输出 `docs/bench_compare/hermes_vs_pipeline_<date>.md`

**为什么**：
- 拿数据证明 Hermes 内核质量。不出数据，M0 就不能宣告完成。

**验证点**：
- 脚本能跑完 15 条 holdout。
- 产出 markdown 表里至少包含：vid / 老总分 / Hermes 总分 / 维度 MAE / 老耗时 / Hermes 耗时 / 失败原因。
- 指标对照第 5.9 节的达标线：
    - 全部达标 → M0 通过，写入 `AGENT_CHANGELOG.md`，通知人工盲评主编顾问文字质量。
    - 未达标 → 产出《Hermes M0 问题清单》，定位原因（prompt 不够好 / step 编排缺失 / 模型 fallback 异常），回去修，不上 canary。

**风险**：
- holdout 太少 → M0 暂定 15 条，已经够看出大方向。M1 再扩。
- maizen 历史上可能没跑过老 pipeline（没 baseline）→ 先用老 pipeline 把 15 条跑一遍当 baseline，消耗预算大约是 15 × 单条耗时。

---

## 7. 执行顺序与 commit 约定

```
Task 1 → commit: feat(hermes): 新增 contracts 层定义 CanonicalResult 契约
Task 2 → commit: feat(hermes): 新增 skill_registry 与 maizen pilot skill
Task 3 → commit: feat(hermes): 新增 step_executor 对接 llm_client stage key
Task 4 → commit: feat(hermes): 新增 HermesRunner 按 skill pipeline 执行
Task 5 → commit: feat(hermes): 新增 legacy_adapter 回写老前端格式
Task 6 → commit: feat(hermes): 新增 dispatcher 与 shadow 模式接入 serve_settings
Task 7 → commit: feat(hermes): 新增 Hermes vs Pipeline holdout 评测脚本与首次数据
```

**每个 commit 必须**：
1. 通过 `python3 -m pytest VidAudit/tests/test_hermes_*.py -q`（至少相关新测试全绿）。
2. 追加一条 `VidAudit/docs/AGENT_CHANGELOG.md` 记录，格式遵循该文件现有风格。
3. 按仓库规则推送到 `github` 远端。
4. 若改了任何 prompt，**必须**额外跑 `python3 VidAudit/scripts/regression_check.py` 并达到 `4/4 PASS`。

---

## 8. 验收标准（M0 通过 = 全部满足）

| #  | 条款                                                                              | 负责模块                   |
|----|-----------------------------------------------------------------------------------|---------------------------|
| A1 | `HERMES_MODE=off` 时行为与当前线上**逐字节一致**                                  | dispatcher                |
| A2 | `HERMES_MODE=shadow` 下 maizen 视频额外产出 `hermes_result.json`，不影响前端      | dispatcher + shadow_eval  |
| A3 | 非 maizen 视频完全不触发 Hermes                                                   | dispatcher                |
| A4 | skill.yaml 内禁止出现 model/endpoint/temperature 字段（有则加载失败）             | skill_registry            |
| A5 | step 执行时 stage key 直接复用 model-settings，fallback 链一致                    | step_executor             |
| A6 | 非 LLM step 仅允许 `lib.anchor_scores.*` / `lib.heatmap.*`                        | step_executor             |
| A7 | 15 条 holdout 评测报告产出，五项指标全部达到第 5.9 节达标线                       | eval_hermes_vs_pipeline   |
| A8 | `legacy_adapter` 生成的 `report.md` / `report_summary.json` 能被前端无报错渲染     | legacy_adapter            |
| A9 | 所有新测试通过：`pytest VidAudit/tests/test_hermes_*.py test_legacy_adapter.py`   | 各任务单测                |
| A10| `AGENT_CHANGELOG.md` 有完整 7 条记录，每条含 commit hash                          | 文档                      |

全部满足才能宣告 M0 通过；M1（canary 放量）另开计划。

---

## 9. 明确"不做"清单（避免被带偏）

- ❌ 不做统一 Job 引擎
- ❌ 不改前端任何 `.astro` / `.svelte` / `.ts` 文件
- ❌ 不改 `model-settings.json`
- ❌ 不改 `pipeline.py`、`ingest.py`、`llm_client.py`（除可选的 `llm_chat_by_stage` 薄封装）
- ❌ 不删除 `lib/score_grading.py`、`lib/scoring_dims.py`
- ❌ 不删除 `benchmark_store.py`、`pipeline_guard.py`
- ❌ 不做 skill 自动进化、自动路由
- ❌ 不做动态维度渲染、chat UI
- ❌ 不做 canary 放量（留给 M1）
- ❌ 不扩展多频道 skill（maizen 之外一律 M1 再议）

---

## 10. 风险登记

| 风险                                                         | 概率 | 影响 | 对策                                                                 |
|--------------------------------------------------------------|------|------|----------------------------------------------------------------------|
| Hermes 复刻老 pipeline prompt 有偏差导致评分漂移             | 中   | 高   | 严格对照老 prompt 文件；评测 MAE 超阈值就不往下走                    |
| legacy_adapter 缺字段导致前端崩溃                            | 中   | 高   | Task 5 必须先审计老 `report.ts` 字段清单；必做人工验证               |
| shadow 异步线程影响主任务性能                                 | 低   | 中   | daemon thread + 任务计数限制；M0 只在 pilot 频道开                   |
| holdout 样本代表性不足                                       | 中   | 中   | 覆盖长短/高低热；M1 扩大到 30+                                       |
| 试点人只懂 skill，不懂老管线内部依赖                          | 中   | 中   | 本计划文件作为唯一执行依据，明确禁止改动列表                         |
| `_build_data_user_msg` 等私有函数 M1 剥离时成本高            | 中   | 低   | contracts.py 顶部留 TODO 注释，M1 专门开任务解耦                     |
| 非 maizen 视频意外被打上 `maizen` channel 标签               | 低   | 中   | dispatcher 里做 channel 精确小写匹配 + 日志留痕                      |

---

## 11. 执行入口

**新会话里让 GPT 执行时，只需发这一句**：

> 请严格按照 `VidAudit/docs/HERMES_M0_PLAN.md` 从 Task 1 开始顺序执行，每个任务完成后：
> 1. 跑该任务的验证点
> 2. 追加 `AGENT_CHANGELOG.md`
> 3. 中文 commit 消息，推送到 `github` 远端
> 4. 然后继续下一个任务
> 遇到违反 C-1 ~ C-4 硬约束或验收表 A1~A10 的情况时**必须停下来汇报**，不要自行变通。

---

**维护人**：VidAudit 团队
**版本**：v1.0（M0 初稿）
**最后更新**：待实际落笔时填
