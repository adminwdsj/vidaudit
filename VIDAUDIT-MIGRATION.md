# VidAudit 迁移说明

本仓库已完成主干迁移：

- 新主项目：`VidAudit/`
- 历史归档：`archived-legacy/`

## 规则

1. 后续所有新开发只在 `VidAudit/` 下进行。
2. `archived-legacy/` 仅保留历史实现与参考，不再接受新功能开发。
3. 仓库根目录 `docs/v1-archive/` 是历史资料归档区，只读参考，不再作为当前主线文档入口。
4. 新的后端入口：`VidAudit/pipeline.py`、`VidAudit/serve_settings.py`
5. 新的前端入口：`VidAudit/audit-web-astro/`
6. 新缓存目录：`VidAudit/docs/.sub_cache/`

## 命名规范

新管线阶段统一使用：

- 目录：`step-00-09-premise`
- 代码 key：`step_00_09_premise`
- 阶段产物：`{vid}.step-00-09-premise.md`

请不要继续在老目录维护平行版本。
