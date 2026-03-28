# llm_client.py 调用代码问题与优化建议

> 给下游同事，基于源码审查
> 2026-03-20

---

## 一、已确认的问题

### 1）`max_tokens` 默认值偏低

```python
def llm_chat(..., max_tokens: int = 5000, ...):
```

Step3 distiller 输出需要 4000-7000 字（约 5000-9000 tokens），Step1C ops 也需要类似体量。默认 5000 tokens 在长输出场景下偏低。

虽然 cursor2api 内部会 `Math.max(req.max_tokens, 8192)` 兜底，但这个兜底只在 cursor2api 链路生效。如果未来换其他上游提供商，5000 可能导致截断。

**建议**：Step3/Step1C 场景显式传 `max_tokens=8000` 或更高。

### 2）`_stream_collect` 的 `timeout` 是连接级超时，不是空闲超时

```python
with urllib.request.urlopen(req, timeout=timeout) as resp:
```

`urllib.request.urlopen` 的 `timeout` 参数是**套接字超时**（两次数据到达之间的最大等待时间），不是总超时。

cursor2api 的续写机制会在内部做多轮续写，每轮之间会发 keepalive 心跳（`: keepalive\n\n`）。但 `_stream_collect` 里：

```python
if not line.startswith("data: "):
    continue  # ← keepalive 注释行会被跳过，但不会重置超时
```

这是正确的——keepalive 数据到达时 socket 超时会自动重置。**当前没有 bug，但要确保 `timeout=300` 足够覆盖续写的最长耗时**（实测最长 241.7s）。

**建议**：Step3 和 Step1C 保持 `timeout=300`，不要降低。

### 3）`_should_omit_temperature` 对 Gemini-3-Flash-F 不生效

```python
def _should_omit_temperature(model: str) -> bool:
    return (m.startswith("Claude-S-46") or m.startswith("Claude-S-45")
            or m.startswith("Claude-S46") or m.startswith("Claude-S45"))
```

Claude 模型省略了 temperature，但 Gemini-3-Flash-F 仍然传 `temperature=0.4`。

**实际上这个参数传了也没用**——cursor2api 底层的 Cursor API 不接受 temperature 参数，会被完全忽略。所以这不是 bug，但代码意图和实际行为不一致。

**建议**：了解即可，不需要改代码。如果想要更确定性输出，在 prompt 里加约束比调 temperature 更有效。

### 4）`short_retry_wait_factor=10` 导致重试等待时间过长

```python
return _retry_loop_candidates(
    ...
    short_retry_wait_factor=10,
)
```

重试等待时间 = `short_retry_wait_factor * attempt`：
- 第 1 次重试等 10 秒
- 第 2 次重试等 20 秒
- 第 3 次重试等 30 秒

加上每次请求本身 60-180 秒，3 次重试总耗时可达 **10+ 分钟**。这就是同事报告里"10 分钟跑不完 1 个样例"的原因。

**建议**：cursor2api 的限流是并发维度不是频率维度，串行调用不需要长等待。可以降低到 `short_retry_wait_factor=3`。

---

## 二、优化建议

### 1）给 Step3/Step1C 加 `min_result_len`

当前复现脚本没传 `min_result_len`：

```python
llm_chat('Gemini-3-Flash-F', prompt, user,
    max_tokens=6500, temperature=0.4, timeout=180,
    allow_model_fallback=False,
)
```

如果上游偶发返回短内容（如 95 字），没有 `min_result_len` 就不会自动重试。

**建议**：
```python
llm_chat('Gemini-3-Flash-F', prompt, user,
    max_tokens=8000,       # ← 提高
    temperature=0.4,
    timeout=300,           # ← 提高到 300，覆盖续写
    min_result_len=1500,   # ← 加上，低于此字数自动重试
    allow_model_fallback=False,
)
```

### 2）用 `result_validator` 做结构校验

`llm_chat` 支持 `result_validator` 参数，可以在收到结果后立即校验结构完整性，不完整就自动重试：

```python
def _validate_step1c(content: str) -> str | None:
    """返回 None 表示通过，返回字符串表示失败原因"""
    if '4）可复用的认知提炼' not in content:
        return '缺少第4部分'
    if '## 总编交接卡' not in content:
        return '缺少总编交接卡'
    return None

llm_chat('Gemini-3-Flash-F', prompt, user,
    max_tokens=8000,
    timeout=300,
    min_result_len=1500,
    result_validator=_validate_step1c,  # ← 结构校验
    allow_model_fallback=False,
)
```

这样即使上游偶发截断，客户端也能自动重试，不需要等到外层 pipeline 发现问题。

### 3）Step1C 的 timeout=180 太短

同事报告里 Gemini-3-Flash-F 在 Step1C 最长耗时 241.7s，但代码里 `timeout=180`。

```python
llm_chat(..., timeout=180, ...)  # ← 可能超时
```

**建议**：改为 `timeout=300`。

### 4）`_build_chat_payload` 每次都重新序列化相同 payload

```python
def _make_payload(current_candidate: dict) -> bytes:
    return _build_chat_payload(request_model, system_prompt, user_prompt, temperature, max_tokens)

def _send(current_candidate: dict, payload: bytes) -> tuple[dict, float]:
    payload_obj = json.loads(payload)      # ← 反序列化
    payload_obj["stream"] = True
    payload = json.dumps(payload_obj, ...) # ← 再序列化
```

每次请求先 `_build_chat_payload` 序列化一次，`_send` 里再反序列化 + 重序列化。虽然性能影响很小，但逻辑上不干净。

**建议**：不影响功能，优先级最低，了解即可。

---

## 三、不需要改的地方

| 项目 | 说明 |
|------|------|
| `stream=True` | 正确，cursor2api 需要流式 |
| `_should_omit_temperature` | 正确，cursor2api 链路上 temperature 不生效 |
| `_reasoning_effort_for` 对 -F 模型返回 None | 正确，cursor2api 内部处理 |
| `_stream_collect` 的 SSE 解析 | 正确，能正确处理 keepalive 注释行 |
| `_extract_content` 的 reasoning 回退 | 正确，content 空时用 reasoning_content |

---

## 四、耗时抖动解释

同事报告 Step1C 耗时从 52s 到 241.7s 波动。这不是 bug：

| 耗时 | 字数 | 可能原因 |
|------|------|---------|
| 52s | 2979 | cursor2api 首次输出就接近完整，续写 0-1 次 |
| 71s | 3160 | 续写 1 次 |
| 117s | 4088 | 续写 2-3 次 |
| 241.7s | 5490 | 续写 4-5 次 + 可能触发了 1 次拒绝重试 |

Cursor 后端每次输出约 900 tokens（~2500 chars），cursor2api 检测到不完整后自动续写。输出越长，续写越多轮，耗时越长。**字数和耗时正相关是正常行为。**
