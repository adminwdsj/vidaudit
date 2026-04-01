# VidAudit 产品体验与阅读体验升级 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 让用户第一次进入就能看懂产品价值、快速选中值得阅读的报告，并在详情页先看到结论再进入深读。

**Architecture:** 第一批只做低风险前端升级，不动后端管线和评分结构。首页补产品价值首屏与推荐起手样本；列表基于现有字段前端生成“推荐理由”标签；详情页新增“先看这里”摘要区并把阅读顺序调整为先结论后证据；全局样式往更耐读、更适合长时间阅读的方向校准。

**Tech Stack:** Astro、Svelte 5、TypeScript、Tailwind v4、CSS。

---

## 一、设计结论

### 1. 当前主要问题
- 首页更像“报告档案列表”，不像“第一次进来就知道怎么用的产品首页”。
- 列表更偏检索工具，缺少“为什么值得点开”的决策理由。
- 详情页信息很多，但默认阅读顺序像分析控制台，不像长文阅读器。
- 整体视觉层级偏深色工作台，不够适合连续阅读 10-20 分钟。

### 2. 第一批改造目标
- 5 秒内让新用户看懂产品在干什么。
- 10 秒内知道先看哪条、或者直接提交自己的内容。
- 30 秒内进入一份报告，并先看到“值不值得学、先看什么”。

### 3. 第一批范围
1. 首页：产品价值首屏、主路径按钮、推荐起手样本。
2. 列表：推荐理由标签、一句话结论强化、次要信息降噪。
3. 详情：新增“先看这里”摘要区，原始资产和技术信息降级，正文阅读宽度与字号优化。
4. 全局：默认主题与正文排版做耐读性微调。

### 4. 明确不做
- 不改后端任务管线。
- 不新增数据库或接口。
- 不重构 TaskDrawer、compare 页或 settings 页。
- 不一次性重做整套品牌视觉，只做低风险、高回报的阅读体验升级。

### 5. 第二批补强方向
- 任务提交成功后，不只显示“已提交”，还要直接告诉用户现在该看什么、去哪盯进度、什么时候能打开报告。
- 首页补一组“第一次使用就按这 3 步走”的新手阅读路径，降低第一次使用时的理解成本。
- 详情页给出“拿这条去和谁对比”的直接入口，把单篇阅读自然接到横向比较。

### 6. 第二批目标
- 提交后 3 秒内让用户知道下一步该做什么。
- 第一次进入首页的用户，不用猜就知道“先看样本 → 再做对比 → 最后提交自己内容”的顺序。
- 单篇报告读到一半时，就能顺手进入对比，而不是只能自己抄 VID 去 compare 页。

---

## 二、实施任务

### Task 1: 首页补产品价值首屏与推荐起手样本

**Files:**
- Modify: `VidAudit/audit-web-astro/src/pages/index.astro`
- Modify: `VidAudit/audit-web-astro/src/lib/report-list.ts`
- Test: `VidAudit/audit-web-astro/src/pages/index.astro`

**Step 1: 计算首页首屏需要的推荐集合**
- 在 `report-list.ts` 里补可复用的前端规则函数。
- 基于现有字段挑出：推荐起手样本 / 高学习价值样本 / 谨慎参考样本。

**Step 2: 首页新增 Hero 区**
- 用一句话说清产品价值。
- 提供两个主按钮：`看推荐样本`、`提交我的内容`。
- 复用现有 `data-task-drawer-trigger` 接到任务面板，不造新入口。

**Step 3: 首页展示推荐起手样本**
- 在列表上方增加 3 组小型策展区域。
- 每组展示 1-3 条代表样本，并给出为什么值得看。

### Task 2: 列表补推荐理由标签并优化扫读体验

**Files:**
- Modify: `VidAudit/audit-web-astro/src/lib/report-list.ts`
- Modify: `VidAudit/audit-web-astro/src/islands/ReportList.svelte`
- Modify: `VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`
- Modify: `VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`

**Step 1: 定义前端规则标签**
- 基于 `learning_value`、`risk_level`、`score_numeric`、`issueCount`、`content_kind` 生成推荐标签。
- 第一批标签控制在 2-3 个，避免信息过载。

**Step 2: 列表行视图强化一句话结论**
- 一句话结论允许 2 行展示。
- 推荐标签贴近标题或摘要展示。
- 弱化播放量、封面评级等次要信息权重。

**Step 3: 卡片视图同步标签体系**
- 卡片也展示推荐理由，保持统一口径。
- 保持现有结构，不做大改。

### Task 3: 详情页改成“先结论后深读”

**Files:**
- Modify: `VidAudit/audit-web-astro/src/pages/r/[vid].astro`
- Modify: `VidAudit/audit-web-astro/src/lib/report.ts`
- Modify: `VidAudit/audit-web-astro/src/styles/global.css`

**Step 1: 构造详情页摘要信息**
- 用现有字段生成：是否值得学、学习价值、风险提醒、问题数量、建议先读哪里。
- 第一批不依赖新接口，不强行抽取复杂 NLP 摘要。

**Step 2: 在详情页正文前新增“先看这里”模块**
- 至少包含：一句话结论、值不值得学、最适合谁看、建议阅读路径。
- 把原始资产链接降级成次级区域。

**Step 3: 优化阅读顺序与排版**
- 正文恢复舒适阅读宽度，不再铺满大容器。
- 移动端正文字号回到更耐读的范围。
- 调整首屏模块层级，让正文入口更近。

### Task 4: 全局样式减噪并提升耐读性

**Files:**
- Modify: `VidAudit/audit-web-astro/src/layouts/Base.astro`
- Modify: `VidAudit/audit-web-astro/src/styles/global.css`

**Step 1: 主题默认值改成更适合阅读的浅色主题**
- 仍保留深色切换，但默认优先给长时间阅读更舒服的主题。

**Step 2: 降低视觉噪音**
- 减轻过重阴影、过亮强调和过深背景对正文的干扰。
- 保持高级感，但不抢正文注意力。

### Task 5: 验证、记录、提交推送

**Files:**
- Modify: `VidAudit/docs/AGENT_CHANGELOG.md`

**Step 1: 验证最近改动文件**
- 跑 Astro 构建。
- 检查最近修改文件的 lints / diagnostics。
- 对 Svelte 文件跑官方校验，确保没有 runes 或模板问题。

**Step 2: 追加变更记录**
- 记录本次产品体验升级的目标、修改文件、验证结果。

**Step 3: 提交并推送**
- 使用中文提交信息。
- 推送到 `github` 远端当前分支。
