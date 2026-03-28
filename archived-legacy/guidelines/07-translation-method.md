# 07 字幕翻译方法（最新版）

整理自 `translate_subtitles.py`、`audit-api-rust/src/core/worker.rs` 的成功经验，优胜劣汰后形成的统一方案。

---

## 1. 总体原则

| 原则 | 来源 | 说明 |
|------|------|------|
| **字幕源必须优先英文默认字幕** | 本轮验证结论 | 禁止直接取 YouTube 自带中文字幕（机翻质量差）；先抓默认英文字幕，再做中文二配 |
| 用 LLM 翻译，不用 YouTube 自动翻译 | Python / 06-session | 自动翻译质量差，影响分析；v7 引入 LLM 翻译后分析质量显著提升 |
| 成片级中文，非机翻 | 两处一致 | 理解上下文后用自然中文重新表达，短句、常用词、初中生能懂 |
| 少儿游戏视频语境 | Python | 明确告知「少儿游戏视频」，语气活泼自然 |
| 保留时间戳 `[MM:SS]` | 两处一致 | 硬性要求，每行必须保留起始时间戳 |

---

## 2. 提示词（最新版）

### System Prompt

```
你是资深中文字幕编辑，为二创团队产出可直接使用的成片级中文字幕。
你的翻译不是机翻，而是在理解上下文后用自然中文重新表达。
要求：通俗易懂、句子短、语法简单、意思连贯；避免拗口书面腔与成语生僻词。
```

### User Prompt（核心）

```
请将以下带时间戳的英文字幕翻译并润色为中文成片字幕。

【语境】这是少儿游戏视频（Minecraft/Roblox 等），语气要活泼自然，像小朋友看的动画片配音。

【核心原则】
- 用通俗易懂的口语化中文，初中生也能听懂：短句、常用词、语法简单、意思连贯。
- 保留原意但允许意译。不要玩拗口的书面腔，不要用成语/生僻词。

【硬性要求】
1. 时间戳：每行保留起始时间戳 [MM:SS]，禁止丢失时间戳。
2. 输出格式：只输出字幕正文，不要任何解释/标题/列表/序号/markdown。
3. 禁止项目符号：不要输出 • - * 1. 等。
4. 禁止说话人标签：不要「旁白：」「角色名：」等前缀。
5. 行长与连贯：
   - 一行尽量表达一个完整意思，不要把一句话拆得太碎。
   - 句子过长时，用更短的句子重写（可拆为两行，重复同一时间戳）。
   - 避免长定语、被动句和抽象名词堆叠。
6. 人名不翻译：Mikey, JJ, Benny, Val, KC, Noi, Kim, Aphmau 等直接保留英文。
7. 游戏/道具专有名词：首次出现时 英文（中文），如 Warden（守卫者），后续直接用中文。
8. 音效标记：[music] [applause] 等翻译为 [音乐] [掌声]。

【示例】

输入：
[00:00] So this cartoon cat
[00:02] is coming tonight to attack
[00:04] Mikey we need to build a safe house

输出：
[00:00] 那只卡通猫今晚要来攻击我们了。
[00:04] Mikey，我们得建个安全屋。

待翻译内容：
{chunk_text}
```

---

## 3. 技术参数

| 参数 | Python 当前 | Rust 当前 | 推荐（Python 工作流） |
|------|-------------|-----------|------------------------|
| 模型（实测排序） | GPT-5.2 / GPT-5.3-Codex / Gemini-3-Pro / Gemini-3-Flash | gpt-5.2 / Gemini-CS | **Gemini-3-Pro > GPT-5.3-Codex > Gemini-3-Flash > GPT-5.2** |
| 温度 | GPT系 0.25 / Gemini系 0.15 | GPT 0.25 / Gemini 0.15 | 保持当前 |
| max_tokens | 自适应（2x估算，2000~8000） | 自适应 | 保持当前 |
| 分块策略 | ≤375行一次全文；>375行分块 + 20行重叠 | 300行 | 保持当前 |
| 块间延迟 | 1s | 无 | 1s（防 rate limit） |
| 重试 | 异常重试 3 次 + 结果过短重试 | 异常 + 结果过短重试 2 次 | 保持当前 |

