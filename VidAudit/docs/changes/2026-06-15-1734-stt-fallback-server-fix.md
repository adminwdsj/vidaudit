# STT 兜底服务器检查与修复

## 改动时间

2026-06-15 17:34（UTC+8）

## 改动目的 / 背景

用户反馈需要检查服务器上的 STT 兜底是否仍有问题。检查发现服务器 STT 兜底确实存在不稳定点：服务器代码版本落后、媒体工具路径依赖 `PATH`、以及最近任务中出现过 `transcript_unavailable_degraded`。

## 问题定位

- 服务器上的 `lib/whisper_stt.py` 版本落后，导入 `_get_fallback_config` 失败，说明 Mimo ASR → Whisper 兼容 STT 的二级兜底逻辑没有同步到服务器。
- 服务器运行环境 `PATH` 不包含 `/opt/homebrew/bin`。
- `ffmpeg`、`ffprobe`、`yt-dlp` 实际安装在 `/opt/homebrew/bin`，但旧代码直接调用命令名，容易在 launchd / SSH 环境中找不到。
- 最近任务中存在 `transcript_unavailable_degraded`，例如 `末影龙蛋测试11`，说明缺字幕时 STT 兜底曾经没有生成可用中文稿。

## 修改文件

- `ingest.py`
- `serve_settings.py`
- `lib/whisper_stt.py`
- `docs/changes/2026-06-15-1734-stt-fallback-server-fix.md`
- `docs/AGENT_CHANGELOG.md`

## 具体改动

- 在 `ingest.py` 中新增媒体工具路径解析逻辑：
  - 优先读取 `VIDAUDIT_YT_DLP_BIN` / `VIDAUDIT_FFMPEG_BIN`。
  - 其次自动尝试 `/opt/homebrew/bin/yt-dlp`、`/opt/homebrew/bin/ffmpeg`。
  - 再回退到 `/usr/local/bin` 和命令名。
- 将 `ingest.py` 中的 `yt-dlp` / `ffmpeg` 调用切换为解析后的绝对路径。
- 在 `serve_settings.py` 中新增 `ffmpeg` / `ffprobe` / `yt-dlp` 路径解析逻辑。
- 将本地最新 `lib/whisper_stt.py` 同步到服务器，恢复：
  - Mimo ASR 主链：`mimo-v2.5-asr`
  - Whisper 兼容接口二级兜底：`whisper-large-v3-turbo`
- 重启服务器上的 `VidAudit` 服务。

## 验证方式与结果

- 本地语法检查通过：
  - `python3 -m py_compile ingest.py serve_settings.py lib/whisper_stt.py`
- 服务器语法检查通过：
  - `/opt/homebrew/bin/python3 -m py_compile ingest.py serve_settings.py lib/whisper_stt.py`
- 服务器工具解析结果正确：
  - `yt-dlp` → `/opt/homebrew/bin/yt-dlp`
  - `ffmpeg` → `/opt/homebrew/bin/ffmpeg`
  - `ffprobe` → `/opt/homebrew/bin/ffprobe`
- 服务器 STT 运行时配置确认：
  - 主链：`https://token-plan-sgp.xiaomimimo.com/v1` + `mimo-v2.5-asr`
  - 二级兜底：`http://111.22.105.10:25281/v1` + `whisper-large-v3-turbo`
- 最小音频实测通过：
  - 输入音频：系统语音生成“你好，这是语音识别测试”
  - STT 输出：`[00:00] 你好，这是语音识别测试。`
- 服务健康检查通过：
  - `GET http://127.0.0.1:4100/api/session/me` 返回 `HTTP 200`

## 部署情况

已同步并部署到服务器：

- `/Users/macminim4/srv/vidaudit/code/VidAudit/ingest.py`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/serve_settings.py`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/lib/whisper_stt.py`

已重启 `com.vidaudit.server` 服务。

## 后续注意事项

- 这次修复解决的是 STT 兜底链路中的“工具路径”和“服务器代码版本不同步”问题。
- 如果某个 YouTube 视频音频下载本身失败、视频无可下载音轨、或上游 ASR 服务短时波动，仍可能进入降级报告，但现在会比之前更稳定。
- 后续如再出现 `transcript_unavailable_degraded`，应优先检查对应视频的音频下载日志和 ASR 请求返回内容。
