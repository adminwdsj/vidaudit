# 修复文本任务被误判缺少默认语言字幕

时间：2026-06-23 10:56

## 背景

用户反馈任务失败：

```text
缺少默认语言字幕：txt_5656ff7a2664_094346.en.txt / txt_5656ff7a2664_094346.default-only.txt 均不存在
```

该任务 ID 以 `txt_` 开头，属于文本/文档类任务，不是 YouTube 视频字幕任务。

## 排查

服务器检查发现文件实际存在：

```text
txt_5656ff7a2664_094346.default-only.txt
txt_5656ff7a2664_094346.zh.txt
txt_5656ff7a2664_094346.meta.json
```

因此报错并不是文件真的不存在，而是纯文本内容没有 `[00:00]` 这类字幕时间戳，被视频字幕校验规则判定为无效，进而被当成“默认语言字幕不存在”。

## 修复

### 1. `lib/pipeline_guard.py`

新增文本任务识别：

```text
vid.startswith("txt_")
```

对于文本任务：

- `source_subtitle_path()` 校验 `.default-only.txt` / `.en.txt` / `.txt` 时不再要求时间戳；
- `load_source_text_for_analysis()` 不再强制 `_validate_timestamp_lines()`；
- `load_zh_text_if_exists()` 允许无时间戳纯文本；
- `load_analysis_text()` 对 `txt_` 任务优先读取已有 `.zh.txt`，避免误触发翻译/字幕链路。

### 2. `pipeline.py`

文本任务的源文本检查和无效缓存清理不再要求时间戳：

- `_valid_source_subtitle_path()` 对 `txt_` 使用 `min_timestamp_hits=0`；
- `_cleanup_invalid_subtitle_cache()` 对 `txt_` 使用 `min_timestamp_hits=0`。

## 验证

本地：

```text
python3 -m py_compile lib/pipeline_guard.py pipeline.py
ReadLints: No linter errors found
```

服务器：

```text
VERIFY_DEFAULT_EXISTS True
VERIFY_ZH_EXISTS True
VERIFY_DEFAULT_VALID_TEXT_TASK True
VERIFY_SOURCE_PATH (PosixPath('/Users/macminim4/srv/vidaudit/data/cache/txt_5656ff7a2664_094346.default-only.txt'), 'default')
VERIFY_LOAD_ANALYSIS_OK zh txt_5656ff7a2664_094346.zh.txt 756
```

服务已重启：

```text
com.vidaudit.server running
```

## 结果

后续 `txt_...` 文本/文档任务不会再被按视频字幕规则要求 `[MM:SS]` 时间戳，也不会再误报：

```text
缺少默认语言字幕：xxx.en.txt / xxx.default-only.txt 均不存在
```

只要 `.zh.txt` 或 `.default-only.txt` 里有足够文本内容，就可以继续进入完整 AI 分析。
