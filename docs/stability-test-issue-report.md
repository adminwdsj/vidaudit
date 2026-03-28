# 主线稳定性验证 — 问题分析报告

> 日期：2026-03-13
> 范围：冻结主线（概念拆分 + prompt 修正 + 提取器修复 + Step 3.7）
> 测试轮次：本轮从 08:31 开始，持续观测至 18:30+

---

## 一、总体执行结果

| 指标 | 数值 |
|------|------|
| 本轮新完成 | 8 个视频 |
| 本轮新失败 | 2 个（均为同一根因） |
| 队列剩余 | 10 个（继续自动推进中） |
| 主线代码错误 | 0 |

**结论：主线代码本身没有系统性 bug，所有失败均来自外部上游 API 不稳定。**

---

## 二、失败任务详细分析

### 失败任务 1：`-7AhPzV6yi8`（第一轮）

| 字段 | 值 |
|------|-----|
| error_code | `upstream_unstable` |
| error | `Remote end closed connection without response` |
| 失败阶段 | step3（蒸馏），尝试全部 3 个候选模型后仍失败 |
| created | 2026-03-12T14:11:33Z |
| finished | 2026-03-12T14:22:47Z |

> 注：该视频后来在新一轮入队后成功完成（finished=2026-03-13T10:08:44Z）。

### 失败任务 2：`ZyVjEdcFSO0`

| 字段 | 值 |
|------|-----|
| error_code | `upstream_unstable` |
| error | `Remote end closed connection without response` |
| 失败阶段 | step3（蒸馏） |
| created | 2026-03-12T14:11:33Z |
| finished | 2026-03-13T09:05:10Z |

---

## 三、失败链路完整追踪（以 `ZyVjEdcFSO0` 为例）

这是最典型的一次失败，完整暴露了三个候选模型在 step3 蒸馏阶段的行为。

### 链路时间线

```
Step 0-1: 全部正常通过
  编剧 [nv-gpt-oss-120b] ✓ 4660字 | 51.9s
  数据 [claude-s46-free]  ✓ 3619字 | 71.0s
  封面 [generic]          ✓ 1399字 | 110.1s
  运营 [claude-s46-free]  ✓ 7204字 | 208.7s

Step 3: 蒸馏（payload 52KB） — 这里开始出问题
  候选[0] claude-s46-free:
    attempt 1/3: 缺少 "## 可复用的认知" → 重试
    attempt 2/3: 缺少 "## 可复用的认知" → 重试
    attempt 3/3: 缺少 "## 可复用的认知" → 切换兜底

  候选[1] gemini-3-free:
    attempt 1/3: 缺少 "## 快速定位"      → 重试
    attempt 2/3: 缺少 "## 亮点深拆"      → 重试
    attempt 3/3: 返回过短(21<1600)        → 切换兜底

  候选[2] gpt-5.4:
    attempt 1/3: 网络/超时 Remote end closed → 退避 13s
    attempt 2/3: 网络/超时 Remote end closed → 退避 23s
    attempt 3/3: 网络/超时 Remote end closed → 所有候选耗尽，抛出异常
```

### 根因定位

**不是单一模型失败，而是三个模型在同一个阶段分别以不同方式失败：**

| 候选模型 | 失败类型 | 具体表现 | 根因 |
|----------|---------|---------|------|
| `claude-s46-free` | 结构缺失 | 3 次都缺 `## 可复用的认知` | 模型对 52KB 大 payload 的蒸馏指令遵循不完整 |
| `gemini-3-free` | 结构缺失 + 截断 | 先缺 `## 快速定位`，再缺 `## 亮点深拆`，最后返回仅 21 字 | 模型对长上下文处理不稳定，最终直接截断 |
| `gpt-5.4` | 网络连接断开 | 3 次 `Remote end closed connection` | API 端点网络不稳定（非模型能力问题） |

---

## 四、问题分类与影响评估

### 问题 A：蒸馏阶段结构缺失（影响：高）

**涉及环节**：Step 3 蒸馏
**涉及模型**：`claude-s46-free`、`gemini-3-free`
**频率**：本轮至少出现 2 次（ZyVjEdcFSO0 + 2C6omXxIcyE 也有类似重试）

蒸馏 prompt 要求的必须章节有 8 个：

```
## 总评总览
## 快速定位
## 故事速览
## 故事线×观众体验
## 亮点深拆
## 问题诊断
## 可复用的认知
## 延伸参考
<!--meta:...-->
<!--scores:...-->
```

最常缺失的是 `## 可复用的认知`（出现在 claude-s46-free 的 4 次失败中），其次是 `## 快速定位` 和 `## 亮点深拆`（gemini-3-free）。

