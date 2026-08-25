# 方向层实施计划（前端「先看方向」）

> 目标读者：执行本计划的编码 agent（Cursor / Claude Code）。
> 所有行号基于分支 `claude/video-audit-report-readability-3ac9aa`，已逐条核对。
> 动手前先 `git pull` 并重新确认行号；行号漂移时以**锚点字符串**为准（每步都给了锚点）。

---

## 0. 背景与边界

### 要解决的问题

用户（非技术，内容团队负责人）的原话：

> 报告展示出来的东西过于细节，反倒忽略了一些原则性的根本规律……
> 其实只要这句话给到运营或者封面，他们就知道怎么去改了，因为这是一个副驾驶系统，
> 并不是生产线标准化的验收工具。系统不需要把话说太细，而是将方向性的问题纠正出来，该细则细。
> 整套系统的检验标准还是没问题，就是给到用户的时候，乱的很，应该是后端一套，前端一套，
> 主要是上手方便容易。

### 核心诊断（已用 9 份真实产物验证）

上游阶段**每条视频都算出了方向性结论**，但 `prompts/step-03-01-distill/distiller.md` 的输出模板没有对应槽位，因此这些结论全部丢失；同时模板强制 11 个固定板块，导致同一发现被重复 6 次填满版面。

| 上游已产出 | 位置 | 命中率 | 现状 |
| --- | --- | --- | --- |
| 总编交接卡 5 行（含**最优先动作**） | `step-01-06-scoring.md` `## 总编交接卡` | 视频 5/5 | 报告 0 次出现 |
| 前提强度 + 天花板/地板 | `step-00-09-premise.md` | 9/9 | 仅弱前提有落点 |
| 核心判断（前提/执行/混合）+ 承诺兑现路径 | `step-01-05-diagnosis.md` | 9/9 | 报告 0 次出现 |
| 冷场严重程度（致命/较重） | `step-01-01-story.md` | 9/9 | 两个问题等权铺开 |
| 节奏判断（如「两头紧、中间松」） | `step-01-01-story.md` | 9/9 | 只剩裸分 R1 |
| 留存曲线类型（山脉/平原/悬崖） | `step-01-02-data.md` | 视频 5/5 | 9 份里 1 份偶然带过 |

### 硬边界：本计划**不动**后端

- `prompts/` 全目录 **0 字节改动** → `scripts/prompt_fingerprint.py` 指纹不变 → **本计划全程不需要跑 `regression_check.py`**（除 Step 4 例外，见该步说明）。
- 评分/评级/诊断口径 0 改动：七维算法、等级阈值（SSS≥9.0 / S≥8.2 / A≥7.2 / B≥5.5 / C≥3.5）、底盘分、破格升级、红线规则全部原样。
- `report.md` 生成逻辑 0 改动，含 `pipeline.py:1795` 的封面拼接行为。**已落盘的 61 份历史报告一份都不重跑。**
- `report_summary.json` 结构除 Step 4 新增 1 个键外不变。

### 关键设计约束：方向层只做「选 + 引 + 排」，绝不新增判断

前端渲染的每一句话都必须能在 `step-*.md` 里逐字找到；唯一的例外是「标尺句」，它必须能在 `prompts/` 里逐字找到（由 `check_principles.py` 强制）。**禁止前端二次创作措辞、禁止前端计算新分数、禁止前端调 LLM。**

### 用户硬性偏好（违反即返工）

- 桌面端口径，**不做移动端适配**。
- **禁用圆角**：所有新增元素 `border-radius: 0`。复用 `.surface-panel` / `.surface-panel-strong` 时必须本地覆盖（它们带 `--radius-xl`）。
- 避免刺眼深黑主色调；重层次感与换行节奏，适合长时间阅读。
- **信息收紧不能以牺牲关键证据和理由为代价**。折叠 ≠ 保留，关键证据必须默认可见。
- 正文精读是主阅读轨，默认可见；补充材料才折叠。
- 分类体系必须稳定通用，不要临时拼凑标签。
- 需要讲解的指标要前端可见、可**单独**解释。
- 简体中文，大白话。

---

## 1. 验收标准

全部满足才算完成：

1. `/r/-7AhPzV6yi8` 第一屏出现 `#detail-direction`，含三张卡（选题 / 剪辑 / 封面），每张卡有「你这条在哪」「下一刀」两行。
2. 两个评级各自标注归属：视频评级不带后缀，封面评级带「点击冲动 X/10，另一把尺子」。
3. `/r/txt_5b0026a1525f_192504`（D 级纯文本）：标题变「这条要不要继续做」，封面卡**整张不渲染**，「最值得抄的一笔」**不渲染**。
4. `/r/txt_9fe011950538_013112`（D 级，正文写「无有效亮点」）：「最值得抄的一笔」不渲染。
5. 「亮点深拆」「可复用的认知」两节在正文里**默认展开**。
6. 封面 `# Part 1 / # Part 2` 收进折叠；红线全过时压成一行；侧栏目录不再出现封面的 8 个 h2。
7. 页面上不再出现：`发现问题 0 个`、`核心受众 —`、`学习价值:`、`风险级别:`、`这份报告适合先快速扫读`。
8. 口径说明（七维定义 / 底盘分 / 等级阈值）**默认可见**，不在折叠里。
9. `python3 VidAudit/scripts/check_principles.py` 退出码 0。
10. `npm run build` 在 `VidAudit/audit-web-astro/` 下通过，61 份报告全部生成、无报错。
11. 手动抽查 `Dh5VQs0G37o`（视频 A / 封面 A）与 `2C6omXxIcyE`（视频 S / 封面 SSS）：两个评级不混淆，卡片内容与各自 `step-*.md` 一致。

