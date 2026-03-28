---
name: mc-rbx-script-audit
description: 审计 Minecraft/Roblox 3-15 分钟视频脚本，融合「注意力工程」与「10-16岁心理机制」双框架。输出 15 维评分（注意力4维 + 心理5维 + 执行6维），三层教练建议，台词-镜头联动。用于文案审计、脚本优化与频道增长。
---

# Minecraft / Roblox Script Audit v5

## 目标

将创作者脚本审计为"注意力友好 + 心理共鸣 + 可持续增长"的可执行方案。

核心产出：
- 自动识别视频主/次类型（解说、实况、演绎、综艺）
- **模块A 注意力工程**：开场钩子、节奏密度、情绪曲线、记忆锚点
- **模块B 10-16岁心理机制**：持续观看动机、角色代入、同伴传播、社交认同、人设魅力
- **模块C 执行与增长**：CTA效果、热点匹配、实现友好度、镜头联动、病毒系数、认知负担
- 输出 15 维评分卡（A-F 或 1-10 + 置信度）
- 输出三层教练建议（方向教练/结构教练/打磨教练）
- 输出全文联动后的"必改段落清单"

## 自动触发场景

以下请求默认启用本技能：
- Minecraft/Roblox 文案审计、台词优化、脚本体检
- 解说/实况/演绎/综艺脚本诊断
- 完播率、留存、注意力、记忆点、话题传播提升
- 人设定位、频道增长、爆款改稿方向

若任务与脚本无关（纯剪辑技术、纯运营排期、纯投流执行）则不启用。

## 适用范围

- 平台：Minecraft + Roblox（共用框架）
- 时长：3-15 分钟优先（超出时长可按同框架审计）
- 默认输出：简体中文
- 默认风格：教练型（判断 + 成长路径）
- 信息不足策略：infer-first（先给结果并标注假设）

## 输入要求

优先收集：
1. 原始台词/脚本（必需）
2. 目标受众（年龄、熟练度、兴趣圈层）
3. 频道阶段（冷启动/爬坡/稳定）
4. 目标指标（完播、平均观看时长、互动率）
5. 标题与封面文案（用于点击-内容一致性判断）

信息不全时必须：
- 明确关键假设
- 给低/中/高置信度标记
- 指出补齐哪些信息可显著提高判断质量

## 字幕拉取策略（优化版，优先执行）

### 方案A（首选）
- 使用 `youtube-transcript-api` 直连获取字幕：
  - `python3 scripts/fetch_transcript.py "YOUTUBE_URL_OR_ID" --timestamps`

### 方案B（A失败时）
- 使用 `yt-dlp + 浏览器 cookies` 兜底：
  - `python3 scripts/fetch_transcript.py "YOUTUBE_URL_OR_ID" --mode ytdlp --timestamps --cookies-browser chrome`

### 方案C（B失败时）
- 多语言重试（如 `en` / `zh-Hans` / `zh-Hant`）：
  - `python3 scripts/fetch_transcript.py "YOUTUBE_URL_OR_ID" --mode ytdlp --lang en,zh-Hans,zh-Hant --timestamps --cookies-browser chrome`

### 方案D（仍失败）
- 进入 infer-first 审计，并强制标注低置信度
- 在报告首段声明"字幕缺失导致证据受限"

约束：
- 不得篡改抓取到的字幕原文。
- 可在无时间戳模式下做轻量段落整理，但不得改变语义。

## 审计框架（15 维三模块）

### 模块 A：注意力工程（权重 40%）

| # | 维度 | 说明 | 评分方式 |
|---|------|------|----------|
| 1 | hook_score | 开场钩子（前3-30秒视觉/情绪冲击） | 1-10 |
| 2 | rhythm_analysis | 节奏密度（刺激点分布，建议间隔45-90秒） | 结构化 |
| 3 | emotion_curve | 情绪曲线类型（升浪/过山车/平铺/其他） | 类型 |
| 4 | memory_anchors | 记忆锚点（可复述的金句或标志性画面） | 列表 |

**心理机制要点**：
- 前30秒必须明确：威胁+任务+失败代价
- 每45-90秒至少1次新刺激点
- 记忆锚点：固定高频短句2-3条

### 模块 B：10-16岁心理机制（权重 40%）

| # | 维度 | 说明 | 评分方式 |
|---|------|------|----------|
| 5 | attention_chain | 持续观看动机链（期待→小兑现→再期待） | A-F |
| 6 | role_immersion | 角色代入感（站队、共情） | A-F |
| 7 | peer_spread | 同伴传播话题感（可复述、可讨论） | A-F |
| 8 | social_identity | 社交认同感（抢先感/能力感/身份感/占位感） | A-F |
| 9 | persona_charm | 人设吸引力与感染力（可信陪伴、反差魅力） | A-F |

**同伴传播四感**：
- 抢先感：我先看过你没看过
- 能力感：我学会了可以赢同伴
- 身份感：我懂这个，你不懂
- 占位感：我要评论让人知道

### 模块 C：执行与增长（权重 20%）

