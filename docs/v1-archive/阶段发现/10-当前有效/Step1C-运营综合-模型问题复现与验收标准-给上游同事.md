# Step 1C 运营综合环节 — 上游模型问题复盘与最小复现说明

> 给负责模型调试 / 调用链路的同事
> 更新时间：2026-03-20
> 状态：**本地问题已修；仍有历史真截断样本与明显时延抖动，需上游继续排查**

---

## 一句话总结

这次 `step1_ops` 的故障，已经确认**不是纯模型问题**。

已经查清楚的情况是：

1. **有 3 个本地问题**，之前会把正常输出误判成失败，或者把无效结果误当成功；这 3 个问题都已经修掉。
2. **但也确实存在至少 1 份历史真截断样本**：输出只到第 3 部分，后面的第 4/5 部分和 `总编交接卡` 都没了，这个不能用“本地校验器误伤”解释掉。
3. **修完本地问题后重新做小批量验证**，4 次有效调用全部通过，没有再复现结构缺失；但同一模型、同类长 payload 的**耗时波动很大**，从 `52s` 到 `241.7s` 都出现过。

因此这份报告给上游的重点不是“目前稳定必现的硬故障”，而是：

- 历史上确实出现过一次**真实不完整输出**
- 当前还有明显的**响应时延抖动**
- 请上游结合请求日志继续查 `Gemini-3-Flash-F` 在长文本中文 markdown 输出场景下，是否存在偶发截断 / 流式提前结束 / 服务端 finish_reason 异常

---

## 问题分层结论

| # | 现象 | 根因判断 | 归属 | 状态 |
|---|---|---|---|---|
| 1 | `运营结果缺少可复用认知` | 校验器仍在认旧格式 `### 📌`，与现行 `common_v3.md` 脱节 | 本地 | **已修复** |
| 2 | `最终分直通失败` | 解析器正则过窄，不认 `最终分 = 公式 = 数字` 这种现行写法 | 本地 | **已修复** |
| 3 | 最后一个候选模型返回无效内容仍被当成功 | 候选链尾部逻辑有 bug，最后一个候选无效时没有抛错 | 本地 | **已修复** |
| 4 | 历史缓存里出现真正缺后半段的 `step1_ops` 输出 | 旧缓存样本只到第 3 部分，后面 4/5/交接卡全部消失，无法用“误判”解释 | **需上游排查** | **待查** |
| 5 | 同类请求耗时波动极大（52s ~ 241.7s） | 当前看更像调用链路 / 服务端响应波动，不像下游解析问题 | **需上游排查** | **待查** |

---

## 已确认关闭的本地问题

### 1）校验器与 prompt 脱节

现行 prompt：`prompts/step1_ops/common_v3.md`

它要求第 4 部分标题是：
- `4）可复用的认知提炼`
- 小节是普通 `### 原则名`

但旧校验器只认：
- `### 📌`
- `### 📌 原则`

结果就是：
- 模型明明把第 4/5/6 部分都写全了
- 仍然会被本地错误判成 `运营结果缺少可复用认知`

这个问题已经修掉，现在线上校验逻辑已与 `common_v3.md` 对齐。

### 2）`final_score` 解析过窄

旧解析器只认：
- `最终分：6.38`
- `= 最终分：6.38`

但现行输出经常是：
- `最终分 = 6.00 × 0.945 × 1.125 = 6.38 → 评级：A`

所以之前的 `最终分直通失败`，很大一部分并不是模型没写，而是本地 regex 没认出来。

这个问题已经修掉，现已兼容公式写法。

### 3）候选链尾部“带病放行”

旧逻辑里，如果最后一个候选模型输出仍然不合格，有机会被直接当成功返回。

这会把“真实失败”伪装成“调用成功但内容怪”。

这个问题也已经修掉。现在最后一个候选如果仍不符合校验，会明确抛错，不再静默放行。

---

## 需要上游继续看的问题

### 问题 A：历史上确实出现过一次真截断样本

历史缓存文件：
- `docs/.sub_cache/eqZ_E9nKdoM.step1_ops.md`

这份缓存不是“标题写法不同”，而是**真的提前结束了**：

- 有评分表
- 有第 2 部分亮点
- 有第 3 部分问题归因开头
- **但第 4 部分 `可复用的认知提炼` 没有**
- **第 5 部分 `标题优化 + 选题标签 + 好桥段` 没有**
- **`## 总编交接卡` 没有**

