# 台词引导力独立维度 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 把“台词引导力”从 B1 的隐含校准规则升级成可展示、可入总分、可进入前端详情页的独立评分维度。

**Architecture:** 评分阶段 prompt 增加 `L1（台词引导力）` 行，Python 侧同步扩展评分解析与总分公式，并把新字段写入 `<!--scores:...-->` 与 `report_summary.json`。前端只做最小展示改造：补类型、补说明文案、在详情页展示七维拆解，确保培训时能直接看到该维度。

**Tech Stack:** Python、pytest、Astro、TypeScript。

---

### Task 1: 先补后端测试，锁定 L1 行为

**Files:**
- Modify: `VidAudit/tests/test_score_v7.py`
- Create: `VidAudit/tests/test_scoring_context_parse.py`

**Step 1: 写失败测试，定义 L1 进入总分后的预期**
- `compute_score_v7` 缺少 `L1` 时应返回空结果。
- `L1` 较低时，同样的 `B1/R1/M1/M2` 应得到更低的 `final_score_v7`。
- 评分阶段表格出现 `L1` 行时，`_extract_scoring_v7_context()` 能正确解析并重算主评分。

**Step 2: 运行单测确认先失败**
- Run: `python3 -m pytest VidAudit/tests/test_score_v7.py VidAudit/tests/test_scoring_context_parse.py -q`
- Expected: FAIL，因为生产代码还不认识 `L1`。

**Step 3: 最小实现到通过**
- 只改与评分维度和公式直接相关的代码，不顺手重构 `pipeline.py`。

**Step 4: 再跑单测确认转绿**
- Run: `python3 -m pytest VidAudit/tests/test_score_v7.py VidAudit/tests/test_scoring_context_parse.py -q`
- Expected: PASS。

### Task 2: 修改评分 prompt 与后端摘要写入

**Files:**
- Modify: `VidAudit/prompts/step-01-06-scoring/common.md`
- Modify: `VidAudit/pipeline.py`
- Modify: `VidAudit/lib/score_grading.py`
- Modify: `VidAudit/scripts/regression_check.py`

**Step 1: 在 prompt 中新增 L1 维度说明和输出行**
- 把评分表从 6 维扩成 7 维。
- 明确 `L1` 是“剧情推进和观众理解是否由台词稳定带动”。
- 把主评分公式改成 `B1` 与 `L1` 的加权底盘，再叠加节奏与爆发。

**Step 2: Python 侧扩展解析**
- `pipeline.py` 识别 `L1` 行。
- `_extract_scoring_v7_context()` 把 `L1` 写进 `scores`，并用新公式计算主评分。
- `_normalize_distill_report()` 和 `report_summary.json` 输出包含 `scores.L1`。

**Step 3: V7 参考评分同步纳入 L1**
- `compute_score_v7()` 改成需要 `L1`，并让 `L1` 真正影响 `final_score_v7`。
- 保留现有门槛封顶逻辑，只做最小改动。

**Step 4: 回归检查脚本同步要求 L1**
- 视频样本新增 `scores.L1` 必填校验。

### Task 3: 前端展示七维拆解

**Files:**
- Modify: `VidAudit/audit-web-astro/src/lib/report-types.ts`
- Modify: `VidAudit/audit-web-astro/src/lib/report.ts`
- Modify: `VidAudit/audit-web-astro/src/pages/r/[vid].astro`
- Modify: `VidAudit/tests/test_frontend_smoke.py`

**Step 1: 类型补全**
- `ScoreBreakdown` 增加 `L1`。

**Step 2: 页面展示最小改造**
- 评分逻辑文案从“6 维”改成“7 维”。
- 详情页新增一个“维度拆解”区域，至少展示 `G1/G2/B1/L1/R1/M1/M2`。
- `L1` 的中文标签直接写“台词引导力”，方便培训使用。

**Step 3: 冒烟测试补断言**
- 详情页应能看到“台词引导力”。

### Task 4: 验证、记录、提交推送

**Files:**
- Modify: `VidAudit/docs/AGENT_CHANGELOG.md`
- Modify: `VidAudit/data/prompt_fingerprints.json`（若 prompt 指纹刷新需要）

**Step 1: 运行必要验证**
- Run: `python3 -m pytest VidAudit/tests/test_score_v7.py VidAudit/tests/test_scoring_context_parse.py VidAudit/tests/test_predictions_parse.py -q`
- Run: `python3 -m pytest VidAudit/tests/test_frontend_smoke.py -q`
- Run: `python3 VidAudit/scripts/regression_check.py`
- 如前端资源需要刷新，再运行对应构建命令并复验。

**Step 2: 读取刚改文件的 lint/诊断**
- 检查 `report-types.ts` 和 `[vid].astro` 是否引入新的类型或语法问题。

**Step 3: 追加变更记录**
- 在 `VidAudit/docs/AGENT_CHANGELOG.md` 追加日期、目的、文件、验证结果。

**Step 4: 提交并推送**
- 提交信息用中文，说明“为什么要把台词引导力升级成独立维度”。
- 按仓库规则推送到 `github` 远端当前分支。
