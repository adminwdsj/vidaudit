# VidAudit → SkillForge 改造计划 v2

> 从"写死管线"进化到"Agent + Skill 自适应分析系统"
>
> 核心纪律：**先证明 skill 内核跑赢旧管线，再做产品化。**

---

## 〇、版本节奏总纲

这不是一个项目，而是三条产品线，必须严格分期：

| 阶段 | 目标 | 交付物 | 准入条件 |
|------|------|--------|----------|
| **M0: 内核验证** | 证明 skill 分析链路跑赢旧 pipeline | 1 个 skill + 对比报告 | 无 |
| **M1: 生产平替** | skill 链路可在生产环境替代旧管线 | 新旧并存 + 路由切换 | M0 holdout 胜出 |
| **M2: 炼化工坊** | 用户可自助训练 skill | forge 页面 + 炼化 API | M1 稳定运行 2 周 |
| **M3: 聊天前端** | 贴链接即出报告的交互体验 | chat 页面 | M2 有 ≥3 个 active skill |

**M0 没过，后面全不开工。**

---

## 一、现状盘点（保留 / 淘汰）

### ✅ 保留复用

| 模块 | 文件 | 说明 |
|------|------|------|
| 数据采集 | `ingest.py` | yt-dlp 抓元数据、字幕、热力图 |
| LLM 客户端 | `lib/llm_client.py` | 多模型 fallback、候选链 |
| 热力图 | `lib/heatmap.py` `lib/heatmap_calibration.py` | 热力图解析、高峰提取 |
| 封面分析 | `lib/cover_analysis.py` | 多模态封面打分 |
| 翻译 | `lib/translate_subtitles.py` | 字幕翻译 |
| STT 兜底 | `lib/whisper_stt.py` | 无字幕时语音转写 |
| 模型配置 | `model-settings.json` | endpoint / fallback / preset |
| 前端框架 | `audit-web-astro/` | Astro + Svelte 基座 |
| 服务框架 | `serve_settings.py` | HTTP 服务、认证、任务队列、SSE |
| 锚点数据 | `lib/anchor_scores.py` | 播放量/互动率基线 |

### ❌ 逐步淘汰（M1 之后）

| 模块 | 说明 | 淘汰时机 |
|------|------|----------|
| `lib/scoring_dims.py` | 7 维度硬编码 | M1 通过后 |
| `lib/score_grading.py` | 固定权重评分 | M1 通过后 |
| `prompts/step-01-06-scoring/` | 硬编码评分 prompt | M1 通过后 |
| `prompts/step-03-01-distill/` | 硬编码报告模板 | M1 通过后 |
| `pipeline.py` 14 步固定流程 | 整体替换 | M1 稳定 2 周后 |
| `lib/benchmark_store.py` | 固定基线对比 | **最后淘汰，先当裁判用** |
| `lib/pipeline_guard.py` | 硬编码校验 | M1 通过后 |

---

## 二、新架构总览

