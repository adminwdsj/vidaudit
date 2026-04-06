# 评级系统统一 + 主题修正 执行方案

> 日期：2026-03-30
> 目标：砍掉双轨评级，只留一套；新阈值落地；暗色主题从纯黑改深灰
> 状态：码农照着做，一步一验证，不要自由发挥

---

## 改动总览

三件事一起做，做完应该是：**一套评级（V7 公式 + 新阈值）、一个评分卡片、深灰主题**。

---

## 第 1 步：`score_grading.py` — 统一阈值 + 清理返回字段

### 1a. `auto_fix_score_grade` 函数（第 72-74 行）

**改前**：
```python
_GRADE_MAP = [
    (9.0, "SSS"), (7.5, "S"), (6.0, "A"),
    (4.5, "B"), (3.0, "C"),
]
```

**改后**：
```python
_GRADE_MAP = [
    (9.0, "SSS"), (8.2, "S"), (7.2, "A"),
    (5.5, "B"), (3.5, "C"),
]
```

### 1b. `compute_score_v7` 函数（第 257 行）

**改前**：
```python
for threshold, token in [(9.0, "SSS"), (7.5, "S"), (6.0, "A"), (4.5, "B"), (3.0, "C")]:
```

**改后**：
```python
for threshold, token in [(9.0, "SSS"), (8.2, "S"), (7.2, "A"), (5.5, "B"), (3.5, "C")]:
```

### 1c. `compute_score_v7` 返回值去掉 `_v7` 后缀（第 262-268 行）

**改前**：
```python
return {
    "final_score_v7": final,
    "grade_v7": grade,
    "v7_base": base,
    "v7_rhythm_adj": round(rhythm_adj, 3),
    "v7_burst": round(burst, 3),
    "v7_ceiling": ceiling,
}
```

**改后**：
```python
return {
    "final_score": final,
    "grade": grade,
    "base": base,
    "rhythm_adj": round(rhythm_adj, 3),
    "burst": round(burst, 3),
    "ceiling": ceiling,
}
```

### 1d. `compute_score_v7` 第 230 行空返回也改

**改前**：
```python
return {"final_score_v7": None, "grade_v7": ""}
```

**改后**：
```python
return {"final_score": None, "grade": ""}
```

---

## 第 2 步：`pipeline.py` — 砍掉双轨，只用 V7

### 2a. `_compute_v7_grade` 函数（第 502-515 行）

阈值改成新的：

**改前**：
```python
for threshold, token in [(9.0, "SSS"), (7.5, "S"), (6.0, "A"), (4.5, "B"), (3.0, "C")]:
```

**改后**：
```python
for threshold, token in [(9.0, "SSS"), (8.2, "S"), (7.2, "A"), (5.5, "B"), (3.5, "C")]:
```

### 2b. `_normalize_distill_report` 函数（第 642-679 行）

砍掉 V6/V7 双轨逻辑，只用 `compute_score_v7` 的结果。

**改前（第 662-670 行）**：
```python
        v7 = compute_score_v7(scores)
        if v7.get("final_score_v7") is not None:
            scores_obj["final_score_v7"] = v7["final_score_v7"]
            scores_obj["grade_v7"] = v7["grade_v7"]
            scores_obj["v7_base"] = v7.get("v7_base")
            scores_obj["v7_rhythm_adj"] = v7.get("v7_rhythm_adj")
            scores_obj["v7_burst"] = v7.get("v7_burst")
            scores_obj["v7_ceiling"] = v7.get("v7_ceiling")
```

**改后**：
```python
        v7 = compute_score_v7(scores)
        if v7.get("final_score") is not None:
            # V7 结果覆盖主评分，不再双轨
            final_score = v7["final_score"]
            score_token = v7["grade"]
            scores_payload["final_score"] = final_score
            scores_payload["grade"] = score_token
            scores_payload["weighted"] = final_score
```

