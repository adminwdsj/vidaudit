## Learned User Preferences
- 用户偏好所有回复使用简体中文，尽量用大白话表达，先说结论，再解释原因和下一步。
- 用户在需求已经明确时，偏好 agent 直接推进并一次性收口，不希望频繁来回确认。
- 用户在修 bug、做收尾或按计划执行时，偏好顺手清理相邻的旧字段、重复逻辑和其他垃圾代码，不希望只做表层补丁。
- 用户在评分/培训类需求上，偏好把需要讲解的指标做成前端可见、可单独解释的独立维度，而不是只作为其他维度里的隐含规则。
- 用户偏好“更适合人眼”、适合长时间阅读的界面与文案，尤其重视报告正文的层次感、重点区分、换行节奏和整体审美，不喜欢刺眼的深黑主色调。
- 用户在前端信息组织上偏好稳定、通用的分类体系，避免随意分类和临时拼凑的标签。

## Learned Workspace Facts
- `VidAudit/` 是当前主线项目目录；需要继续开发时，应优先在这个目录内推进。
- 仓库当前处于维护态：默认不开新功能，优先处理明确 bug、收尾项或命中的触发式需求。
- 只要修改 prompt，必须运行 `python3 VidAudit/scripts/regression_check.py`，且结果需要达到 `4/4 PASS`。
- `DEFAULT_COVER_MODE` 当前保持冻结，`v11b` 仍处于实验位，不应默认切主线。
- `4100` 对应 `serve_settings.py` 提供的服务，同时承载静态页面与 API；`4321` 是 Astro 预览端口，只用于前端静态预览。
- 报告与任务产物链路围绕 `VidAudit/docs/.sub_cache/` 和前端报告产物同步流程协同。
- 生产更新主要通过 `VidAudit/deploy/deploy.sh`；前端报告列表依赖 `manifest.json`，构建与服务应优先读取 `REPORTS_DIR` / `AUDIT_REPORTS_DIR` 指向的独立报告目录，避免把运行时产物回写到 `audit-web-astro/public/reports`。