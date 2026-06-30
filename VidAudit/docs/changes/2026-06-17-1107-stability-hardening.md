# 分析稳定性加固：模型网关与 STT 兜底

## 背景

服务器最近分析任务仍有不稳定现象。排查 `/Users/macminim4/srv/vidaudit/data/logs/server.out.log` 与任务状态后，当前高频问题主要分为两类：

1. 模型网关瞬断/502/SSL EOF：

```text
<urlopen error [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1081)>
Remote end closed connection without response
HTTP 502
```

2. STT 兜底不稳定：

```text
Mimo ASR 返回空文本
Whisper 兜底 Operation timed out
```

旧的 `gpt-5.2@czyd` 与 `No route to host` 已在上一轮修复中移除。本次重点是让当前 `gpt-5.4@mcfan` / `gpt-5.5@mcfan` 链路和 STT fallback 更稳。

## 修改内容

### 1. 模型调用默认改为非流式

修改 `lib/llm_client.py`：

- 对 `mcfan` 通用模型默认设置：
  - `prefer_non_stream: true`
  - `force_stream: false`
  - `min_timeout: 300`
- 这样可以避开流式 SSE 长连接中途被网关断开导致的 `UNEXPECTED_EOF_WHILE_READING`。

### 2. 自动模型路由每候选至少短重试 2 次

原逻辑在自动路由开启时，默认每个候选只试 1 次：

```text
VIDAUDIT_AUTO_MODEL_RETRIES_PER_CANDIDATE=1
```

这会导致 SSL EOF/502 这类瞬断“一次失败就切候选”，两个候选都瞬断时直接进入失败/自动重试。

现在改为：

- 默认每个候选至少 2 次。
- 对 SSL EOF、Remote closed、502、timeout 等快速错误，先短退避 3-8 秒重试当前候选。
- 当前候选重试仍失败后，再切换到下一个候选。

### 3. 缩短快速错误冷却时间

旧逻辑对 fast-fail 错误会给模型和 endpoint 较长冷却，容易导致所有候选都进入冷却后任务等待 60 秒甚至更久。

现在调整为：

- fast-fail 模型冷却：最多 300 秒，按 45 秒递增。
- fast-fail endpoint 冷却：最多 300 秒，按 45 秒递增。
- 非快速错误冷却也适度降低。

这样能避免偶发 EOF 把整个链路冷却过久。

### 4. STT Whisper 兜底增强

修改 `lib/whisper_stt.py`：

- Mimo ASR 多次返回空文本后，Whisper fallback 不再只试一次。
- 新增：
  - `WHISPER_FALLBACK_TIMEOUT`，默认 420 秒。
  - `WHISPER_FALLBACK_RETRIES`，默认 2 次。
- Whisper fallback 失败时会记录每次尝试，短暂停顿后再试。

### 5. STT 分段更小

修改 `ingest.py`：

- 整段 STT 失败后，音频切片从 300 秒改为 180 秒。
- 分段识别 timeout 从 240 秒提高到 360 秒。

这样单段音频更小，减少 Mimo 空文本和 Whisper 超时概率。

## 验证

本地执行：

```bash
python3 -m py_compile lib/llm_client.py lib/whisper_stt.py ingest.py
```

并验证模型策略：

```text
translate ['gpt-5.4@mcfan', 'gpt-5.5@mcfan']
data ['gpt-5.4@mcfan', 'gpt-5.5@mcfan']
audit ['gpt-5.4@mcfan', 'gpt-5.5@mcfan']
cover ['gpt-5.4@mcfan', 'gpt-5.5@mcfan', 'Gemini-3-Flash@mcfan']
OK stability policy
```

`ReadLints` 检查：

- `lib/llm_client.py`
- `lib/whisper_stt.py`
- `ingest.py`

均无新增错误。

### 6. 长字幕翻译分块与断点续翻

复查 `imuygApNDlE` 后发现，该任务主要卡在 640 行长字幕翻译：单块请求约 18-20KB，网关断流后会从头重试，导致反复消耗时间。

修改 `lib/translate_subtitles.py`：

- `FULL_LINES_THRESHOLD` 从 375 降到 180，长字幕切成更小块。
- `OVERLAP_LINES` 从 20 调整为 15，保留上下文但减少每块 payload。
- 分块翻译结果落盘到 `{vid}.zh_chunks/chunk_XXX_of_YYY.txt`。
- 任务重试时会复用已成功分块，从失败块继续，不再每次从第一块重翻。

## 影响

- 新任务遇到 SSL EOF、Remote closed、HTTP 502 时，会先短重试，再切 `gpt-5.5`，不再一次瞬断就失败。
- `mcfan` 模型请求默认非流式，降低 SSL 长连接断流概率。
- 长字幕翻译请求更小，并支持断点续翻，降低 600+ 行字幕反复从头失败的概率。
- STT fallback 对 Mimo 空文本和 Whisper 超时更耐受。
- 视频本身不可用（例如 YouTube `Video unavailable`）仍然会失败，这是源视频不可访问，不应被伪装成系统稳定性问题。
