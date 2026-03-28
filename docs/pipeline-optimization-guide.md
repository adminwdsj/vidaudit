# Pipeline 优化指南 — 供 Agent 执行的改造手册

> 创建日期：2026-03-12
> 状态：待执行
> 范围：pipeline.py + lib/ + prompts/ + scripts/ + audit-web/
> 前置阅读：`docs/design-audit-report.md`（架构审计报告）

---

## 目录

1. [现状基线](#一现状基线)
2. [精彩段落对齐热力图（核心攻关）](#二精彩段落对齐热力图核心攻关)
3. [Pipeline 流程优化](#三pipeline-流程优化)
4. [前端模块化重构](#四前端模块化重构)
5. [执行顺序与验收标准](#五执行顺序与验收标准)

---

## 一、现状基线

### 1.1 架构概览

```
三角架构 v1 流程：

Step 0   翻译（确保中文字幕）
Step 0.5 分镜标注（纯文本模式专用）
Step 0.8 锚点预计算（heatmap → Hook/情绪/回报密度基准分）
  ┌──────────────────────────────────┐
  │ Step 1 三角并行                   │
  │  1A 编剧分析（只看字幕）           │
  │  1B 数据分析（只看 heatmap）       │
  │  1C 封面分析（只看缩略图）         │
  └──────────────┬───────────────────┘
Step 1C-ops 运营汇总（编剧+数据+封面 → 6维评分）
Step 3   蒸馏（三份材料 → 教育型报告）
Step 3.5 自审（独立模型复核）
Step 3.6 评级修正（程序化一致性修复）
```

### 1.2 关键指标基线

| 指标 | 当前值 | 目标值 | 数据来源 |
|------|--------|--------|---------|
| 精彩段落命中率 | ~33% (F1) | ≥85% (可预测类型) | `guidelines/05-backlog.md` |
| 精彩段落覆盖率 | ~36% | ≥80% | `scripts/heatmap_calibrate.py` |
| 纯文本模式锚点置信度 | 0.3（无效） | ≥0.6 | `lib/anchor_scores.py` |
| 运营 user_msg 长度 | ~10K 字 | ≤5K 字 | `pipeline.py:_build_ops_user_msg` |
| 蒸馏 user_msg 长度 | ~15K 字 | ≤8K 字 | `pipeline.py:step3_distill` |
| report-list.js 行数 | 5395 行 | ≤800 行/模块 | 前端 |

### 1.3 关键文件索引

| 文件 | 职责 | 行数 |
|------|------|------|
| `pipeline.py` | 主编排 + 阶段注册 | 1386 |
| `lib/llm_client.py` | LLM 调用 + prompt 加载 + 模型路由 | 930 |
| `lib/anchor_scores.py` | 锚点分预计算 | 163 |
| `lib/heatmap.py` | 热力图解析 + 冷区检测 + 摘要生成 | 330 |
| `lib/cover_analysis.py` | 封面结构指标 + 视觉模型分析 | 222 |
| `lib/score_grading.py` | 评分自动修正 + 偏离告警 | 194 |
| `scripts/heatmap_calibrate.py` | 精彩段落 vs heatmap 校准工具 | 356 |
| `prompts/step1_story/common.md` | 编剧分析提示词 | 109 |
| `prompts/step1_data/common.md` | 数据分析提示词 | 48 |
| `prompts/step1_ops/common.md` | 运营汇总提示词 | 96 |
| `prompts/step3/distiller.md` | 蒸馏提示词 | 215 |
| `prompts/step3_5/common.md` | 自审提示词 | 107 |
| `audit-web-astro/src/` | Astro + Svelte 前端结构（列表 / 详情 / 对比 / 设置） | 当前主前端 |

---

## 二、精彩段落对齐热力图（核心攻关）

### 2.1 问题诊断

**根因：模型标的是"叙事转折点"，观众重播的是"情绪爆发点+结局揭晓"。**

这是两个不同的认知框架：

| 模型视角 | 观众行为 | 对齐程度 |
|---------|---------|---------|
| 铺垫→反转（叙事转折） | 不重播铺垫，只重播反转爆发的瞬间 | ❌ 模型标了整段，观众只看高潮秒 |
| 结局揭晓（承诺兑现） | 疯狂重播结局 | ✅ 对齐 |
| 搞笑翻车（小回报） | 重播频率极高 | ⚠️ 模型不认为是"精彩段落"但观众爱看 |
| 精彩施工/建造过程 | 不重播过程，只看成品 | ❌ 完全错位 |
| 视觉/BGM 高潮 | 重播 | ❌ 纯字幕无法感知 |

**纯字幕分析的理论天花板约 40-50%。** 要突破需引入观众行为数据作为训练信号。

### 2.2 改造计划（5 个阶段）

---

#### Phase 0: 概念拆分 — 重新定义"精彩段落"

**改什么：** `prompts/step1_story/common.md` 第 61-66 行

**当前定义：**
> "从逐段解说中挑出最让观众激动的3-5个段落"

**改为两个独立标签：**

```markdown
**3）叙事关键点（创作者视角）**
从逐段解说中挑出对故事结构不可或缺的3-5个节点。
标注标准：去掉这个节点故事就讲不通了。

**4）重播热点预测（观众行为视角）**
预测观众会反复重播的片段（3-5个）。
判断标准——观众重播的是"爽的瞬间"而非"好的段落"：

什么会被重播（按优先级）：
1. 😂 搞笑翻车/意外时刻 — 短、独立、看一遍还想看
2. 😱 视觉/听觉爆发点 — 爆炸、惊吓、BGM 高潮落点
3. 🎯 结局/答案揭晓 — 悬念解开的那几秒
4. 🗣️ 名场面/金句 — 可截图可传播的画面或台词
5. 😭 情绪极值点 — 哭、笑、害怕到顶点的瞬间
6. 🤔 互动邀请 — 创作者直接问观众问题、投票

什么不会被重播（哪怕叙事上很重要）：
- ❌ 铺垫/建设过程（哪怕很精彩的铺垫）
- ❌ 信息密度高但情绪平淡的解说
- ❌ "我觉得有趣但观众不会暂停回看"的段落
- ❌ 超过2分钟的长段落（观众重播的是"瞬间"不是"段落"）

每个重播热点标注：
- 时间范围（尽量精确到15-60秒的短区间）
- 重播类型（上述6类中选1个）
- 置信度：高（几乎确定会重播）/ 中（可能重播）/ 低（不太确定）
- 预估 heatmap 表现：该段的互动热度会是全片 Top3 / Top5 / 普通
```

**同步改 `prompts/step1_ops/common.md`：** 运营的"亮点原理拆解"应基于"重播热点"而非"叙事关键点"。

**同步改 `prompts/step3/distiller.md`：** 蒸馏的"亮点深拆"章节应优先收录"重播热点"，叙事关键点降级为上下文引用。

**验收标准：** 修改后跑 3 个已知高 F1 视频（如 `-7AhPzV6yi8`），确认报告中"重播热点"标签存在且格式正确。

---

#### Phase 1: Few-Shot 样本注入

**改什么：** `lib/llm_client.py` 的 `load_prompt()` + 新文件 `lib/few_shot_highlights.py`

**原理：** 从校准数据中提取 F1 最高的视频作为正例/反例，动态注入编剧 prompt。

**实现步骤：**

1. **新建 `lib/few_shot_highlights.py`：**

```python
"""从校准数据中构建 Few-Shot 示例，注入编剧 prompt。"""

import json
from pathlib import Path

CALIBRATION_PATH = Path(__file__).parent.parent / "audit-web" / "reports" / "heatmap-calibration.json"

def _fmt_ts(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    return f"{m:02d}:{s:02d}"

def build_few_shot_block(top_k: int = 3, max_hits_per_video: int = 4) -> str:
    """返回可直接拼接到 prompt 末尾的 Few-Shot 文本块。"""
    if not CALIBRATION_PATH.exists():
        return ""
    
    try:
        data = json.loads(CALIBRATION_PATH.read_text("utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    
    # 只选有足够数据的视频，按 F1 降序
    candidates = [v for v in data if v.get("f1", 0) > 0.4 and v.get("num_highlights", 0) >= 3]
    candidates.sort(key=lambda x: x["f1"], reverse=True)
    best = candidates[:top_k]
    
    if not best:
        return ""
    
    lines = [
        "",
        "【参考：以下是命中率>80%的精彩段落示例，你的预测应对标 ✅ 类型】",
    ]
    
    for v in best:
        lines.append(f"\n视频《{v['title'][:40]}》(F1={v['f1']:.0%}):")
        hits_shown = 0
        for h in v.get("hits", []):
            if hits_shown >= max_hits_per_video:
                break
            ts = f"[{_fmt_ts(h['start'])}-{_fmt_ts(h['end'])}]"
            hm = h.get("heatmap_value", 0)
            title = h.get("title", "")[:35]
            if h.get("hit"):
                lines.append(f"  ✅ {ts} heatmap={hm:.2f} | {title} ← 观众确实重播")
                hits_shown += 1
            else:
                lines.append(f"  ❌ {ts} heatmap={hm:.2f} | {title} ← 叙事重要但观众不重播")
                hits_shown += 1
    
    lines.append("")
    lines.append("你标的"重播热点"应该命中 ✅ 类型。如果你想标的段落更像 ❌ 类型，请降低置信度或不标。")
    
    return "\n".join(lines)
```

2. **修改 `pipeline.py` 的 `step1_triangle()` 函数：** 在构建 `story_prompt` 后拼接 Few-Shot：

```python
from lib.few_shot_highlights import build_few_shot_block

# 在 step1_triangle 中，story_prompt 构建之后：
few_shot = build_few_shot_block(top_k=3)
if few_shot:
    story_prompt = story_prompt + "\n" + few_shot
```

**验收标准：** 
- `build_few_shot_block()` 对当前校准数据能生成 ≥1 个视频的示例
- 编剧 prompt 长度增加 < 800 字
- 跑 3 个视频确认命中率提升（期望 F1 从 33% → 50%+）

---

#### Phase 2: 校准反馈循环（Step 3.7）

**改什么：** `pipeline.py` 主流程，在 Step 3.6 之后新增 Step 3.7

**原理：** 报告生成后，立刻用 heatmap 校准精彩段落。如果命中率 < 70%，把 miss/uncovered 信息喂回 LLM 做一次定向修正。

**实现步骤：**

1. **在 `pipeline.py` 的 `STAGE_REGISTRY` 中添加：**

```python
{"key": "step3_7",  "label": "精彩段落校准", "depends_on": ["step3_6"], "parallel_group": None},
```

2. **新建校准修正函数：**

```python
def step3_7_highlight_calibration(
    vid: str,
    report: str,
    meta: dict,
    metrics_sink: dict | None = None,
) -> str:
    """精彩段落 vs heatmap 校准。命中率不足时自动修正。"""
    if vid.startswith("txt_"):
        return report  # 纯文本无 heatmap，跳过
    
    from scripts.heatmap_calibrate import calibrate_video, extract_highlights
    
    cal = calibrate_video(vid)
    if cal is None:
        return report  # 无校准数据，跳过
    
    hit_rate = cal.get("hit_rate", 0)
    if hit_rate >= 0.7:
        print(f"    ✅ 精彩段落命中率 {hit_rate:.0%}，无需修正", flush=True)
        return report
    
    # 收集 miss 和 uncovered 信息
    misses = [h for h in cal.get("hits", []) if not h.get("hit")]
    
    # 找 heatmap 高峰但报告没覆盖的段落
    peaks = [p for p in cal.get("heatmap", []) 
             if p.get("value", 0) > 0.35 and p.get("start_time", 0) > 30]
    highlights = extract_highlights(report)
    uncovered = []
    for p in peaks:
        covered = False
        for hl in highlights:
            if abs(p["start_time"] - hl["start"]) < 30 or abs(p["end_time"] - hl["end"]) < 30:
                covered = True
                break
        if not covered:
            uncovered.append(p)
    uncovered = sorted(uncovered, key=lambda x: x["value"], reverse=True)[:5]
    
    if not misses and not uncovered:
        return report
    
    # 构建修正指令
    correction_parts = [
        f"精彩段落命中率仅 {hit_rate:.0%}，需要修正亮点深拆章节。\n",
    ]
    
    if misses:
        correction_parts.append("你标为精彩但观众没有重播的（误报，考虑移除或降级）：")
        for h in misses[:5]:
            m1, s1 = divmod(int(h["start"]), 60)
            m2, s2 = divmod(int(h["end"]), 60)
            correction_parts.append(
                f"  - [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={h['heatmap_value']:.2f} | {h.get('title','')[:30]}"
            )
    
    if uncovered:
        correction_parts.append("\n观众疯狂重播但你没标的（漏报，考虑新增）：")
        for p in uncovered:
            m1, s1 = divmod(int(p["start_time"]), 60)
            m2, s2 = divmod(int(p.get("end_time", p["start_time"] + 30)), 60)
            correction_parts.append(
                f"  - [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={p['value']:.2f}"
            )
    
    correction_parts.append("\n请只修正"亮点深拆"章节中的段落选择，其余章节保持不变。")
    correction_text = "\n".join(correction_parts)
    
    # 用蒸馏模型做定向修正
    stages = _resolve_models()
    s3_candidates = stages["step3"]
    s3_primary = s3_candidates[0]
    s3_model = str(s3_primary.get("model") or "")
    
    user_msg = f"## 待修正报告\n\n{report}\n\n---\n\n## 校准反馈\n\n{correction_text}"
    system_prompt = (
        "你是精彩段落校准员。根据 heatmap 校准反馈，修正报告中的"亮点深拆"章节。\n"
        "规则：\n"
        "1. 只修改"亮点深拆"章节的段落选择，其余所有章节原样保留\n"
        "2. 移除误报的段落（观众不重播的）\n"
        "3. 新增漏报的段落（观众重播但你没标的），用报告已有的上下文推断内容\n"
        "4. 输出完整报告（不能只输出修改的部分）"
    )
    
    t0 = time.time()
    out, elapsed, usage = llm_chat(
        s3_model, system_prompt, user_msg,
        max_tokens=6500, temperature=0.1, timeout=180,
        base_url=s3_primary.get("base_url"), api_key=s3_primary.get("api_key"),
        candidates=s3_candidates,
        min_result_len=1600,
    )
    _record_stage_metric(metrics_sink, "step3_7", sec=elapsed,
                         tokens=usage.get("total_tokens", "?"), usage=usage)
    
    # 验证修正后的报告仍然完整
    if "## 总评总览" in out and "## 亮点深拆" in out and "<!--meta:" in out:
        print(f"    🎯 Step3.7 精彩段落已校准 | {elapsed:.1f}s", flush=True)
        return out
    else:
        print(f"    ⚠ Step3.7 修正后报告不完整，保留原报告", flush=True)
        return report
```

3. **在 `run_pipeline()` 的 Step 3.6 之后调用：**

```python
# Step 3.7: 精彩段落校准（仅视频模式）
if not is_text_vid:
    _emit_progress("step3.7", 97, "Step 3.7: 精彩段落校准")
    print("  🎯 Step 3.7: 精彩段落校准...", flush=True)
    report = step3_7_highlight_calibration(vid, report, meta, metrics_sink=stage_metrics)
```

**验收标准：**
- 视频模式下 Step 3.7 正常触发
- 命中率 < 70% 的视频触发修正，修正后 F1 提升 ≥ 15pp
- 命中率 ≥ 70% 的视频不触发修正（无额外 API 消耗）
- 纯文本模式跳过

---

#### Phase 3: 扩大样本 + 失败模式分析

**改什么：** `scripts/heatmap_calibrate.py` 增强分析能力

**实现步骤：**

1. **在 `calibrate_video()` 返回中增加失败模式分类：**

```python
def classify_failure_mode(hits: list, peaks: list, meta: dict) -> str:
    """分类精彩段落预测失败模式。"""
    if not hits:
        return "no_predictions"
    
    misses = [h for h in hits if not h["hit"]]
    if not misses:
        return "none"  # 全部命中
    
    # 模式1：前半段扎堆，后半段漏标
    duration = meta.get("duration", 0)
    if duration > 0:
        miss_positions = [h["start"] / duration for h in misses]
        if all(p > 0.6 for p in miss_positions):
            return "late_segment_bias"  # 模型只标了前半段
    
    # 模式2：标了铺垫型段落
    miss_hm_values = [h.get("heatmap_value", 0) for h in misses]
    if all(v < 0.1 for v in miss_hm_values):
        return "narrative_vs_replay"  # 叙事重要但观众不重播
    
    # 模式3：未覆盖的高峰集中在结尾
    uncovered_peaks = []
    for p in peaks:
        covered = any(
            abs(p["start_time"] - h["start"]) < 30
            for h in hits if h["hit"]
        )
        if not covered:
            uncovered_peaks.append(p)
    
    if uncovered_peaks and all(
        p["start_time"] > duration * 0.8 for p in uncovered_peaks
    ):
        return "ending_miss"  # 结局高峰漏标
    
    return "mixed"  # 混合类型
```

2. **在 `calibrate_video()` 返回值中增加：**

```python
result["failure_mode"] = classify_failure_mode(hits, peaks, meta)
result["predictability"] = "high" if f1 >= 0.6 else ("medium" if f1 >= 0.3 else "low")
```

3. **新增汇总分析脚本 `scripts/analyze_calibration_failures.py`：**

该脚本应：
- 按 failure_mode 分组统计
- 对每种失败模式给出 prompt 优化建议
- 输出可直接注入 prompt 的修正规则

**验收标准：**
- 校准报告包含 `failure_mode` 字段
- 每种失败模式的视频数量和占比清晰
- 至少覆盖 30+ 视频的校准数据

---

#### Phase 4: 轻量级重播概率分类器

**前置条件：** 50+ 视频的校准数据

**改什么：** 新建 `lib/replay_predictor.py`

**设计：**

```python
"""轻量级重播概率预测器 — 给每个段落一个"观众重播概率"分数。

输入特征（每个字幕段落一行）：
- 文本特征：
  - 情绪词密度（感叹号、语气词、大写比例）
  - 对话 vs 叙述比例
  - 段落字数（越短越可能是"瞬间"）
  - 问句密度（互动邀请信号）
- 位置特征：
  - 段落在视频中的相对位置（0-1）
  - 距离最近的叙事转折点的距离
- 上下文特征：
  - 前后段落的情绪变化梯度（越大越可能是爆发点）
  - 是否紧跟铺垫段之后（铺垫→爆发模式）

标签：heatmap value > 0.35 在该段 ±15秒内 → 1, else → 0

模型：sklearn LogisticRegression 或 XGBoost
  - 不用深度学习，样本量不够
  - 模型文件 < 1MB
  - 推理 < 10ms/段落

使用方式：
  在 step1_story 的 user_msg 中注入每个段落的"预测重播概率"：
  
  ## 各段落预测重播概率（供参考）
  - [00:00-00:15] p=0.82 ← 很可能被重播
  - [00:15-02:30] p=0.12 ← 不太会被重播
  - [02:30-03:05] p=0.91 ← 很可能被重播
  ...
"""
```

**训练流程：**

1. 从 `heatmap-calibration.json` 提取所有段落（正例/负例）
2. 从对应的 `.report.md` 提取字幕文本
3. 构建特征矩阵
4. 训练 + 5-fold 交叉验证
5. 保存模型到 `data/replay_predictor.pkl`

**集成方式：**

```python
# 在 pipeline.py step1_triangle() 中
from lib.replay_predictor import predict_replay_probabilities

# 如果模型存在，给编剧的 user_msg 注入预测概率
replay_probs = predict_replay_probabilities(vid, sub_text)
if replay_probs:
    story_user += "\n\n" + format_replay_predictions(replay_probs)
```

**验收标准：**
- 分类器 AUC ≥ 0.75（交叉验证）
- 注入预测后 F1 提升 ≥ 10pp
- 推理延迟 < 100ms / 视频

---

### 2.3 不可预测类型的处理

有些视频从纯字幕无法达到高命中率，需要标记而非强行追求：

| 类型 | 为什么不可预测 | 处理方式 |
|------|-------------|---------|
| 音乐/节奏驱动 | 重播热点由 BGM 高潮决定，字幕无信息 | 标记 `predictability: low` |
| 纯视觉创作（LEGO/绘画） | 重播热点在成品展示，字幕是旁白 | 标记 `predictability: low` |
| 无对白的动画/游戏录屏 | 字幕极少，无文本信号 | 标记 `predictability: low` |

**前端处理：** `predictability: low` 的视频不显示命中率 badge，避免误导用户。

在 `scripts/heatmap_calibrate.py` 中增加：

```python
def detect_predictability(vid, meta, report):
    """判断该视频的精彩段落是否可从字幕预测。"""
    # 字幕太短 → 可能是无对白视频
    sub_path = CACHE_DIR / f"{vid}.zh.txt"
    if sub_path.exists():
        sub_text = sub_path.read_text("utf-8")
        if len(sub_text.strip()) < 500:
            return "low", "字幕过短（<500字），文本信号不足"
    
    # 历史校准 F1 < 0.2 且已尝试过 Few-Shot → 标记为不可预测
    # （需要在校准数据中记录是否已应用 Few-Shot）
    
    return "high", ""
```

---

## 三、Pipeline 流程优化

### 3.1 运营输入瘦身

**问题：** `_build_ops_user_msg()` 把编剧全文 + 数据全文 + 封面全文直接拼接，~10K 字。模型容易在长上下文中遗漏关键信息。

**改什么：** `pipeline.py` 的 `_build_ops_user_msg()` 和新增 `lib/summary_extractor.py`

**方案：** 在传入运营之前，对编剧和数据输出做结构化摘要提取（程序化，不需要 LLM）。

```python
# lib/summary_extractor.py

import re

def extract_story_summary(story_output: str) -> str:
    """从编剧输出中提取结构化摘要，供运营快速消费。"""
    sections = {
        "故事骨架": "",
        "精彩段落": "",       # 改为"重播热点"后更新此 key
        "问题段落": "",
        "承诺兑现": "",
        "叙事结构类型": "",
        "台词金句": "",
    }
    
    for key in sections:
        pattern = rf'\*\*\d+）{key}.*?\*\*\s*\n(.*?)(?=\*\*\d+）|\Z)'
        m = re.search(pattern, story_output, re.DOTALL)
        if m:
            sections[key] = m.group(1).strip()
    
    lines = ["## 编剧分析摘要"]
    for key, content in sections.items():
        if content:
            # 只保留前 300 字
            truncated = content[:300] + ("..." if len(content) > 300 else "")
            lines.append(f"\n### {key}\n{truncated}")
    
    return "\n".join(lines)


def extract_data_summary(data_output: str) -> str:
    """从数据分析输出中提取结构化摘要。"""
    lines = ["## 数据分析摘要"]
    
    # 提取曲线类型
    m = re.search(r'曲线类型[：:]\s*(.+)', data_output)
    if m:
        lines.append(f"- 曲线类型: {m.group(1).strip()}")
    
    # 提取冷区信息
    m = re.search(r'冷区总时长.*?(\d+)', data_output)
    if m:
        lines.append(f"- 冷区总时长: {m.group(1)}秒")
    
    # 提取热门片段（只取前5个）
    hot_matches = re.findall(r'\[(\d{2}:\d{2})-(\d{2}:\d{2})\]\s*value=(\d+\.\d+)', data_output)
    if hot_matches:
        lines.append("- 热门片段:")
        for start, end, val in hot_matches[:5]:
            lines.append(f"  - [{start}-{end}] value={val}")
    
    # 提取锚点校验结论
    m = re.search(r'锚点.*?校验(.*?)(?=\*\*\d+）|\Z)', data_output, re.DOTALL)
    if m:
        lines.append(f"- 锚点校验: {m.group(1).strip()[:200]}")
    
    return "\n".join(lines)
```

**修改 `_build_ops_user_msg()`：**

```python
def _build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors):
    story_summary = extract_story_summary(story_out)
    data_summary = extract_data_summary(data_out)
    
    parts = [
        f"## 视频信息\n- 标题: {title}\n- 时长: {format_duration(dur)}\n- 播放量: {views}\n",
        f"\n{anchor_text}\n",
        f"\n{story_summary}\n",   # 摘要而非全文
        f"\n{data_summary}\n",    # 摘要而非全文
    ]
    if cover_out:
        parts.append(f"\n## 封面分析\n\n{cover_out}\n")  # 封面较短，可保留全文
    return "".join(parts)
```

**验收标准：**
- 运营 user_msg 从 ~10K 字降到 ≤5K 字
- 运营输出的6维评分与全文输入版本偏差 ≤ 0.5 分/维度
- 自审 PASS 率不下降

### 3.2 蒸馏去重

**问题：** Step 3 user_msg 包含锚点 + heatmap + 编剧全文 + 数据全文 + 运营全文 + 封面全文。运营本身已是前三者的综合，重复读取浪费 token 且可能引入矛盾。

**改什么：** `pipeline.py` 的 `step3_distill()` 的 `user_parts` 构建逻辑

**方案：** 蒸馏只读运营输出 + 锚点分 + heatmap 摘要，不重读编剧/数据原始材料。

```python
# 修改 step3_distill 的 user_parts：
user_parts = [
    f"## 视频: {title}\n",
    f"\n{anchor_text}\n",
    f"\n## 热力图数据（YouTube观众互动）\n\n{heatmap_summary}\n",
    f"\n---\n\n## 运营综合分析（已整合编剧+数据+封面三方分析）\n\n{ops_out}\n",
]
if cover_out:
    user_parts.append(f"\n## 封面分析（原始）\n\n{cover_out}\n")
# 不再传 story_out 和 data_out
```

**验收标准：**
- 蒸馏 user_msg 从 ~15K 字降到 ≤8K 字
- API 成本降低约 40%
- 蒸馏报告质量不下降（自审 PASS 率持平或提升）

### 3.3 纯文本模式替代锚点

**问题：** 纯文本模式锚点全部给默认 6.0 + 置信度 0.3，锚点约束失效，LLM 可随意打分。

**改什么：** `lib/anchor_scores.py` 的纯文本分支

**方案：** 用文本结构特征计算替代锚点。

```python
# 在 compute_anchor_scores 的 is_text 分支中：
if is_text:
    scene_path = CACHE_DIR / f"{vid}.scene.txt"
    if scene_path.exists():
        scene_text = scene_path.read_text(encoding="utf-8")
        scene_count = len(re.findall(r'\[S\d+\]', scene_text))
        total_chars = len(scene_text.strip())
        
        # 回报密度：每分镜平均字数越少 → 节奏越快 → 回报密度越高
        avg_chars_per_scene = total_chars / max(scene_count, 1)
        if avg_chars_per_scene < 100:
            d5 = 7.5  # 节奏快
            d5_reason = f"平均每分镜{avg_chars_per_scene:.0f}字，节奏偏快"
        elif avg_chars_per_scene < 200:
            d5 = 6.0
            d5_reason = f"平均每分镜{avg_chars_per_scene:.0f}字，节奏适中"
        else:
            d5 = 4.5
            d5_reason = f"平均每分镜{avg_chars_per_scene:.0f}字，节奏偏慢"
        
        # 钩子：第一个分镜的字数和内容特征
        first_scene_match = re.search(r'\[S01\](.*?)(?=\[S\d+\]|\Z)', scene_text, re.DOTALL)
        if first_scene_match:
            first_scene = first_scene_match.group(1).strip()
            hook_signals = sum([
                '！' in first_scene or '!' in first_scene,
                '？' in first_scene or '?' in first_scene,
                len(first_scene) < 150,  # 短开头 = 快节奏
            ])
            d2 = 5.0 + hook_signals * 1.0
            d2_reason = f"首分镜{len(first_scene)}字，{hook_signals}个钩子信号"
        else:
            d2 = 6.0
            d2_reason = "无法解析首分镜"
        
        # 情绪：分镜间的内容变化度（用简单的字符差异估算）
        scenes = re.split(r'\[S\d+\]', scene_text)
        scenes = [s.strip() for s in scenes if s.strip()]
        if len(scenes) >= 3:
            # 粗略估算：问句/感叹句占比越高 → 情绪越丰富
            emotional_markers = sum(
                s.count('！') + s.count('!') + s.count('？') + s.count('?')
                for s in scenes
            )
            emotion_density = emotional_markers / max(len(scenes), 1)
            if emotion_density > 3:
                d4 = 7.5
            elif emotion_density > 1.5:
                d4 = 6.0
            else:
                d4 = 4.5
            d4_reason = f"情绪标记密度{emotion_density:.1f}/分镜"
        else:
            d4 = 6.0
            d4_reason = "分镜数不足，无法判断情绪变化"
        
        return {
            "d2_hook": {"anchor": d2, "reason": d2_reason, "adjustable": 2.0},
            "d4_emotion": {"anchor": d4, "reason": d4_reason, "adjustable": 2.0},
            "d5_reward": {"anchor": d5, "reason": d5_reason, "adjustable": 2.0},
            "confidence": 0.5,  # 从 0.3 提升到 0.5，使锚点约束生效
            "mode": "text",
        }
```

**验收标准：**
- 纯文本模式 `confidence` 从 0.3 提升到 0.5
- 锚点分不再是全部默认 6.0
- 纯文本报告评分分布更合理（不再集中在 B/B+ 区间）

### 3.4 自审连续 FAIL 标记

**改什么：** `pipeline.py` 的 T2-3 返工逻辑末尾

**方案：** 返工后仍 FAIL 时，在报告 meta 中标记 `needs_human_review: true`。

```python
# 在 T2-3 返工逻辑的 try 块末尾：
if retry_audit_verdict["verdict"] == "FAIL":
    print(f"    ⚠ 返工后仍 FAIL，标记需要人工复核", flush=True)
    # 在 meta 中标记
    report = report.replace(
        '<!--meta:',
        '<!--meta:' if '"needs_human_review"' in report else
        report  # 后续在 meta 对象中添加字段
    )
```

更精确的做法是在最终 `report_summary` 写入时添加：

```python
# 在 run_pipeline 的 summary_data 构建中：
summary_data["needs_human_review"] = (
    audit_verdict.get("verdict") == "FAIL"
)
```

**前端处理：** 在 `report-list.js` 的卡片渲染中，`needs_human_review: true` 的报告显示红色"需人工复核"标签。

**验收标准：**
- 连续 FAIL 的报告在 `report_summary.json` 中有 `needs_human_review: true`
- 前端能读取并显示该标记

---

## 四、前端模块化重构

### 4.1 目标

将 `report-list.js`（5395 行）拆分为可独立维护的模块。

### 4.2 模块拆分方案

```
audit-web/src/
├── main-report-list.js          # 入口：初始化 + 全局状态
├── modules/
│   ├── list-filter.js           # 筛选/排序/分页（computeList, renderList, renderPager）
│   ├── list-render.js           # 卡片 HTML 生成（renderInlineTaskCard, vid-card 模板）
│   ├── detail-view.js           # 详情面板（openDetailByVid, renderDetail, sections）
│   ├── player.js                # YouTube 播放器（ytReady, safeSeek, 字幕同步）
│   ├── heatmap-canvas.js        # 热力图 Canvas（drawHeatmap, 点击跳转, 播放指示线）
│   ├── task-monitor.js          # SSE 任务流（TASKS, SSE 连接, 进度渲染）
│   ├── trash-manager.js         # 回收站 CRUD（TRASH, PURGED, getTrashKey）
│   ├── stage-results.js         # 阶段结果展开/收起（STAGE_RESULTS_UI）
│   └── auth.js                  # 认证（loadAuth, saveAuth, toggleAuthModal）
├── shared/
│   ├── ui-utils.js              # 合并 shared-ui.js 内容
│   ├── score-utils.js           # scoreGrade, scoreLetter, scoreClass, scoreSemanticLabel
│   ├── format.js                # fmtN, fmtDur, fmtDate, esc, normalize, daysSince
│   └── icons.js                 # ICON_SVG 常量（~100行）
├── constants/
│   └── section-map.js           # SEC_MAP 章节分类正则表（~80行）
```

### 4.3 构建工具

用 esbuild（零配置，构建 < 100ms）：

```json
// package.json 新增
{
  "scripts": {
    "build": "esbuild src/main-report-list.js --bundle --outfile=report-list.bundle.js --format=iife",
    "watch": "esbuild src/main-report-list.js --bundle --outfile=report-list.bundle.js --format=iife --watch"
  }
}
```

### 4.4 迁移策略

1. 先创建 `src/shared/` 目录，把 `icons.js`、`format.js`、`score-utils.js` 提取出来
2. 在 `report-list.js` 顶部改为 `import { ICON_SVG } from './shared/icons.js'`
3. 逐个模块迁移，每次迁移后 `npm run build` + 手动验证核心流程
4. 最后把 `report-list.html` 的 `<script src="report-list.js">` 改为 `<script src="report-list.bundle.js">`

### 4.5 清理 v2 残留

删除以下文件（确认当前线上不使用后）：
- `report-list.v2.js`
- `report-list.v2.css`
- `shared.v2.css`
- `settings.v2.html`
- `patterns.v2.html`
- `pipeline-workflow.v2.html`

---

## 五、执行顺序与验收标准

### 优先级排序

```
Phase 0 ─ 概念拆分（改 prompt）                [0.5天] [P0]
Phase 1 ─ Few-Shot 样本注入                    [1天]   [P0]
  ↓ 跑校准验证 F1 提升
3.1 ─ 运营输入瘦身                             [0.5天] [P1]
3.2 ─ 蒸馏去重                                 [0.5天] [P1]
Phase 2 ─ Step 3.7 校准反馈循环                 [1-2天] [P1]
3.3 ─ 纯文本替代锚点                           [0.5天] [P1]
3.4 ─ 自审 FAIL 标记                           [0.5天] [P2]
4.x ─ 前端模块化                               [2-3天] [P2]
Phase 3 ─ 扩大样本 + 失败分析                   [持续]  [P2]
Phase 4 ─ 重播概率分类器                        [1-2周] [P3]
```

### 每阶段验收清单

| 阶段 | 验收命令 | 通过标准 |
|------|---------|---------|
| Phase 0 | `python3 pipeline.py -7AhPzV6yi8` | 报告含"重播热点"标签 |
| Phase 1 | `python3 scripts/heatmap_calibrate.py` | 平均 F1 ≥ 45% |
| 3.1 | `python3 pipeline.py -7AhPzV6yi8` + 检查 ops user_msg 长度 | ≤ 5K 字 |
| 3.2 | `python3 pipeline.py -7AhPzV6yi8` + 检查 step3 user_msg 长度 | ≤ 8K 字 |
| Phase 2 | `python3 pipeline.py -7AhPzV6yi8` + 检查 step3_7 日志 | 低命中视频触发修正 |
| 3.3 | `python3 pipeline.py txt_xxx` | 纯文本 confidence ≥ 0.5 |
| 3.4 | 制造一个连续 FAIL 场景 | report_summary 含 `needs_human_review` |
| 4.x | `npm run build` | bundle 正常，页面功能不回归 |
| Phase 3 | `python3 scripts/heatmap_calibrate.py` | 30+ 视频，含 failure_mode |
| Phase 4 | `python3 -c "from lib.replay_predictor import predict_replay_probabilities"` | 不报错，AUC ≥ 0.75 |

### 回归检查清单

每次改动后必须验证：
- [ ] `python3 pipeline.py -7AhPzV6yi8` 完整跑通，报告写入成功
- [ ] 报告含 `<!--meta:...-->` 和 `<!--scores:...-->` 标签
- [ ] 自审结果非 FAIL（或 FAIL 有合理原因）
- [ ] `python3 scripts/heatmap_calibrate.py -7AhPzV6yi8` 输出校准结果
- [ ] 前端 `report-list.html` 正常加载，卡片显示正确

---

## 六、当前主线状态（2026-03-12 冻结快照）

- 主线配置：概念拆分 ✅ / prompt 修正 ✅ / 提取器修复 ✅ / few-shot ❌ / replay predictor ❌
- 干净样本数：11（在 21 个有效校准样本中，过滤掉含数据端描述的污染样本后得到）
- 当前 F1 基线：平均 F1 = 57.7%（21 个有效样本），中位数 F1 = 0.60
- 说明：上述基线来自当前全量 `python3 scripts/heatmap_calibrate.py` 的校准快照，用于交接和后续对比
- 下一步触发条件：当干净样本 ≥ 20 时，再启动“规律总结版 few-shot”研究；在此之前主线保持关闭 few-shot 与 replay predictor 的稳定版本

---

*本文档为长期演进指南，每个 Phase 完成后建议更新基线数据和验收结果。*