也就是说，这份输出在结构上就是不完整的。

这类现象无法用“校验器误伤”解释掉，说明历史上确实发生过一次**真实输出被截断或提前结束**。

### 问题 B：修完本地问题后，结构恢复正常，但耗时波动仍大

2026-03-20 晚上做了一轮生产口径的小批量验证：

- 主模型：`Gemini-3-Flash-F`
- fallback：`nv-kimi-k2-instruct`
- prompt：`prompts/step1_ops/common_v3.md`
- 结果：4 次有效调用全部 PASS，0 次 fallback

但耗时分别是：

- `52.0s`
- `241.7s`
- `117.2s`
- `71.2s`

这说明：

- 当前**质量面**看起来已经稳定
- 但**时延面**波动仍然很大

如果上游日志里能看到：
- `finish_reason`
- 流式结束原因
- 是否发生服务端续写/重试
- 是否命中过滤 / 降级 / provider fallback

建议重点查看这些字段。

---

## 最小复现（给上游直接跑）

### 复现目标

复现 `step1_ops` 在长 payload 中文 markdown 输出场景下，是否会出现：

1. 空内容
2. 只输出到第 3 部分就结束
3. `## 总编交接卡` 缺失
4. 同类请求耗时异常抖动

### 复现样本

优先使用：
- `eqZ_E9nKdoM`

原因：
- 历史上这个样本出现过真截断缓存
- 当前 repo 中它的 `story/data/cover/visual_pre` 材料齐全
- 便于复用同一输入做多次对照

### 复现代码（最小口径）

```python
from pathlib import Path
from pipeline import _build_ops_user_msg, _validate_ops_output
from lib.llm_client import load_metadata, llm_chat
from lib.anchor_scores import compute_anchor_scores

vid = 'eqZ_E9nKdoM'
meta = load_metadata(vid)
story_out = Path(f'docs/.sub_cache/{vid}.step1_story.md').read_text('utf-8')
data_out = Path(f'docs/.sub_cache/{vid}.step1_data.md').read_text('utf-8')
cover_out = Path(f'docs/.sub_cache/{vid}.step1_cover.md').read_text('utf-8')
visual_pre = Path(f'docs/.sub_cache/{vid}.step1_ops_pre.md').read_text('utf-8')
anchors = compute_anchor_scores(vid, meta)
user = _build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors, visual_pre=visual_pre)
prompt = Path('prompts/step1_ops/common_v3.md').read_text('utf-8')

out, elapsed, usage = llm_chat(
    'Gemini-3-Flash-F',
    prompt,
    user,
    max_tokens=6500,
    temperature=0.4,
    timeout=180,
    base_url='https://api.mcfan.tv/v1',
    api_key='sk-cursor',
    allow_model_fallback=False,
)

print('elapsed=', round(elapsed, 1))
print('tokens=', usage.get('total_tokens'))
print('chars=', len(out or ''))
print('validator=', _validate_ops_output(out) or 'PASS')
print('has_sec4=', '4）可复用的认知提炼' in out)
print('has_sec5=', '5）标题优化 + 选题标签 + 好桥段' in out)
print('has_handoff=', '## 总编交接卡' in out)
print('tail=')
print('\n'.join((out or '').splitlines()[-12:]))
```

### 建议复现方式

请对**同一输入**至少跑 10 次，记录：

- `chars`
- `elapsed`
- `tokens`
- `finish_reason`（如果日志里有）
- 是否出现第 4/5 部分缺失
- 是否出现 `总编交接卡` 缺失
- 是否出现明显短输出

---

## 2026-03-20 当晚 fresh rerun 结果

### 一组“历史误判”证据

同一输入、同一模型、连续 3 次 fresh rerun（不走 fallback）：

| run | chars | elapsed | 现象 |
|---|---:|---:|---|
| 1 | 3218 | 63.3s | 第 4/5/交接卡全有，但旧 validator 误判失败 |
| 2 | 2755 | 89.4s | 第 4/5/交接卡全有，但旧 validator 误判失败 |
| 3 | 4157 | 152.0s | 第 4/5/交接卡全有，但旧 validator 误判失败 |

这 3 次都说明：
- 当时大量重试的一个重要来源，其实是**本地 validator 过时**
- 不是模型真的没写第 4 部分

