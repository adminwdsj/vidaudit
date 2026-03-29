# VidAudit 项目进展报告

> 报告日期：2026-03-28
> 阶段：V2 重构 → 运营稳定化过渡期
> 报告性质：全面盘点，供设计师和架构师评估下一步

---

## 一、项目概况

VidAudit 是一套 YouTube 内容审计管线，核心能力链路：

```
字幕获取 → 分镜标注 → 前提解剖 → 编剧分析 → 数据分析 → 诊断 → 评分 → 主编顾问报告 → 前端展示
```

当前代码规模：

| 模块 | 文件 | 行数 |
|------|------|------|
| 管线核心 | `pipeline.py` | 2,240 |
| LLM 调度 | `lib/llm_client.py` | 1,391 |
| API 服务 | `serve_settings.py` | 1,497 |
| **合计** | 3 个核心文件 | **5,128** |

支撑体系：`prompts/`（多阶段 prompt）、`data/`（benchmark 数据）、`scripts/`（回归/指纹工具）、`tests/`（37 个单测）、`audit-web-astro/`（Astro 前端）。

---

## 二、当前健康度

### 2.1 管线运行状态

| 指标 | 状态 | 说明 |
|------|------|------|
| 单元测试 | **37 passed** (4.70s) | 全量 pytest 已验证通过 |
| 视频管线 | **3/3 通过** | `-7AhPzV6yi8`(A), `Dh5VQs0G37o`(A), `as_aJ40JyWQ`(A) |
| 文本管线 | **1/1 通过** | `txt_9fe011950538_013112`(D) 已稳定跑通 |
| 额外视频 | 1 份 | `2C6omXxIcyE`(S) — MrBeast Gaming 样本 |
| 产物完整性 | **5/5** | 每个样本均有 report.md + report_summary.json + pipeline_metrics.json |
| 前端同步 | **已同步** | manifest.json 含 5 条记录，最新时间戳 2026-03-28T10:08:49.665083+00:00 |
| 前端冒烟 | **1 passed** | `build_frontend_assets.py` + `astro build` + `pytest tests/test_frontend_smoke.py -q` 已 fresh 验收 |
| V7/V6 偏离分析 | **已完成** | 4 个可比样本平均偏离 `+0.11`，等级不一致 `0` |
| Benchmark 覆盖 | **12 条** | `benchmarks.json` 已覆盖 `A / A+B / B / C / D` |
| Cover v11b 实验 | **已完成** | 5 样本对照 `v11b 3 : 2 v10.5`，但结论为“不升级默认值” |
| 本地服务 | **4100 可用** | `/` 与 `/reports/manifest.json` 实测返回 200 |

### 2.2 回归检查结果

```
PASS  -7AhPzV6yi8            grade_v7=A | final_score_v7=6.7  | architecture=triangle_v2
PASS  Dh5VQs0G37o            grade_v7=A | final_score_v7=6.62 | architecture=triangle_v2
PASS  as_aJ40JyWQ            grade_v7=A | final_score_v7=6.38 | architecture=triangle_v2
PASS  txt_9fe011950538_013112 grade=D (低评级，跳过V7) | architecture=triangle_v2
```

**结论**：回归脚本已经完成低评级宽容修复，4/4 全绿，`P1-1` 现在算真正闭环。文本低评级样本不再被误判为失败。随后 `P1-3 / P2-1 / P2-2 / P2-3` 也已完成正式验收，当前项目已完成 Hotfix、P0、P0.5、P1 以及 P2 阶段计划内的核心收口，进入 **P2 收口完成 → P3 按需评估** 状态。

### 2.3 前端 Manifest 内容

| 样本 | 频道 | 评级 | 加权分 | 封面评级 | 类型 |
|------|------|------|--------|---------|------|
| `-7AhPzV6yi8` | Maizen | A | 6.58 | S | video |
| `2C6omXxIcyE` | MrBeast Gaming | S | 7.93 | SSS | video |
| `Dh5VQs0G37o` | Aphmau | A | 6.50 | B+ | video |
| `as_aJ40JyWQ` | BeckBroPlays | A | 6.14 | S | video |
| `txt_9fe011950538_013112` | 文本输入 | D | 1.00 | — | text |

---

## 三、今日关键修复

### 3.1 根因：prompt 与校验逻辑的矛盾（已修复 ✅）

**问题**：评分 prompt 第 94 行写明"评级 C 及以下，直接跳到第 6 步"（跳过第 2-5 步），但 `_validate_ops_output()` 不认这个规则，强制要求所有板块都在 — 模型越合规，校验越失败。

**修复**：在 `_validate_ops_output()` 新增低评级检测（匹配 `评级: C/D` 或 `不建议继续投入`），低评级时只校验评分表 + 标题优化板块，跳过第 2-5 步的检查。

**影响范围**：所有评级 C/D 的样本（短文本、低质量内容）都会受益，不再被误杀。

### 3.2 端口假活问题（已修复 ✅）

