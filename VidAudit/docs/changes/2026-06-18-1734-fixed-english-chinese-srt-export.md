# 固定导出英文与中文 SRT

时间：2026-06-18 17:34

## 用户需求

用户明确要求：不需要原文 SRT，只需要固定导出英文 SRT 和中文 SRT。

## 问题背景

此前为避免无英文字幕视频的英文字幕 404，曾把 `default-only.txt` 作为“原文字幕”导出，并临时把按钮改成“导出原文 SRT”。但用户的实际交付需求是：无论源语言是葡语、西语、日语还是其他语言，最终都应有：

- 中文 SRT：中文二配台本。
- 英文 SRT：真正英文字幕。

因此不能再导出源语言 SRT，也不能把源语言伪装成英文。

## 修复内容

### 1. 新增源语言到英文字幕生成

文件：`lib/translate_subtitles.py`

新增：

- `pick_original_subtitle_file()`：优先选择真实原文 `default-only.txt`，避免把已生成英文再次当作原文。
- `translate_source_to_english()`：将真实原文字幕翻译成英文字幕，输出 `<vid>.en.txt`。
- 英文翻译支持：
  - 保留 `[MM:SS]` 时间戳；
  - 大字幕分块翻译；
  - 分块缓存 `<vid>.en_chunks`；
  - 后处理修复时间戳缺失或异常。

### 2. 接入自动翻译入口

文件：`lib/pipeline_guard.py`

在 `ensure_zh_optional()` 中增加英文保障逻辑：

- 当允许自动翻译时，如果 `<vid>.en.txt` 缺失或无效，会先调用 `translate_source_to_english()` 生成真正英文字幕。
- 随后中文翻译继续基于英文字幕生成 `.zh.txt`。

这样后续非英文视频流程变为：

`源语言字幕 / Whisper STT` → `英文字幕 .en.txt` → `中文字幕 .zh.txt` → `报告分析与 SRT 导出`

### 3. 前端恢复固定英文 SRT

文件：

- `audit-web-astro/src/lib/report.ts`
- `audit-web-astro/src/islands/SubtitlePanel.svelte`
- `audit-web-astro/src/pages/r/[vid].astro`

改动：

- 报告详情页英文字幕只读取真正的 `.en.txt`。
- 右侧按钮恢复为“导出英文 SRT”。
- 英文导出文件名恢复为 `<vid>.en.srt`。
- 移除“导出原文 SRT”显示。

## 服务器验证

以 `rE9itjErtxM` 为例：

- 已从葡语 `default-only.txt` 生成真正英文 `rE9itjErtxM.en.txt`。
- 英文字幕大小：11142 字符。
- 英文样例：

```text
[00:00] Dad, thanks to the glitch spreading here... I think it's already started. Can you see the Glitch bar? That means it's begun consuming the world. We can't let it consume everything, man.
```

- 中文字幕仍为中文：

```text
[00:00] 爸，看那边的黑雾！
[00:04] 故障体血条出来了！
```

- Astro build 成功。
- 构建 HTML 验证：
  - 包含“导出中文 SRT”；
  - 包含“导出英文 SRT”；
  - 不包含“导出原文 SRT”；
  - 包含 `rE9itjErtxM.en.srt`；
  - 不包含 `rE9itjErtxM.source.srt`。

## 结果

后续固定导出：

- `<vid>.zh.srt`：中文。
- `<vid>.en.srt`：英文。

非英文源语言不会再作为 SRT 导出按钮暴露给用户。