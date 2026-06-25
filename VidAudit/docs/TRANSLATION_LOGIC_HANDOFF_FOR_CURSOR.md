# VidAudit 字幕翻译逻辑交接文档（给 Cursor / 同事使用）

## 目的

这份文档用于把当前 VidAudit 的字幕翻译逻辑完整交接给同事。  
同事可以把本文档直接丢给 Cursor，让 Cursor 理解现有流程，并在此基础上继续优化翻译、术语、人名识别、质量校验或模型路由。

---

## 一、当前字幕翻译在整体管线中的位置

VidAudit 的完整视频分析管线中，字幕翻译属于最前置阶段：

```text
Step 00.01: 确保中文字幕
```

后续阶段，例如：

- 分镜标注
- 前提解剖
- 编剧分析
- 数据分析
- 封面分析
- 红线扫描
- 报告生成

默认都会使用这一步产出的中文台本作为主要分析文本。

也就是说，字幕翻译质量会直接影响后续所有分析质量。

---

## 二、关键文件位置

当前字幕翻译逻辑主要涉及以下文件：

```text
VidAudit/lib/pipeline_guard.py
VidAudit/lib/translate_subtitles.py
VidAudit/lib/term_resolver.py
VidAudit/lib/translation_metrics.py
VidAudit/lib/translation_rework.py
VidAudit/pipeline.py
VidAudit/model-settings.json
VidAudit/prompts/translate/
VidAudit/prompts/translate/custom_glossary.json
```

### 文件职责

| 文件 | 作用 |
|---|---|
| `pipeline.py` | 主分析管线；在 Step 00.01 调用字幕准备/翻译逻辑 |
| `pipeline_guard.py` | 控制字幕来源、语言模式、是否自动翻译 |
| `translate_subtitles.py` | 核心翻译逻辑：全文/分块翻译、prompt 构造、后处理 |
| `term_resolver.py` | 术语词表、动态术语抽取、术语一致性强制替换 |
| `translation_metrics.py` | 计算翻译质量指标 |
| `translation_rework.py` | 对低质量翻译片段做定向返工 |
| `model-settings.json` | 配置翻译阶段使用的模型和 endpoint |
| `prompts/translate/` | 不同模型的翻译提示词模板 |
| `custom_glossary.json` | 用户指定专名/术语中英文对照表，最高优先级 |

---

## 三、字幕来源优先级

当前源字幕优先级是：

```text
{vid}.en.txt
  ↓
{vid}.default-only.txt
  ↓
{vid}.txt（旧逻辑/legacy，默认不建议依赖）
```

在新版主流程中，默认主要依赖：

```text
{vid}.en.txt
{vid}.default-only.txt
```

如果源字幕不存在，主流程会尝试重新入库并使用 STT 兜底。

相关逻辑位置：

```text
VidAudit/pipeline.py
- _ensure_source_subtitle_with_stt_fallback()

VidAudit/lib/pipeline_guard.py
- source_subtitle_path()
- load_source_text_for_analysis()
```

---

## 四、STT 兜底逻辑

当视频缺少源字幕时，会进入 STT 兜底流程：

1. 调用 `ingest_one(vid)` 重新入库。
2. 使用 `yt-dlp` 拉取 YouTube 元数据/音频。
3. 若无字幕，则下载音频。
4. 使用 STT 服务生成字幕。
5. 生成可用于后续翻译/分析的源字幕文件。

如果视频本身不可用，例如：

```text
Video unavailable
private video
copyright claim
members-only content
```

当前逻辑会抛出更明确的错误，而不是误报成“STT 兜底失败”。

---

## 五、语言模式逻辑

语言模式由环境变量控制：

```text
SUB_LANG_MODE=auto | zh | source
```

当前默认值是：

```text
auto
```

实际含义：

| 模式 | 行为 |
|---|---|
| `auto` | 等同于优先中文；没有 `.zh.txt` 时自动翻译 |
| `zh` | 强制使用中文；没有 `.zh.txt` 时自动翻译，失败则报错 |
| `source` | 不翻译，直接使用源字幕做分析 |

当前默认分析流程等价于：

```text
优先使用 {vid}.zh.txt
如果不存在，则自动调用翻译生成 {vid}.zh.txt
```

相关逻辑：

```text
VidAudit/lib/pipeline_guard.py
- resolve_lang_mode()
- resolve_analysis_settings()
- load_analysis_text()
```

---

## 六、缓存复用逻辑

如果已经存在：

