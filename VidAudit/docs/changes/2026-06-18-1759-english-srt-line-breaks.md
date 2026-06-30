# 英文 SRT 断句优化

时间：2026-06-18 17:59

## 问题

用户指出 `rE9itjErtxM.en.srt` 的英文字幕断句不佳。检查后发现：

- 英文 `.en.txt` 中部分字幕把 10～17 秒内容塞到同一个时间段；
- 导出的 SRT 继承了长时间段和长文本；
- 单条 SRT 字幕横向过长，不利于剪辑软件、播放器和人工校对。

示例旧问题：

```text
00:00:00,000 --> 00:00:12,000
Dad, thanks to the glitch spreading here... I think it's already started. Can you see the Glitch bar? That means it's begun consuming the world. We can't let it consume everything, man.
```

## 修复

### 1. 英文字幕生成后自动重断句

文件：`lib/translate_subtitles.py`

新增：

- `_parse_subtitle_timestamp()`
- `_format_subtitle_timestamp()`
- `_split_english_sentences()`
- `refine_english_subtitle_breaks()`

逻辑：

- 解析 `[MM:SS]` / `[HH:MM:SS]` 时间戳；
- 根据英文标点 `. ! ?` 先拆句；
- 对超过阈值的长句，按逗号、分号、连接词、空格进一步拆分；
- 根据当前字幕到下一条字幕的时间跨度，线性分配新的起始时间点；
- 最小间隔默认约 1.4～1.5 秒，避免过密。

### 2. 英文字幕落盘前执行断句优化

`translate_source_to_english()` 现在会在写入 `<vid>.en.txt` 前执行：

```python
en_text = refine_english_subtitle_breaks(en_text)
```

因此后续所有非英文源语言生成的英文字幕都会自动获得更好的断句。

### 3. SRT 导出时自动换行

文件：`audit-web-astro/src/islands/SubtitlePanel.svelte`

新增 `wrapSrtLine()`，导出 SRT 时将单行文本按约 42 字符自动拆成多行显示，避免单条字幕横向过长。

## 服务器验证

已在服务器对 `rE9itjErtxM` 的英文字幕执行后处理并重建前端。

旧第一条：

```text
[00:00] Dad, thanks to the glitch spreading here... I think it's already started. Can you see the Glitch bar? That means it's begun consuming the world. We can't let it consume everything, man.
```

新前几条：

```text
[00:00] Dad, thanks to the glitch spreading here...
[00:02] I think it's already started.
[00:05] Can you see the Glitch bar?
[00:07] That means it's begun consuming the world.
[00:10] We can't let it consume everything, man.
```

验证结果：

- `rE9itjErtxM.en.txt` 从 128 行优化为 286 行；
- Astro build 成功；
- 构建 HTML 包含 `rE9itjErtxM.en.srt`；
- 页面仍包含“导出英文 SRT”；
- `com.vidaudit.server` 已重启。
