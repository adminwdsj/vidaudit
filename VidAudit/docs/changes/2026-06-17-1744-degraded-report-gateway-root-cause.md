# 修复分析频繁生成“模型网关不可用”降级报告

## 背景

用户反馈：现在分析结果大量显示：

```text
模型网关不可用，已生成降级报告；请稍后重跑完整审计
```

要求在服务器上仔细排查并彻底解决。

## 服务器排查结果

服务器当前配置实际已是：

- 主模型：`gpt-5.5@mcfan`
- 兜底：`gpt-5.4@mcfan`
- `gpt-5.2` / `czyd` / `cursor2api` 已不在当前配置中

但日志显示仍出现大量降级，关键原因不是配置没生效，而是运行时熔断和降级策略不合理。

### 发现 1：endpoint 级冷却误伤主模型

日志显示：

```text
自动模型路由: 跳过冷却中候选 gpt-5.5@mcfan(180s)
非流式模式: gpt-5.4 ...
gpt-5.4@mcfan attempt 1/2: SSL EOF
```

问题：

- `mcfan` 的偶发 SSL EOF 会同时标记模型和 endpoint 失败。
- endpoint 级冷却会导致后续阶段跳过 `gpt-5.5`。
- 系统被迫使用实测成功率更低的 `gpt-5.4`。
- 多阶段连续失败后被写成降级报告。

### 发现 2：降级报告原因被统一写成“模型网关不可用”

有些任务真实原因是：

```text
缺少字幕且 STT 兜底未生成可用中文稿
```

但降级报告仍显示：

```text
模型网关不可用
```

这会误导判断，让字幕/STT 问题看起来像模型网关问题。

### 发现 3：自动重试耗尽后的 final_action 是 degrade

配置中：

```json
"final_action": "degrade"
```

这会让网关临时失败在重试耗尽后直接变成“已完成降级报告”，导致列表里看起来“全都是降级完成”。

## 修复内容

### 1. 缩短模型级冷却

文件：`lib/llm_client.py`

- 快速网络失败冷却从最多 300 秒降为最多 45 秒。
- 普通失败冷却从最多 600 秒降为最多 180 秒。

目的：避免一次 SSL EOF 长时间影响后续阶段。

### 2. endpoint 级冷却不再被单次 SSL EOF 触发

文件：`lib/llm_client.py`

- 单个模型的 SSL EOF / Remote closed 不再立即冷却整个 endpoint。
- 只有 endpoint 连续失败达到阈值后才短冷却，最多 30 秒。

目的：避免 `gpt-5.5@mcfan` 被 endpoint 冷却误伤。

### 3. 主模型 `gpt-5.5` 短冷却可绕过

文件：`lib/llm_client.py`

- 对 `gpt-5.5` 主候选，如果冷却剩余不超过 45 秒，自动路由不跳过它。
- 环境变量可调：`VIDAUDIT_PRIMARY_MODEL_COOLDOWN_BYPASS_SEC`。

目的：优先坚持使用服务器实测最稳的 5.5，而不是过早切到 5.4。

### 4. 每候选默认重试次数提高到 3

文件：`lib/llm_client.py`

- `VIDAUDIT_AUTO_MODEL_RETRIES_PER_CANDIDATE` 默认值从 2 提升到 3。

目的：对 SSL EOF / Remote closed 这种瞬时失败更抗抖。

### 5. 自动重试最终动作从 degrade 改为 fail

文件：`model-settings.json`

```json
"gateway_auto_retry": {
  "enabled": true,
  "max_retries": 3,
  "interval_seconds": 180,
  "retry_degraded_failures": true,
  "final_action": "fail"
}
```

目的：

- 不再把网关临时失败包装成“已完成降级报告”。
- 如果多轮重试仍失败，任务明确标记为失败，方便继续排查或手动重跑。

### 6. 降级报告按真实原因分类

文件：`serve_settings.py`

新增 `_degraded_report_reason()`：

- 字幕/STT 问题显示“缺少可用字幕/转写”。
- 模型网关问题才显示“模型网关不可用”。

目的：避免把 STT/字幕问题误判为模型网关问题。

## 验证

本地验证：

```text
python3 -m py_compile lib/llm_client.py serve_settings.py pipeline.py
```

并验证：

- `缺少字幕且 STT...` 会分类为 `transcript_unavailable`
- `SSL: UNEXPECTED_EOF...` 会分类为 `model_gateway_failure`
- `gateway_auto_retry.final_action` 已为 `fail`

## 预期效果

- 后续分析不会因为一次 SSL EOF 就长时间跳过 `gpt-5.5`。
- 不会大量被迫走更不稳定的 `gpt-5.4`。
- 网关连续失败不会再被伪装成“已完成降级报告”。
- 缺字幕/STT 问题会显示真实原因，便于定位。