---

## 2. Step 0 — 纯删除（不写新逻辑，优先做）

> 这一步单独上线就能消掉用户抱怨里最直接的两条：「该露的被折叠了」「页面说没硬伤、正文一堆问题」。全是删除，无新增行为风险。

### 0.1 放出被折叠的高价值章节

**文件**：`audit-web-astro/src/lib/markdown.ts`
**锚点**：`const collapseHintMap: Partial<Record<string, string>> = {`（当前 487 行）

删除这两行：

```ts
    '亮点深拆': '亮点证据较长，按需展开',
    '可复用的认知': '培训复盘时再展开',
```

保留 `故事速览` / `故事线×观众体验` / `延伸参考` 三个折叠（它们是补充材料）。

**为什么安全**：`sectionMap`（478 行）不动，这两节仍走和已默认展开的《问题诊断》完全同一条渲染路径；`transformSectionBlocks` 里 h2 永远留在 `<details>` 外面（545 行模板），锚点零风险。

### 0.2 删 KpiBar 整块（一删四修）

**文件**：`audit-web-astro/src/pages/r/[vid].astro`
**锚点**：`<KpiBar overview={overview} />`（当前 469 行）

1. 删这一行。
2. 删文件顶部对 `KpiBar` 的 import。
3. 删除文件 `audit-web-astro/src/components/KpiBar.astro`。

**这一删同时修掉四个问题**（`KpiBar.astro` 内实证）：
- 第 16/20 行：本页**第三次**重复显示视频/封面评级。
- 第 23-24 行：`核心受众 {overview.audience || '—'}` —— `audience` 字段 61/61 全空，恒显示 `—`。
- 第 27-28 行：`发现问题 {overview.issueCount} 个` —— `improvement_count` 在 9 份里 4 份为 0，而正文明确写着 2-3 个问题诊断，**页面与正文自相矛盾**。
- 第 39 行：`border-radius: 0 0 var(--radius-xl) var(--radius-xl)` —— 全页唯一圆角违例。

### 0.3 删两个装饰性标签

**文件**：`[vid].astro`
**锚点**：`<span class="detail-tag detail-tag--accent">学习价值:`（当前 294 行）

删除「学习价值」和「风险级别」两个 `<span class="detail-tag ...">`，以及 `formatLearningValue` / `formatRiskLevel` 的 import（若无其它调用点，用 `grep -rn` 确认后连函数一起删）。

**理由**：`scripts/build_frontend_assets.py:343-354` 的两个 `high` 分支都要求 `issue_total >= 5`，而 `issue_total = improvement_count(被 pipeline.py:598 夹到 ≤3) + audit_issue_count(恒 0)`，**最大只能到 3，high 永久不可达**。manifest 实测 `risk_level` low 57/61、`learning_value` medium 39/61 —— 93% 的报告上是常量装饰。

> `build_frontend_assets.py` 里那几个不可达分支**本轮不改**（属于评分派生口径，用户说了检验标准不动）。在 `:343` 上方加一行 `# TODO-LATER: high 分支因 issue_total 上限被夹到 3 而永久不可达，待评分派生口径统一时处理`。

### 0.4 删决策标签渲染

**文件**：`[vid].astro`
**锚点**：`<div class="detail-quicklook__tags">`（当前 378 行）

删除这个 `<div>` 及其内部渲染。**`buildReportDecisionTags` 函数本身保留** —— `index.astro` 与两个列表卡 island 仍在用。

**理由**：这是列表页的筛选词汇，读者已经点进详情页了，不需要再看一次分类标签。

### 0.5 删重复的评级卡

**文件**：`[vid].astro`
**锚点**：`<section class="detail-score-forecast surface-panel" id="detail-scores">`（当前 397 行）之后

删掉该 section 顶部的「综合评级 / 综合得分」两张卡（Hero 里已有，滚动距离不到一屏，是第二次重复）。**保留七维表本体**。

### 0.6 删热点校准补充整块

**文件**：`[vid].astro`
**锚点**：`<h2 class="detail-hotspot__title">重播热点校准补充</h2>`（当前 602 行）

删除 `<div class="detail-hotspot">`(601 行) 整块，以及对应 CSS `.detail-hotspot`(1995 行) / `.detail-hotspot__title`(2003 行)。

**理由**：整块只有一段写死文案、不含本条视频数据，9 份里 1 份命中。

### 0.7 删套话导读字段

**文件**：`audit-web-astro/src/lib/report.ts`

1. 删 `[vid].astro:354` 的 `<p class="detail-hero__summary">{quickSummary.recommendation}</p>` 及 CSS `.detail-hero__summary`(907 行)。
2. 在 `buildDetailQuickSummary`（当前 221-237 行）里删除三个字段：
   - `recommendation`（写死 4 句文案）
   - `audience`（永远走 fallback 套话）
   - `issueFocus` —— 这就是「当前没有明显硬伤」这句和正文打架的措辞出处（233 行）
3. 连带删除只被上述字段调用的函数：`getDetailRecommendationText`(130-139 行)、`getReportAudienceText`(124-128 行)、`getReportReadingPath`（连同 `readingPath` 字段与 import）。删前用 `grep -rn` 确认无其它调用点。
4. **保留** `summaryText` / `primaryDecision` / `tags` / `compareCandidates`（列表页与其它组件仍在用）。