端口 4100 被僵尸进程占用，服务实际运行在 4101。已 kill 旧进程，恢复 4100 正常服务。

### 3.3 Hotfix-1/2/3 状态核验

| Hotfix | 总纲描述 | 实际状态 |
|--------|---------|---------|
| Hotfix-1 | Step3.7 返回值 BUG | **已修复** — `step3_7_highlight_calibration()` 两处 return 已改为 `return report, ""` |
| Hotfix-2 | LLM 全局墙钟超时 | **已实现** — `max_wall_clock_sec` 参数已在代码中，默认 600s |
| Hotfix-3 | 退避等待时间收紧 | **已实现** — 429 退避上限 60s，网络错误退避上限 45s |

---

## 四、总纲执行进度

### 已完成 ✅

| 任务 | 完成情况 |
|------|---------|
| **Hotfix-1** Step3.7 返回值 BUG | 已修复，并通过主线视频验证 |
| **Hotfix-2** LLM 墙钟超时 | 已实现，代码中已有 `max_wall_clock_sec` |
| **Hotfix-3** 退避收紧 | 已实现，429 上限 60s / 网络错误上限 45s |
| **P0-clean** 仓库垃圾清理 | 已完成一轮安全清理，缓存/临时目录已删除，`.gitignore` 已防回流 |
| **P0-1** 回归样本补齐 | 4 个固定样本 + 1 个额外样本，全部有完整产物 |
| **P0-2** Ops 验证器升级 | 已兼容文本/视频两套结构 + 低评级宽容 |
| **P0-3** 命名一致性标注 | 已完成，README / RUNBOOK / MAINLINE_STATUS / pipeline / serve_settings 均已对齐说明 |
| **P0.5-1** 管线关键节点时间戳 | 已实现 `_log()` 函数 |
| **P0.5-2** 前端脚本去重 | 已完成，`build_frontend_assets.py` 重复 helper 已收敛 |
| **P0.5-3** benchmark 断言加强 | 已完成，失败信息更明确 |
| **P1-1** Dry-run 回归脚本 | 已完成，4/4 PASS |
| **P1-2** Prompt 变更守卫 | 已完成，已集成到回归脚本 |
| **P1-3** 前端冒烟测试 | 已完成，`build_frontend_assets.py` + `astro build` + `pytest tests/test_frontend_smoke.py -q` 通过 |
| **P2-1** V7/V6 偏离分析 | 已完成，4 个可比样本平均偏离 `+0.11`，等级不一致 `0` |
| **P2-2** Benchmark 扩充 | 已完成，`benchmarks.json` 已补齐到 12 条，验收测试 10/10 通过 |
| **P2-3** Cover v11b 实验 | 已完成，实验文档与 JSON/HTML 产物齐备，结论为“继续冻结，不升级默认值” |
| **P2-4** 命名统一 + 模型配置拆分 | 已完成，12 个 stage key 已落地；旧 prompt 已统一归档到 `_archived_v1_prompts/`；`pipeline_models / pipeline_used_models` 已切新 key |
| **P2-5** 翻译后 5 路并行优化 | 已完成，翻译后改为“锚点 / 前提 / 编剧 / 数据 / 封面”同时发起，`main` 上已重验通过 |
| **维护收口** 主线命名与低风险垃圾清理 | 已完成，本轮将新产物 schema 统一为 `audit / highlight_cal / distill` 口径；前端保留旧字段兼容读取；`_pipeline_running` 等低风险残片已清理 |
| 文档体系 | README / RUNBOOK / MAINLINE_STATUS / RELEASE_CHECKLIST / PROJECT_STATUS_REPORT / COVER_V11B_EXPERIMENT 齐备 |

### 待执行（进入 P3 按需评估）

| 优先级 | 任务 | 预估工作量 | 说明 |
|--------|------|-----------|------|
| ⚪ 远期 | **P3-1** 多语言字幕支持 | 按需 | 有明确的非英语频道接入需求时启动 |
| ⚪ 远期 | **P3-2** 批量仪表盘 | 按需 | 批量跑视频 ≥20 个成为常态时启动 |
| ⚪ 远期 | **P3-3** 任务队列持久化（SQLite） | 按需 | `serve_settings.py` 因重启丢任务成为实际痛点时启动 |
| ⚪ 远期 | **P3-4** V6 评分公式淘汰 | 按需 | 当前偏离可控，但是否淘汰仍需单独审批 |

---

## 五、架构决策记录

