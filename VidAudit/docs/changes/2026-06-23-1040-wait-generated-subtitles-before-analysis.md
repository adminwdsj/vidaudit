# 无原字幕视频等待生成字幕后再执行完整 AI 分析

时间：2026-06-23 10:40

## 背景

用户反馈：报告中显示：

```text
本次审计没有完成完整 AI 分析，因为没有可用字幕/转写文本；系统已保留视频信息并生成降级报告，避免任务卡住。
```

但系统实际上已经生成了中文字幕和英文字幕。用户建议：如果原视频没有字幕，应等待字幕生成出来之后再去分析。

## 问题原因

任务入口 `serve_settings.py` 中的 `_run_task_pipeline()` 逻辑存在过早降级：

1. 外网/URL 任务先调用 `ingest_one(source_url)`；
2. 如果 `ingest_one()` 返回 `status=no_subs`；
3. 入口层立即写出“缺少字幕/转写”的降级报告并 `return`；
4. 后面的完整 Pipeline 没有机会继续执行，也就没有机会使用已经生成或稍后生成的 `.en.txt` / `.zh.txt`。

同时 `pipeline.py` 的前置源字幕检查只看源字幕文件：

```text
.en.txt / .default-only.txt / .txt
```

如果已经存在有效 `.zh.txt`，也可能因为缺少源字幕而继续触发 STT 兜底或失败路径。

## 修复

### 1. `serve_settings.py`：`no_subs` 不再立即降级

当 `ingest_one()` 返回 `no_subs` 时：

- 不再写降级报告；
- 不再 `return`；
- 更新任务状态为：

```text
原视频无可用字幕，继续等待 STT/翻译字幕生成后执行完整 AI 分析
```

然后继续进入 `run_pipeline()`。

这样 Pipeline 的 Step 00.01 会继续执行：

- 检查已有中文；
- 检查源字幕；
- 必要时重新 STT；
- 生成英文/中文；
- 再进入完整 AI 审计。

### 2. `pipeline.py`：已有可用中文字幕时直接进入分析

在 `_ensure_source_subtitle_with_stt_fallback()` 开头新增检查：

```text
如果 {vid}.zh.txt 已存在且有效，直接返回，不再因为缺少源字幕阻断分析。
```

这样对于已经生成过中文字幕的视频，不会再被源字幕缺失误判为“无可用字幕”。

## 验证

本地：

```text
python3 -m py_compile serve_settings.py pipeline.py
ReadLints: No linter errors found
```

服务器部署后验证：

```text
VERIFY_ZH_EXISTS True
✅ 已存在可用中文字幕，直接进入分析: rE9itjErtxM.zh.txt
VERIFY_ZH_BYPASS_OK True
```

ngrok 外网验证：

```text
HTTP/2 200
```

代码级确认：

```text
serve_settings.py:
- no_subs 分支现在记录 task_ingest_no_subs_continue_pipeline
- 不再在该分支写 transcript_degraded 降级报告

pipeline.py:
- 已存在可用中文字幕时直接进入分析
```

## 结果

后续流程应为：

1. 原视频无 YouTube 字幕；
2. 系统尝试 STT；
3. 生成源字幕/英文字幕/中文字幕；
4. 只要生成了有效 `.zh.txt` 或有效源字幕，就继续完整 AI 分析；
5. 只有 STT/翻译最终都无法生成可用文本时，才走降级报告。