### Step 0 自检

```bash
cd VidAudit/audit-web-astro && npm run build
```

构建通过后，`grep` 产物确认下列字符串全部消失：

```bash
cd VidAudit/audit-web-astro && grep -rl "发现问题\|核心受众\|适合先快速扫读\|学习价值:\|风险级别:" dist/ ; echo "exit=$?"
```

期望：无输出（`exit=1`）。

---

## 3. Step 1 — 方向层三张卡（核心）

### 3.1 数据来源与取用位置

**全部在前端构建期完成**，读 `ReportDetailData.stageResults`（`report-types.ts:294` 已声明，`STAGE_RESULT_KEYS` 见 `report-types.ts:1-11`）。

**为什么放前端不放 pipeline**：放前端，**已落盘的 61 份历史报告改完立刻全部生效**；放 pipeline 只对重跑的新报告生效，要花 LLM 费用重跑 61 条。

需要用到的 stage key：

| key | 抽什么 |
| --- | --- |
| `step_00_09_premise` | 前提强度、天花板/地板、判断理由 |
| `step_01_05_diagnosis` | 核心判断、承诺兑现路径、策划层该改什么 |
| `step_01_06_scoring` | 总编交接卡 5 行 |
| `step_01_01_story` | 节奏判断、冷场严重程度 |
| `step_01_02_data` | 留存曲线类型 |
| `step_01_03_cover` | 封面评级、点击冲动分、红线命中、六维表、如果只改一个方向 |

### 3.2 新增文件 A：`audit-web-astro/src/lib/principles.json`

**只放「标尺句」常量，5 条以内。** 每条 6 个字段，`text` 必须是 `source` 指向那一行的**逐字子串**，禁止改写、禁止合并两行。

```json
[
  {
    "id": "cover.eyeball.minecraft",
    "lane": "cover",
    "key": "minecraft",
    "text": "记住：对 Minecraft 来说，真正高档封面不是“画得完整”，而是“事件一眼成立、危险一眼成立、输赢一眼成立”。",
    "source": "prompts/cover/scoring_minecraft_v11.md:85",
    "audience": "封面设计"
  },
  {
    "id": "cover.eyeball.roblox",
    "lane": "cover",
    "key": "roblox",
    "text": "记住：对 Roblox 来说，真正高档封面不是“够亮”，而是“玩法冲突、结果问题、体量反差一眼就让人想点”。",
    "source": "prompts/cover/scoring_roblox_v11.md:85",
    "audience": "封面设计"
  },
  {
    "id": "cover.eyeball.generic",
    "lane": "cover",
    "key": "generic",
    "text": "无论频道类型是什么，都优先判断它是否在卖\"事件\"。",
    "source": "prompts/cover/analyst_generic_v10.md:307",
    "audience": "封面设计"
  }
]
```

> 三条原文均已逐行核对存在。**不要自行往这个文件里加条目**——每加一条都要先确认 `prompts/` 里有逐字原文，并同步更新 `check_principles.py`。

### 3.3 标尺句的触发规则（防退化的关键）

**这是本计划最重要的一条规则，实现时不得简化。**

标尺句是常量，所以必须**只在真的没做到时才出现**，否则同品类每份报告都印同一句话 → 退化成新套话。

```
仅当【封面六维里得分率最低的那一维】∈ {视觉钩子, 好奇驱动, 关系/冲突}
且 该维得分率 < 1.0
时，才渲染标尺句。
否则 standard = null，只渲染「你这条在哪」+「下一刀」。
```

**为什么用这三维当闸门**：这三维正是「事件 / 危险 / 输赢一眼成立」在评分卡上的对应项。如果最低维是「移动端清晰度」或「点击契约」，那这句 MC 标尺不是对症的话，说了就是说教。

实测效果：
- `-7AhPzV6yi8`：最低维 视觉钩子 1.5/2 = 0.75 → **出**标尺句。
- `Dh5VQs0G37o`：最低维 点击契约 0/1 → **不出**（它的问题是标题与封面承诺断裂，不是「一眼成立」）。

**已验证会失败的做法，不要采用**：按七维最低分维度查一张常量表。实测 `R1` 是七维最低维 6/9，并列时固定序又选中 `R1` → 剪辑卡在 **7/9** 份报告上字面相同。更糟的是会自我矛盾：`txt_7f929c873d58_190808.report.md:17` 的 `G2=5.0` 扣分理由是「职场黑话太多，小朋友完全听不懂」，而按维度查表给 `G2` 配的原则是 `prompts/step-01-06-scoring/common.md:49`「重复关键信息……不应按成人效率标准扣分」——**一个说扣、一个说别扣，印在同一张卡上**。所以 video / premise 两条 lane **不使用任何常量原则句**，全部用上游 per-video 原句。

### 3.4 新增文件 B：`audit-web-astro/src/lib/direction.ts`

纯函数，无副作用。导出：

```ts
export interface DirectionCard {
  lane: 'topic' | 'cut' | 'cover';
  role: string;           // 「给选题」「给剪辑」「给封面」
  standard: string | null; // 标尺句，见 3.3；为 null 时不渲染引用块
  standardSource: string | null;
  place: string;           // 「你这条在哪」
  action: string;          // 「下一刀」
}

export interface DirectionLayer {
  mode: 'improve' | 'stop';   // stop = 差片，标题换成「这条要不要继续做」
  headline: string;           // improve: '三句拿去就能改' / stop: '这条要不要继续做'
  videoGrade: string;
  coverGrade: string | null;
  coverImpulse: string | null;
  cards: DirectionCard[];
  bestBit: string | null;     // 「最值得抄的一笔」，差片或无亮点时为 null
}

export function buildDirectionLayer(data: ReportDetailData): DirectionLayer | null;
```

