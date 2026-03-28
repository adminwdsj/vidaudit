# Step 1C-pre 画面依赖度预评估 实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在 Step 1C (ops) 之前新增一个轻量 LLM 环节，评估内容的画面依赖度，输出 B1 校准锚点，注入 ops 的输入，同时精简 ops prompt 中的重复校准指引。

**Architecture:** story+data 完成后、ops 调用前，插入一次独立 LLM 调用（复用 ops 模型池，max_tokens=800，timeout=60s）。其输出作为"内容特征预评估"注入 ops 的 user message。ops prompt 中的重复 B1 校准块被删除，改为引用预评估锚点。失败时静默降级，ops 正常运行。

**Tech Stack:** Python 3 / pipeline.py / prompts Markdown / llm_chat

**硬性约束（不可违反）：**
- 不使用市场数据（播放量、点赞数、日均等）作为评判输入
- 只用 LLM 判断力
- 不改公式、不改门槛、不改档位
- 不回退 SS、不回退 v1-v6
- 模型名必须精确匹配：主模型 `Gemini-3-Flash-F`、第二模型 `nv-kimi-k2-instruct`

---

## Task 1: 创建 visual_pre.md 提示词

**Files:**
- Create: `prompts/step1_ops/visual_pre.md`

**Step 1: 写 prompt 文件**

```markdown
你是一位内容类型分析专家。你的工作在正式评分之前完成——帮助评分环节理解这个视频"主要靠什么吸引观众"。

你会收到：
- 视频基本信息（标题/频道/时长）
- 编剧的故事分析（逐段爽感地图、记忆锚点、冷场预警、回报节奏诊断）
- 数据分析师的留存诊断（冷区、热门片段）

你不负责打分。你只做以下 4 件事：

---

**1）目标受众（一句话）**

判断这个频道/这类内容面向谁。

**2）内容驱动类型**

三选一：
- **画面驱动型**：核心吸引力来自视觉变化——追逐、特效、变身、数字飞涨、大小变换、猎奇画面、角色状态剧烈变化。台词/旁白只是配角。
- **叙事驱动型**：核心吸引力来自剧情推进、台词密度、情感共鸣、信息量。画面只是辅助。
- **混合型**：画面和叙事各占一半左右。

给出一句话判断依据。

**3）画面盲区识别**

你收到的材料是文字形式。有些吸引力来自画面，文字无法体现。请根据内容逻辑推断：

- **文字能确认的回报来源**：列 1-2 个（从编剧分析的触发器和段落描述中可以直接确认的）
- **文字看不见的可能画面信号**：列 1-3 个（按内容逻辑推断可能存在、但文字材料看不到的画面层面吸引力）
- **反向信号**（如有）：如果文字看起来"一直在发生事"但内容可能只是重复同一套玩法，指出来

**4）B1（内容回报力）校准建议**

基于你对内容类型和画面盲区的判断，给评分环节一个锚点参考：

- 如果画面确实存在上述画面信号：B1 建议不低于 X.X（一句话理由）
- 如果画面没有上述信号 / 内容回报主要靠文字：B1 建议不高于 X.X（一句话理由）

**给运营的条件式提示**（一句话）：
告诉运营，在什么画面条件下，B1 可以往上理解；在什么画面条件下，B1 不应被文字热闹拉高。

---

【输出规范】
- 不要输出评分表、不要打分、不要输出评级
- 不要引用播放量、点赞数等市场数据
- 用大白话，简洁直接
- 总输出控制在 300 字以内
```

**Step 2: 确认文件写入成功**

Run: `wc -l prompts/step1_ops/visual_pre.md`
Expected: ~50 行

---

## Task 2: 修复 prompt 加载（common.md 问题）

**Files:**
- Create: `prompts/step1_ops/common.md` (symlink → common_v3.md)

**背景：**
`lib/llm_client.py` 的 `load_prompt("step1_ops")` 默认找 `common.md`，但当前目录下只有 `common_v3.md`。生产 pipeline 的 ops 步骤依赖这个路径。

**Step 1: 创建符号链接**

Run: `cd prompts/step1_ops && ln -sf common_v3.md common.md`

**Step 2: 验证**

Run: `ls -la prompts/step1_ops/common.md`
Expected: `common.md -> common_v3.md`

