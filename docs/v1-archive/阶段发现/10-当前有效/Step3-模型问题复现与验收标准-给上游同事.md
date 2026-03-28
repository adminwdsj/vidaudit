# Step 3 主编顾问环节 — 模型稳定性问题跟踪

> 给负责 cursor2api / CLIProxyAPI 的同事
> 更新时间：2026-03-20（最终版）
> **状态：全部解决。bench50 全量测试 50/50 PASS。本文归档。**

---

## 一句话总结

所有问题已解决。上游修复了 cursor2api 的"去重逻辑"误删 `<!--scores:-->` 标签的 bug；我方将 `<!--meta:-->` 标签改为代码自动生成（不依赖 LLM 输出），彻底消除了续写机制导致的 meta 缺失问题。

**全量验证结果（bench50）：50 个视频 / 6 路并发 / Claude-S46-F → 50/50 PASS，0 fallback，总耗时 21.6 分钟。**

---

## 问题清单（全部已关闭）

| # | 问题 | 根因 | 解决方 | 状态 |
|---|---|---|---|---|
| 1 | `<!--scores:-->` 标签丢失 | cursor2api 去重逻辑误删 HTML 注释标签 | 上游修复去重逻辑 | **已关闭** |
| 2 | 输出过短（95 字） | 同上，去重误删大量内容 | 同上 | **已关闭** |
| 3 | `<!--meta:-->` 缺失 | 续写机制拼接时首次输出前摇被 sanitize 剥离 | 我方改为代码自动生成 meta，不依赖 LLM | **已关闭** |
| 4 | SSL 偶发断连 | 网络层面 UNEXPECTED_EOF | 自动重试（retries=3）兜住 | **已关闭** |
| 5 | 模型名路由错误 | `Claude-S-46-F` 多了横杠 | 修正为 `Claude-S46-F` | **已关闭** |

---

## 全量验证结果

| 指标 | 数值 |
|---|---|
| 样本数 | 50 |
| 并发 | 6 路（stagger 0.5s） |
| 通过率 | **50/50 (100%)** |
| Fallback 触发 | 0 次 |
| 主模型 | Claude-S46-F |
| 单个均耗 | ~135 秒 |
| 字数范围 | 4449-7161 字 |
| 总墙钟 | 1296 秒（21.6 分钟） |

---

## 调用配置（生产级）

```json
{
  "model": "Claude-S46-F",
  "fallbacks": ["Claude-S-46", "Gemini-3-Flash-F"],
  "base_url": "https://api.mcfan.tv/v1",
  "temperature": 0.3,
  "timeout": 300,
  "retries": 3,
  "min_result_len": 1600,
  "concurrency": 6,
  "stagger": "0.5s"
}
```

---

## 历史测试记录

| 轮次 | 时间 | 结果 | 备注 |
|---|---|---|---|
| 第一轮 | 3/20 上午 | 全败 | 模型名错（带横杠），走错路由 |
| 第二轮 | 3/20 中午 | 全败 | 模型名修正，但 cursor2api 返回空 |
| 第三轮 | 3/20 下午 | 单测 PASS | 上游修复后单独调用正常 |
| 第四轮 | 3/20 下午 | 2/3 PASS | 全量测试有截断和重试 |
| 第五轮 | 3/20 傍晚 | 全败 | 去重 bug 导致 scores 全丢 |
| 第六轮 | 3/20 傍晚 | 2/3 PASS | 去重修复后 scores 恢复，meta 靠后处理补 |
| **第七轮** | **3/20 晚** | **50/50 PASS** | **meta 改为代码生成，6 路并发全量通过** |

---

## 相关文件

| 文件 | 说明 |
|---|---|
| `prompts/step3/distiller.md` | Step 3 提示词（主编顾问角色） |
| `pipeline.py` | 流水线主文件，`_normalize_step3_report` 负责 meta 自动生成 |
| `lib/llm_client.py` | LLM 调用封装 |
| `audit-web/model-settings.json` | 模型配置 |
| `docs/.sub_cache/step3_bench50_report.html` | bench50 全量测试 HTML 报告 |
| `docs/.sub_cache/step3_bench50_results.json` | bench50 结构化结果 |