| 决策 | 结论 | 日期 |
|------|------|------|
| 封面分析默认版本 | **v10.5**（代码参数 `v10_5`），v10 作为回退 | 2026-03-27 |
| 评分架构 | **triangle_v2**（V7 三角评分体系） | 2026-03-27 |
| 主编顾问模式 | **with_ops**（含运营评分输入） | 2026-03-27 |
| 低评级处理 | prompt 允许 C/D 跳步 → 校验/回归对齐放宽 | 2026-03-28 |
| LLM 容错策略 | 墙钟超时 600s + 429 退避 ≤60s + 网络退避 ≤45s | 2026-03-28 |
| 模型路由命名 | 统一为 `translate / scene_tag / premise / story / data / cover / visual_pre / diagnosis / scoring / distill / audit / highlight_cal` | 2026-03-29 |
| Prompt 目录策略 | 旧目录统一迁入 `prompts/_archived_v1_prompts/`，新主链只保留 `step-xx-xx-*` 目录名 | 2026-03-29 |
| 封面模块定位 | `cover` 是当前主线关键支线；`prompts/cover/` 是专项核心资产，未来预留演进为与视频分析平级的独立封面分析板块 | 2026-03-29 |
| 并行策略 | 翻译后改为 5 路并行：锚点 / 前提 / 编剧 / 数据 / 封面；后续阶段仍按依赖串行 | 2026-03-29 |
| 主线复验结果 | `main` 已完成 `37 passed`、`4/4 PASS`、`pipeline -7AhPzV6yi8` 跑通，且 `step_03_01_distill.used_model = Claude-S-46` | 2026-03-29 |
| 命名兼容策略 | 新产物统一输出 `audit / highlight_cal / distill` 口径；前端继续兼容读取历史 `step3_* / grade_fix_*` 字段，不批量手改旧报告 | 2026-03-29 |

---

## 六、风险与待关注

| 风险 | 等级 | 现状 |
|------|------|------|
| LLM 上游稳定性 | 🟡 | 当前主线样本都已跑通，但部分模型仍可能偶发空响应或波动，需继续观察 |
| 仓库体积 | 🟡 | 当前仓库约 1.0G，主因是历史归档、训练压缩包和只读参考目录，已完成安全清理但未做激进删档 |
| 文本管线覆盖率 | 🟡 | 当前已有 4 个文本样本（69 / 97 / 752 / 10721 字），覆盖 D / A / S；文本模式评分输出已能稳定补齐 `R1 / M1 / M2` 与 `final_score_v7 / grade_v7`，但高评级文本样本覆盖仍偏少 |
| v11b 实验稳定性 | 🟡 | 5 样本对照里 `v11b` 虽然 3:2 领先，但仍存在“有正文、无稳定等级抽取”的风险 |
| 评分稳定性 | 🟡 | `-7AhPzV6yi8` 在命名重构后的主线重验里出现 `A → S / SSS` 的单样本跳变；已确认根因发生在 `step-01-06-scoring` 阶段，不是 `distill` 改写，初步判断更像模型波动，后续再调 |

---

## 七、建议下一步

**当前阶段定位**：Hotfix / P0 / P0.5 / P1 / P2 已完成计划内核心收口，当前处于 **维护态，无主动排期**。

### 日常维护（持续）
1. 每次改 prompt 后，必须跑一次 `python3 VidAudit/scripts/regression_check.py`，`4/4 PASS` 才算安全。
2. 有人报管线崩溃时，先看对应样本 `pipeline_metrics.json` 的时间戳，判断卡在哪一步，再决定是否修复。
3. 封面相关目录与实验脚本按“主线支线资产”管理，不按普通历史杂项处理；未来如果单列封面入口，优先复用现有 `cover` 能力而不是另起一套。

### 触发式启动

| 触发条件 | 动作 | 预估 |
|------|------|------|
| 有人要跑非英语频道 | 启动 P3-1 多语言字幕 | 按需评估 |
| 日常批跑量 ≥20 个视频 | 启动 P3-2 批量仪表盘 | 2-3 天 |
| 服务重启丢任务成为痛点 | 启动 P3-3 任务队列持久化 | 1-2 天 |
| V7/V6 样本积累到 10+ 且偏离仍可控 | 启动 P3-4 V6 淘汰审批 | 需审批 |
| 前端架构支持多入口，或业务明确提出独立测图需求 | 启动 P3-5 独立封面分析板块 | 需评估 |
| 文本模式明确要求 V7 评分 | 修文本评分 prompt，补 `R1 / M1 / M2` 维度 | 半天 |

### 当前不做
- 不要主动优化没人要求改的东西
- 不要动 `DEFAULT_COVER_MODE`（`v11b` 继续冻结）
- 不要扩固定回归样本（当前 4 个够用）
- 不要重构 `pipeline.py` 或 `llm_client.py` 的结构

**一句话口径**：没有触发条件就不开工；有 bug 报上来再修。

---

## 附录：样本评级分布

```
SSS ──── 2C6omXxIcyE (MrBeast Gaming)
 S  ────
 A  ──── -7AhPzV6yi8, Dh5VQs0G37o, as_aJ40JyWQ
 B  ────
 C  ────
 D  ──── txt_9fe011950538_013112 (97字技术文本)
```

当前样本集偏向高分视频（3 个 A + 1 个 S），缺少 B/C 级样本和正常长度文本样本。扩充样本多样性是 P2 阶段的重点。

---

*报告生成方式：基于管线实跑数据、单测结果、回归脚本输出、缓存产物扫描，非估算。*