---

## Task 3: 修改 pipeline.py — 插入预评估环节

**Files:**
- Modify: `pipeline.py`

### Step 1: 添加 prompt 路径常量

在文件头部 `STAGE_REGISTRY` 之前添加：

```python
VISUAL_PRE_PROMPT = BASE_DIR / "prompts" / "step1_ops" / "visual_pre.md"
```

### Step 2: 添加 `_build_visual_pre_user_msg()` 函数

在 `_build_ops_user_msg()` 之前（约 482 行前）添加：

```python
def _build_visual_pre_user_msg(vid: str, meta: dict, story_out: str, data_out: str) -> str:
    """构建画面依赖度预评估的 user message。不含市场数据。"""
    title = load_title(vid)
    dur = meta.get("duration", 0)
    channel = meta.get("channel", "")
    return (
        f"## 视频基本信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"\n## 编剧分析\n\n{story_out}\n"
        f"\n## 数据分析\n\n{data_out}\n"
    )
```

### Step 3: 修改 `_build_ops_user_msg()` — 接收预评估结果

在 `_build_ops_user_msg` 签名中添加 `visual_pre: str = ""` 参数。

在函数 return 前（video 模式的 parts 列表末尾），插入：

```python
if visual_pre:
    parts.append(f"\n## 内容特征预评估（画面依赖度预判，供 B1 校准参考）\n\n{visual_pre}\n")
```

### Step 4: 在 `step1_triangle()` 中插入 Phase 1.5

在 Phase 1 结束（约 594 行 `results["cover"] = cover_out` 之后）、Phase 2 开始之前，插入：

```python
    # Phase 1.5: 画面依赖度预评估（不阻断主流程）
    visual_pre_out = ""
    if not is_text_vid and VISUAL_PRE_PROMPT.exists():
        try:
            vp_prompt = VISUAL_PRE_PROMPT.read_text(encoding="utf-8")
            vp_user = _build_visual_pre_user_msg(vid, meta, story_out, data_out)
            vp_candidates = stages["ops"]
            vp_primary = vp_candidates[0]
            vp_model = str(vp_primary.get("model") or "")
            vp_out, vp_elapsed, vp_usage = llm_chat(
                vp_model, vp_prompt, vp_user,
                max_tokens=800, temperature=0.3, timeout=60,
                base_url=vp_primary.get("base_url"), api_key=vp_primary.get("api_key"),
                candidates=vp_candidates,
            )
            vp_tokens = vp_usage.get('total_tokens', '?')
            _record_stage_metric(stage_metrics, "step1_ops_pre", sec=vp_elapsed, tokens=vp_tokens, usage=vp_usage)
            print(f"    👁️ 画面预评估 [{vp_model}] ✓ {len(vp_out)}字 | {vp_elapsed:.1f}s | tokens: {vp_tokens}", flush=True)
            visual_pre_out = vp_out
        except Exception as e:
            print(f"    ⚠️ 画面预评估跳过: {e}", flush=True)
```

### Step 5: 修改 ops 调用 — 传入 visual_pre

将 `ops_user = _build_ops_user_msg(...)` 改为：

```python
ops_user = _build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors, visual_pre=visual_pre_out)
```

### Step 6: 更新 STAGE_REGISTRY

在 `step1_cover` 和 `step1_ops` 之间插入：

```python
{"key": "step1_ops_pre", "label": "画面预评估", "depends_on": ["step1_story", "step1_data"], "parallel_group": None},
```

### Step 7: 验证无语法错误

Run: `python3 -c "import pipeline; print('OK')"`
Expected: `OK`

---

## Task 4: 修改 common_v3.md — 精简 B1 校准块

**Files:**
- Modify: `prompts/step1_ops/common_v3.md`

### Step 1: 删除 4 个重复校准块

删除以下 4 个 `⚠` 块（保留核心评判定义和冷区锚点不动）：

1. **"B1 评判必须站在目标受众视角"** 整块（3 行，从 `**⚠ B1 评判必须站在目标受众视角**` 到 `不是"你自己会不会想看"`）
2. **"纯文字分析有盲区"** 整块（3 行，从 `**⚠ 纯文字分析有盲区**` 到 `B1 不应按"普通无聊内容"处理`）
3. **"B1 反向防高估提醒"** 整块（3 行，从 `**⚠ B1 反向防高估提醒**` 到 `要看观众是否真的持续拿到新鲜反馈`）
4. **"B1 经验锚点补充"** 整块（3 行，从 `**B1 经验锚点补充**` 到 `它的高回报到底体现在哪些连续兑现上`）

