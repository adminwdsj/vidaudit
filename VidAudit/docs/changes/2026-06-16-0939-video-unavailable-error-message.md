# 优化视频不可用错误提示，避免误判为 STT 兜底失败

## 背景

用户看到任务失败日志：

```text
缺少字幕且 STT 兜底入库失败: yt-dlp 失败: ERROR: [youtube] XB-OzNEGj10: Video unavailable
```

由于错误前缀包含“缺少字幕且 STT 兜底入库失败”，容易误判为字幕或 STT 兜底系统仍然有问题。实际底层错误是 YouTube 返回 `Video unavailable`，表示视频 ID/链接本身不可用、输错、下架、私有、地区/年龄限制等。

## 改动

文件：`VidAudit/pipeline.py`

- 新增 `_looks_like_video_unavailable_error()`：识别以下视频不可用类错误：
  - `Video unavailable`
  - private video
  - removed/deleted
  - copyright claim
  - country unavailable
  - age confirmation
  - members-only content
- 新增 `_video_unavailable_message()`：给出更准确的中文提示。
- `_ensure_source_subtitle_with_stt_fallback()` 捕获入库异常时：
  - 如果是视频不可用类错误，直接抛出“视频不可用，无法入库分析”；
  - 并提示检查数字 `1` 与字母 `l/j`、数字 `0` 与字母 `O` 是否混淆；
  - 其他入库异常仍保留“STT 兜底入库失败”的提示。

## 验证

本地：

- `python3 -m py_compile pipeline.py` 通过。
- `ReadLints` 检查 `pipeline.py` 无新增报错。

服务器 `macminim4`：

- 已同步 `pipeline.py`。
- `python3 -m py_compile pipeline.py` 通过。
- 已重启 `com.vidaudit.server`。
- 验证输出：

```text
CLASSIFY_UNAVAILABLE True
MESSAGE 视频不可用，无法入库分析：XB-OzNEGj10。请检查 YouTube 链接/VID 是否输错，尤其注意数字 1 与字母 l/j、数字 0 与字母 O 是否混淆；原始错误：yt-dlp 失败: ERROR: [youtube] XB-OzNEGj10: Video unavailable
```

## 结论

后续遇到 `Video unavailable` 时，任务错误会更准确地指向“视频不可用/VID 可能输错”，不再误导为 STT 兜底失败。
