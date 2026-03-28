# ZeroGravity 模型调用指南（给下游同事）

> 更新：2026-03-21
> 上游架构调整后的调用规范，请**务必阅读后再接入**

---

## 一、可用模型及推荐用途

通过 CLIProxyAPI（OpenAI 兼容接口）调用，所有模型走 `ZG-macminim4` 上游。

| 模型名（调用时用 alias） | 底层模型 | 推荐场景 | 并发安全 |
|--------------------------|----------|----------|:--------:|
| `Gemini-3-Flash` | gemini-3-flash | 高频批量、低成本任务 | ✅ 首选 |
| `Gemini-31-Pro` | gemini-3.1-pro | 复杂推理、长文本 | ⚠️ 适度 |
| `Gemini-31-Pro-High` | gemini-3.1-pro-high | 最高质量推理 | ⚠️ 少量 |
| `Gemini-CO-46` | opus-4.6 (Claude) | 最强模型、关键任务 | ⚠️ 少量 |
| `Gemini-CS-46` | sonnet-4.6 (Claude) | 性价比推理 | ⚠️ 适度 |

> Claude 系列模型（opus/sonnet）走 Anthropic 兼容协议转换，额外有翻译开销，延迟更高。

---

## 二、⚠️ 并发限制（最重要）

### 硬性上限

| 参数 | 值 | 说明 |
|------|-----|------|
| 每实例并发 | **1** | MITM 管道限制，不可提高 |
| 实例数 | **4** | HAProxy 负载均衡 |
| **总并发上限** | **4** | 超出排队，队列满返回 503 |
| 队列深度 | 50 | 排队中的请求上限 |
| 每账号 RPM | 10 | ZG 内部硬限 |

### 调用方必须遵守的规则

```python
# ❌ 错误：无限制并发
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=20) as pool:  # 20路并发直接打爆
    results = pool.map(call_llm, tasks)

# ✅ 正确：限制并发数
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=4) as pool:   # 控制在 4-6 路
    results = pool.map(call_llm, tasks)
```

**推荐并发数：4-6 路**（留余量给其他调用方）。如果多人同时使用，每人控制在 **2-3 路**。

---

## 三、调用代码模板

### 基础调用（OpenAI 兼容）

```python
import openai

client = openai.OpenAI(
    base_url="https://api.mcfan.tv/v1",   # CLIProxyAPI 入口
    api_key="你的 API Key",                 # 找上游要
)

response = client.chat.completions.create(
    model="Gemini-3-Flash",                # 用 alias 名称
    messages=[
        {"role": "system", "content": "你是一个专业的剧本分析师。"},
        {"role": "user", "content": prompt},
    ],
    max_tokens=8000,                        # 见下方说明
    stream=True,                            # 推荐流式
    timeout=300,                            # 必须 >= 300
)

# 流式收集
content = ""
for chunk in response:
    delta = chunk.choices[0].delta.content
    if delta:
        content += delta
```

### 带重试的调用

```python
import time
import openai

def call_with_retry(prompt: str, model: str = "Gemini-3-Flash",
                    max_retries: int = 3, min_len: int = 500) -> str:
    """带重试和最小长度校验的调用"""
    client = openai.OpenAI(
        base_url="https://api.mcfan.tv/v1",
        api_key="你的 API Key",
    )

    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=8000,
                stream=True,
                timeout=300,
            )

            content = ""
            for chunk in response:
                delta = chunk.choices[0].delta.content
                if delta:
                    content += delta

            # 最小长度校验
            if len(content) < min_len:
                print(f"[重试 {attempt+1}] 输出过短: {len(content)} 字")
                time.sleep(3)
                continue

            return content

        except openai.APIStatusError as e:
            if e.status_code == 429:
                # 限流，等待后重试
                wait = 5 * (attempt + 1)
                print(f"[限流] 等待 {wait}s 后重试...")
                time.sleep(wait)
            elif e.status_code == 503:
                # 队列满，短暂等待
                print(f"[队列满] 等待 10s 后重试...")
                time.sleep(10)
            else:
                raise
        except Exception as e:
            print(f"[错误] {e}")
            time.sleep(3)

    raise RuntimeError(f"{max_retries} 次重试均失败")
```

