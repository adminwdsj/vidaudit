# 后端文件系统目录建议（可选）

> 目标：统一本地开发/测试/生产目录结构，避免混放；便于清理与备份。

## 推荐根目录结构
在 `audit-api-rust/` 下新增一个统一数据根目录：

```
./data
  /db            # sqlite 或其他数据库文件
  /reports       # 导出的结构化报告/对比结果
  /transcripts   # 字幕与中间文件
  /jobs          # 任务相关缓存
  /logs          # 服务日志/运行时日志
  /tmp           # 临时文件（可定期清理）
  /cache         # 运行缓存（LLM/摘要/manifest）
```

## 环境变量映射建议
建议新增/约定以下变量（在 `.env.example` 中注释说明）：

- `DATA_ROOT=./data`
- `DATABASE_URL=sqlite://data/db/audit.db?mode=rwc`
- `TRANSCRIPT_OUTPUT_DIR=data/transcripts`
- `REPORT_OUTPUT_DIR=data/reports`
- `LOG_DIR=data/logs`
- `CACHE_DIR=data/cache`
- `TMP_DIR=data/tmp`

## 现有路径迁移映射（不强制）
- `audit-api-rust/data/audit.db` → `audit-api-rust/data/db/audit.db`
- `audit-api-rust/data/transcripts/` 保留
- `audit-api-rust/server.log` → `audit-api-rust/data/logs/server.log`

## 约束与注意
- 仅用相对路径，便于迁移；最终落在 `audit-api-rust/` 下
- 数据与代码分离，避免误删
- 统一脚本/服务读写目录；前端读取报告可指向 `REPORT_OUTPUT_DIR`

如果你认可，我可以：
1) 在 `config.rs` 增加 `DATA_ROOT`/`REPORT_OUTPUT_DIR` 等读取
2) 把 `server.log`、`server.step4.log` 归档到 `data/logs/`
3) 更新 `.env.example` 与 `README.md`