```
┌──────────────────────────────────────────────────────┐
│                    前端应用层                          │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────┐   │
│  │ 聊天窗口  │  │ 报告页       │  │ Skill 炼化工坊 │   │
│  │  (M3)    │  │ /r/{yt_id}   │  │  (M2)         │   │
│  │          │  │ (M1 改造)    │  │               │   │
│  └────┬─────┘  └──────┬───────┘  └───────┬───────┘   │
│       └───────────────┼──────────────────┘           │
│                       ▼                              │
├───────────────────────────────────────────────────────┤
│  ┌────────────────────────────────────────────────┐   │
│  │           统一 Job 引擎                         │   │
│  │  所有长任务 = Job:                              │   │
│  │  - analyze job (分析视频)                       │   │
│  │  - forge job (炼化 skill)                      │   │
│  │  - compare job (A/B 对比)                      │   │
│  │  统一状态机 / SSE 事件流 / 日志模型              │   │
│  └────────────────────┬───────────────────────────┘   │
│                       ▼                              │
├───────────────────────────────────────────────────────┤
│  ┌────────────────────────────────────────────────┐   │
│  │              Agent 调度层                       │   │
│  │  1. 接收视频 → 数据采集                         │   │
│  │  2. 内容识别（品类/类型/作者）                    │   │
│  │  3. Skill 路由（匹配 + 继承合并）                │   │
│  │  4. 信号完整性检查 → 退化策略                    │   │
│  │  5. 按 skill 执行分析                          │   │
│  │  6. 评分计算（后端统一）                         │   │
│  │  7. 格式化输出                                  │   │
│  └────────────────────┬───────────────────────────┘   │
│                       ▼                              │
├───────────────────────────────────────────────────────┤
│  ┌──────────────────┐  ┌─────────────────────────┐   │
│  │  Skill 存储层     │  │  评估闸门（独立裁判）     │   │
│  │  skills/tree...   │  │  holdout 集 + 回归门槛   │   │
│  └──────────────────┘  └─────────────────────────┘   │
│                       ▼                              │
├───────────────────────────────────────────────────────┤
│  ┌────────────────────────────────────────────────┐   │
│  │           数据采集层（保留不动）                   │   │
│  │  ingest.py / heatmap / cover / stt / anchors   │   │
│  └────────────────────────────────────────────────┘   │
└───────────────────────────────────────────────────────┘
```

---

## 三、Skill 继承链（统一公式）

```
回退链（精确 → 宽泛，固定4层）：

  作者级 skill
    ↓ 未命中
  类型级 _base skill
    ↓ 未命中
  品类级 _base skill
    ↓ 未命中
  全局 _base skill（兜底，必须存在）
```

目录结构：

```
skills/
├── _base/
│   └── skill.yaml                    ← 全局兜底（任何内容都能分析）
├── minecraft/
│   ├── _base/
│   │   └── skill.yaml                ← Minecraft 品类通用
│   ├── 解说/
│   │   ├── _base/
│   │   │   └── skill.yaml            ← MC 解说类型通用
│   │   ├── mikey-jj/
│   │   │   └── skill.yaml            ← 具体频道
│   │   └── aphmau/
│   │       └── skill.yaml
│   └── 教程/
│       └── _base/
│           └── skill.yaml
└── vlog/
    └── _base/
        └── skill.yaml
```

**合并规则：** 子级的字段覆写父级同名字段；`dimensions` 列表整体替换不做合并（避免维度混乱）；`profile.signature_traits` 做追加合并。

---

## 四、Skill 数据结构

### 4.1 skill.yaml（运行时配置，瘦版）

