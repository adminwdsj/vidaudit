# 发布与回滚（本机/launchd）

## 前置依赖
- Rust toolchain
- python3
- yt-dlp（用于元数据+热度图获取）

## 启动（本机）
- 后端：`cd audit-api-rust && APP_HOST=127.0.0.1 APP_PORT=10001 cargo run`
- 前端：`cd audit-web && python3 -m http.server 4100`
  - 访问：`http://127.0.0.1:4100/app.html`

## 启动脚本
- 后端：`audit-api-rust/scripts/start_api.sh`
- 前端：`audit-web/scripts/start_web.sh`

## 停止脚本
- 后端：`audit-api-rust/scripts/stop_api.sh`
- 前端：Ctrl+C 退出 http.server

## launchd 示例（macOS）
- 文件：`audit-api-rust/scripts/launchd-audit-api-rust.plist`
- 安装：`cp audit-api-rust/scripts/launchd-audit-api-rust.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/launchd-audit-api-rust.plist`
- 卸载：`launchctl unload ~/Library/LaunchAgents/launchd-audit-api-rust.plist`

## 回滚策略
- 数据库备份：`audit-api-rust/data/audit.db.bak`（手工恢复覆盖 audit.db）
- 代码：切回上一个已知版本或使用 git reset（若有 git 仓库）
- 服务：如遇异常，先 `stop_api.sh`，回滚文件/数据库后再 `start_api.sh`