```text
{vid}.zh.txt
```

且没有强制重翻，则直接复用，不会再次调用模型。

只有以下情况会重新翻译：

- `.zh.txt` 不存在
- 显式传入 `force=True` 或 CLI 使用 `--force`
- 使用了不同输出 suffix
- 代码层主动要求重翻

核心逻辑：

```text
VidAudit/lib/translate_subtitles.py
- translate_subtitle()
```

---

## 七、当前翻译模型配置

当前 `model-settings.json` 中的翻译阶段配置是：

```json
"translate": {
  "model": "gpt-5.4",
  "endpoint": "mcfan",
  "fallbacks": []
}
```

也就是说，当前默认翻译模型是：

```text
gpt-5.4@mcfan
```

注意：当前 `prompts/translate/` 下没有 `gpt-5.4` 专属提示词目录。  
因此代码会回退到默认目录：

```text
prompts/translate/gpt-5.2/
```

所以当前实际情况是：

```text
模型：gpt-5.4
翻译提示词模板：gpt-5.2 模板
```

如果后续要优化，建议补一个：

```text
prompts/translate/gpt-5.4/
```

并放入：

```text
system.md
translate_rules.md
user_full.md
user_chunk.md
polish_system.md
polish_user.md
```

---

## 八、翻译目标：不是直译，而是“中文二配台本”

当前翻译逻辑的核心定位是：

```text
中文配音导演 / 二配台本导演
```

不是普通字幕翻译员。

目标是把英文字幕改写成适合中国儿童/青少年观看的中文配音台本。

核心原则：

1. 先理解剧情和场景。
2. 不逐字翻译。
3. 输出自然中文口语。
4. 像视频本来就是中文制作的一样。
5. 适合直接录音配音。
6. 保留时间戳。
7. 控制台词长度，避免配音念不完。
8. 角色语气要尽量有区分。
9. 允许合并同一角色连续碎句。
10. 禁止输出解释、标题、markdown、项目符号。

示例目标风格：

```text
英文：So this cartoon cat is coming tonight to attack Mikey we need to build a safe house
中文目标：那只卡通猫今晚要来搞事了！Mikey，赶紧建安全屋！
```

不是：

```text
所以这只卡通猫今晚要来攻击，Mikey，我们需要建造一个安全屋。
```

---

## 九、内容类型分类和风格注入

翻译前会根据标题和字幕前文做简单分类。

分类包括：

```text
gaming
tutorial
narration
documentary
interview
dialogue
```

不同分类会注入不同风格说明。

常见映射：

| 类型 | 风格 |
|---|---|
| `gaming` | 语气口语化、简单好懂，保留语气词但不要拗口 |
| `dialogue` | 口语化、简单好懂 |
| `narration` | 像讲故事一样自然，句子短 |
| `tutorial` | 说清步骤，用短句，必要术语解释一次 |
| `documentary` | 语气客观，但用简单句 |
| `interview` | 对话体，通俗易懂 |

相关函数：

```text
VidAudit/lib/translate_subtitles.py
- classify_content_type()
- style_instruction_for_classification()
```

---

## 十、全文翻译与分块翻译策略

当前阈值：

```text
FULL_LINES_THRESHOLD = 375
OVERLAP_LINES = 20
```

逻辑：

```text
字幕行数 <= 375：一次性全文翻译
字幕行数 > 375：分块翻译
```

分块翻译时：

1. 自动计算分块数量。
2. 每块约 375 行以内。
3. 后续块会带前 20 行英文上下文。
4. 同时带上一块中文翻译尾部，帮助保持剧情和语气连续。
5. 每块翻完后合并。

相关代码：

```text
VidAudit/lib/translate_subtitles.py
- build_user_prompt_full()
- build_user_prompt_chunk()
- translate_subtitle()
```

---

## 十一、自适应 max_tokens

翻译时会根据输入长度估算输出 token 上限。

逻辑大致是：

```text
输入越长，输出 max_tokens 越大
最小 2000
最大 8000
全文翻译时至少给 8000
```

相关函数：

```text
adaptive_max_tokens()
```

---

## 十二、温度设置

当前会根据模型名调整 temperature：

| 模型类型 | temperature |
|---|---:|
| gemini | 0.15 |
| gpt-5.3 | 0.35 |
| kimi | 0.25 |
| coder | 0.2 |
| 默认 | 0.25 |

当前翻译模型是 `gpt-5.4`，会走默认：

```text
temperature = 0.25
```

---