### Step 2: 在原位置加入预评估锚点引用

在 B1 校准提醒（冷区占比那段）之后，加入：

```markdown
**⚠ B1 校准参考**：
- 输入中如有「内容特征预评估」，视为 B1 的额外锚点，偏离其建议范围超过 2 分须给出强理由
- 画面驱动型内容：不要因为"文字看起来简单"就低估 B1
- 叙事驱动型内容：不要因为"台词密度高"就高估 B1；文字热闹 ≠ 内容回报高
- 评分视角始终站在目标受众，不是你自己的审美
```

### Step 3: 修复毛刺

1. 将 `B1 应控制在 B+/A 区间` 中的 `B+/A` 改为 `B/A`（B+ 已废弃）

### Step 4: 验证 prompt 完整性

Run: `grep -c '⚠' prompts/step1_ops/common_v3.md`
Expected: 比修改前少 3 个（删了 3 个 ⚠ 块，新增 1 个 ⚠ 块）

---

## Task 5: 修改训练脚本 — 支持预评估

**Files:**
- Modify: `scripts/ops_train_analyze.py`

### Step 1: 添加预评估 prompt 路径

在文件头部常量区域添加：

```python
VISUAL_PRE_PROMPT = PROMPT_DIR / "visual_pre.md"
```

### Step 2: 添加 `run_visual_pre()` 函数

在 `build_ops_user_msg()` 之后添加：

```python
def build_visual_pre_user_msg(vid: str, meta: dict, story_out: str, data_out: str) -> str:
    """画面预评估 user message。不含市场数据。"""
    title = meta.get("title", vid)
    channel = meta.get("channel", "")
    dur = meta.get("duration", 0)
    return (
        f"## 视频基本信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"\n## 编剧分析\n\n{story_out}\n"
        f"\n## 数据分析\n\n{data_out}\n"
    )


def run_visual_pre(vid: str, model: str, meta: dict, story_out: str, data_out: str, *, timeout: int = 60) -> str:
    """运行画面依赖度预评估，返回预评估文本。失败返回空字符串。"""
    if not VISUAL_PRE_PROMPT.exists():
        return ""
    try:
        vp_prompt = VISUAL_PRE_PROMPT.read_text("utf-8")
        vp_user = build_visual_pre_user_msg(vid, meta, story_out, data_out)
        content, elapsed, usage = llm_chat(
            model, vp_prompt, vp_user,
            max_tokens=800, temperature=0.3, timeout=timeout,
        )
        print(f"    👁️ 画面预评估 ✓ {len(content)}字 | {elapsed:.1f}s", flush=True)
        return content
    except Exception as e:
        print(f"    ⚠️ 画面预评估跳过: {e}", flush=True)
        return ""
```

### Step 3: 修改 `build_ops_user_msg()` — 接收 visual_pre

在签名中添加 `visual_pre: str = ""` 参数。在 return 前判断：

```python
if visual_pre:
    parts.append(f"\n## 内容特征预评估（画面依赖度预判，供 B1 校准参考）\n\n{visual_pre}\n")
```

### Step 4: 修改 `analyze_one()` — 在线模式调用预评估

在 `analyze_one()` 中，在 `user_msg = build_ops_user_msg(...)` 之前，加入：

```python
visual_pre_out = ""
if not offline:
    visual_pre_out = run_visual_pre(vid, model, meta, story_out, data_out, timeout=60)

user_msg = build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors, visual_pre=visual_pre_out)
```

### Step 5: 修复 GRADE_TOKEN_RE 毛刺

将：
```python
GRADE_TOKEN_RE = r'(SSS|S|A\+|A-|A|B\+|B-|B|C\+|C-|C|D)'
```

改为：
```python
GRADE_TOKEN_RE = r'(SSS|S|A|B|C|D)'
```

去掉 v1-v4 遗留的细粒度档位。

### Step 6: 验证无语法错误

Run: `python3 -c "from scripts.ops_train_analyze import v6_grade; print('OK')"`
Expected: `OK`

