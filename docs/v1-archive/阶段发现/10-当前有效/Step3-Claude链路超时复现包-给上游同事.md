# Step 3 Claude 链路超时复现包 - 给上游同事

> 给负责 CLIProxyAPI / cursor2api / 上游模型链路的同事
> 更新时间：2026-03-21
> 状态：待排查

---

## 一句话总结

当前 `Step 3` 主编顾问链路在生产配置下，`Claude-S46-F@mcfan` 会出现以下异常组合：

1. 首次返回空内容
2. 随后多次流式响应停滞超过 120 秒
3. 自动 fallback 到 `Claude-S45-F@mcfan` 后，仍然连续停滞
4. 说明问题更像是该来源链路的流式输出 / 会话切换 / 上游稳定性问题，而不是单一 prompt 本身格式错误

本仓库已准备好可直接运行的复现脚本，同事可在当前电脑直接进入项目目录执行。

---

## 典型异常日志

来自一次实际运行日志，现象如下：

```text
🔄 流式模式: Claude-S46-F | payload 40KB → https://api.mcfan.tv/v1/chat/completions
⚠ Claude-S46-F@mcfan attempt 1/3: 返回空内容，重试...
🔄 流式模式: Claude-S46-F | payload 40KB → https://api.mcfan.tv/v1/chat/completions
⚠ Claude-S46-F@mcfan attempt 2/3: 网络/超时 流式响应停滞超过 120s，视为挂起
退避 24s 后重试...
🔄 流式模式: Claude-S46-F | payload 40KB → https://api.mcfan.tv/v1/chat/completions
⚠ Claude-S46-F@mcfan attempt 3/3: 网络/超时 流式响应停滞超过 120s，视为挂起
当前候选已耗尽，准备切换下一个兜底...
⚠ 切换兜底候选：Claude-S45-F@mcfan
🔄 流式模式: Claude-S45-F | payload 40KB → https://api.mcfan.tv/v1/chat/completions
⚠ Claude-S45-F@mcfan attempt 1/3: 网络/超时 流式响应停滞超过 120s，视为挂起
...
```

---

## 推荐复现方式

### 方案 A：最小复现脚本

直接运行仓内脚本：

```bash
cd /Users/mac/Code/001-Web/ai剧本审计
python3 scripts/repro_step3_claude_chain.py
```

只打印复现输入，不实际调用模型：

```bash
python3 scripts/repro_step3_claude_chain.py --print-inputs
```

换样本：

```bash
python3 scripts/repro_step3_claude_chain.py --vid 2C6omXxIcyE
```

保存完整输出：

```bash
python3 scripts/repro_step3_claude_chain.py --dump-output docs/.tmp/step3_repro_output.md
```

### 方案 B：主流程复现

如果希望复现完整生产路径，可直接跑：

```bash
cd /Users/mac/Code/001-Web/ai剧本审计
python3 pipeline.py -7AhPzV6yi8 -j 1
```

如果想看 3 样本串行主流程：

```bash
python3 pipeline.py -7AhPzV6yi8 2C6omXxIcyE 7ahP8Mt8sFA -j 1
```

---

## 已准备好的复现脚本

| 文件 | 作用 |
|---|---|
| `scripts/repro_step3_claude_chain.py` | 最小复现 `Step3` 主编顾问的 Claude 候选链问题 |
| `pipeline.py` | 生产主流程；`step3_distill()` 是主调用入口 |
| `lib/llm_client.py` | 实际 LLM 调用封装、流式收集、重试与 fallback |
| `audit-web/model-settings.json` | 当前生产模型配置，包含 `step3` 候选链 |
| `prompts/step3/distiller.md` | `Step3` 主编顾问提示词 |

---

## 当前 Step3 生产候选链

来自 `audit-web/model-settings.json`：

```json
{
  "step3": {
    "model": "Claude-S46-F",
    "endpoint": "mcfan",
    "fallbacks": [
      {"model": "Claude-S45-F", "endpoint": "mcfan"},
      {"model": "Gemini-3-Flash-F", "endpoint": "mcfan"},
      {"model": "Gemini-CS-46", "endpoint": "mcfan"}
    ]
  }
}
```

最小复现脚本会直接打印运行时解析出的候选链，避免配置理解偏差。

---

## 建议使用的默认样本

默认样本：`-7AhPzV6yi8`

原因：

1. 当前仓内缓存完整
2. 已确认生产摘要中 `step3` 实际使用的是 `Claude-S46-F@mcfan`
3. 可直接复用本地缓存文件，不必重新构造输入

相关证明文件：

- `audit-web/reports/-7AhPzV6yi8.report_summary.json`
- `audit-web/reports/-7AhPzV6yi8.pipeline_metrics.json`

其中 `pipeline_metrics.json` 里记录了：

- `used_model = Claude-S46-F`
- `used_endpoint = mcfan`
- `used_base_url = https://api.mcfan.tv/v1`

---

## 复现所需输入文件

最小复现脚本默认读取以下本地文件：

- `docs/.sub_cache/-7AhPzV6yi8.meta.json`
- `docs/.sub_cache/-7AhPzV6yi8.title`
- `docs/.sub_cache/-7AhPzV6yi8.zh.txt`
- `docs/.sub_cache/-7AhPzV6yi8.step1_story.md`
- `docs/.sub_cache/-7AhPzV6yi8.step1_data.md`
- `docs/.sub_cache/-7AhPzV6yi8.step1_ops.md`
- `docs/.sub_cache/-7AhPzV6yi8.step1_ops_pre.md`
- `docs/.sub_cache/-7AhPzV6yi8.step1_cover.md`

