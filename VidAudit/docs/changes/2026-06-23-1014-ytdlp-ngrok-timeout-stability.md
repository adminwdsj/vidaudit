# ngrok 外网提交时 yt-dlp 超时稳定性修复

时间：2026-06-23 10:14

## 背景

用户反馈：别人通过 ngrok 外网地址提交任务时，经常出现 `yt-dlp` 超时。

当前公网入口：

```text
https://clapping-endearing-twine.ngrok-free.dev
```

## 排查

服务器状态：

```text
com.vidaudit.ngrok 运行中
com.vidaudit.server 运行中
```

服务日志中未直接记录完整 `yt-dlp` stderr，但系统日志显示外网提交时会在短时间内创建多个任务请求临时文件：

```text
/Users/macminim4/srv/vidaudit/data/cache/task_requests/tmp...
```

说明请求确实到达服务端。

代码排查发现 `ingest.py` 中 `yt-dlp` 调用原先较脆弱：

- 元数据抓取：单次 `timeout=90`；
- 字幕下载：单次 `timeout=120`；
- 音频下载：单次 `timeout=300`；
- 没有统一的 `yt-dlp` 网络重试参数；
- 没有强制 IPv4；
- 外层重试不足，某次 YouTube 网络慢就容易失败。

任务 worker 并发默认仍是 1，因此主要不是服务内并发过高，而是 YouTube/yt-dlp 网络波动、解析或下载链路偶发慢导致。

## 修复

文件：`ingest.py`

### 1. 新增统一 `yt-dlp` 网络稳定参数

新增 `_ytdlp_network_args()`，所有 `yt-dlp` 调用统一追加：

```text
--force-ipv4
--socket-timeout 20
--retries 5
--fragment-retries 5
--retry-sleep linear=2::8
--no-check-certificates
```

可通过环境变量调整：

```text
VIDAUDIT_YTDLP_SOCKET_TIMEOUT
VIDAUDIT_YTDLP_RETRIES
VIDAUDIT_YTDLP_FRAGMENT_RETRIES
VIDAUDIT_YTDLP_USER_AGENT
```

### 2. 新增外层重试封装

新增 `_run_ytdlp()`：

- 支持外层重试，默认 2~3 次；
- 单次失败会打印精简 stderr 到任务日志；
- 超时会明确打印第几次超时；
- 重试之间增加短退避；
- 可通过 `VIDAUDIT_YTDLP_OUTER_ATTEMPTS` 调整外层重试次数。

### 3. 应用到三条关键链路

- `fetch_meta()`：元数据抓取，超时从 90s 调整为 150s，外层 3 次；
- `download_subtitles()`：字幕下载，超时从 120s 调整为 180s，外层 2 次；
- `_download_audio()`：STT 音频下载，超时从 300s 调整为 420s，外层 3 次。

## 部署与验证

已部署到服务器并重启服务。

服务器验证：

```text
VERIFY_YTDLP_ARGS ['--force-ipv4', '--socket-timeout', '20', '--retries', '5', '--fragment-retries', '5', '--retry-sleep', 'linear=2::8', '--no-check-certificates']
VERIFY_FETCH_META_OK True 213
```

ngrok 外网验证：

```text
HTTP/2 200
```

本地代码确认：

```text
LOCAL_HAS_YTDLP_WRAPPER True
```

## 结果

外网用户通过 ngrok 提交任务时，`yt-dlp` 对 YouTube 的短时网络波动会更耐受：

- 单次连接慢不会立即失败；
- 元数据、字幕、音频下载都有重试；
- 强制 IPv4 避免 IPv6 路径不稳定；
- 任务日志会更清楚显示是哪一步失败或重试。

如果后续仍出现超时，应优先检查：

1. 是否某个具体 YouTube 视频不可用或被地区/年龄限制；
2. 当前服务器网络访问 YouTube 是否被限速；
3. 是否需要配置 `VIDAUDIT_YTDLP_USER_AGENT` 或 cookies；
4. 是否需要把 STT 音频下载改成更小格式或分段下载。