### 2c. 砍掉 `scores_obj` 里的 `_v7` 字段（第 665-670 行和第 678 行）

**删除所有**：
- `scores_obj["final_score_v7"]`
- `scores_obj["grade_v7"]`
- `scores_obj["v7_base"]`
- `scores_obj["v7_rhythm_adj"]`
- `scores_obj["v7_burst"]`
- `scores_obj["v7_ceiling"]`

**第 678 行**也删掉 `"final_score_v7": None, "grade_v7": ""`。

### 2d. `report_summary` 输出（第 1899-1900 行）

**删除**：
```python
"final_score_v7": report_scores.get("final_score_v7"),
"grade_v7": report_scores.get("grade_v7"),
```

`report_summary.json` 里只保留 `score` / `weighted` / `scores.final_score` / `scores.grade`，不再有 `_v7` 后缀的任何字段。

---

## 第 3 步：`report-types.ts` — 砍掉 V7 类型

### 第 171-172 行

**删除**：
```typescript
final_score_v7?: number | null;
grade_v7?: string;
```

`ReportSummaryData` 里不再有 `_v7` 字段。

---

## 第 4 步：`pages/r/[vid].astro` — 砍掉双卡片

### 4a. 删掉 V7 变量（第 30-31 行）

**删除**：
```javascript
const scoreV7 = data.summary.final_score_v7 ?? data.summary.scores?.final_score_v7 ?? null;
const gradeV7 = data.summary.grade_v7 ?? data.summary.scores?.grade_v7 ?? '';
```

### 4b. 评分区块（约第 127-145 行）

**改前**（两个卡片 + 解释文字）：
```html
<p class="detail-score-forecast__desc">当前报告会同时展示"主评分"和"V7 参考评级"。主评分代表本次正式结论，V7 用来模拟更保守的新分级口径...</p>

<div class="detail-score-card detail-score-card--primary">
  <span class="detail-score-card__label">主评分（正式结论）</span>
  ...
</div>

<div class="detail-score-card detail-score-card--muted">
  <span class="detail-score-card__label">V7 参考评级（校准口径）</span>
  ...
</div>
```

**改后**（一个卡片，无解释废话）：
```html
<p class="detail-score-forecast__desc">基于七维诊断量化的综合评级。</p>

<div class="detail-score-card detail-score-card--primary">
  <span class="detail-score-card__label">综合评级</span>
  <div class="detail-score-card__value">{data.summary.score || '—'}</div>
  <div class="detail-score-card__sub">{primaryScore} 分</div>
</div>
```

删掉第二个 `detail-score-card--muted` 卡片。

### 4c. 评分逻辑说明（约第 76-78 行）

**改前**：
```javascript
const scoringLogicNotes = [
  '当前评分已升级成 7 维诊断量化：G1 / G2 / B1 / L1 / R1 / M1 / M2。',
  ...
  'R1 负责节奏修正，M1 / M2 决定爆发系数，V7 参考评级用于模拟更保守的校准口径。',
];
```

**改后**：
```javascript
const scoringLogicNotes = [
  '评分基于 7 维诊断量化：G1(吸附力) / G2(门槛) / B1(回报力) / L1(台词引导力) / R1(节奏) / M1(沉浸) / M2(社交弹药)。',
  'B1 与 L1 共同构成底盘分，R1 调节节奏修正，M1 / M2 决定爆发加成。',
  '评级阈值：SSS ≥ 9.0 / S ≥ 8.2 / A ≥ 7.2 / B ≥ 5.5 / C ≥ 3.5 / D < 3.5。',
];
```

---

## 第 5 步：`global.css` — 暗色主题从纯黑改深灰

### 5a. `:root` 变量（第 5-9 行）

**改前**：
```css
--surface: #0a0a0a;
--surface-dim: #050505;
--surface-card: rgba(24, 24, 27, 0.5);
--surface-card-hover: rgba(39, 39, 42, 0.3);
--page-bg: #0a0a0a;
```