#### 3.4.1 抽取正则（**已在 9 份真实产物上验证命中率，照抄，不要自行"优化"**）

上游同一字段存在 `**key**：` 与 `key：` 两种写法（`Dh5VQs0G37o` 用后者，其余用前者），所有正则必须用 `\**` 容错。

```ts
const RE = {
  // step_00_09_premise —— 9/9
  premiseStrength: /前提强度\**\s*[：:]\s*\**\s*(强前提|中性前提|弱前提)/,
  premiseCeiling:  /P5\s*天花板\/地板\s*\|\s*([^|]+?)\s*\|/,
  premiseReason:   /判断理由\**\s*[：:]\s*(.+)/,

  // step_01_05_diagnosis —— 核心判断/承诺兑现路径 9/9，策划层该改 4/9
  diagCore:    /核心判断\**\s*[：:]\s*\**\s*(.+?)\**\s*$/m,
  diagPath:    /承诺兑现路径\**\s*[：:]\s*\**\s*(.+?)\**\s*$/m,
  diagPlanFix: /如果不能[，,]\s*策划层该改什么\**\s*[：:]\s*(.+)/,

  // step_01_06_scoring —— 视频 5/5（纯文本报告 0/4，见 3.4.3 兜底）
  handoffBlock: /##\s*总编交接卡\s*\n([\s\S]*?)(?=\n##\s|$)/,
  // 块内逐行：`- **最优先动作**：xxx` 或 `- 最优先动作：xxx`
  // handoffLine(k) = new RegExp(`${k}\\**\\s*[：:]\\s*(.+)`)

  // step_01_01_story —— 节奏判断 9/9
  rhythm:   /节奏判断\**\s*[：:]\s*(.+)/,
  severity: /严重程度\**\s*[：:]\s*\**\s*(\S+?)\**\s*$/gm,

  // step_01_02_data —— 视频 5/5（纯文本无 heatmap，正常缺失）
  curveType: /曲线类型\**\s*[：:]\s*【?\s*([^】\n]+?)\s*】?\s*$/m,

  // step_01_03_cover —— 视频 5/5
  coverGrade:   /\|\s*最终评级\s*\|\s*\**\s*(SSS|S|[A-D])\s*级/i,
  coverImpulse: /\|\s*点击冲动分\s*\|\s*([\d.]+)/,
  coverRedline: /\|\s*红线命中\s*\|\s*([^|]+?)\s*\|/,
  coverDimRow:  /\|\s*(视觉钩子|好奇驱动|情绪冲击|关系\/冲突|移动端清晰度|点击契约)\s*\|\s*(\d)\s*\|\s*([\d.]+)\s*\|\s*([^|]*?)\s*\|/g,
  coverDirection: /##\s*如果只改一个方向\s*\n([\s\S]*?)(?=\n##\s|\n---|$)/,
  coverFallbackDirection: /##\s*改进建议[^\n]*\n([\s\S]*?)(?=\n##\s|\n---|$)/,
};
```

#### 3.4.2 必需的清洗helper

抽出来的原文必须过这三个 helper，否则第一屏会出现整段 markdown 和残留 `**`：

```ts
// 1. 去 markdown 标记
function clean(s: string): string {
  return (s || '').replace(/\*\*/g, '').replace(/^[-*•\s]+/, '').trim();
}

// 2. 截到第一句（上游有些字段是整段，实测 Dh5VQs0G37o 的 承诺兑现路径 是一整段）
function firstSentence(s: string, maxLen = 110): string {
  const c = clean(s);
  const m = c.match(/^[\s\S]*?[。！？!?]/);
  const out = m ? m[0] : c;
  return out.length > maxLen ? out.slice(0, maxLen).trimEnd() + '…' : out;
}

// 3. 「无」「暂无」「N/A」视为空（实测 -7AhPzV6yi8 的 策划层该改 = 「无」，
//    若不过滤，选题卡的「下一刀」会渲染出「无」）
function nonEmpty(s: string | undefined): string {
  const c = clean(s || '');
  return /^(无|暂无|N\/A|-|—)$/i.test(c) ? '' : c;
}
```

#### 3.4.3 交接卡在纯文本报告上的兜底

`## 总编交接卡` 视频 5/5 命中，纯文本报告 0/4。缺失时依次回退到 `report.md`：

| 交接卡字段 | 兜底来源（`report.md`） |
| --- | --- |
| 最优先动作 | `## 如果只改一件事` 段内 `一句话结论：` → 退 `**改后**：` |
| 最大问题 | `## 问题诊断` 段内首个 `**现象**：` |
| 最大亮点 | `## 亮点深拆` 段内首个 `### ` 标题 |

加兜底后实测三个字段均 **9/9** 命中。

#### 3.4.4 三张卡的组装规则

**落点与动作全部是上游原句的直接引用 + 固定模板拼接。前端不写新措辞。**

