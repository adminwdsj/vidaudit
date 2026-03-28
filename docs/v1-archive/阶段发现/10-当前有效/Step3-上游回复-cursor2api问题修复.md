# Step 3 主编顾问环节 — 上游回复

> 回复：模型问题复现与验收标准
> 回复人：cursor2api / CLIProxyAPI 运维
> 时间：2026-03-20

---

## 问题一：Claude-S-46-F / Claude-S-45-F 返回空内容

### 根因（双重问题）

**问题 A：模型名写错。** 下游代码传 `Claude-S-46-F`（有横杠），但 cursor2api 在 CLIProxyAPI 注册的别名是 `Claude-S46-F`（无横杠）。有横杠的版本路由到了第三方 API（zhansi.top / huxiaonb.top），不走 cursor2api 的续写逻辑。

| 下游传的名字 | 实际路由到 | 结果 |
|---|---|---|
| `Claude-S-46-F` ❌ | 第三方 API（priority=99） | 稳定空壳 |
| `Claude-S46-F` ✅ | cursor2api（有续写恢复） | 大概率成功 |

**问题 B：Cursor 后端概率性拒绝。** 即使用正确模型名走 cursor2api，Cursor 后端的 Claude 仍有概率拒绝非编程内容（"I am a support assistant for Cursor"）。cursor2api 有 2 次重试，大部分情况够用，但偶尔 3 次都失败会返回模板回复。

实测：同样的 Step 3 请求用正确模型名跑 3 次，2 次成功（5000+ 字完整报告），1 次失败（拒绝降级）。满足"连续 3 次至少 2 次成功"的验收标准。

### 修复方法

**下游改模型名（必须）：**

```python
# 错误
'Claude-S-46-F'   # → 走第三方，稳定空壳
'Claude-S-45-F'   # → 走第三方，稳定空壳

# 正确
'Claude-S46-F'    # → 走 cursor2api，有续写，大概率成功
'Claude-S45-F'    # → 走 cursor2api，有续写，大概率成功
```

**下游保留重试逻辑（建议）：** cursor2api 内部有 2 次拒绝重试，但下游 `llm_client` 的 3 次重试也应保留作为外层兜底。

### 其他两个子问题

1. **`reasoning_effort: "low"` 参数**：cursor2api 的 OpenAI 兼容路径会忽略此参数（不转发给 Cursor 后端）。但第三方 API 可能把它误解为"少输出"。改用正确模型名后此问题自动消失。建议：对 `-F` 后缀模型**不传 `reasoning_effort`**，cursor2api 内部已有 thinking 控制。

2. **`temperature` 冲突**：`_should_omit_temperature` 只匹配 `"Claude-S-46"`。建议改为前缀匹配：
   ```python
   def _should_omit_temperature(model: str) -> bool:
       m = model.strip()
       return m.startswith("Claude-S-46") or m.startswith("Claude-S-45") or m.startswith("Claude-S46") or m.startswith("Claude-S45")
   ```
   cursor2api 对 temperature 无限制，但统一处理更安全。

3. **token 计数异常（13062 tokens 但内容为空）**：这是第三方 API 的行为，不是 cursor2api。改用正确模型名后不会出现。

---

## 问题二：Gemini-3-Flash-F 黑话

### 结论

**Gemini 系列不适合 Step 3 报告编辑。** 这是 Gemini 在中文写作场景的固有偏好，不是 bug。

实测数据（5 个视频样本）：
- Gemini Flash 稳定命中 4+ 个禁用词（认知错位、结构性断链、断链、闭环等）
- prompt 里的禁用词清单对 Gemini 约束力远低于 Claude/GPT
- 这个模型在 Step 1 运营分析（不面向用户）表现很好，但 Step 3 需要"说人话"，不适合

**建议保持现有选型：gpt-5.4 主力 + Claude-S-46 备选。**

---

## 正确的模型名对照表

下游调用 `https://api.mcfan.tv/v1` 时应使用的模型名：

| 用途 | 模型名（正确） | 底层 | 备注 |
|---|---|---|---|
| Claude 4.6（cursor2api 免费） | `Claude-S46-F` | anthropic/claude-sonnet-4.6 via Cursor | 有续写，~200s |
| Claude 4.5（cursor2api 免费） | `Claude-S45-F` | claude-sonnet-4-5-20250929 via Cursor | 有续写，~190s |
| Claude 4.6（直连付费） | `Claude-S-46` | claude-sonnet-4-6 via 付费API | 无续写，更快 |
| Gemini Flash（cursor2api 免费） | `Gemini-3-Flash-F` | google/gemini-3-flash via Cursor | ~60-90s |
| GPT 5.4 | `gpt-5.4` | codex 渠道 | 最稳 |

**命名规则：cursor2api 免费模型用 `无横杠-F` 后缀（如 `S46-F`），付费直连用 `有横杠`（如 `S-46`）。**

---

## 并发调用指南

### 支持的并发

CLIProxyAPI 后面有 **3 个 cursor2api 实例**，round-robin 分发：

| 实例 | 位置 | 端口 |
|---|---|---|
| mcfan docker | 香港 | localhost:8322 |
| macminim4 | 家庭 NAT | 111.22.105.10:25050 |
| Google VM | 美国 | 34.94.27.152:3010 |

- **同模型并发**：支持。3 路请求会被分发到 3 个实例，互不干扰
- **多模型并发**：支持。不同模型可以同时调用
- **建议并发数**：**≤ 3 路**。每个实例同一时间只能处理 1 个 Cursor API 请求（Cursor 后端串行），第 4 个请求会排队等待
- **上游压力**：Cursor 后端有自己的 rate limit，单实例连续请求没问题，但如果 3 个实例同时给同一个 Cursor 账号发请求可能触发限流。实测 3 路并发正常

### 客户端避免超时

cursor2api 的 Claude 模型需要 **~200 秒**（含 3 次续写）才能出完整结果。客户端需要：

1. **必须用流式**（`stream: true`）：cursor2api 每 15 秒发 keepalive 心跳保活，不会超时
2. **客户端 timeout 设 ≥ 300 秒**：`timeout=300` 足够
3. **不要用非流式**（`stream: false`）：虽然也能工作，但续写少一轮、输出短 ~20%（~5000 vs ~7500 chars）
4. **不需要传 `reasoning_effort`**：cursor2api 内部控制 thinking
5. **`max_tokens` 保持默认或传 8192**：cursor2api 内部强制下限 8192，Cursor 后端不真正尊重此参数

### 客户端代码示例

```python
out, elapsed, usage = llm_chat(
    'Claude-S46-F',      # ← 无横杠！
    system, user,
    temperature=0.3,     # cursor2api 会透传
    timeout=300,         # ≥ 300s
    base_url='https://api.mcfan.tv/v1',
    api_key='sk-xxx',
)
```

---

## 验收状态更新

| 验收项 | 修复方案 | 预期状态 |
|---|---|---|
| Claude-S46-F 能出完整报告 | 下游改用正确模型名 `Claude-S46-F` | ✅ 可通过（实测 7000+ 字） |
| Claude-S45-F 能出完整报告 | 下游改用正确模型名 `Claude-S45-F` | ✅ 可通过（实测 7000+ 字） |
| Gemini-3-Flash-F 禁用词 | 不修复，确认结论 | ❌ 不适合 Step 3 |
| gpt-5.4（基准线） | — | ✅ 通过 |