### 一组“修完本地问题后的基线”证据

生产口径小批量验证结果文件：
- `docs/.replay_training/ops_stability_runs/20260320_224523/summary.json`

有效样本结果：

| vid | round | status | elapsed | chars | actual_model | final_score | grade |
|---|---:|---|---:|---:|---|---:|---|
| `eqZ_E9nKdoM` | 1 | PASS | 52.0s | 2979 | `Gemini-3-Flash-F` | 6.38 | A |
| `eqZ_E9nKdoM` | 2 | PASS | 241.7s | 5490 | `Gemini-3-Flash-F` | 6.88 | A |
| `7ahP8Mt8sFA` | 1 | PASS | 117.2s | 4088 | `Gemini-3-Flash-F` | 6.00 | A |
| `7ahP8Mt8sFA` | 2 | PASS | 71.2s | 3160 | `Gemini-3-Flash-F` | 6.17 | A |

说明：
- 修完本地问题后，当前 fresh runs 没再出现结构缺失
- 但时延抖动仍明显
- 当前没有新的 stable repro 可以证明“现在仍稳定截断”
- 所以上游更适合按“历史偶发不完整输出 + 当前时延抖动”这两个方向排查

---

## 上游建议重点排查项

建议上游同事重点查以下几类日志或指标：

1. **服务端 finish_reason / stop_reason**
   - 历史真截断样本是否是正常 stop
   - 还是流式提前结束 / provider 侧中断

2. **流式输出完整性**
   - 是否出现 server 端已经结束，但客户端只收到前半截内容
   - 是否有 chunk 丢失、stream close 提前、续写未接上

3. **长 payload 中文 markdown 场景**
   - `step1_ops` 输入体量通常在 25KB~35KB 左右
   - 输出是长 markdown + 表格 +多级标题
   - 这类场景是否更容易出现截断或超时

4. **耗时抖动来源**
   - 为什么同样级别的请求会从 52 秒抖到 241.7 秒
   - 是否存在队列拥塞、provider 重试、隐式续写或限流等待

5. **历史请求日志回溯**
   - 如果能按时间查 2026-03-20 白天 `eqZ_E9nKdoM` 的历史请求
   - 优先看那次产出 `docs/.sub_cache/eqZ_E9nKdoM.step1_ops.md` 的调用记录

---

## 验收标准（给上游）

建议把 Step 1C 这类长输出场景的验收标准定成：

### 结构验收

同一输入连续跑 10 次：

- `| 维度 |` 评分表：10/10 都有
- `3）问题认知归因`：10/10 都有
- `4）可复用的认知提炼`：10/10 都有
- `5）标题优化 + 选题标签 + 好桥段`：10/10 都有
- `## 总编交接卡`：10/10 都有

### 完整性验收

- 不允许出现“只到第 3 部分就结束”的情况
- 不允许出现空内容
- 不允许出现明显短壳输出

### 时延验收

这个环节不是追求极限低延迟，但至少应避免明显异常抖动。

建议底线：
- 同一输入 10 次的 `p95` 明显低于当前观察到的 `241.7s`
- 不应频繁出现同类请求耗时相差 4-5 倍的情况

---

## 最终判断

现在可以明确说：

- **之前的大头故障不是纯上游模型问题**，而是本地 validator / parser / candidate-loop 三处 bug 叠加
- **但上游也不是完全没事**：历史上确实留下一份真截断样本，而且当前还有明显的时延波动
- 所以这份报告不是“甩锅上游”，而是给上游一个更干净的排查入口：
  - 本地脏变量已经清掉了
  - 剩下请重点查“历史偶发不完整输出”和“长 payload 时延抖动”

---

## 相关文件

| 文件 | 说明 |
|---|---|
| `prompts/step1_ops/common_v3.md` | 当前 `step1_ops` prompt |
| `pipeline.py` | `_build_ops_user_msg`、`_validate_ops_output`、`_extract_ops_v7_context` |
| `lib/llm_client.py` | LLM 调用封装与候选链重试逻辑 |
| `docs/.sub_cache/eqZ_E9nKdoM.step1_ops.md` | 历史真截断样本 |
| `docs/.replay_training/ops_stability_runs/20260320_224523/summary.json` | 修复本地问题后的新基线验证结果 |