```
mode 判定：
  isStop = videoGrade ∈ {C, D}  ||  premiseStrength === '弱前提'
  headline = isStop ? '这条要不要继续做' : '三句拿去就能改'

── 卡 1 · 给选题 ──
role   = isStop ? '给选题（先决定要不要做）' : '给选题'
standard = null            // premise lane 不用常量句，见 3.3
place  = `${强度}，天花板/地板 ${天花板地板}。病根判的是「${核心判断}」，承诺兑现路径「${firstSentence(承诺兑现路径)}」。${firstSentence(判断理由)}`
action = nonEmpty(策划层该改) 
      || (isStop ? 最优先动作 : '前提本身托底，别换题——问题在执行层，看下面两张卡。')

── 卡 2 · 给剪辑 ──
role   = '给剪辑'
standard = null            // video lane 不用常量句，见 3.3
place  = `${最大问题} ${冷场预警 N 处（致命/较重…）}${节奏「X」}${，留存曲线Y型}`
         —— 严重程度数组为空时省略该子句；曲线类型缺失时省略该子句
action = 最优先动作

── 卡 3 · 给封面 ── （仅当 coverGrade 抽到时渲染，否则整张不输出）
role   = '给封面'
standard = 按 3.3 规则决定
place  = `封面 ${coverGrade} 级（点击冲动 ${coverImpulse}/10，另一把尺子），红线命中 ${红线}。六维最低是 ${维名} ${得分}/${满分}：${该行关键判定}`
action = coverDirection 首条非「为什么」开头的行  ||  coverFallbackDirection 首条
      || '（上游未给方向，看下面封面报告全文）'

── 底部 · 最值得抄的一笔 ──
bestBit = (!isStop && highlightOk) ? 最大亮点 : null
其中 highlightOk = !/无有效亮点|无亮点|不可直接/.test(report.md 的《亮点深拆》段)
```

#### 3.4.5 三级兜底（宁缺勿滥）

1. 单个字段抽不到 → 该子句不渲染，**不显示占位符、不显示 `—`**。
2. 一整张卡的必需字段抽不到（如无封面产物）→ **该卡整张不渲染**。纯文本报告因此只出 2 张卡，这是设计不是 bug。
3. 三张卡全空（理论上不会）→ `buildDirectionLayer` 返回 `null`，整个 section 不输出，页面退回现状，**不留空壳**。

### 3.4.6 封面品类怎么取（关键：不要在 TS 里复刻判定）

标尺句需要品类键（minecraft / roblox / generic）。

- 若 `report_summary.json` 有 `cover_profile` 字段 → 直接用。
- **若没有（历史 61 份都没有）→ 用 `generic` 那条**。

**严禁在 TS 里重新实现 `lib/llm_client.py:1376` 的 `detect_cover_prompt_profile`。** 那会造成第二套品类口径，和真正给这张封面打分的 python 侧静默分叉（前端判成 minecraft、实际用 generic prompt 评的分），而自检脚本查不到这种漂移。用户明确要求「不接受双口径并存」。

补齐 `cover_profile` 是 Step 4 的事。

### 3.5 新增文件 C：`VidAudit/scripts/check_principles.py`

两个断言，跑一次几十毫秒。**这是 `prompts/` 与前端之间唯一的耦合点**——谁改了 prompt 里那句原则、或改了上游输出的小标题，跑一次就红，不会静默给运营看一句已经作废的口径。

```
断言 A —— 引文不漂移
  逐条读 principles.json，打开 source 指的文件、取那一行（±2 行容差）。
  把 text 与该行都归一化：去掉 `*` `>` `- ` 空格，全角引号 “ ” 「 」 统一成 "。
  断言 text 是该行的子串。不中则 print id + source 并 exit 1。

断言 B —— 抽取器不断线
  遍历 audit-web-astro/public/reports/：
    *.step-00-09-premise.md          → 100% 命中 前提强度
    *.step-01-05-diagnosis.md        → 100% 命中 核心判断
    视频报告(非 txt_ 前缀) 的 *.step-01-06-scoring.md → 100% 命中 `## 总编交接卡` 三行
    视频报告的 *.step-01-03-cover.md → 100% 命中 六维表，且命中
                                       「如果只改一个方向」或「改进建议」之一
  任何一项掉线 exit 1，并打印掉线的文件名。
```

**注意**：正则必须与 `direction.ts` 里的**完全一致**（含 `\**` 容错）。在脚本头部注释里写明「本文件正则须与 `audit-web-astro/src/lib/direction.ts` 的 RE 常量保持同步」。

**不要挂进 `regression_check.py`** —— 用户现有的验收口令是「4/4 PASS」，挂进去会变成 5/5，破坏既有口径。独立脚本运行。

### 3.6 插入点与 DOM

**文件**：`[vid].astro`
**位置**：`#detail-summary` section 的 `</section>` 之后、`#detail-scores` section（锚点 `<section class="detail-score-forecast surface-panel" id="detail-scores">`，当前 397 行）之前。

