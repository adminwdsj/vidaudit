# 修复 yt-dlp JavaScript runtime 导致 STT 兜底入库失败

## 背景

任务 `XB-OzNEGj10` 在 Step 00.01 确保中文字幕时触发 STT 兜底，重新入库阶段失败，日志显示：

```text
WARNING: [youtube] No supported JavaScript runtime could be found.
Only deno is enabled by default; to use another runtime add --js-runtimes RUNTIME[:PATH]
```

这说明 `yt-dlp` 已经被找到，但它在服务进程环境里找不到可用的 JavaScript runtime。`launchd` 启动的服务通常没有完整 shell PATH，即使机器安装了 `node` / `deno`，`yt-dlp` 也可能无法自动发现。

## 根因

`ingest.py` 之前只解析了：

- `yt-dlp`
- `ffmpeg`

但没有：

- 解析 `node` / `deno` 的真实路径；
- 给 `yt-dlp` 显式传入 `--js-runtimes`；
- 给 `subprocess.run()` 注入包含 Homebrew 和 runtime 目录的 `PATH`。

因此在 SSH 手动执行可能正常，但在后台服务里可能失败。

## 改动

文件：`VidAudit/ingest.py`

- 新增 `NODE_BIN = _resolve_tool("node")`。
- 新增 `DENO_BIN = _resolve_tool("deno")`。
- 新增 `_yt_dlp_js_runtime_args()`：
  - 如果存在 `deno`，传 `deno:/path/to/deno`；
  - 如果存在 `node`，传 `node:/path/to/node`；
  - 自动拼成 `--js-runtimes deno:...,node:...`。
- 新增 `_subprocess_env()`：
  - 为子进程 PATH 注入 `yt-dlp` / `ffmpeg` / `node` / `deno` 所在目录；
  - 同时兜底加入 `/opt/homebrew/bin` 和 `/usr/local/bin`。
- 所有 `yt-dlp` 调用改为显式带上 runtime 参数和环境变量：
  - `fetch_meta()` 元数据获取；
  - 字幕下载；
  - 音频下载。
- `ffmpeg` 音频压缩/切片也使用同一套 PATH 环境，避免后台服务找不到 `ffmpeg`。

## 验证

本地：

- `python3 -m py_compile ingest.py` 通过。
- `ReadLints` 检查 `ingest.py` 无新增报错。
- 输出确认：
  - `JS_ARGS ['--js-runtimes', 'deno:/opt/homebrew/bin/deno,node:/opt/homebrew/bin/node']`
  - `PATH_HAS_HOMEBREW True`

服务器 `macminim4`：

- 已同步 `ingest.py`。
- `python3 -m py_compile ingest.py` 通过。
- 已重启 `com.vidaudit.server`。
- 服务器输出确认：
  - `YT_DLP_BIN /opt/homebrew/bin/yt-dlp`
  - `NODE_BIN /opt/homebrew/bin/node`
  - `JS_ARGS ['--js-runtimes', 'node:/opt/homebrew/bin/node']`
- 用用户日志里的 `XB-OzNEGj10` 验证：runtime 错误已消失，返回的是 `Video unavailable`。
- 用相似且现有报告中存在的 `XB-OzNEG1j0` 验证：
  - `FETCH_META_OK XB-OzNEG1j0 ...`

## 结论

这次日志包含两个问题：

1. `yt-dlp` JavaScript runtime 环境确实不稳，已修复。
2. 用户日志里的 `XB-OzNEGj10` 本身不可用；正确可用 ID 很可能是 `XB-OzNEG1j0`，其中 `1` 是数字一，不是字母 `j`。

后续如果看到 `Video unavailable`，应优先检查链接/VID 是否输错、视频是否下架、地区/年龄/登录限制等；如果再次看到 `No supported JavaScript runtime`，则说明服务器 runtime 安装或路径又发生变化。