## 十三、术语系统

术语系统是当前翻译链路里很重要的一部分。

它分三层：

```text
用户自定义词表（最高优先级）
  ↓
内置静态词表
  ↓
动态术语抽取
```

---

## 十四、用户自定义词表

用户自定义词表位置：

```text
VidAudit/prompts/translate/custom_glossary.json
```

该词表来自用户提供的中英文对照文档，例如：

```text
战争之歌（Songs of War）中英文词汇对照表.docx
```

自定义词表会注入翻译 prompt，规则是：

```text
遇到这些英文专名时，必须按右侧中文汉化；不要保留英文，也不要另译。
```

例如：

```text
Songs of War => 战争之歌
Thalleous Sendoris => 塔里亚斯·森达里斯
Tygren => 泰格瑞恩
Samuel Khyber => 塞缪尔·凯伯
```

代码里还为一些常见误识别做了 alias，例如：

```text
Song of War => 战争之歌
歌之力 of War => 战争之歌
Tygran / Tigran => 泰格瑞恩
Sendoris / Sendaris 类拼写变体
```

相关代码：

```text
VidAudit/lib/term_resolver.py
- load_custom_glossary_terms()
- _build_custom_glossary_aliases()
```

---

## 十五、内置静态词表

当前内置词表包括：

```text
minecraft => 我的世界
roblox => 罗布乐思
hardcore => 极限模式
creeper => 苦力怕
warden => 守卫者
```

位置：

```text
VidAudit/lib/term_resolver.py
TERM_DICT
```

---

## 十六、动态术语抽取

初稿翻译完成后，系统会再调用模型，从英文字幕和中文初稿中抽取动态术语。

提取范围：

- 游戏术语
- 角色名
- 道具名
- 地点名

限制：

```text
最多 15 个
confidence >= 0.6 才会使用
不重复已有静态/自定义术语
```

输出会缓存到：

```text
{vid}.terms.json
```

后续同一视频如果源字幕没有变化，会复用 terms 缓存。

相关代码：

```text
VidAudit/lib/term_resolver.py
- extract_dynamic_terms()
- resolve_all_terms()
- save_term_cache()
- load_term_cache()
```

---

## 十七、术语一致性强制处理

翻译完成后会执行术语统一。

逻辑是：

1. 如果英文原字幕中出现某个术语。
2. 中文台本里没有对应中文译名。
3. 或中文台本里保留了英文原词。
4. 则通过后处理尽量替换成指定中文。

相关代码：

```text
VidAudit/lib/term_resolver.py
- enforce_term_consistency()
```

注意：如果 ASR 或 YouTube 自动字幕一开始就把英文名听错，后处理只能靠 alias 和上下文补救，不能 100% 保证还原。

---

## 十八、翻译后处理

翻译初稿出来后，不会直接保存，会经过后处理。

后处理步骤：

1. 规范化换行和空行。
2. 术语统一。
3. 修复字幕缺陷。
4. 必要时二次润色。
5. 再次术语统一。
6. 计算质量指标。
7. 必要时触发定向返工。
8. 保存 `.zh.txt`。

相关代码：

```text
VidAudit/lib/translate_subtitles.py
- normalize_subtitle_text()
- repair_subtitle_defects()
- polish_script_if_needed()
- translate_subtitle()
```

---

## 十九、字幕缺陷修补逻辑

`repair_subtitle_defects()` 会处理：

1. 极短碎片行合并。
2. 连续重复行去重。
3. 没有时间戳的行，按源字幕时间戳比例回填。

目的是减少模型输出异常，例如：

```text
[00:01] 快
跑
```

被修成更可用的：

```text
[00:01] 快跑
```

---

## 二十、二次润色逻辑

当前只有模型名包含：

```text
gpt-5.3
```

才会触发二次润色。

当前主翻译模型是：

```text
gpt-5.4
```

所以默认不会触发二次润色。

如果后续希望 `gpt-5.4` 也进行二次润色，需要修改：

```text
polish_script_if_needed()
```

让它支持 `gpt-5.4`。

---

## 二十一、质量指标

翻译后会计算并保存质量指标。

输出文件：

```text
{vid}.translation_metrics.json
```

主要指标：

| 指标 | 含义 |
|---|---|
| `term_consistency` | 术语一致率 |
| `timestamp_validity` | 时间戳合规率 |
| `avg_line_length` | 平均行长 |
| `fragment_ratio` | 碎片率 |

相关代码：