---

## 4. 流程与校验

### 4.1 前置

- **源字幕**：由 yt-dlp 抓取英文字幕，缓存到 `docs/.sub_cache/{vid}.txt`
- **中文检测**：`is_chinese(text)`（中文字符占比 > 30%）→ 已是中文则直接复制为 `.zh.txt`，不调用 LLM

### 4.2 分块翻译

1. 按行 split，每块 100–150 行
2. 逐块调用 LLM，拼接结果
3. 块间 sleep 1s 防 rate limit
4. 异常时重试 3 次，每次间隔 5s×attempt

### 4.3 结果校验（可选，来自 Rust）

- 若单块返回长度 < 50 字符，视为异常，重试 1 次
- 单块失败不中断全流程，可插占位符：`[MM:SS] [翻译失败，请切换英文查看原文]`

### 4.4 输出

- 保存到 `docs/.sub_cache/{vid}.zh.txt`
- Step 1 等后续步骤优先读取 `.zh.txt`，无则降级用 `.txt`

---

## 4.5 Rust 与 Python 翻译：异同与优劣

### 相同点

| 维度 | 说明 |
|------|------|
| 角色定位 | 都是「资深中文字幕编辑」、成片级中文、非机翻 |
| 核心原则 | 通俗易懂、短句、常用词、初中生能懂；保留时间戳 `[MM:SS]` |
| 硬性约束 | 只输出字幕正文；禁止解释/markdown/项目符号/说话人标签 |
| 示例 | 均有「卡通猫→安全屋」类示例，格式一致 |
| 模型与温度 | 均支持 GPT；Python 固定 0.25，Rust 按模型区分（GPT 0.25 / Gemini-CS 0.15 等） |

### 差异点

| 维度 | Python（translate_subtitles.py） | Rust（worker.rs translate_chunk） |
|------|----------------------------------|-----------------------------------|
| **语境说明** | 显式写「少儿游戏视频」「像小朋友看的动画片配音」 | 无固定「少儿」语境，靠 S0.5 分类注入风格 |
| **人名不翻译** | 提示词里列出 Mikey, JJ, Benny, Val, KC, Noi, Kim, Aphmau 等 | 无显式列表，仅分类里有 detected_names 用于别处 |
| **游戏/道具术语** | 明确「首次 英文（中文）如 Warden（守卫者），后续用中文」 | 无在翻译 prompt 里写；靠后置 domain_term_resolver 做术语统一 |
| **音效标记** | 明确「[music]→[音乐]、[applause]→[掌声]」 | 未在翻译 prompt 里写 |
| **分块大小** | 100 行/块 | 300 行/块，且 MAX_CHUNKS=16 防长视频爆量 |
| **单块重试** | 异常重试 3 次 | 单块重试 2 次 + **结果过短会重试** |
| **失败兜底** | 无占位 | 单块失败插占位符「[MM:SS] [翻译失败，请切换英文查看原文]」 |
| **风格指令** | 固定「少儿游戏、活泼自然」 | 按 S0.5 分类动态注入：dialogue/gaming→口语化，narration→讲故事，tutorial→步骤清晰等 |
| **模型分支** | 只写一套 prompt | GPT / Gemini-CS / 其他分三套 system，约束略有不同（如禁止 emoji/客套） |
| **max_tokens** | 固定 6000 | 按输入长度自适应（约 2× 估算 token，上限 8000） |
| **后处理** | 无 | 有：normalize → 翻译 → domain_term_resolver → repair_subtitle_defects（碎片合并、去重、时间戳回填） |

### 孰优孰劣（简要）

- **Python 优势**  
  - 提示词更「收窄」：少儿游戏、人名不译、游戏术语与音效规则写死，适合当前主打的 Minecraft/Roblox 二创场景，**术语与人名更稳**。  
  - 实现简单、易改 prompt、不依赖分类接口，**适合做主流程推荐**（yt-dlp + 本脚本 → .zh.txt）。