```html
{directionLayer && (
  <section class="detail-direction" id="detail-direction">
    <div class="detail-direction__head">
      <div class="ui-kicker">先看方向</div>
      <h2 class="detail-direction__title">{directionLayer.headline}</h2>
      <div class="detail-direction__grades">
        <span>视频 {directionLayer.videoGrade} 级</span>
        {directionLayer.coverGrade && (
          <span>封面 {directionLayer.coverGrade} 级（点击冲动 {directionLayer.coverImpulse}/10，另一把尺子）</span>
        )}
      </div>
    </div>

    {directionLayer.cards.map((card) => (
      <article class="direction-card" id={`lane-${card.lane}`}>
        <div class="direction-card__role">{card.role}</div>
        {card.standard && (
          <blockquote class="direction-card__standard">
            {card.standard}
            <cite>{card.standardSource}</cite>
          </blockquote>
        )}
        <div class="direction-card__field">
          <span class="direction-card__k">你这条在哪</span>
          <span class="direction-card__v">{card.place}</span>
        </div>
        <div class="direction-card__field">
          <span class="direction-card__k">下一刀</span>
          <span class="direction-card__v direction-card__v--action">{card.action}</span>
        </div>
      </article>
    ))}

    {directionLayer.bestBit && (
      <div class="direction-bestbit">
        <span class="direction-bestbit__k">最值得抄的一笔</span>
        <span>{directionLayer.bestBit}</span>
      </div>
    )}
  </section>
)}
```

**体量硬上限**：每张卡两行合计 ≤130 字，整层 ≤450 字（不含评级行与「最值得抄的一笔」）。超出时在 `direction.ts` 里用 `firstSentence` 收紧，不要在模板里截断。

### 3.7 样式（尽量复用，别新造）

可直接复用的现成类（都已是直角，合规）：
- 引用块：`global.css:678-724` 的 `.cognition-card` / `__quote` / `__explain`
- 语义色左边框：`global.css:626-667` 的 `.insight-section--highlight` / `--problem`
- 卡片外壳：`[vid].astro:1223-1249` 的 `.detail-quicklook__grid` / `__card` / `__label` 一组类名（目前已无消费点，可直接接管，接管后就不必再走 Step 4 的死 CSS 删除）

**若用 `.surface-panel` / `.surface-panel-strong`（`global.css:149/155`），必须本地覆盖 `border-radius: 0`** —— 它们自带 `--radius-xl`。

`[MM:SS-MM:SS]` 形式的时间戳要能点击跳播放器：`linkifyTimestamps`（`markdown.ts:743`）只作用于 `renderMarkdown` 的产物，方向层是独立 DOM，需要让 `TimestampLinkBinder`（`[vid].astro:663`）也覆盖 `#detail-direction`，或在 `direction.ts` 里对 place/action 做同样的 linkify。

### 3.8 注册导航入口

**文件**：`report.ts`
**锚点**：`const REPORT_READER_SECTIONS: ReportReaderSection[] = [`（当前 40 行）

在数组**首位**插入：

```ts
  { id: 'detail-direction', label: '先看方向', note: '三句拿去就能改的话' },
```

改完 jumpbar（`[vid].astro:359` 的 `readerSections.map`）和 `ChapterNav`（662 行）两个入口自动长出来，不用手改。

---

## 4. Step 2 — 封面轨折叠 + 红线压缩 + 目录截断

> **这三件事必须在同一个 commit 里完成。** 只做前两件会让 `ChapterNav` 卡死，见 4.3。

### 4.1 封面两个 h1 收进折叠

**文件**：`markdown.ts`
**位置**：在 `transformCoverScorecard`（567 行）**之后**新增一个小函数，在 `enhanceStructuredBlocks` 里调用。

做法：找到 `<h1 id="part-1评分卡">` / `<h1 id="part-2分析报告">`，把它到下一个 `<h1>`（或结尾）之间包进 `<details>`，**h1 留在 `<details>` 外面**。完全照抄 `markdown.ts:545` 的形状，复用 `.article-collapse__*` 全套样式（`[vid].astro:1824-1874`），零新 CSS。

**⚠ 不要走 `sectionMap` 从 h2 下刀**：`transformSectionBlocks`（465 行）按 h2 的字符位置平铺切割，会把 `cover-panel` 的 `</div>` 切进新 wrapper，产出破碎嵌套。

### 4.2 红线全过压成一行

**文件**：`markdown.ts`
**锚点**：`/(<h2[^>]*>\s*红线扫描\s*<\/h2>\s*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g`（当前 660-661 行）

在生成 `itemsHtml` 之后判断：**若解析出的所有行都是 `passed`**，则只输出一行摘要 `红线全过（强 N 条 · 普通 M 条，0 命中）`，把 9 行明细放进一个默认关闭的 `<details>`。

**判定必须基于逐行解析结果**（现有代码 671 行已有 `passed` 变量），**不要去读《总评》表里那句「强 0 条 · 普通 0 条」** —— 那两个数是模型另写的，与明细可能不一致；`Dh5VQs0G37o` 实测有一条真实 ✅（普通 / 文字遮挡主体），若按总评行判断会被误折叠，违反「关键证据不牺牲」。

### 4.3 目录截断（**同 commit 必做**）

**文件**：`[vid].astro`
**锚点**：`const articleHeadings = data.headings.filter((heading) => heading.depth === 2 && heading.text !== '架构总览');`（219 行）

改成：先找到第一个 `depth === 1` 的 heading 下标，只保留它之前的 `depth === 2`。

```ts
const coverH1Index = data.headings.findIndex((h) => h.depth === 1);
const articleHeadings = (coverH1Index === -1 ? data.headings : data.headings.slice(0, coverH1Index))
  .filter((heading) => heading.depth === 2);
```

**为什么必须同 commit**：不截断的话，封面那 8 个 h2 会落进 4.1 新建的闭合 `<details>` 里，点目录跳不动，而且 `ChapterNav` 的 `IntersectionObserver` 永不相交，会把整个封面区间的 active 态**卡死在首项**。

