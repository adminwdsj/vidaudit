# 2026-06-27 服务器日志排查与稳定性修复

## 背景

排查服务器最近日志时发现两个当前问题：

1. 最新文本任务 `txt_625d5b97bd4f_165107` 已成功生成/读取 `zh.txt`，但卡在 `Step 00.05: 纯文本分镜标注`。
2. `com.vidaudit.backup` 每小时执行 `/Users/macminim4/srv/vidaudit/bin/backup-to-gdrive.sh`，但脚本不存在，导致日志持续刷 `No such file or directory`。

## 日志现象

最新任务请求记录显示：

- `stage`: `step_00_05_scene_tag`
- `model`: `gpt-5.4`
- `endpoint`: `mcfan`
- `base_url`: `https://api.mcfan.tv/v1`
- 请求体约 `43KB`
- 连续出现 `HTTP 524` 和 `Remote end closed connection without response`

服务输出中连续多轮重试：

```text
Step 00.05: 纯文本分镜标注...
非流式模式: gpt-5.4 | payload 43KB → https://api.mcfan.tv/v1/chat/completions
⚠ gpt-5.4@mcfan attempt 1/8: HTTP 524
...
⚠ gpt-5.4@mcfan attempt 8/8: HTTP 524
```

## 修复内容

### 1. Step 00.05 增加本地分镜兜底

修改 `pipeline.py`：

- 新增 `_local_scene_tag_text()`。
- 当模型网关在纯文本分镜阶段失败或返回空内容时，不再直接让任务失败。
- 当分镜请求过大（默认 `VIDAUDIT_LOCAL_SCENE_TAG_THRESHOLD=30000` 字符）时，直接走本地分镜，不再先撞模型网关，避免 43KB 级文本反复触发 `HTTP 524`。
- 本地按段落/句子切分并补 `[S01]`、`[S02]` 编号，生成 `.scene.txt`。
- 后续 `premise/story/data/cover/diagnosis/scoring/distill` 阶段继续执行。

这样可以避免“文本已经有内容，但因为第一步分镜模型网关超时导致整条任务卡死/失败”，也避免大文本在该预处理阶段白等多轮重试。

### 2. 补齐 backup launchd 依赖脚本

新增 `bin/backup-to-gdrive.sh`：

- 将 `data/cache`、`data/db`、`data/reports`、`data/logs` 打包到 `data/backups`。
- 排除大音频文件和切片目录，避免备份过大。
- 自动清理 7 天以前的备份。
- 即使暂未配置 Google Drive，也不会再每小时刷不存在脚本错误。

## 验证

- 本地 `pipeline.py` linter 无新增错误。
- 部署后需验证：
  - `python3 -m py_compile pipeline.py`
  - `bin/backup-to-gdrive.sh` 可执行并生成备份包。
  - 重启 `com.vidaudit.server` 后，新文本任务在 Step 00.05 模型失败时能进入本地兜底。

## 影响范围

- 只影响纯文本任务的分镜预处理阶段。
- 视频任务字幕、STT、翻译、报告读取逻辑不变。
- 模型正常时仍优先使用模型分镜；只有模型异常时才使用本地兜底。
