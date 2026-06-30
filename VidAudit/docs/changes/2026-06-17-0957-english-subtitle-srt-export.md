# 英文字幕 404 修复与英文 SRT 导出

## 背景

报告详情页的原始/英文字幕入口固定指向 `/reports/{vid}.en.txt`。但当前很多视频入库时保存的是默认语言字幕文件 `{vid}.default-only.txt`，并没有生成 `{vid}.en.txt`。同时前端资产同步脚本此前只同步 `.zh.txt`、`.en.txt` 等文件，没有同步 `.default-only.txt`，导致点击英文字幕时容易出现 404。

## 本次改动

### 1. 前端资产同步兼容默认字幕

修改 `scripts/build_frontend_assets.py`：

- 同步报告资产时新增 `.default-only.txt`。
- 如果某个视频存在 `{vid}.default-only.txt`，但目标目录中不存在 `{vid}.en.txt`，自动复制一份为 `{vid}.en.txt`。
- 这样前端已有的 `/reports/{vid}.en.txt` 链接可以继续保持稳定，不需要用户区分“英文字幕”和“默认字幕”。

### 2. 报告详情数据读取增加回退

修改 `audit-web-astro/src/lib/report.ts`：

- `loadSubtitleText(vid, 'en')` 先读取 `{vid}.en.txt`。
- 如果为空，再回退读取 `{vid}.default-only.txt`。
- 这样即使构建产物里暂时还没生成 `.en.txt` 别名，详情页内部也能拿到原文字幕内容。

### 3. 字幕面板新增英文 SRT 导出

修改 `audit-web-astro/src/islands/SubtitlePanel.svelte` 和 `audit-web-astro/src/pages/r/[vid].astro`：

- 字幕面板保留当前展示的中文字幕。
- 新增“导出中文 SRT”和“导出英文 SRT”两个按钮。
- 英文 SRT 使用 `data.subtitleEn` 解析出的原文字幕 cue。
- 导出文件名格式：
  - 中文：`{vid}.zh.srt`
  - 英文：`{vid}.en.srt`
- 仍采用客户端生成 SRT，不额外增加后端接口。

## 影响范围

- 修复报告详情页打开英文字幕链接时的 404 问题。
- 对已有 `default-only` 字幕的旧报告也生效，只要重新执行前端资产同步/构建即可生成 `.en.txt` 别名。
- 用户可以直接在详情页下载英文/原文字幕 SRT。

## 修改文件

- `VidAudit/scripts/build_frontend_assets.py`
- `VidAudit/audit-web-astro/src/lib/report.ts`
- `VidAudit/audit-web-astro/src/islands/SubtitlePanel.svelte`
- `VidAudit/audit-web-astro/src/pages/r/[vid].astro`
- `VidAudit/docs/changes/2026-06-17-0957-english-subtitle-srt-export.md`
- `VidAudit/docs/AGENT_CHANGELOG.md`

## 验证

- 已执行 `python3 ../scripts/build_frontend_assets.py && npm run build`，构建通过。
- 构建后 `audit-web-astro/public/reports` 中已出现 `.en.txt` 与 `.default-only.txt` 字幕资产。
- `ReadLints` 检查本次修改的 `SubtitlePanel.svelte`、`src/pages/r/[vid].astro`、`src/lib/report.ts` 无新增 lint 报错。
