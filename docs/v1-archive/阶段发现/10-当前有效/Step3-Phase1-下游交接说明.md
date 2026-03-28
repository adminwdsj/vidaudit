# Step 3 Phase 1 下游交接说明

> 更新时间：2026-03-20（最终版）
> 对应计划：`docs/plans/2026-03-20-step3-phase1-chief-editor-plan.md`
> **bench50 全量验证 50/50 PASS**

---

## 本次改了什么

Step 3 从"旧蒸馏器（d1-d6 加权 + 自行打分）"改成了**"主编顾问（沿用 ops v7 结论 + 输出可执行建议）"**。

核心变化：
1. Step 3 不再自行评分，所有分数直通 Step 1C (ops) v7 结论
2. 报告结构从数据罗列改为"5秒决策 → 30秒吸收 → 选读展开"的主编式报告
3. `<!--meta:-->` 标签由代码自动生成，不依赖 LLM 输出
4. 模型从 gpt-5.4 切换为 Claude-S46-F

### 改动文件清单

| 文件 | 改动性质 |
|---|---|
| `prompts/step3/distiller.md` | **完全重写** — 主编顾问角色、新结构、新写作原则 |
| `prompts/step3_5/common.md` | **完全重写** — 从"分数契约校验"改成"主编审美审校" |
| `prompts/step1_ops/common_v3.md` | **追加** — 末尾加了 `## 总编交接卡`（5 行摘要） |
| `pipeline.py` | **多处修改** — v7 直通、normalize 自动生成 meta、3.5 简化、schema 版本 |
| `lib/score_grading.py` | **重写 auto_fix** — 改用 v7 阈值表，同步修 scores.grade |
| `lib/llm_client.py` | 修复 `-F` 模型的 reasoning_effort 和 temperature 处理 |
| `audit-web/model-settings.json` | step3 主模型为 Claude-S46-F，兜底链改为 Claude-S-46 → Gemini-3-Flash-F |

### 没改的文件（需要下阶段处理）

| 文件 | 现状 | 建议 |
|---|---|---|
| `lib/db.py` | 仍读 `weighted / d2 / d3 / d6` | 当前兼容双写，暂不会断；后续可加 `G1-M2 / final_score` 列 |
| `serve_settings.py` | 仍读 `weighted / d2 / d3 / d6 / improvement_count` | 同上，兼容双写保底 |
| `scripts/build_run_summary.py` | 仍读 `improvement_count` | 类型已修正为 int，兼容 |
| `scripts/build_frontend_assets.py` | 未检查 | 需要确认是否有 d1/d1a/d1b 依赖 |
| `audit-web-astro/src/pages/r/[vid].astro` | 章节结构已迁到 Astro 详情页 | 当前由 Astro 详情页继续消费这些标题 |
| `serve_settings.py` | 默认静态根目录已切到 `audit-web-astro/dist` | 旧前端仅保留回退用途 |

---

## 新的 scores 标签结构

```json
{
  "G1": 7.5,
  "G2": 9.0,
  "B1": 5.5,
  "R1": 4.0,
  "M1": 6.5,
  "M2": 8.0,
  "final_score": 5.88,
  "grade": "B",
  "weighted": 5.88,
  "d2": 7.5,
  "d3": 9.0,
  "d6": 8.0
}
```

兼容映射规则：
- `weighted = final_score`
- `d2 = G1`
- `d3 = G2`
- `d6 = M2`

### 已废弃字段

以下字段不再由 Step 3 产出，下游如果还在读，会拿到 `null` 或缺失：

- `d1` / `d1a` / `d1b` / `d4` / `d5` / `d7`
- `A+` / `A-` / `B+` / `B-` / `C+` / `C-` / `SS` 评级档位

---

## meta 标签结构

**重要变更：meta 现在由代码自动生成**（`pipeline.py` 的 `_normalize_step3_report`），不再依赖 LLM 输出。

```json
{
  "score": "B",
  "audience": "...",
  "improvement_count": 3,
  "confidence": "高",
  "title_zh": "..."
}
```

---

## Step 3.5 / 3.6 / 3.7 职责

| 环节 | 旧职责 | 新职责 |
|---|---|---|
| 3.5 | d1-d6 公式校验 + 锚点偏离检查 | **主编审美审校**：一针见血 / 建议具体 / 数量克制 / 结构清晰 / 不越界 |
| 3.6 | 旧 weighted → grade 修正 | **v7 一致性修正**：final_score → grade，同步修 meta.score + scores.grade |
| 3.7 | 亮点深拆 heatmap 校准 | **保留不变**，校准后追加 normalize + auto_fix |

---

## 报告 schema 版本

`REPORT_SCHEMA_VERSION` 从 `1.0.0` → `1.1.0`

---

## bench50 全量验证结果

| 指标 | 数值 |
|---|---|
| 样本数 | 50 |
| 通过率 | **50/50 (100%)** |
| 主模型 | Claude-S46-F |
| Fallback | 0 次 |
| 并发 | 6 路 |
| 单个均耗 | ~135 秒 |
| 字数范围 | 4449-7161 字 |
| 总墙钟 | 1296 秒（21.6 分钟） |

详细报告：`docs/.sub_cache/step3_bench50_report.html`

### 现行口径说明（补充）

1. 这张 bench50 表反映的是 **2026-03-20 当时那一轮验证结果**，不是之后每次线上运行都必然 `Fallback = 0`。
2. 当前 Step3 现行配置仍以 `audit-web/model-settings.json` 为准：主模型 `Claude-S46-F`，兜底 `Claude-S-46` → `Gemini-3-Flash-F`。
3. 排障或验收时，**实际成功模型** 请看 `*.pipeline_metrics.json` 的 `stages.step3.used_model`，不要只看 `report.md` 头部或摘要里的配置模型字段。

---

## 下阶段建议

1. **前端重建时**：可以直接读 `G1-M2 + final_score + grade`，不再需要 `d1-d7` 系列
2. **DB 迁移时**：加 `final_score REAL` / `grade TEXT` 列，逐步废弃 `weighted` 列
3. **serve_settings.py**：确认 `/api/videos` 接口返回的 `weighted` 字段是否有外部消费者
4. **Step 3.5 可选升级**：当前主编审校是 LLM 驱动的，如果 WARN 率过高可以收紧 prompt 或加白名单
5. **总编交接卡**：如果 ops token 开销明显上涨，可以把交接卡改成代码提取而不是让 LLM 额外写