顺手删掉同一行里的死过滤 `heading.text !== '架构总览'` —— 9/9 报告里 0 个该标题，且 `- 架构:` 块在 `[vid].astro:203` 的 `extractArchitectureOverview` 就已被剥走。配套死 CSS 在 `[vid].astro:1889-1897`，一并删。

封面入口靠已有的 `dividerHeadingId` 机制（`getCoverDividerHeadingId`，197-201 行）保留，`ChapterNav` 的 `dividerLabel="封面报告"` 不动。

### 4.4 ChapterNav 处理折叠内锚点

**文件**：`islands/ChapterNav.svelte`

加一个 `hashchange` handler：跳转目标若在闭合的 `<details>` 内，则 `details.open = true` 后再滚动。约 3 行。

---

## 5. Step 3 — 口径说明默认可见

**文件**：`[vid].astro`
**数据**：`scoringLogicNotes`（278-282 行）
**当前位置**：`{scoringLogicNotes.map((note) => <li>{note}</li>)}`（630 行），埋在「原始产物」折叠里。

把它移到 `#detail-direction` 下方，作为一块**默认可见**（不是 `<details>`）的窄条，标题写「这些词是什么口径」。

**理由（用户硬性偏好）**：「需要讲解的指标要做成前端可见、可单独解释的独立维度」。方向层第一屏会出现「地板 B」「一眼成立」「无效冷区」这些词，正因为要用这些词，解释就必须默认可读。折叠起来的口径说明还是折叠。

同时把 `scoringLogicNotes` 的措辞去黑话化——现有第 2 条是「B1 与 L1 共同构成底盘分，R1 调节节奏修正，M1 / M2 决定爆发加成」，改写成大白话，并统一用 `SCORE_DIMENSION_META`（`report.ts:48-56`）里的中文名，不要再出现「社交弹药」「爆发加成」这类只在内部用的词。

在「原始产物」区加一行说明：**「上面三张卡是索引，这里是后端全量产物，口径以这里为准。」** 并保留 `report.md` / `report_summary.json` 直链。

---

## 6. Step 4 — `cover_profile` 落库（唯一动后端的一步）

> 只为让标尺句能区分 minecraft / roblox / generic。**这是唯一需要跑回归的一步。**

### 6.1 pipeline 写入

**文件**：`VidAudit/pipeline.py`
**锚点**：`summary_data = {`（当前 1901 行）内，`"cover_mode": cover_mode,`（1929 行）旁边

新增一个键：

```python
"cover_profile": detect_cover_prompt_profile(meta.get("title", ""), meta),
```

`detect_cover_prompt_profile` 已从 `lib` 导出（`lib/__init__.py:8`），签名见 `lib/llm_client.py:1376`。确认 `pipeline.py` 顶部已 import；没有则加。

**这不改评分、不改 prompt、不改 report.md**，只是把 pipeline 早已算出的品类结果落一份到 summary。

### 6.2 历史报告一次性回填

新增 `VidAudit/scripts/backfill_cover_profile.py`：遍历 `REPORTS_DIR` 下所有 `*.report_summary.json`，读同名 `*.meta.json` 的 title/channel，调**同一个** python 函数 `detect_cover_prompt_profile` 算出 profile 写回。

**必须调同一个函数**——这是保证单一口径的唯一办法。

跑法：

```bash
python3 VidAudit/scripts/backfill_cover_profile.py
```

### 6.3 回归

这一步动了 `pipeline.py`（虽然没动 `prompts/`）。按仓库规矩跑一次：

```bash
python3 VidAudit/scripts/regression_check.py
```

要求 **4/4 PASS**。

---

## 7. Step 5 — ComparePanel 三个恒空列（纯删）

**文件**：`audit-web-astro/src/islands/ComparePanel.svelte`
**锚点**：227 / 235 / 243 行的 `key: 'd2' / 'd3' / 'd6'`

**直接删掉这三个列定义（227-250 行区间），不要接线。**

**理由**：`manifest.json` 的 61 条 video 行里**既没有 `d2/d3/d6`，也没有 `G1/G2/M2`**。所以 `formatMetric(video.d2)` 是 `formatMetric(undefined)` → **61/61 全显示 `—`**。这三列现在是「错名字 + 空值」双重坏：
- `d2` 标「结构推进」，实际是 前奏吸附力 G1
- `d3` 标「节奏与桥段」，实际是 认知门槛 G2
- `d6` 标「复用价值」，实际是 社交弹药 M2

要真接上得同时改 `scripts/build_frontend_assets.py` 把七维写进 manifest —— 那是另一件事，本轮不做。删掉恒空列是最省的正解。

---

## 8. 明确禁止（防止自作聪明）

1. **不要动 `prompts/` 任何文件。** 一个字节都不要。
2. **不要删 `pipeline.py:1921-1924` 的顶层 `weighted` / `d2` / `d3` / `d6`。** 它们看着和 `scores` 内同名键完全相等（9/9 实测），但有四个消费点会跑挂：
   - `scripts/build_frontend_assets.py:415` 与 `:435` 都是 `summary.get("weighted")` 顶层单读，**无 fallback**（`:244` 有 `rm.get("weighted")` 兜底，另两处没有）→ manifest 的 `weighted` 变 None → `derive_casehub_fields`(`:325-331`) 的 `score_numeric` 退化成 `score_to_numeric(grade)` → 列表页分数/排序/派生字段全变
   - `serve_settings.py:1652-1781` 的 `/api/compare` 三层兜底读 `d2/d3/d6`（`:1705` 直接 SELECT 这三列，`:1736` 读 `summary.get("d2")`，`:1781` 再退 `rs.get("d2")`）
   - `lib/db.py:32-36` 是真实 DB 列定义，`:287-291` 从 `scores.get("d2")` 写入
   - `scripts/regression_check.py:105` 的 `_extract_primary_score` 第一句就是 `summary.get("weighted")`
   
   在 `pipeline.py:1921` 上方加 `# TODO-LATER: 与 scores 内同名键恒等，待 build_frontend_assets / api/compare / db 三处消费点统一后再删`。