```yaml
# skills/minecraft/解说/mikey-jj/skill.yaml

meta:
  id: "minecraft.解说.mikey-jj"
  name: "Mikey & JJ 解说系列"
  inherits: "minecraft.解说._base"
  version: 3
  status: "active"                  # active / draft / archived

# 内容特征画像
profile:
  content_type: "Minecraft 解说/剧情"
  typical_duration: "8-15min"
  language: "en"
  style_tags: ["角色扮演", "剧情驱动", "低龄向"]
  narrative_pattern: "开场冲突 → 探索 → 高潮反转 → 结尾彩蛋"
  hook_pattern: "前10秒必有视觉冲击+角色反应"
  pacing: "快节奏，30s内必须有一个事件点"
  signature_traits:
    - "Mikey/JJ 双人互动是核心引擎"
    - "标题必含大写关键词+感叹号"
    - "缩略图必有夸张表情"

# 评估维度
dimensions:
  - key: "hook_power"
    label: "开场钩子力"
    weight: 0.20
    description: "前15秒是否有足够的视觉冲击和悬念设置"
    good_signal: "有明确冲突/悬念/视觉冲击"
    bad_signal: "开场平淡，无事件驱动"
    reference_heatmap_zone: [0, 15]

  - key: "narrative_drive"
    label: "叙事推进力"
    weight: 0.20
    description: "剧情是否持续推进，有明确因果链"
    good_signal: "每30秒有新事件/转折"
    bad_signal: "中段拖沓，重复无进展"

  - key: "character_chemistry"
    label: "角色互动张力"
    weight: 0.15
    description: "角色互动是否有戏剧张力"
    good_signal: "有冲突、合作、意外"
    bad_signal: "各自行动无化学反应"

  - key: "emotional_rhythm"
    label: "情绪节奏"
    weight: 0.15
    description: "情绪起伏是否合理，高低交替"
    good_signal: "紧张-放松-高潮自然"
    bad_signal: "情绪单调或持续高亢"

  - key: "replay_value"
    label: "重看价值"
    weight: 0.15
    description: "是否有让观众想重看或分享的桥段"
    good_signal: "有名场面、有梗、有反转"
    bad_signal: "看完即忘无记忆点"

  - key: "title_thumb_match"
    label: "标题封面匹配度"
    weight: 0.15
    description: "标题封面是否准确预告且有吸引力"
    good_signal: "标题制造好奇，封面视觉冲击，内容兑现"
    bad_signal: "标题党或封面无关"

# 评分策略 —— 明确谁算分、怎么算、怎么评级
scoring:
  dimension_scale: [1, 10]            # 每维度分值范围
  aggregation_method: "weighted_sum"  # weighted_sum | llm_holistic | hybrid
  # weighted_sum = 后端按 weight 计算，LLM 只给维度分
  # llm_holistic = LLM 直接给总分，后端只校验
  # hybrid = 后端算加权，LLM 可微调 ±0.5
  scoring_owner: "backend"            # backend | llm
  # 谁为最终分数的权威？冲突时以谁为准
  grade_thresholds:
    S: 9.0
    A: 7.5
    B: 6.0
    C: 4.5
    D: 0                              # 低于 C 阈值即 D
  validation_rules:
    - "每个维度必须给出 evidence 字段"
    - "evidence 必须包含时间戳引用"
    - "总分与维度加权差值不超过 0.5"

# 所需信号声明 —— agent 用来判断退化策略
required_signals:
  must_have: ["subtitles", "metadata"]
  should_have: ["heatmap", "cover_image"]
  nice_to_have: ["anchor_scores"]

# 分析 prompt 模板
prompts:
  analysis: |
    你是一位专注于 {content_type} 的内容分析师。

    该频道的内容特征：
    {profile_summary}

    请基于以下维度对这个视频进行分析：
    {dimensions_table}

    输入材料：
    - 视频标题：{title}
    - 频道：{channel}
    - 时长：{duration}
    - 字幕全文：{subtitles}
    - 热力图摘要：{heatmap_summary}
    - 数据概览：{data_overview}

    ## 输出要求（严格 JSON）
    ```json
    {
      "dimensions": [
        {"key": "hook_power", "score": 8, "evidence": "...", "comment": "..."},
        ...
      ],
      "highlights": [...],
      "issues": [...],
      "reusable_insights": [...]
    }
    ```
```

### 4.2 skill.training.yaml（治理元数据，独立文件）

```yaml
# skills/minecraft/解说/mikey-jj/skill.training.yaml
# 训练记录 & 评估指标，不参与运行时加载

skill_id: "minecraft.解说.mikey-jj"

training_log:
  - date: "2026-03-15"
    action: "initial_creation"
    samples: ["KlLMiN9nuyA", "dEQRn7XrT-0", "Dh5VQs0G37o"]
    notes: "从3个样本中提炼初始特征"
  - date: "2026-04-10"
    action: "calibration"
    trigger: "user_feedback"
    changes: "hook_power 权重从 0.15 调高到 0.20"

evaluation:
  holdout_set: ["81HYjxroLSM", "eMekNbFFTdI"]   # 验证集，不参与训练
  last_eval_date: "2026-04-10"
  metrics:
    evidence_locatability: 0.88    # 证据可定位率
    rerun_stability: 0.92          # 重跑稳定性（3次跑同一视频，结果一致度）
    human_preference_rate: 0.80    # 人工偏好率（vs 旧管线 or 上一版 skill）
    routing_accuracy: 1.0          # 路由正确率（这个 skill 被选中时是否正确）
```