---

## Task 6: 对 3 个遗留样本做验证

**Files:**
- 无新文件，使用已有训练脚本

### Step 1: 单独跑 3 个样本

对 3 个遗留样本逐个运行在线分析（使用主模型 Gemini-3-Flash-F）：

```bash
python3 scripts/ops_train_analyze.py \
  --model "Gemini-3-Flash-F" \
  --prompt-version v3 \
  --force \
  --sample 0 \
  --workers 1
```

注意：需要过滤只跑这 3 个 vid：`8NBvKMbQqug`、`7ahP8Mt8sFA`、`AkyOS1_wWU4`。
如果脚本不支持按 vid 过滤，可能需要临时修改或写一个小测试脚本。

### Step 2: 对比验收标准

| 样本 | 验收底线 | 理想目标 |
|------|---------|---------|
| 8NBvKMbQqug | 不再以 C/B 为主 | 进入 A |
| 7ahP8Mt8sFA | 稳定 A | 出现 S |
| AkyOS1_wWU4 | 不再以 SSS 为主 | 回落到 A/B 附近 |

### Step 3: 检查预评估输出质量

确认 3 个样本的 visual_pre 输出：
- 8NBvKMbQqug：应判断为"画面驱动型"，识别出数字飞涨/变身/翻车等画面盲区
- 7ahP8Mt8sFA：应判断为"画面驱动型"，识别出大小变换视觉冲击
- AkyOS1_wWU4：应判断为"混合型"或"叙事偏重"，识别出文字密度高的反向信号

如果预评估输出不符合预期，回到 Task 1 调整 prompt。

---

## Task 7: 更新文档

**Files:**
- Modify: `docs/阶段发现/10-当前有效/现行-评分体系-状态说明-v4-2026-03-20.md`
- Modify: `docs/阶段发现/10-当前有效/CHANGELOG-评分体系.md`
- Modify: `docs/阶段发现/10-当前有效/现行-Step1C-新窗口交接提示词-v1-2026-03-20.md`

### Step 1: 更新状态说明

在"七、关键文件"中添加：
```
- 画面预评估 Prompt：`prompts/step1_ops/visual_pre.md`
```

在"九、一句话总结"后追加一段，说明 Step 1C-pre 已上线。

### Step 2: 更新 CHANGELOG

在 v7 之后追加一个条目（不改版本号，记为 v7.1 或 v7+patch）：

```markdown
## v7+：画面依赖度预评估环节（Step 1C-pre）

### 改了什么
1. 在 ops 之前新增轻量 LLM 环节：评估内容的画面依赖度
2. 预评估输出注入 ops 输入，作为 B1 额外锚点
3. ops prompt 中删除 4 个重复 B1 校准块，改为引用预评估锚点
4. 修复 prompt 加载问题（common.md 符号链接）
5. 修复 GRADE_TOKEN_RE 中的旧档位残留

### 为什么做
- B1 在纯文字条件下对画面驱动型内容系统性低估，对"文字热闹"内容系统性高估
- 将 B1 校准的"慢思考"从 ops 的 6500 token 重负载 prompt 中拆出，让独立 LLM 调用专注做一件事
- ops prompt 反而变短，认知负载降低
```

### Step 3: 更新新窗口交接提示词

在提示词中追加 `visual_pre.md` 到必读文件列表。

---

## 风险与降级

| 风险 | 降级方案 |
|------|---------|
| 预评估 LLM 调用失败 | try/except 静默跳过，ops 正常运行，无预评估锚点 |
| 预评估输出质量差（套话） | 调整 visual_pre.md prompt，不影响 ops 和公式 |
| 预评估增加延迟 | max_tokens=800 + timeout=60s，预计 2-4 秒，可接受 |
| 纯文本模式（txt_ 前缀） | 跳过预评估（纯文本没有"画面"概念） |

---

## 执行顺序总结

```
Task 1 → Task 2 → Task 3 → Task 4 → Task 5 → Task 6 → Task 7
创建prompt   修symlink   改pipeline   改ops prompt  改训练脚本  验证3样本  更新文档
```

Task 1-2 可以并行。Task 3 和 Task 4 有依赖（都改 ops user msg 构建方式）。Task 6 依赖 1-5 全部完成。