3. **不要在 TS 里复刻 `detect_cover_prompt_profile`。** 见 3.4.6。
4. **不要按七维最低分维度查常量表生成建议。** 见 3.3，已实证会退化并自我矛盾。
5. **不要给方向层加 LLM 调用**。用户明确要求评分类调用低温度、多次跑结果稳定可比；方向层必须零随机、可回归。
6. **不要新增圆角**，不要用刺眼深黑做主色。
7. **不要做移动端适配**（桌面端口径）。
8. **不要把关键证据折叠掉**。折叠只用于补充材料。封面六维除最低维之外的五行「关键判定」进折叠是可接受的（一键可达 + 报告全文保留），但不能连目录入口都没有。

---

## 9. 提交与记录

- 分步提交，Step 0 / Step 1 / Step 2 各自一个 commit（Step 2 三件事必须在同一个）。
- 按仓库规矩，改完在 `VidAudit/docs/AGENT_CHANGELOG.md` 追加一条变更记录，写清动了哪些文件、为什么、有没有跑回归。
- Step 0-3、Step 5 不需要 `regression_check.py`（`prompts/` 与 `pipeline.py` 均未改动）。**只有 Step 4 需要，要求 4/4 PASS。**

---

## 10. 附录：三份样本的期望输出（用来对照验收）

### `-7AhPzV6yi8`（视频 A / 封面 S，Minecraft）

```
先看方向 · 三句拿去就能改        视频 A 级   封面 S 级（点击冲动 8.5/10，另一把尺子）

给选题
  你这条在哪  强前提，天花板/地板 天花板 S / 地板 B。病根判的是「混合问题」，
              承诺兑现路径「拖太久」。
  下一刀      需在策划阶段采用"分段压力测试"模型，将长建造拆解为"小规模搭建+
              即时怪物骚扰"，让对抗承诺提前上桌。

给剪辑
  你这条在哪  中段4分钟纯建造冷区（红石接线+无效埋雷）导致严重流失。冷场预警 2 处
              （致命/较重）。节奏「松（中段严重拖沓，两头紧）」，留存曲线山脉型。
  下一刀      将长建造拆解为"小段搭建+即时怪物骚扰"的穿插结构，或采用"边建边测"
              策略压缩冷区。

给封面
  「记住：对 Minecraft 来说，真正高档封面不是"画得完整"，而是"事件一眼成立、
    危险一眼成立、输赢一眼成立"。」
                              prompts/cover/scoring_minecraft_v11.md:85
  你这条在哪  封面 S 级，红线命中 强 0 条 · 普通 0 条。六维最低是 视觉钩子 1.5/2：
              密密麻麻的 Warden 大军形成强烈的色块冲击，虽然缺乏一个"巨型"焦点，
              但数量感足够。
  下一刀      强化"领头 Warden"的压迫感：在左侧最靠近镜头的位子，放一个超巨大的、
              正在咆哮/蓄力攻击的 Warden 主体，让它打破整齐的阵列，直接冲向镜头。

最值得抄的一笔  反常行为引爆终极反转（banana kid跳怪自爆），将前期闲置伏笔转化为
                破局关键。
```

> 注意：`cover_profile` 未回填时，标尺句应显示 generic 那条（`analyst_generic_v10.md:307`）；跑完 Step 4 回填后才显示上面这条 Minecraft 的。

### `Dh5VQs0G37o`（视频 A / 封面 A）

- 选题卡的「下一刀」应走 fallback：`前提本身托底，别换题——问题在执行层，看下面两张卡。`（该报告 `策划层该改` 缺失）
- 剪辑卡：`[07:10] 铺垫过长，220秒的文戏冷区是严重的结构性失误。冷场预警 2 处（轻微/较重）。节奏「中等」，留存曲线平原型。` / 下一刀 `将"怀孕变身"镜头剪辑到开头5秒做前置预告。`
- 封面卡：最低维是 `点击契约 0.0/1` → **不属于三个"一眼成立"维度，standard 必须为 null**，只出落点+动作。
- 这份的 `承诺兑现路径` 上游是一整段，必须被 `firstSentence` 截断。

### `txt_5b0026a1525f_192504`（D 级纯文本）

- `mode = 'stop'`，headline = `这条要不要继续做`
- 选题卡 role = `给选题（先决定要不要做）`；`弱前提，天花板 C / 地板 D。病根判的是「策划层问题」，承诺兑现路径「未兑现」。` / 下一刀 `需彻底重构选题方向，将枯燥的参数验证转化为具有普适性的技术复盘故事…`
- 剪辑卡的「下一刀」走交接卡兜底（该报告无 `## 总编交接卡`）
- **封面卡整张不渲染**（无封面产物）
- **`bestBit` 为 null**（`isStop`）

### `txt_9fe011950538_013112`（D 级，正文写「无有效亮点」）

- **`bestBit` 为 null**，既因为 `isStop`，也因为 `highlightOk === false`。两道闸门都要生效，不要只实现一道。
