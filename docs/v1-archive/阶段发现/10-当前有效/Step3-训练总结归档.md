# Step 3 主编顾问 — 训练总结归档

> 完成时间：2026-03-20
> bench50 全量验证：**50/50 PASS**

---

## 训练目标

将 Step 3 从旧的"蒸馏器"（多模型加权取舍 + 自行打分）转型为"主编顾问"（沿用上游 v7 结论 + 生成可执行的高质量报告），并通过 50 样本全量验证。

---

## 达成结果

| 指标 | 目标 | 实际 |
|---|---|---|
| 通过率 | ≥90% | **100%（50/50）** |
| 模型命中率 | 主模型优先 | **100% Claude-S46-F** |
| Fallback 触发 | 尽可能少 | **0 次** |
| 报告字数 | ≥1600 字 | 4449-7161 字 |
| 结构完整性 | 5 个必备章节 | **50/50 全有** |
| meta/scores 标签 | 100% 存在 | **100%（代码生成）** |
| 并发 | 按上游规范 | 6 路，stagger 0.5s |
| 总耗时 | 合理 | 21.6 分钟 |

---

## 核心改动

### 1. 角色重定义

- **旧**：蒸馏器 — 多模型结果加权，自行计算 d1-d7 分数，输出数据型报告
- **新**：主编顾问 — 沿用 ops v7 结论（不重新打分），输出"5秒决策 → 30秒吸收 → 选读展开"结构的可执行报告

### 2. 评分直通

Step 3 不再自行评分。所有维度分（G1-M2）、最终分（final_score）、评级（grade）全部直通 Step 1C (ops) v7 结论。Step 3.6 仅做一致性校正。

### 3. meta 标签代码化

`<!--meta:-->` 标签从依赖 LLM 输出改为 `_normalize_step3_report` 函数代码自动生成，彻底消除了 API 续写机制导致的丢失问题。

### 4. 模型选型

经过 9 个模型（Gemini-3-Flash-F、nv-qwen-122b、nv-gpt-oss-120b、nv-kimi-k2、Gemini-3-Flash、gpt-oss-120b-F、gpt-5.4-F、Claude-S45-F、Claude-S46-F）的对比测试，选定 **Claude-S46-F** 作为主力模型。

选型依据：
- 格式最规范，5 章节结构一次成型
- 语言最自然，无互联网黑话
- 建议最具体，可直接执行
- API 稳定性经上游修复后达标

### 5. Step 3.5 审美审校

从"分数契约校验"重写为"主编审美审校"，关注：一针见血 / 建议具体 / 数量克制 / 结构清晰 / 不越界画面评论。

---

## 遇到的问题与解决

| 问题 | 根因 | 解决方式 |
|---|---|---|
| 模型名路由错误 | `Claude-S-46-F` 多横杠 | 修正为 `Claude-S46-F` |
| scores 标签丢失 | cursor2api 去重逻辑误删 | 上游修复 |
| meta 标签偶发缺失 | API 续写机制剥离前摇 | 代码自动生成 meta |
| SSL 偶发断连 | 网络层面 | retries=3 兜底 |
| Step 3 偷偷重新打分 | `_extract_ops_v7_context` 有 fallback 计算 | 移除 fallback，仅做提取 |
| 热力图过度解读 | prompt 无约束 | 加"不能过度解读"红线 |
| Gemini 禁用词不服从 | 模型特性 | 弃用 Gemini 做 Step 3 |
| gpt-5.4-F HTTP 502 | 上游暂不可用 | 不选用该模型 |

---

## 文件变更全览

| 文件 | 变更类型 |
|---|---|
| `prompts/step3/distiller.md` | 完全重写 |
| `prompts/step3_5/common.md` | 完全重写 |
| `prompts/step1_ops/common_v3.md` | 追加总编交接卡 |
| `prompts/step1_ops/visual_pre.md` | 新增（画面预评估） |
| `pipeline.py` | 大量修改（v7 直通、normalize、meta 代码化） |
| `lib/score_grading.py` | 重写 auto_fix |
| `lib/llm_client.py` | 修复 -F 模型参数处理 |
| `audit-web/model-settings.json` | step3 切换为 Claude-S46-F |

---

## 产出物

| 产出 | 路径 |
|---|---|
| bench50 HTML 报告 | `docs/.sub_cache/step3_bench50_report.html` |
| bench50 JSON 结果 | `docs/.sub_cache/step3_bench50_results.json` |
| 上游问题跟踪（最终版） | `docs/阶段发现/10-当前有效/Step3-模型问题复现与验收标准-给上游同事.md` |
| 下游交接说明 | `docs/阶段发现/10-当前有效/Step3-Phase1-下游交接说明.md` |
| 模型调用规范 | `docs/阶段发现/10-当前有效/模型调用规范-全环节必读.md` |
| 本文件 | `docs/阶段发现/10-当前有效/Step3-训练总结归档.md` |

---

## 下一步

Step 3 主编顾问训练完成，可进入下一个环节的训练。
