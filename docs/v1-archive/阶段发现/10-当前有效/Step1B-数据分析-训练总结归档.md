# Step 1B 数据分析 — 训练总结归档

> 完成时间：2026-03-22
> 基准：v3 Prompt 全模型对比
> 状态：生产可用，主力模型锁定 `gpt-5.4`

---

## 训练目标

让 Step 1B 只看 heatmap、播放量、互动指标和程序化锚点分，不掺杂内容主观判断，稳定输出留存曲线诊断、冷区分析、热门片段识别和锚点校验。

---

## 达成结果

来源：`docs/.replay_training/analysis_data/data_insight_v3.md`

| 指标 | 结果 |
|---|---|
| Prompt 版本 | **v3** |
| 主力模型 | **gpt-5.4** |
| 替补模型 | `nv-gpt-oss-120b` |
| 曲线分类准确率 | **98.0%** |
| 冷区准确率 | 98.0% |
| 锚点偏差 | 0.73 |

---

## 全模型对比（v3 Prompt）

| 模型 | 样本 | 曲线 | 冷区 | 锚点偏差 | 主要错误 |
|---|---|---|---|---|---|
| **gpt-5.4** | 152 | **98.0%** | 98.0% | 0.73 | cliff→plain(4) |
| gpt-5.1-codex-mini | 142 | 95.1% | 99.3% | **0.13** | mountain→plain(11) |
| nv-gpt-oss-120b | 142 | 95.1% | **99.6%** | 0.53 | mountain→plain(11) |
| nv-kimi-k2-instruct | 142 | 88.0% | 100% | 0.30 | mountain→plain(32) |
| qwen-3.5-plus | 77 | 94.2% | 99.4% | 0.33 | mountain→plain(6) |

---

## 当前生产配置

| 项目 | 配置 |
|---|---|
| 主模型 | `gpt-5.4` |
| fallback 1 | `nv-gpt-oss-120b` |
| fallback 2 | `Gemini-3-Flash` |
| endpoint | `mcfan` |
| prompt | `prompts/step1_data/common.md`（已于 2026-03-22 同步为 v3 内容） |

---

## 选型理由

选 `gpt-5.4` 的原因：

1. 曲线分类准确率最高（98.0%）
2. 冷区识别同样处于第一梯队
3. 作为数据分析主力，它在“曲线类型判断”这个最关键指标上最稳
4. `nv-gpt-oss-120b` 虽然冷区准确率略高，但整体没有超过 `gpt-5.4`

---

## 重要修正

### 生产 prompt 错位修复（2026-03-22）

训练锁定的是 **v3 Prompt**，但生产 `pipeline.py` 之前实际加载的是旧版 `common.md`。本轮已完成：

- 备份旧版 `prompts/step1_data/common.md`
- 将 `common_v3.md` 内容同步到 `common.md`
- 增加版本标记头，防止后续回溯混乱

这次修复后，生产环境与训练基线重新对齐。

---

## 遇到的问题与教训

| 问题 | 根因 | 结论 |
|---|---|---|
| 曲线分类经常把“低存活率”误判成“悬崖型” | 没理解 YouTube 热力图的归一化基线 | v3 Prompt 必须保留“热力图基线效应”说明 |
| 生产和训练 prompt 不一致 | `common_v3.md` 没同步回 `common.md` | 以后生产 prompt 一律通过版本标记头确认 |
| 过度追求锚点偏差低，可能牺牲曲线分类准确率 | 指标取舍不清 | 数据环节优先看“曲线分类” |

---

## 产出物

| 产出 | 路径 |
|---|---|
| 数据分析训练结论 | `docs/.replay_training/analysis_data/data_insight_v3.md` |
| 当前生产 prompt | `prompts/step1_data/common.md` |
| v3 源版本 | `prompts/step1_data/common_v3.md` |
| 本文件 | `docs/阶段发现/10-当前有效/Step1B-数据分析-训练总结归档.md` |

---

## 下一步

Step 1B 训练完成，重点不再是继续比模型，而是保持 prompt 与生产配置的一致性，确保 Step 1C 和 Step 3 使用的数据分析结论与训练基线一致。