---

## 五、评估闸门（独立裁判）

### 5.1 核心原则

**Skill 可以进化，但裁判不能也是它自己。**

评估系统独立于 skill 和 agent，由固定的外部数据 + 人工标注驱动。

### 5.2 评估维度

| 指标 | 定义 | 计算方式 | 门槛 |
|------|------|----------|------|
| 证据可定位率 | 报告中引用的时间戳/片段在字幕中可定位 | 自动校验 | ≥ 80% |
| 重跑稳定性 | 同一视频跑 3 次，维度分数标准差 | 自动计算 | σ ≤ 1.0 |
| 人工偏好率 | 盲评：新 skill 输出 vs 旧管线输出，人选哪个 | 人工标注 | ≥ 60% |
| 路由正确率 | skill 被选中时，是否真的匹配该内容 | 人工标注 | ≥ 90% |
| 结构完整性 | 输出 JSON 是否通过 schema 校验 | 自动校验 | 100% |

### 5.3 Holdout 集管理

```
evaluation/
├── holdout_global.json          ← 全局 holdout 视频列表（≥10个，跨品类）
├── holdout_minecraft_解说.json   ← 品类级 holdout
└── eval_results/
    ├── 2026-04-10_skill-v3_vs_pipeline.json
    └── ...
```

- holdout 集**永远不参与训练/炼化**
- 新 skill 上线前必须跑 holdout 集 + 通过门槛
- A/B 对比时，新旧 skill 跑相同 holdout 集，人工盲评

### 5.4 回归闸门流程

```
skill 准备上线（draft → active）
      │
      ▼
  跑 holdout 集（自动）
      │
      ├─ 结构完整性 < 100% → ❌ 打回
      ├─ 证据可定位率 < 80% → ❌ 打回
      ├─ 重跑稳定性 σ > 1.0 → ❌ 打回
      │
      ▼
  人工盲评（至少 3 个视频）
      │
      ├─ 人工偏好率 < 60% → ❌ 打回
      │
      ▼
  ✅ 通过 → status: active, version +1
```

---

## 六、失败退化矩阵

### 6.1 信号缺失退化

| 缺失信号 | 影响范围 | 退化策略 |
|----------|----------|----------|
| 字幕缺失 | 所有文本维度 | 尝试 STT → 仍失败则只做封面+元数据分析，报告标注"仅基于元数据" |
| 热力图缺失 | 钩子力、重看价值 | 跳过热力图相关分析，相关维度标注"无热力图数据，此维度仅基于文本推断" |
| 封面缺失 | 标题封面匹配度 | 该维度不评分，权重重分配到其他维度 |
| 元数据缺失 | 数据概览 | 跳过锚点基线，纯内容分析 |
| 锚点数据缺失 | 数据对比 | 不影响核心分析，报告中省略基线对比段 |

### 6.2 Skill 路由退化

| 情况 | 策略 |
|------|------|
| 精确匹配到作者级 skill | 直接使用 |
| 未匹配作者级，有类型级 | 使用类型级，报告标注"使用通用类型 skill" |
| 未匹配类型级，有品类级 | 使用品类级，报告标注 |
| 完全未匹配 | 使用全局 `_base` skill，报告标注"使用通用分析" |
| 路由置信度 < 0.6 | 强制回退到上一层级，不冒险使用低置信度匹配 |

### 6.3 LLM 输出异常

| 情况 | 策略 |
|------|------|
| 返回非 JSON / 结构不合规 | 重试 1 次（换 fallback 模型）→ 仍失败则返回错误 |
| 维度分数超出 scale 范围 | 自动 clamp 到 [1, 10]，标注警告 |
| evidence 为空 | 该维度标注"模型未提供证据"，不影响其他维度 |
| 总分与维度加权差 > 0.5 | 以后端加权计算为准，标注"已校正" |
| 模型返回自述/草稿 | 判定为无效输出，重试 |