```text
VidAudit/lib/translation_metrics.py
```

---

## 二十二、定向返工逻辑

如果翻译质量不达标，会触发定向返工。

触发阈值：

```text
fragment_ratio > 0.15
timestamp_validity < 0.90
term_consistency < 0.85
```

最多返工：

```text
2 轮
```

返工不是整篇重翻，而是：

1. 找出有问题的行。
2. 扩展成局部片段。
3. 让模型只修问题片段。
4. 修完后重新计算指标。
5. 只有质量变好才采用。

相关代码：

```text
VidAudit/lib/translation_rework.py
```

---

## 二十三、最终产物

正常视频翻译后，可能产生以下文件：

```text
{vid}.en.txt
{vid}.default-only.txt
{vid}.zh.txt
{vid}.terms.json
{vid}.translation_metrics.json
```

其中最关键的是：

```text
{vid}.zh.txt
```

后续报告分析默认使用它。

---

## 二十四、当前逻辑的已知风险

### 1. `gpt-5.4` 没有专属 prompt 模板

当前模型是 `gpt-5.4`，但提示词模板实际回退到 `gpt-5.2`。

建议补：

```text
prompts/translate/gpt-5.4/
```

### 2. 翻译 fallback 为空

当前配置：

```json
"fallbacks": []
```

如果 `gpt-5.4@mcfan` 网关失败，翻译阶段缺少备用模型。

建议加备用模型，例如：

```json
"fallbacks": [
  { "model": "kimi-k2.5-turbo", "endpoint": "mcfan" },
  { "model": "qwen3.6-plus", "endpoint": "mcfan" }
]
```

具体模型需要结合实际可用性测试。

### 3. 人名/专名仍受源字幕质量影响

如果 YouTube 自动字幕或 STT 把英文名识别错，例如：

```text
Ender Knights
```

被听成别的词，后续词表匹配会失败。

解决方向：

- 扩充 alias
- 根据用户词表做模糊匹配
- 对高频未知大写词做候选纠错
- 翻译前先跑一轮专名识别/恢复

### 4. 动态术语抽取依赖初稿质量

动态术语是在初稿之后抽取的。  
如果初稿已经把术语翻歪，抽取结果也可能不理想。

建议后续把“术语预识别”前置，在翻译前先基于英文字幕抽取候选专名。

---

## 二十五、建议同事/Cursor 后续优化方向

### 优先级 P0：补 `gpt-5.4` 翻译 prompt

新增：

```text
prompts/translate/gpt-5.4/system.md
prompts/translate/gpt-5.4/translate_rules.md
prompts/translate/gpt-5.4/user_full.md
prompts/translate/gpt-5.4/user_chunk.md
prompts/translate/gpt-5.4/polish_system.md
prompts/translate/gpt-5.4/polish_user.md
```

要求：

- 保持“中文二配台本”定位。
- 强化儿童/青少年口语。
- 强化时间戳保留。
- 强化专名词表优先级。
- 明确不要乱翻人名、频道名、角色名。

### 优先级 P0：给翻译阶段加 fallback

在 `model-settings.json` 中给 `translate` 增加可用 fallback。  
避免单一模型/网关失败导致任务失败。

### 优先级 P1：翻译前专名预识别

新增一个前置步骤：

```text
extract_source_proper_nouns(en_text, custom_glossary)
```

目标：

- 从源字幕中先找可能的人名/地名/阵营名/道具名。
- 与 `custom_glossary.json` 做模糊匹配。
- 将候选纠错结果注入翻译 prompt。

### 优先级 P1：强化 Songs of War 词表别名

针对用户词表做：

- 大小写归一
- 复数归一
- 常见 ASR 错拼
- 音近错拼
- 后缀错拼

例如：

```text
Ender Knight / Ender Knights
Ender Dragon / Ender Dragons
Sendaris / Sendoris
Voltaris / Voltarus / Voltarius
```

### 优先级 P1：允许 `gpt-5.4` 触发二次润色

当前只有 `gpt-5.3` 会二次润色。  
可改成：

```text
gpt-5.3 / gpt-5.4 / 指定高阶模型 都可以触发
```

但必须保留时间戳结构校验，不通过则回退初稿。

### 优先级 P2：翻译质量面板可视化

前端可展示：

- 本次翻译模型
- 术语一致率
- 时间戳合规率
- 碎片率
- 是否触发返工
- 返工采用的是 baseline 还是 reworked

---

## 二十六、可以直接丢给 Cursor 的任务提示词