这些文件都已经在当前电脑项目目录内存在，脚本会自动校验缺失情况。

---

## 代码入口说明

### 1. 主调用入口

`pipeline.py -> step3_distill()`

作用：

- 汇总 `story/data/ops/cover/anchors`
- 组装 `Step3` user message
- 调用 `llm_chat(..., candidates=s3_candidates)`

### 2. 模型调用封装

`lib/llm_client.py -> llm_chat()`

作用：

- 注入流式请求
- 执行候选链 fallback
- 执行响应长度校验与结果校验

### 3. 重试与候选切换

`lib/llm_client.py -> _retry_loop_candidates()`

作用：

- 每个 candidate 最多重试 `retries` 次
- 空返回 / 网络错误 / 停滞超时都可触发重试
- 当前 candidate 耗尽后切换到下一个 fallback

### 4. 流式停滞判定

`lib/llm_client.py -> _stream_collect()`

当前逻辑：

- 如果连续超过 `120s` 没收到有效 chunk
- 视为挂起
- 抛出 `TimeoutError`
- 上层再进入退避与重试

---

## 本地观察到的问题特征

当前不是单点故障，而是下面几类现象混合出现：

1. **返回空内容**
   - HTTP 未必报错
   - 但正文为空，触发内容级重试

2. **流式长时间无 chunk**
   - 连接建立了
   - 但长时间没有有效 `data:` 行
   - 被本地 `_stream_collect()` 认定为停滞挂起

3. **fallback 后仍然同类问题**
   - 从 `Claude-S46-F` 切到 `Claude-S45-F`
   - 同样出现停滞
   - 说明更像是该来源链路共性问题，而非单模型专属问题

4. **同批次其他模型可能正常**
   - 在同一条业务链路里，非 Claude 候选有时可成功
   - 进一步指向上游 Claude 这组来源链路的稳定性

---

## 建议上游重点排查

建议按下面顺序排查：

1. `Claude-S46-F` 与 `Claude-S45-F` 在当前上游链路是否共享同一类 session / route / worker
2. 流式模式下是否存在“连接建立成功但长时间不吐 chunk”的已知问题
3. 空返回时上游网关是否实际收到了完整 completion，但被过滤/截断/吞掉
4. 候选切换后是否仍打到同一路由池，导致 fallback 实际没有绕开故障点
5. 是否与 payload 体积相关，当前现场日志里 payload 约 `40KB`
6. 是否与高并发无关，因为主流程已按 `-j 1` 串行复现过

---

## 我方当前保护措施

当前本地代码已经做了这些保护：

- 流式模式调用
- `timeout >= 300`
- chunk 停滞超时检测（120s）
- 失败后指数退避
- 候选链 fallback
- 串行保护和冷却策略

也就是说，这次问题不是“完全没有保护导致一打就挂”，而是在有保护的情况下，Claude 这条候选链仍会出现持续不稳定。

---

## 建议同事操作顺序

建议上游同事直接按这个顺序操作：

1. 进入项目目录
2. 先跑 `python3 scripts/repro_step3_claude_chain.py --print-inputs`
3. 确认候选链和输入文件无误
4. 再跑 `python3 scripts/repro_step3_claude_chain.py`
5. 如需更多上下文，再跑 `python3 pipeline.py -7AhPzV6yi8 -j 1`
6. 对照 `lib/llm_client.py` 的 `_stream_collect()` / `_retry_loop_candidates()` 看失败类型

---

## 相关文件总表

| 文件 | 用途 |
|---|---|
| `scripts/repro_step3_claude_chain.py` | 最小复现脚本 |
| `pipeline.py` | 主流程与 `step3_distill()` 入口 |
| `lib/llm_client.py` | 流式调用、重试、fallback、停滞判定 |
| `audit-web/model-settings.json` | 生产模型配置 |
| `prompts/step3/distiller.md` | `Step3` 提示词 |
| `docs/.sub_cache/-7AhPzV6yi8.meta.json` | 样本 meta |
| `docs/.sub_cache/-7AhPzV6yi8.title` | 样本标题 |
| `docs/.sub_cache/-7AhPzV6yi8.zh.txt` | 中文字幕 |
| `docs/.sub_cache/-7AhPzV6yi8.step1_story.md` | 编剧材料 |
| `docs/.sub_cache/-7AhPzV6yi8.step1_data.md` | 数据材料 |
| `docs/.sub_cache/-7AhPzV6yi8.step1_ops.md` | 运营材料 |
| `docs/.sub_cache/-7AhPzV6yi8.step1_ops_pre.md` | 画面预评估材料 |
| `docs/.sub_cache/-7AhPzV6yi8.step1_cover.md` | 封面材料 |
| `audit-web/reports/-7AhPzV6yi8.report_summary.json` | 生产摘要证明文件 |
| `audit-web/reports/-7AhPzV6yi8.pipeline_metrics.json` | 生产实际使用模型证明文件 |

---

## 备注

如果上游同事希望把复现再缩小一层，可以在 `scripts/repro_step3_claude_chain.py` 的基础上继续拆成“只调用 `llm_chat()`、不走 `step3_distill()`”的版本；当前版本优先保证“最接近生产真实输入”。