---

## 七、报告 Schema 迁移方案（P0）

### 7.1 双 Schema 并存

```
report_schema_version: "1.x" → 旧管线产出（7 维固定）
report_schema_version: "2.x" → skill 链路产出（动态维度）
```

### 7.2 v2 报告结构

```json
{
  "schema_version": "2.0",
  "vid": "KlLMiN9nuyA",
  "skill_id": "minecraft.解说.mikey-jj",
  "skill_version": 3,
  "generated_at": "2026-04-10T12:00:00Z",

  "scores": {
    "dimensions": [
      {
        "key": "hook_power",
        "label": "开场钩子力",
        "score": 8,
        "weight": 0.20,
        "evidence": "00:03 巨大TNT出现...",
        "comment": "开场冲击力强"
      }
    ],
    "total_score": 7.65,
    "grade": "A",
    "aggregation_method": "weighted_sum"
  },

  "highlights": [...],
  "issues": [...],
  "reusable_insights": [...],

  "_legacy_compat": {
    "G1": 8, "G2": 7, "B1": 8, "L1": 7,
    "R1": 8, "M1": 7, "M2": 7,
    "final_score": 7.65, "grade": "A"
  }
}
```

### 7.3 前端兼容策略

| 阶段 | 策略 |
|------|------|
| **M0-M1** | v2 报告必须带 `_legacy_compat` 字段，映射回旧 7 维。前端不改，用旧字段渲染 |
| **M1 后期** | 前端报告页增加 `schema_version` 判断：v1 走旧渲染，v2 走新渲染（动态维度卡片） |
| **M2** | 前端完全支持动态维度，`_legacy_compat` 降为可选 |
| **M3** | 停止生成 `_legacy_compat` |

### 7.4 首个 skill 的维度映射

M0 阶段，第一个 skill 的维度需要**能映射回旧 7 维**，用于对比验证：

```
hook_power        → G1 (前奏吸附力)
narrative_drive   → B1 (内容回报力) + R1 (节奏控制力) 取均值
character_chemistry → M1 (沉浸拉力)
emotional_rhythm  → R1 (节奏控制力)
replay_value      → M2 (社交弹药)
title_thumb_match → G2 (认知门槛) 近似
```

这个映射只用于 M0 对比验证，不是长期方案。

---

## 八、统一 Job 引擎

所有长任务统一为 Job，不再各搞一套：

```python
# Job 统一数据模型
{
  "job_id": "J-uuid",
  "job_type": "analyze" | "forge" | "compare",
  "status": "queued" | "running" | "completed" | "failed",
  "created_at": "...",
  "updated_at": "...",
  "progress": 45,              # 0-100
  "input": { ... },            # 按 job_type 不同
  "output": { ... },           # 按 job_type 不同
  "logs": [ ... ],
  "error": null
}
```

```
POST /api/jobs                   → 创建 job（type + input）
GET  /api/jobs/{id}              → 查询状态
GET  /api/jobs/{id}/events       → SSE 实时进度
GET  /api/jobs                   → 列表

# 聊天不是独立引擎，是一个带上下文的壳
POST /api/chat                   → 内部创建 analyze job，加上对话上下文
```

---

## 九、API 规划

### 9.1 Job API

```
POST   /api/jobs                          → 创建（analyze / forge / compare）
GET    /api/jobs?type=analyze&limit=20    → 列表
GET    /api/jobs/{job_id}                 → 详情
GET    /api/jobs/{job_id}/events          → SSE 事件流
DELETE /api/jobs/{job_id}                 → 取消/删除
```

### 9.2 Skill API

