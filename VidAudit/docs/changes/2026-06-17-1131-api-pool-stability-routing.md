# API 地址池稳定性测试与模型重新分配

## 背景

用户反馈分析仍出现：

```text
<urlopen error [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1081)>
```

本次按要求先在服务器上实际测试 API 地址池，再根据稳定性重新分配模型链路。

## 测试环境

测试位置：Mac 服务器 `macminim4`，即 VidAudit 实际运行环境。  
测试方式：OpenAI-compatible `/chat/completions`，`stream=false`，小 prompt 连续测试。

参与 endpoint：

- `mcfan`: `https://api.mcfan.tv/v1`
- `cursor2api`: `http://mcfan.tv:8322/v1`
- `czyd`: `http://czyd.mcfun.tv:25301/v1`

## 地址池连通性

宽测阶段发现：

- `mcfan /models`：SSL EOF，说明 `/models` 本身不稳定，但 chat 仍可用。
- `cursor2api /models`：Remote closed。
- `czyd /models`：No route to host。

因此继续用 chat 小请求进行稳定性测试。

## 精简稳定性测试结果

| Endpoint | Model | 成功 | 总数 | 成功率 | p50 | 结论 |
|---|---:|---:|---:|---:|---:|---|
| `mcfan` | `gpt-5.5` | 6 | 6 | 100% | 4.377s | 当前最稳定 |
| `mcfan` | `gpt-5.4` | 3 | 6 | 50% | 3.702s | 可做兜底，不适合主链 |
| `cursor2api` | `gpt-5.4` | 0 | 2 | 0% | - | 不可用，Remote closed |
| `cursor2api` | `gpt-5.5` | 0 | 2 | 0% | - | 不可用，Remote closed |
| `czyd` | `gpt-5.4` | 0 | 1 | 0% | - | 不可达，No route to host |

宽测还发现：

- `qwen3.6-plus@mcfan`：连续 502。
- `MiMo-V2-Omni@mcfan`：连续 502。
- `kimi-k2.5-turbo@mcfan`：连续 502。
- `Gemini-31-Pro@mcfan`：连续 502。

## 分配策略

根据测试结果，将正式链路改为：

- 所有阶段主模型：`gpt-5.5@mcfan`
- 所有阶段 fallback：`gpt-5.4@mcfan`
- 继续禁用：
  - `cursor2api`
  - `czyd`
  - `gpt-5.2`
  - 当前连续 502 的非 GPT 旧模型

## 修改文件

- `model-settings.json`
  - 所有 `current` 阶段改为 `gpt-5.5@mcfan` 主、`gpt-5.4@mcfan` 兜底。
  - preset A 同步改为 `GPT 5.5 / 5.4 稳定主链`。
- `lib/llm_client.py`
  - 默认模型顺序改为 `gpt-5.5,gpt-5.4`。
  - 自动 fallback 默认偏好顺序改为 `gpt-5.5` → `gpt-5.4`。
- `lib/translate_subtitles.py`
  - 字幕翻译函数和命令行默认模型从 `gpt-5.4` 改为 `gpt-5.5`。
- `lib/pipeline_guard.py`
  - 字幕守护逻辑默认模型从旧 `gpt-5.2` 改为 `gpt-5.5`，避免未显式传参时回退到旧模型。

## 本地验证

执行候选链检查：

```text
translate ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
scene_tag ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
premise ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
story ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
data ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
cover ['gpt-5.5@mcfan', 'gpt-5.4@mcfan', 'Gemini-3-Flash@mcfan']
visual_pre ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
diagnosis ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
scoring ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
distill ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
audit ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
highlight_cal ['gpt-5.5@mcfan', 'gpt-5.4@mcfan']
OK 5.5 first
```

同时确认无 `gpt-5.2`、`czyd`、`cursor2api` 活跃候选。

## 影响

- 新任务优先走实测最稳定的 `gpt-5.5@mcfan`。
- `gpt-5.4@mcfan` 从主链降为兜底，避免 50% 成功率的模型承担主流程。
- 不再把不可用地址池放入自动路由，避免反复撞 `Remote closed` 和 `No route to host`。