### 并发批量调用

```python
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

def batch_process(tasks: list[dict], max_workers: int = 4) -> list[str]:
    """
    并发批量处理，控制并发数。

    tasks: [{"prompt": "...", "model": "Gemini-3-Flash"}, ...]
    """
    results = [None] * len(tasks)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_to_idx = {}
        for i, task in enumerate(tasks):
            future = pool.submit(
                call_with_retry,
                prompt=task["prompt"],
                model=task.get("model", "Gemini-3-Flash"),
            )
            future_to_idx[future] = i

        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            try:
                results[idx] = future.result()
                print(f"✅ 任务 {idx+1}/{len(tasks)} 完成")
            except Exception as e:
                print(f"❌ 任务 {idx+1} 失败: {e}")
                results[idx] = None

    return results
```

---

## 四、关键参数说明

| 参数 | 推荐值 | 说明 |
|------|--------|------|
| `max_tokens` | **8000** | ZG 默认兜底 64000，但显式设置更稳妥 |
| `timeout` | **300** | ZG 流式空闲超时 120-300s，不要低于 300 |
| `stream` | **True** | 必须用流式，非流式长请求容易超时 |
| `temperature` | 按需 | ZG 会透传给 Gemini 后端，有效 |

### temperature 对 ZG 链路的影响

与 cursor2api 不同，**ZG 链路的 temperature 是生效的**：
- `temperature=0` → 确定性输出（推荐用于结构化任务）
- `temperature=0.4` → 略有创造性
- `temperature=1.0` → 高创造性

---

## 五、错误码处理

| HTTP 状态码 | 含义 | 应对 |
|-------------|------|------|
| **200** | 成功 | — |
| **408** | 队列等待超时（>600s） | 减少并发或稍后重试 |
| **429** | 账号限流/配额耗尽 | 等待 5-15s 重试，ZG 会自动轮换账号 |
| **503** | 队列已满或上游过载 | 等待 10s 重试，降低并发数 |
| **401** | API Key 无效 | 检查 Key |

---

## 六、与旧 cursor2api 链路的区别

| 对比项 | cursor2api (旧) | ZeroGravity (新) |
|--------|----------------|-----------------|
| temperature | ❌ 不生效，被忽略 | ✅ 生效，透传到 Gemini |
| max_tokens | 兜底 8192 | 兜底 64000 |
| 续写机制 | 有（自动续写截断） | 无（单次完整输出） |
| 耗时波动 | 大（52s-241s） | 小（取决于输出长度） |
| 并发能力 | 低（串行为主） | 中（总计 9 路） |
| 支持模型 | Cursor 内置模型 | Gemini + Claude 别名 |
| 稳定性 | 依赖 Cursor 后端 | 依赖 Google Gemini |

### 迁移注意

1. **去掉 `_should_omit_temperature` 的特殊处理** — ZG 链路 temperature 有效
2. **`min_result_len` 仍然建议保留** — 任何上游都可能偶发短输出
3. **`short_retry_wait_factor` 可以降到 3** — ZG 限流是并发维度，不需要长等待
4. **`timeout` 统一设 300** — ZG 的 `STREAM_IDLE_TIMEOUT_SECS=300`

---

## 七、FAQ

**Q: 能跑多少路并发？**
A: 整个集群最多 9 路同时处理，建议单人 4-6 路，多人共用时每人 2-3 路。

**Q: 为什么返回 503？**
A: 队列满了（当前深度 50），说明并发太高。降低 `max_workers` 或加延迟。

**Q: 请求很慢怎么办？**
A: 检查是否在队列里排队。可以通过 HAProxy 统计页面看实时状态（问上游要地址）。

**Q: 模型名用什么？**
A: 用上面表格里的 **alias 名称**，不要用底层模型名。

**Q: 支持非流式吗？**
A: 支持但不推荐。长请求（>60s）非流式容易被中间代理层超时切断。