```
GET    /api/skills                         → skill 树
GET    /api/skills/{skill_id}              → 详情（skill.yaml 内容）
POST   /api/skills                         → 创建（空壳或模板）
PUT    /api/skills/{skill_id}              → 更新
DELETE /api/skills/{skill_id}              → 归档
POST   /api/skills/{skill_id}/activate     → draft → active（触发评估闸门）
GET    /api/skills/{skill_id}/training     → 训练记录（skill.training.yaml）
```

### 9.3 报告 API

```
GET    /api/reports/{vid}                  → 报告 JSON（v1 或 v2，按 schema_version）
GET    /r/{vid}                            → 报告 HTML 页面
```

### 9.4 聊天 API（M3 阶段）

```
POST   /api/chat                           → 创建对话 + 内部自动创建 analyze job
GET    /api/chat/{session_id}/events       → SSE 对话流
```

---

## 十、执行计划

### M0: 内核验证（2-3 周）

**目标：证明 1 个 skill 跑出的报告质量 ≥ 旧管线**

- [ ] 定义 `skill.yaml` schema + 加载器（继承合并逻辑）
- [ ] 编写全局 `_base/skill.yaml`
- [ ] 从现有管线经验提炼 `minecraft/解说/mikey-jj/skill.yaml`
- [ ] 实现 skill 分析执行器（加载 skill → 填充 prompt → 调 LLM → 解析输出 → 后端算分）
- [ ] 对接现有数据采集层（ingest + heatmap + cover + anchors）
- [ ] 搭建评估闸门脚本（holdout 集 + 自动指标）
- [ ] **关键交付：holdout 集上新 skill vs 旧 pipeline 的对比报告**
- [ ] 前端不动，不加新页面
- [ ] `_legacy_compat` 映射确保旧前端能渲染

**M0 通过标准：**
- 结构完整性 100%
- 证据可定位率 ≥ 80%
- 重跑稳定性 σ ≤ 1.0
- 人工盲评偏好率 ≥ 60%（3 人 × 5 视频）

### M1: 生产平替（2 周）

**准入：M0 通过**

- [ ] 实现内容分类识别器（channel + 标签 → skill 路由）
- [ ] 实现退化策略（信号缺失 / 路由未命中 / LLM 异常）
- [ ] 统一 Job 引擎（替代现有 task 系统）
- [ ] `/api/jobs` 接口 + SSE 进度
- [ ] `serve_settings.py` 增加新旧管线切换开关
- [ ] 报告页 `/r/{vid}` 增加 `schema_version` 判断，v2 走新渲染
- [ ] 生产环境灰度：新用户走 skill，旧用户走 pipeline

### M2: 炼化工坊（2-3 周）

**准入：M1 稳定运行 2 周**

- [ ] `/forge` 前端页面
- [ ] forge job 后端（批量采集 → LLM 提炼特征 → 生成 draft skill）
- [ ] 验证试跑 + 用户校准反馈循环
- [ ] skill 版本管理 + diff 查看
- [ ] 评估闸门集成（draft → active 必须过闸门）

### M3: 聊天前端（1-2 周）

**准入：M2 有 ≥ 3 个 active skill**

- [ ] `/chat` 页面
- [ ] 对话式交互（贴链接 → 自动分析 → 追问）
- [ ] 内部复用 Job 引擎，chat 只是带上下文的壳

---

## 十一、风险清单

| 风险 | 级别 | 缓解 |
|------|------|------|
| skill 分析质量不如旧管线 | P0 | M0 阶段用 holdout 集严格对比，不过不上线 |
| 前端渲染旧报告崩溃 | P0 | `_legacy_compat` 映射 + schema_version 双模渲染 |
| LLM 自证自己更好 | P1 | 评估闸门独立于 LLM，人工盲评为最终裁判 |
| skill 漂移 | P1 | 定期重跑 holdout 集，指标下降自动告警 |
| 路由误判 | P1 | 低置信度强制回退 + 路由正确率指标 |
| 时间估算过于乐观 | P2 | M0 不做任何前端，只验证内核 |
| skill.yaml 格式未来要拆 | P2 | 首版先一个文件跑通，M2 阶段再评估是否拆分 |