**改后**：
```css
--surface: #1a1a1e;
--surface-dim: #141416;
--surface-card: rgba(30, 30, 35, 0.6);
--surface-card-hover: rgba(45, 45, 50, 0.4);
--page-bg: #1a1a1e;
```

### 5b. 全局替换 6 个文件中的 46 处硬编码暗色值

用以下替换规则：

| 旧值 | 替换为 |
|------|--------|
| `rgba(24, 24, 27, ...)` | `var(--surface-card)` 或具体场景用 `color-mix(in srgb, var(--surface) XX%, transparent)` |
| `rgba(39, 39, 42, ...)` | `var(--surface-card-hover)` 或 `var(--border)` |
| `#27272a` | `var(--border)` |
| `#18181b` | `var(--surface-dim)` |

涉及文件（按硬编码数量排序）：

1. `styles/global.css` — 13 处
2. `islands/SubtitlePanel.svelte` — 7 处
3. `islands/ReportCardSvelte.svelte` — 7 处
4. `islands/ReportRowSvelte.svelte` — 4 处
5. `islands/ChapterNav.svelte` — 3 处
6. `components/KpiBar.astro` — 2 处

**每个文件逐个替换，不要用全局正则盲替**——不同场景（背景/边框/阴影）用的变量不同。

---

## 第 6 步：更新测试

`tests/test_score_v7.py` — 所有断言里的 `grade_v7` 改成 `grade`，`final_score_v7` 改成 `final_score`。

同时按新阈值调整预期值。需要重算的 case：

| case | 旧预期 | 新阈值下预期 |
|------|--------|------------|
| `test_high_all_around` | `grade_v7 == "S"` | 算一下：B1=8,L1=8 → base=8.0, R1=8 → adj=+0.3, burst=0.6 → raw=8.9 → **S**（≥8.2）✅ 不变 |
| `test_high_base_low_burst` | `grade_v7 == "A"` | base=7.0, adj=+0.3, burst=0 → raw=7.3 → **A**（≥7.2）✅ 不变 |
| `test_high_base_no_burst_stays_high` | `grade_v7 == "S"`, `final=8.0` | 8.0 → 新阈值 S≥8.2 → **A** ⚠️ 要改 |
| `test_low_base_high_burst_capped` | `grade_v7 == "A"` | 需重算，可能变 B |
| `test_gate_below_3_hard_cap` | `grade_v7 == "B"` | ceiling=4.5 → 新阈值 B≥5.5 → **C** ⚠️ 要改 |

**具体做法**：改完阈值后，先跑 `pytest`，看哪些 case 失败，再根据实际计算结果调整断言。不要猜。

---

## 第 7 步：验证

```bash
# 1. 测试通过
python3 -m pytest VidAudit/tests

# 2. 回归通过（注意：回归样本的预期评级会变）
python3 VidAudit/scripts/regression_check.py

# 3. 跑偏离分析看新分布
python3 VidAudit/scripts/score_drift_report.py

# 4. 刷新前端
python3 VidAudit/scripts/build_frontend_assets.py
npm --prefix VidAudit/audit-web-astro run build

# 5. 目视检查
# - 详情页只有一个评级卡片
# - 暗色模式是深灰不是纯黑
# - 浅色模式切换后无残留黑色块
```

---

## 不要做的事

1. **不要保留 `final_score_v7` / `grade_v7` 字段**——哪怕是"兼容"也不留，干净砍掉
2. **不要在前端加"旧评级 vs 新评级"对比**——用户只需要看到一个评级
3. **不要改 `_extract_scoring_v7_context` 的函数名**——这个名字虽然带 v7 但它是"从评分输出提取上下文"的意思，改名会导致大面积改动，收益不大
4. **不要用正则全局替换颜色值**——手动逐处确认替换目标变量
5. **不要改 `regression_check.py` 里的检查逻辑**——只改预期值，检查逻辑不动
