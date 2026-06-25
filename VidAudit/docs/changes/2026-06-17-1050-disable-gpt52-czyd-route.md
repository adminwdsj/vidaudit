# 禁用 gpt-5.2 与不可达 czyd 路由

## 背景

服务器最近分析日志反复出现如下错误：

```text
⚠ gpt-5.2@czyd attempt 1/1: 网络/超时 <urlopen error [Errno 65] No route to host>
```

排查服务器后确认：

- 服务器上的 `model-settings.json` 与本地版本不一致，`current` 阶段仍包含大量 `gpt-5.2` fallback。
- 自动模型路由会跨 endpoint 继续尝试 `czyd`、`cursor2api` 等网关。
- `czyd` 网关在服务器网络环境中不可达，错误为 `No route to host`。
- 因自动路由和冷却重试机制叠加，任务会在不可达候选上反复等待和失败，导致分析变慢、降级或 502/超时体验。

## 修改内容

### 1. 收敛当前模型配置

修改 `model-settings.json`：

- `endpoints` 仅保留 `mcfan`。
- 所有阶段主模型统一为 `gpt-5.4@mcfan`。
- 所有阶段 fallback 统一为 `gpt-5.5@mcfan`。
- 移除当前链路中的旧 `gpt-5.2`、`czyd`、`cursor2api`。

### 2. 加固自动模型路由默认链

修改 `lib/llm_client.py`：

- 默认环境模型从 `coder-model,gpt-5.2` 改为 `gpt-5.4,gpt-5.5`。
- 自动 fallback 默认链只保留 `gpt-5.4` / `gpt-5.5`；封面阶段若主模型不是 GPT，也只允许回到这两个模型。
- 默认关闭跨 endpoint 自动路由：`VIDAUDIT_AUTO_MODEL_CROSS_ENDPOINT` 默认从 `1` 改为 `0`。
- 即使显式打开跨 endpoint，也默认禁用 `czyd,cursor2api`：`VIDAUDIT_DISABLED_MODEL_ENDPOINTS=czyd,cursor2api`。
- 旧单模型 fallback 不再回落到旧 5.2，而改为 5.5/5.4 互相兜底。

### 3. 翻译模块默认模型更新

修改 `lib/translate_subtitles.py`：

- 默认翻译模型从旧 5.2 改为 `gpt-5.4`。
- `gpt-5.4` / `gpt-5.5` 复用已有 GPT 翻译 prompt 模板，避免缺少同名 prompt 目录时回退异常。

## 验证

本地执行：

```bash
python3 -m py_compile lib/llm_client.py lib/translate_subtitles.py
python3 -m json.tool model-settings.json >/tmp/vidaudit-model-settings-validated.json
python3 - <<'PY'
from lib.llm_client import load_model_settings, get_stage_candidates
load_model_settings(force=True)
stages=['translate','scene_tag','premise','story','data','cover','visual_pre','diagnosis','scoring','distill','audit','highlight_cal']
for s in stages:
    chain=[f"{c['model']}@{c['endpoint']}" for c in get_stage_candidates(s)]
    print(s, '=>', chain[:8])
    bad=[x for x in chain if 'gpt-5.2' in x or '@czyd' in x or '@cursor2api' in x]
    if bad:
        raise SystemExit(f'bad candidates for {s}: {bad}')
print('OK no gpt-5.2/czyd/cursor2api in active candidates')
PY
```

结果：

- 所有阶段候选链只包含 `gpt-5.4@mcfan` / `gpt-5.5@mcfan`。
- `cover` 因自动链保留封面模型兼容逻辑，候选中可能出现 `Gemini-3-Flash@mcfan`，但不会出现旧 5.2 或不可达 endpoint。
- `ReadLints` 检查 `lib/llm_client.py`、`lib/translate_subtitles.py` 无错误。

## 影响

- 新分析任务不会再主动调用旧 5.2。
- 新分析任务不会再自动撞 `czyd`，从而避免 `No route to host` 重试循环。
- 若 `gpt-5.4@mcfan` 临时失败，会尝试 `gpt-5.5@mcfan`，符合“别用 5.2，用 5.4 和 5.5”的要求。

## 注意

已有任务日志和历史任务 JSON 中仍可能保留旧错误文本，这是历史记录，不代表新任务仍会调用旧链路。部署后应以 `/api/model-health` 或新任务日志中的候选链为准。