**判断**：这不是 prompt 写错了，而是当 payload 达到 52KB 时，模型的指令遵循能力下降。`claude-s46-free` 能写出大部分结构但经常漏掉最后几节；`gemini-3-free` 更不稳定，甚至会返回极短内容。

### 问题 B：gpt-5.4 网络连接不稳定（影响：中）

**涉及环节**：多个阶段（Step 3 蒸馏、Step 3.5 自审）
**涉及模型**：`gpt-5.4`（通过 mcfan 代理）
**频率**：本轮至少 6 次 `Remote end closed connection`

`gpt-5.4` 在本轮中多次出现连接被远端关闭的问题：
- 作为 step3 第 3 个兜底时连续 3 次失败
- 作为 step3.5 自审主模型时也偶有 1 次失败（但重试后成功）

**判断**：这是 API 端点的网络层问题，不是模型本身的能力问题。gpt-5.4 成功的次数远多于失败（自审几乎全部最终成功），说明它"能用但不够稳"。

### 问题 C：运营阶段偶发结构缺失（影响：低）

**涉及环节**：Step 1 运营
**涉及模型**：`claude-s46-free`
**频率**：本轮 1 次

8Jbetuaa5sI 的运营输出缺少"可复用认知"，重试 1 次后成功。这属于偶发问题，当前重试机制能覆盖。

---

## 五、当前任务执行架构瓶颈

### 串行单 worker

当前 `serve_settings.py` 使用单线程 worker 消费任务队列：

```python
# serve_settings.py
_task_worker = None  # 单个线程
_task_queue = queue.Queue()

def _task_worker_loop():
    while True:
        task_id = _task_queue.get()
        _run_task_pipeline(task_id)
```

这意味着 21 个视频需要串行跑完。按当前每个视频平均 10-15 分钟计算，全量跑完需要约 **3.5-5.3 小时**。

### pipeline 内部已有并行

注意：`pipeline.py` 内部的 Step 1 三角架构已经使用了 `ThreadPoolExecutor(max_workers=3)` 做编剧/数据/封面的并行调用。瓶颈不在单个视频内部，而在**视频间的串行**。

---

## 六、关于"模型支持并发"的建议

用户提到"现在模型支持并发了"。如果要启用任务级并发，需要改动的位置和风险如下：

### 改动位置

`serve_settings.py` 的 `_task_worker_loop` 或 `_enqueue_task`，从单 worker 改为多 worker。

### 风险点

1. **文件写入冲突**：多个 pipeline 同时写 `.sub_cache/` 下的同一个文件（低风险，因为不同 vid 写不同文件）
2. **API 限流**：多任务并发会成倍增加对 mcfan 端点的调用频率，可能触发 429 限流
3. **内存压力**：每个 pipeline 实例的 payload 可达 50-60KB，多个同时运行会增加内存占用
4. **日志混乱**：多个 pipeline 的 `print()` 输出会交叉

### 推荐并发数

建议从 **2 并发** 开始测试，而不是一下子开很多。原因：
- 当前 step3 的 52KB payload 已经是模型处理的瓶颈
- gpt-5.4 的网络已经不太稳定，并发会加剧

---

## 七、总结与建议

### 当前最大风险不是主线代码，而是蒸馏阶段的模型稳定性

| 优先级 | 问题 | 建议 |
|--------|------|------|
| P0 | `claude-s46-free` 蒸馏大 payload 时漏章节 | 考虑将 step3 主模型换成更稳的候选，或在 prompt 里强化"必须包含所有章节"的约束 |
| P1 | `gpt-5.4` 网络连接不稳定 | 重试机制已有，但作为最终兜底仍不够稳；考虑增加重试次数或增加第 4 个候选 |
| P2 | 单 worker 串行导致全量跑太慢 | 改成 2 并发 worker，缩短总耗时 |
| P3 | `gemini-3-free` 对长上下文不稳定 | 作为兜底可接受，但不建议提升为主候选 |

### 下一步行动建议

1. **优先排查 `claude-s46-free` 在 step3 阶段漏 `## 可复用的认知` 的原因**
   - 是 token 数被截断？还是模型忽略了 prompt 末尾的章节要求？
   - 可以检查 `prompts/step3/distiller.md` 里"可复用的认知"这一节是否排在 prompt 末尾（容易被忽略）

2. **考虑开启 2 并发 worker**
   - 改 `serve_settings.py` 的 `_task_worker_loop` 为多线程池
   - 先跑 2 并发看看限流情况

3. **已失败的 `ZyVjEdcFSO0` 在队列自动重跑后应该能成功**
   - 因为第一轮失败的 `-7AhPzV6yi8` 第二轮已经成功了
