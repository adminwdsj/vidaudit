# 报告列表最新优先与体验精细化优化

## 改动时间

2026-06-15 17:50（UTC+8）

## 改动目的 / 背景

用户反馈：首页/报告列表中新生成的报告似乎没有排在最前面，同时希望整体样式和体验感做一次更精细的优化。

## 问题定位

- 原“最新”排序主要使用 `submitted_at` 或 `upload_date`。
- 对 YouTube 视频来说，`upload_date` 是视频发布时间，不是报告生成时间。
- 很多任务没有稳定写入 `submitted_at`，因此新生成报告可能被老视频发布日期或空字段影响，无法稳定排在最前。
- 列表页缺少“最新报告”明确提示，用户不容易确认刚生成的报告是否已经进入列表。

## 修改文件

- `scripts/build_frontend_assets.py`
- `audit-web-astro/src/lib/report-types.ts`
- `audit-web-astro/src/lib/report-list.ts`
- `audit-web-astro/src/lib/format.ts`
- `audit-web-astro/src/islands/ReportList.svelte`
- `audit-web-astro/src/islands/ReportRowSvelte.svelte`
- `audit-web-astro/src/islands/ReportCardSvelte.svelte`
- `docs/changes/2026-06-15-1750-report-list-latest-first-ux.md`
- `docs/AGENT_CHANGELOG.md`

## 具体改动

### 1. 最新排序修复

- 在资源同步脚本中为每条报告写入 `report_generated_at`。
- `report_generated_at` 来源优先取报告正文文件的修改时间，即实际生成/同步时间。
- 前端 `ReportListItem` 类型补充 `report_generated_at` 字段。
- `sortReportList(items, 'recent')` 改为优先按：
  1. `report_generated_at`
  2. `submitted_at`
  3. `upload_date`
- 排序时间相同时，再用评分做稳定兜底排序。

### 2. 列表体验优化

- 排序选项文案从“最新”改成“最新生成”，减少歧义。
- 报告列表顶部增加“最新报告：xx 分钟前 · 标题”提示。
- 行列表中增加“最新生成”和相对生成时间标签。
- 卡片视图顶部增加相对生成时间 chip。
- hover 状态增加轻微上浮、边框高亮、左侧 accent 线和阴影，让可点击区域更明确。
- 工具栏改为 sticky，并增加背景模糊，滚动时筛选/排序操作更顺手。
- 报告列表头部增加轻量渐变和边框，视觉层级更清楚。

## 验证方式与结果

- 本地脚本语法检查通过：
  - `python3 -m py_compile scripts/build_frontend_assets.py`
- 前端相关文件 lints 无新增错误。
- 本地前端构建通过：
  - `npm run build`
- 服务器脚本语法检查通过：
  - `/opt/homebrew/bin/python3 -m py_compile scripts/build_frontend_assets.py`
- 服务器前端构建通过：
  - `/opt/homebrew/bin/npm run build`
- 服务健康检查通过：
  - `GET http://127.0.0.1:4100/api/session/me` 返回 `HTTP 200`
- 运行时 manifest 验证：
  - `/reports/manifest.json` 返回 26 条报告。
  - 26 条均已包含 `report_generated_at`。
  - 默认最新排序前 3 条为最新生成报告：`TKx67tVDckE`、`XB-OzNEG1j0`、`Gg0wHcCRJ48`。

## 部署情况

已同步并部署到服务器：

- `/Users/macminim4/srv/vidaudit/code/VidAudit/scripts/build_frontend_assets.py`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/lib/report-types.ts`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/lib/report-list.ts`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/lib/format.ts`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/islands/ReportList.svelte`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/islands/ReportRowSvelte.svelte`
- `/Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/src/islands/ReportCardSvelte.svelte`

已重新构建前端并重启 `com.vidaudit.server` 服务。

## 后续注意事项

- 现在“最新生成”以报告文件实际生成/同步时间为准，不再受 YouTube 视频发布时间影响。
- 如果未来改为数据库存储报告，应把 `report_generated_at` 改为数据库中的任务完成时间或报告版本时间。
