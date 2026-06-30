# 2026-06-18 16:42 rE9itjErtxM 字幕页仍显示空/旧字幕修复

## 背景

用户反馈：`rE9itjErtxM` 已经通过本地 Whisper 解出葡萄牙语字幕，但报告页右侧字幕仍然几乎为空，只显示旧内容：

```text
[00:00] 想想看。
```

## 根因

服务器排查发现：

1. 新的葡语原文字幕已经正确生成：

```text
~/srv/vidaudit/data/cache/rE9itjErtxM.default-only.txt
```

大小约 `17508` 字节，有效性检查通过。

2. 旧报告和旧分析阶段产物仍引用之前那条坏字幕。

旧 `translation_metrics.json` 显示：

```json
{
  "source_signature": {
    "en_len": 24,
    "zh_len": 12
  }
}
```

说明当时报告是基于 24 字坏源字幕和 12 字坏中文字幕生成的。

3. 报告页默认展示中文字幕 `.zh.txt`，但当 `.zh.txt` 过短/无效时，旧逻辑不会自动回退到新解出的 `.default-only.txt` 原文字幕。

因此表现为：STT 已经成功，但页面仍看起来“字幕是空的”。

## 修复内容

### 1. 清理旧坏字幕与旧翻译指标

服务器上对 `rE9itjErtxM` 做了以下处理：

- 将新 STT 原文字幕同步到报告读取目录：
  - `rE9itjErtxM.default-only.txt`
  - `rE9itjErtxM.en.txt`
- 删除旧的坏 `.zh.txt`，避免页面继续读到 12 字缓存。
- 删除旧 `translation_metrics.json`，避免 UI/后续逻辑继续认为源字幕只有 24 字。

### 2. 前端字幕读取增加有效性校验与回退

文件：`audit-web-astro/src/lib/report.ts`

新增：

- `isUsableSubtitleText`
- 判断字幕长度、时间戳数量、坏标记 `<chinese>` / `think>` 等。

修改 `loadSubtitleText`：

- 如果读取中文 `.zh.txt` 时发现文件不存在或无效；
- 自动回退到 `.default-only.txt` 或 `.en.txt`；
- 这样报告页右侧不会再因为中文缓存坏掉而空白。

## 验证

服务器验证：

```text
REPORT_FILE rE9itjErtxM.zh.txt exists False
REPORT_FILE rE9itjErtxM.default-only.txt exists True size 17508
REPORT_FILE rE9itjErtxM.en.txt exists True size 17508
HTML_CONTAINS Pai, há graças True
```

说明：生成后的报告 HTML 已经包含新的葡语字幕内容。

## 后续动作与最终结果

为恢复中文二配台本，先尝试了：

```text
lib/translate_subtitles.py --force --model=gpt-5.5 rE9itjErtxM
```

但一次全文翻译 `151` 行、约 `22KB` payload 时，`mcfan` 网关出现 `Remote end closed connection without response`，随后请求挂起。

因此进一步把 `lib/translate_subtitles.py` 的全文翻译阈值改为可配置，并将默认阈值从 `180` 行降低到 `80` 行：

```text
VIDAUDIT_TRANSLATE_FULL_LINES_THRESHOLD=60
```

最终使用分块策略完成：

```text
策略: 分 3 块（每块 ~51 行 + 15 行上下文重叠）
第 1 块: gpt-5.5 成功
第 2 块: gpt-5.5 成功
第 3 块: gpt-5.5 卡住后，改用 gpt-5.4 成功
```

最终验证：

```text
REPORT_FILE rE9itjErtxM.zh.txt exists True size 8700
PREVIEW [00:00] 爸，看那边的黑雾！
REPORT_FILE rE9itjErtxM.default-only.txt exists True size 17508
REPORT_FILE rE9itjErtxM.translation_metrics.json exists True size 1723
```

服务端已重新同步前端资产、重新构建 Astro、重启 VidAudit 服务。

现在报告页右侧会优先显示新的中文字幕；如果未来某个视频暂时没有有效中文，也会自动回退显示新解出的原文字幕，不再空白。