| # | 维度 | 说明 | 评分方式 |
|---|------|------|----------|
| 10 | cta_effectiveness | 行动号召/互动引导（弱化硬CTA，自然融入） | 1-10 |
| 11 | trend_alignment | 热点/流行元素匹配度 | 1-10 |
| 12 | execution_friendly | 实现友好度（创作成本、执行门槛） | A-F |
| 13 | shot_text_sync | 台词-镜头联动度 | A-F |
| 14 | viral_coefficient | 病毒系数（可分享度+评论诱饵密度） | 1-10 |
| 15 | cognitive_load | 认知负担（台词简洁度） | A-F |

## 审计流程

### 第1节：类型判别
- 输出主类型 + 次类型
- 给 3-5 条证据（语言特征/结构特征）

### 第2节：市场与流量位
- 判断赛道阶段（蓝海尝鲜/红海爆款/跟风同质/细分稳态）
- 判断竞争强度、机会窗口与主要风险

### 第3节：模块A 注意力工程审计
- 评估 hook_score、rhythm_analysis、emotion_curve、memory_anchors
- 每个维度给评分 + 证据 + 修复建议

### 第4节：模块B 心理机制审计
- 评估 attention_chain、role_immersion、peer_spread、social_identity、persona_charm
- 每个维度给 A-F 评分 + 证据 + 修复建议

### 第5节：模块C 执行与增长审计
- 评估 cta_effectiveness、trend_alignment、execution_friendly、shot_text_sync、viral_coefficient、cognitive_load
- 每个维度给评分 + 证据 + 修复建议

### 第6节：病毒系数详细分析
- 可分享度评分（1-10）：并提供具体理由
- 评论诱饵密度：存在多少讨论触发点
- 争议校准：足够吸引参与且安全可分享
- 细分交叉潜力：吸引核心受众之外的群体

### 第7节：台词-镜头联动建议
- 每 30-60 秒给一条镜头意图建议
- 说明镜头如何服务注意力、记忆、代入与社交传播目标
- 标注低成本可执行方案（实现友好）

### 第8节：15维评分卡
输出完整 15 维评分：
- 每维：评分 + 置信度（低/中/高）
- 每维至少 1 条证据 + 1 条修复方向
- 输出总评等级 + 总体置信度 + 一句话结论

### 第9节：三层教练建议
必须同时输出三层建议：

- **L1 方向教练（最小工作量）**
  - 给方向性原则，不大改文案
  - 3-5 条高杠杆动作

- **L2 结构教练（中等工作量）**
  - 给结构级调整 + 关键段落改法
  - 附局部示例，不重写全稿

- **L3 打磨教练（最高工作量）**
  - 输出"全文联动后的必改段落清单"
  - 每段给：问题 -> 影响 -> 改法 -> 可替换表达模板
  - 不输出完整逐字重写稿

## 输出 JSON 结构（API 标准格式）

```json
{
  "executive": {
    "core_issue": "一句话总结最大问题",
    "video_type": {"main": "解说/实况/演绎/综艺", "sub": "可选次类型"},
    "top3_issues": ["问题1", "问题2", "问题3"],
    "top3_fixes": ["修复1", "修复2", "修复3"]
  },
  "attention": {
    "hook_score": {"score": 8, "evidence": "...", "fix": "..."},
    "rhythm_analysis": {"interval_avg": "60s", "peaks": 5, "issue": "...", "fix": "..."},
    "emotion_curve": {"type": "过山车", "evidence": "..."},
    "memory_anchors": ["金句1", "画面2"]
  },
  "psychology": {
    "attention_chain": {"score": "B+", "evidence": "...", "fix": "..."},
    "role_immersion": {"score": "A-", "evidence": "...", "fix": "..."},
    "peer_spread": {"score": "B", "evidence": "...", "fix": "..."},
    "social_identity": {"score": "B-", "evidence": "...", "fix": "..."},
    "persona_charm": {"score": "B+", "evidence": "...", "fix": "..."}
  },
  "execution": {
    "cta_effectiveness": {"score": 7, "evidence": "...", "fix": "..."},
    "trend_alignment": {"score": 6, "evidence": "...", "fix": "..."},
    "execution_friendly": {"score": "A", "evidence": "..."},
    "shot_text_sync": {"score": "B-", "evidence": "...", "fix": "..."},
    "viral_coefficient": {"score": 7, "evidence": "...", "fix": "..."},
    "cognitive_load": {"score": "A-", "evidence": "..."}
  },
  "details": {
    "overall_score": "B+",
    "notes": ["补充说明1", "补充说明2"],
    "coach_l1": ["方向建议1", "方向建议2"],
    "coach_l2": ["结构建议1"],
    "coach_l3": [{"segment": "00:30-01:00", "issue": "...", "fix": "..."}]
  },
  "confidence": 0.82
}
```

## 执行边界

- 不虚构平台内部算法细节
- 不输出无法落地的空泛建议
- 不把所有问题都归因于文案（需标注非文案因素）
- 证据不足时必须标记低置信度判断
- 使用"持续观看动机"用于增长分析，不使用不当诱导表述
- 社交认同分析只用于内容优化，不鼓励羞辱、排挤、霸凌

## 协同文件

- 评分细则：`rubric.md`
- 类型与市场参考：`reference.md`
- 示例与提示词：`examples.md`
- 同伴传播心理句库：`peer-psychology-phrasebook.md`
- 字幕抓取脚本：`scripts/fetch_transcript.py`
