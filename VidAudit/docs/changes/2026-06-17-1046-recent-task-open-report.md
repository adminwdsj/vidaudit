# 最近任务打开报告入口修复

## 背景

用户反馈“最近任务点不了了”。排查后发现有两个现象容易叠加造成误解：

1. 服务器任务接口在未登录/无有效会话时会返回 `401`，页面刷新或热更新后如果登录态失效，最近任务会加载失败。
2. 最近任务列表中的任务卡片点击逻辑本身只用于“选中任务并加载日志”，不会直接打开报告。真正的“打开报告”入口在顶部引导卡里，用户容易认为任务卡片无法点击或点击无效。

## 本次改动

修改 `audit-web-astro/src/islands/TaskDrawer.svelte`：

- 新增 `canOpenTaskReport(task)`：只对已完成、VID 有效、产物完整的任务显示打开报告入口。
- 新增 `getTaskReportHref(task)`：统一生成 `/r/{vid}` 报告链接。
- 在每条最近任务的右侧操作区新增“打开报告”按钮。
- 任务卡片主区域仍保留原行为：点击后加载该任务日志。
- 按钮是 `<a>` 链接，不依赖额外 JS 跳转；即使用户不熟悉顶部引导卡，也能从任务列表直接进报告。

## 影响范围

- 不改变任务提交、停止、删除、重试逻辑。
- 不改变任务卡片点击看日志的原逻辑。
- 已完成且产物完整的任务现在有明确的“打开报告”入口。

## 修改文件

- `VidAudit/audit-web-astro/src/islands/TaskDrawer.svelte`
- `VidAudit/docs/changes/2026-06-17-1046-recent-task-open-report.md`
- `VidAudit/docs/AGENT_CHANGELOG.md`

## 验证

- `ReadLints` 检查 `TaskDrawer.svelte` 无新增报错。
- 本地 `cd audit-web-astro && npm run build` 通过。
- 服务器任务接口未带登录态访问返回 `401`，说明如果用户最近任务加载失败，需要先确认当前浏览器登录态；本次前端修复主要解决“任务卡片只有日志选择，没有显式打开报告入口”的体验问题。