- **Rust 优势**  
  - **多类型适配**：S0.5 分类后按 dialogue/gaming/narration/tutorial 等注入风格，同一套翻译管线可服务多种内容类型。  
  - **鲁棒性更好**：结果过短重试、单块失败占位符、自适应 max_tokens、后置术语统一与缺陷修补，更适合长视频与生产环境。  
  - **可扩展**：后续要加语种、新模型或新内容类型，改 Rust 一处即可。

- **当前取舍（与 07 文档一致）**  
  - **主流程**：以 Python 为准（显式少儿游戏 + 人名/术语/音效规则），保证当前业务口径统一。  
  - **Python 已借鉴 Rust**：换风格（内容类型→风格指令）、自适应 max_tokens、结果过短重试、术语统一（TERM_DICT + enforce_term_consistency）、缺陷修补（normalize + 碎片合并 + 去重 + 时间戳回填），见 `translate_subtitles.py`。  
  - **Rust**：保留 S0.5 风格、术语与缺陷修补；若未来统一走 Rust 管线，建议把 Python 的人名不译、游戏术语、音效规则等**迁到 Rust 的翻译 prompt 或前/后处理**里。

---

## 5. 优胜劣汰结论

| 项目 | Python 原版 | Rust 原版 | 取舍 |
|------|-------------|-----------|------|
| 少儿游戏视频语境 | ✅ 显式 | ❌ 无 | **保留** Python 的显式说明 |
| 人名不翻译列表 | ✅ Mikey, JJ… | ❌ 无 | **保留** Python 的显式列表 |
| 游戏专有名词首次 英文（中文） | ✅ 有 | ❌ 无 | **保留** Python |
| [music]→[音乐] | ✅ 显式 | ❌ 无 | **保留** Python |
| 示例（卡通猫、安全屋） | ✅ 贴近实际 | ✅ 类似 | **保留** Python 版本 |
| S0.5 内容分类→风格指令 | ❌ 无 | ✅ dialogue/gaming/narration 等 | **延后**，Python 工作流暂不引入 |
| 术语一致性（domain_term_resolver） | ❌ 无 | ✅ Minecraft→我的世界 等 | **延后**，prompt 中「首次 英文（中文）」可覆盖大部分 |
| 缺陷修补（碎片合并、去重、时间戳回填） | ❌ 无 | ✅ repair_subtitle_defects | **延后**，若发现碎片/重复问题再加 |
| 分块 100 vs 300 | 100 | 300 | **100–150**，兼顾上下文与 TPM 安全 |
| 结果过短重试 | ❌ 无 | ✅ 有 | **采纳** Rust 逻辑 |

---

## 6. 与流水线的关系

**推荐流程**（唯一推荐）：

```
yt-dlp 抓英文字幕 → docs/.sub_cache/{vid}.txt
                        ↓
              translate_subtitles.py (本方法)
                        ↓
              docs/.sub_cache/{vid}.zh.txt
                        ↓
              Step 1 (Gemini + GPT) 优先用 .zh.txt
                        ↓
              Step 3 蒸馏 → 最终 Markdown 报告
```

**不推荐**：czyd（YouTube 链接直出中文字幕）方式已弃用——耗时长、易出错，仅作实验/存档，见 `prompts/translate-youtube-native.md`。

---

## 7. 关键文件索引

| 文件 | 用途 |
|------|------|
| `translate_subtitles.py` | **推荐** Python 翻译脚本（yt-dlp + GPT → .zh.txt） |
| `audit-api-rust/src/core/worker.rs` | Rust 翻译管线（translate_chunk、domain_term_resolver、repair_subtitle_defects） |
| `prompts/step1-final-v9.md` | Step 1 方案（含翻译说明） |
| `guidelines/06-session-handoff.md` | 当前状态与下一步 |
| `fetch_subtitle_czyd.py` | **已弃用** czyd 直出字幕，仅存档/实验 |

---

## 更新记录

| 日期 | 内容 |
|------|------|
| 2026-02-17 | 初版，整理自 Python + Rust 两套实现，优胜劣汰形成统一方案 |
| 2026-02-17 | 新增 4.5：Rust 与 Python 翻译的异同与优劣对比 |
| 2026-02-17 | Python 借鉴 Rust：换风格、自适应 max_tokens、术语统一、缺陷修补，保证中文字幕更流畅、更符合国人阅读习惯 |
