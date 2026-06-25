# 字幕语言与 SRT 导出修复

时间：2026-06-18 16:57

## 问题

用户反馈：当前字幕显示为葡萄牙语，并且“英文 SRT”和“中文 SRT”导出后也都是葡萄牙语。

## 根因

1. 对于没有 YouTube 英文字幕的视频，本地 Whisper 兜底提取到的是源语言字幕，例如葡萄牙语。
2. 前端资产同步脚本在发现 `<vid>.default-only.txt` 时，会自动补写 `<vid>.en.txt`，导致葡萄牙语原文被错误标记为英文字幕。
3. 前端字幕读取逻辑曾为了避免空白，在中文字幕无效时回退到 `default-only.txt` / `en.txt`，这会让“中文字幕”和“中文 SRT”在翻译缺失或旧构建情况下误用源语言字幕。
4. 报告页按钮文案固定为“导出英文 SRT”，但实际来源可能是葡萄牙语、日语、西语等源语言。

## 修复

1. `audit-web-astro/src/lib/report.ts`
   - `loadSubtitleText(vid, 'zh')` 现在只返回有效的 `.zh.txt`。
   - 中文字幕无效或缺失时返回空字符串，不再回退到源语言。
   - 新增 `loadSourceSubtitleText()`，原文字幕单独读取 `.default-only.txt`，再回退到真正存在的 `.en.txt`。

2. `audit-web-astro/src/islands/SubtitlePanel.svelte`
   - 将按钮从“导出英文 SRT”改为“导出原文 SRT”。
   - tooltip 改为“导出原文字幕为标准 SRT 文件”。

3. `audit-web-astro/src/pages/r/[vid].astro`
   - 原文导出文件名从 `<vid>.en.srt` 改为 `<vid>.source.srt`，避免把非英文源字幕伪装成英文。

4. `scripts/build_frontend_assets.py`
   - 移除 `default-only.txt -> en.txt` 的自动复制逻辑。
   - 后续没有英文字幕的视频不会再被自动生成假 `.en.txt`。

## 结果

- 中文区和“导出中文 SRT”只使用中文翻译文件。
- 原文区和“导出原文 SRT”使用源语言字幕。
- 葡萄牙语原文不再被命名为英文字幕。
- 如果未来某个视频没有生成中文翻译，页面会显示暂无中文字幕，而不是用葡语/其他源语言冒充中文。
