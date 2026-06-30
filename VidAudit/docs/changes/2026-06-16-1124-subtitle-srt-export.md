# 新增报告详情页字幕导出 SRT 功能

## 背景

用户需要将当前报告里的中文字幕导出成标准 `.srt` 文件，方便给剪辑、配音或字幕工具继续使用。

## 改动

- 在报告详情页右侧字幕面板增加「导出 SRT」按钮。
- 复用前端已解析好的 `SubtitleCue[]`，直接在浏览器端生成 `.srt` 文件，无需新增后端接口。
- 导出文件名使用当前报告 VID：`{vid}.zh.srt`。
- 将内部 `[MM:SS] 台词` cue 转成标准 SRT 格式：
  - 序号从 1 开始。
  - 时间格式为 `HH:MM:SS,mmm --> HH:MM:SS,mmm`。
  - 结束时间优先使用下一条 cue 的起始时间；若异常则回退为当前起点后 4 秒。
- 无字幕时按钮禁用，避免下载空文件。

## 影响范围

- 只影响报告详情页字幕面板展示和前端下载能力。
- 不改变后端报告生成逻辑。
- 不改变缓存中的 `.zh.txt` / `.en.txt` 文件格式。

## 修改文件

- `VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`
- `VidAudit/audit-web-astro/src/pages/r/[vid].astro`
- `VidAudit/docs/changes/2026-06-16-1124-subtitle-srt-export.md`
- `VidAudit/docs/AGENT_CHANGELOG.md`

## 验证

- `ReadLints` 检查 `SubtitlePanel.svelte` 和 `src/pages/r/[vid].astro` 无新增报错。
- 本地执行 `cd audit-web-astro && npm run build` 通过。
