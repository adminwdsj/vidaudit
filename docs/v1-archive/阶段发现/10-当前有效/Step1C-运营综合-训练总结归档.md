# Step 1C 运营综合 — 训练总结归档

> 完成时间：2026-03-22
> 基准：88 样本同口径对比（Prompt v1 / current common.md）
> 状态：生产可用，主力模型锁定 `Gemini-3-Flash-F`

---

## 训练目标

让 Step 1C 运营综合在统一评分体系（v6）下，综合编剧分析、数据分析、封面分析和画面预评估，稳定产出：
- 内容评分（G1/G2/B1/R1/M1/M2）
- 亮点原理拆解
- 问题认知归因
- 可复用认知提炼
- 标题优化 + 选题标签 + 好桥段

---

## 本轮对比范围

### 样本集
- `ops_5model_compare`
- 共 88 个样本
- Prompt：`v1`（当前 `prompts/step1_ops/common.md`，与 `common_v3.md` 内容一致）

### 参赛模型
| 模型 | 结果 |
|---|---|
| `Gemini-3-Flash-F` | 完成 |
| `Claude-S46-F` | 完成 |
| `Gemini-3-Flash` | 离线复算完成 |
| `nv-kimi-k2-instruct` | 离线复算完成 |
| `Claude-S-46` | 失败（HTTP 400，不纳入正式评分） |

---

## 可比指标说明

本轮正式纳入比较的指标：
1. 评级一致性（grade accuracy）
2. 结构完整性（structure score）
3. 亮点-热点命中率（highlight hit rate）
4. 问题-冷区命中率（problem-cold hit rate）

**注意：**
- 当前 v6 模型的 `anchor_deviation` 在评估脚本中仍按旧版 `d2/d4/d5` 口径计算
- 因此 `Claude-S46-F` 和 `Gemini-3-Flash-F` 在该项显示为 `N/A`
- 这属于评估脚本口径问题，不是模型没输出
- 所以 `anchor_deviation` **本轮不纳入排名**

---

## 达成结果

| 模型 | 完成样本 | 评级一致 | 结构完整 | 亮点命中 | 冷区命中 | 结论 |
|---|---|---|---|---|---|---|
| **Gemini-3-Flash-F** | 88/88 | **97.7%** | **58.6%** | 80.4% | **75.7%** | **综合最佳，推荐主力** |
| Claude-S46-F | 88/88 | 94.3% | 46.8% | **89.4%** | 71.5% | 亮点捕捉强，但结构差 |
| Gemini-3-Flash | 88/88 | 67.0% | 56.8% | 74.8% | 71.4% | 老基线，可退役 |
| nv-kimi-k2-instruct | 88/88 | 61.4% | 56.8% | 73.8% | 71.4% | 综合落后 |
| Claude-S-46 | 0/88 | — | — | — | — | CLIProxyAPI 返回 HTTP 400，不可用 |

---

## 最终结论

**锁定方案：`Gemini-3-Flash-F`（主力） + `nv-kimi-k2-instruct`（替补）**

选 `Gemini-3-Flash-F` 的原因：
1. 评级一致性最高（97.7%）
2. 结构完整性最高（58.6%）
3. 问题-冷区命中率最高（75.7%）
4. 亮点命中率虽然不如 `Claude-S46-F`，但仍然在高位（80.4%）
5. 综合表现最均衡，适合作为生产主力

`Claude-S46-F` 的亮点命中率最高，但它的结构完整性只有 46.8%，说明它更像“会抓亮点的分析师”，不够像“稳定产出完整运营报告的生产模型”。

---

## 当前生产配置

| 项目 | 配置 |
|---|---|
| 主模型 | `Gemini-3-Flash-F` |
| fallback | `nv-kimi-k2-instruct` |
| endpoint | `mcfan` |
| prompt | `prompts/step1_ops/common.md` |
| 评分体系 | v6 |

---

## 遇到的问题与教训

| 问题 | 根因 | 结论 |
|---|---|---|
| `Claude-S-46` 直接 400 | CLIProxyAPI 对该别名当前不可用 | 暂时不纳入生产和正式横评 |
| `anchor_deviation` 对 v6 模型全是 -1 | 评估脚本仍按旧版 d2/d4/d5 口径计算 | 后续要补 v6 的锚点映射，作为 Phase 1.1 的遗留项 |
| `Claude-S46-F` 亮点抓得很准但结构差 | 模型擅长做“亮点分析”，不擅长稳定输出完整运营报告 | 不适合做 Step 1C 主力 |

---

## 产出物

| 产出 | 路径 |
|---|---|
| Step 1C 对比报告 v2 | `docs/.replay_training/ops_model_compare_report_v2.html` |
| Gemini-3-Flash-F summary | `docs/.replay_training/analysis_ops/ops_summary_v1_20260322_161840.json` |
| Claude-S46-F summary | `docs/.replay_training/analysis_ops/ops_summary_v1_20260322_165453.json` |
| 本文件 | `docs/阶段发现/10-当前有效/Step1C-运营综合-训练总结归档.md` |

---

## 下一步

Step 1C 训练闭环完成。后续需要两件事：
1. 更新 `audit-web/model-settings.json` 和 `模型调用规范-全环节必读.md`
2. 修评估脚本里 v6 模型的锚点偏差口径，让该指标重新可比