下面这段可以直接复制给 Cursor：

```text
请基于本项目当前字幕翻译逻辑做一次稳健优化。重点目标是提升游戏/少儿视频中文二配台本质量，并提升用户自定义词表的人名、地名、阵营名、道具名一致性。

请先阅读以下文件：

- VidAudit/lib/pipeline_guard.py
- VidAudit/lib/translate_subtitles.py
- VidAudit/lib/term_resolver.py
- VidAudit/lib/translation_metrics.py
- VidAudit/lib/translation_rework.py
- VidAudit/pipeline.py
- VidAudit/model-settings.json
- VidAudit/prompts/translate/
- VidAudit/prompts/translate/custom_glossary.json

当前逻辑摘要：

1. Step 00.01 会确保中文字幕存在。
2. 源字幕优先级为 {vid}.en.txt > {vid}.default-only.txt，legacy {vid}.txt 默认不建议依赖。
3. SUB_LANG_MODE 默认 auto，实际等价于优先中文，没有 {vid}.zh.txt 时自动翻译。
4. 当前 translate 模型为 gpt-5.4@mcfan，但没有 gpt-5.4 专属 prompt，实际回退到 gpt-5.2 prompt 模板。
5. 翻译目标不是直译，而是中文二配台本：儿童/青少年口语、自然、短句、适合配音、保留时间戳。
6. 375 行以内一次翻全文，超过 375 行分块翻译，每块带 20 行上下文。
7. 术语系统包括 custom_glossary.json、内置静态词表、动态术语抽取。
8. 翻译后会执行术语统一、时间戳/碎片修补、质量指标计算、必要时定向返工。
9. 质量指标包括 term_consistency、timestamp_validity、avg_line_length、fragment_ratio。
10. 定向返工阈值：fragment_ratio > 0.15、timestamp_validity < 0.90、term_consistency < 0.85，最多 2 轮。

请完成以下优化：

A. 新增 prompts/translate/gpt-5.4/ 专属提示词模板，保持现有变量兼容：system.md、translate_rules.md、user_full.md、user_chunk.md、polish_system.md、polish_user.md。
B. 在 gpt-5.4 模板中强化：少儿口语化、中文二配台本、时间戳保留、不要翻译不确定的人名/频道名、用户自定义词表最高优先级。
C. 检查 term_resolver.py，增强 custom_glossary alias 处理，尤其适配 Songs of War 这类专名、人名、地名、阵营名、复数、ASR 错拼。
D. 设计或实现翻译前专名预识别逻辑：先从英文源字幕中识别可能专名，与 custom_glossary 做模糊匹配，再注入翻译 prompt。
E. 允许 gpt-5.4 触发二次润色，但必须保留时间戳结构校验；如果润色后时间戳签名不一致，必须回退初稿。
F. 给 translate 阶段建议或实现 fallback 配置，避免 gpt-5.4@mcfan 单点失败。
G. 增加必要测试，至少覆盖：已有 zh 缓存不重翻、缺 zh 自动翻译、术语强制一致、时间戳修补、gpt-5.4 prompt 路径选择、二次润色时间戳异常回退。
H. 完成后写一份变更 md，说明改动、影响范围、验证方式。

注意：不要把翻译变回直译。系统目标是“中文二配台本”，不是逐句字幕翻译。
```

---

## 二十七、验收标准

优化完成后，建议按以下标准验收：

1. 已有 `.zh.txt` 时，不重复调用模型。
2. 没有 `.zh.txt` 但有 `.en.txt` 时，会自动生成 `.zh.txt`。
3. 翻译结果保留 `[MM:SS]` 时间戳。
4. 输出不是直译腔，而是自然中文台词。
5. 用户自定义词表中的专名能稳定命中。
6. `translation_metrics.json` 正常生成。
7. 低质量翻译能触发定向返工。
8. 返工变差时不会覆盖 baseline。
9. `gpt-5.4` 能加载自己的 prompt 目录。
10. 翻译阶段有 fallback，不会因为单一网关失败直接全链路失败。

---

## 二十八、当前一句话总结

当前 VidAudit 的字幕翻译逻辑是：

```text
默认用源字幕或 STT 兜底拿到英文/默认字幕，再用 gpt-5.4@mcfan 按“少儿中文二配台本”逻辑生成 {vid}.zh.txt；翻译过程中注入用户自定义术语词表，并在翻译后做术语统一、时间戳/碎片修补、质量指标计算和必要的定向返工。
```
