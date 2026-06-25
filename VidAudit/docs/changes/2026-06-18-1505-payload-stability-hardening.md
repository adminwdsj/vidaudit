# 2026-06-18 15:05 CST｜大 Payload 稳定性修复

## 背景

用户反馈 VidAudit 仍然“极其不稳定”。服务器近期日志显示，当前主要不稳定点已经不是旧的 `gpt-5.2`、`czyd` 或 `cursor2api`，而是 `mcfan` 网关在大请求体场景下频繁断开连接。

日志中典型现象：

- `gpt-5.5@mcfan` 小请求和中等请求能成功。
- `payload 44KB` / `payload 45KB` / `payload 46KB` 的评分、主编相关阶段反复出现：
  - `Remote end closed connection without response`
  - `SSL: UNEXPECTED_EOF_WHILE_READING`
- `payload 93KB` 的 vision 封面请求也容易触发同类网络断开。

因此，这次修复重点不是继续盲目增加重试，而是降低请求体大小，避免频繁触发网关断连。

## 根因

1. `step_01_06_scoring` 评分阶段把编剧分析、数据分析、诊断全文、封面分析、前提诊断和画面预评估全部塞进一次 LLM 请求，导致请求体常见达到 44–46KB。
2. `step_03_01_distill` 主编顾问阶段又重复拼入大块上游材料，进一步放大不稳定概率。
3. vision 封面请求默认会把远程图片下载并转成 base64 data URL，导致实际请求体从小文本膨胀到约 90KB+。
4. 服务器日志表明，mcfan 当前对大 payload 的稳定性明显差于小 payload；小请求可以返回，但大请求容易被远端提前关闭。

## 修改内容

### 1. `pipeline.py` 增加稳定压缩器

新增：

- `_stable_material_limit(name, default)`：支持通过环境变量覆盖各阶段材料长度。
- `_compact_material(text, limit, label=...)`：对过长材料保留头尾，中间插入“稳定模式已压缩”提示。

### 2. 压缩后续阶段输入

以下阶段从“全文拼接”改成“稳定压缩版材料”：

- `step_01_04_visual_precheck`
- `step_01_05_diagnosis`
- `step_01_06_scoring`
- `step_03_01_distill`

重点结果：

- 评分阶段 user 输入压缩到约 `19KB`。
- 主编顾问阶段也减少了重复塞入大段全文的概率。

### 2.1 评分阶段短提示词

二次复查发现：评分阶段 `common.md` 系统提示词本身约 `22KB`，即使 user 输入压缩到 `19KB`，完整请求仍会达到约 `35KB`，仍可能触发 mcfan 网关 `HTTP 502`。

因此新增 `prompts/step-01-06-scoring/stable_short.md`，并让视频评分默认启用短提示词：

- 保留七维评分、计算口径、红线扫描、对赌预测和总编交接卡。
- 删除长提示中大量示例和重复校准说明。
- 可通过环境变量 `VIDAUDIT_STABLE_SHORT_SCORING_PROMPT=0` 临时回退长提示。

服务器构造测试中，评分阶段完整 payload 从约 `35KB` 降到约 `22–23KB`。

补充验证时发现短提示词初版缺少校验器要求的结构标题，会触发“评分结果缺少问题诊断板块”的内容重试；已补齐：

- `## 问题认知归因`
- `## 可复用的认知提炼`
- `## 标题优化 + 选题标签 + 好桥段`

补齐后 payload 仍保持约 `23KB`，避免回到长提示词的大请求体。

### 3. `cover_analysis.py` 压缩封面 prompt 附带材料

新增：

- `_cover_text_limit(name, default)`
- `_cover_compact(text, limit)`

封面请求中的 benchmark、开头字幕、诊断结论均会做长度限制，避免附带文本过长。

### 4. `llm_client.py` 改善 vision 图片传输策略

调整 `llm_chat_vision`：

- 对 `mcfan` 默认优先使用远程图片 URL，不再默认转换成 base64 data URL。
- 只有显式设置 `VIDAUDIT_VISION_DATA_URL=true` 时才强制转 data URL。
- data URL 默认最大阈值改为 `60000` 字符，超过则回退到原始 URL。

这使封面 vision 请求不再从小文本膨胀成约 `93KB` payload。

## 验证

### 本地验证

```bash
python3 -m py_compile pipeline.py lib/cover_analysis.py lib/llm_client.py
```

通过。

评分请求体构造自测：

- `scoring_kb 19`
- `STABLE_COMPACT_OK`

### 服务器验证

部署后服务器端校验输出：

```text
SERVER_SCORING_KB 19
SERVER_VISION_URL_PAYLOAD_KB 0
SERVER_CHAIN_SCORING ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
SERVER_PAYLOAD_STABILITY_OK
```

真实 16KB 网关探针：

```text
PROBE_INPUT_KB 15
非流式模式: gpt-5.5 | payload 16KB → https://api.mcfan.tv/v1/chat/completions
PROBE_OK 2.84 OK
```

## 预期效果

- 明显减少 `Remote end closed connection without response` 和 `UNEXPECTED_EOF_WHILE_READING` 在评分/主编/封面阶段的出现频率。
- 大多数分析不再因为单次 45KB/93KB 大请求触发网关断开而降级或失败。
- 保持模型链仍为 `gpt-5.5@mcfan → gpt-5.4@mcfan`，不重新引入旧的不可用 endpoint。

## 注意

这次修复提升的是“网关大请求稳定性”。如果上游 API 整体不可用，仍然会出现失败，但失败概率应低于修改前。后续如果继续出现不稳定，应优先观察是否仍集中在大 payload、vision、还是 STT/YouTube 下载链路。
