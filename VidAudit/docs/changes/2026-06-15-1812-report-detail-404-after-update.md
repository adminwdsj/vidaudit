# 修复更新后新生成报告详情页 404

- 时间：2026-06-15 18:12 CST
- 类型：生产问题修复
- 影响范围：VidAudit 前端静态详情页构建、报告列表跳转

## 问题现象

每次更新或重新构建后，报告列表里能看到刚生成的报告，但点击进入详情页 `/r/{vid}/` 会出现 404。

## 根因

报告列表的 `/reports/manifest.json` 是运行时由后端特殊静态路径映射到服务器真实报告目录，例如：

- `/Users/macminim4/srv/vidaudit/data/reports`

但 Astro 静态详情页 `/r/[vid]` 在构建时通过 `getStaticPaths()` 读取 `audit-web-astro/src/lib/manifest.ts`。该 TypeScript 模块之前只读取进程环境变量，没有像 Python 脚本一样读取服务器的 `.env` / `~/srv/vidaudit/etc/.env`。

结果是：

1. `build_frontend_assets.py` 已经把新报告同步到真实运行时目录；
2. 列表接口可以看到新报告；
3. 但 Astro 构建阶段仍可能读取默认的 `audit-web-astro/public/reports`；
4. 新 VID 没有被加入 `getStaticPaths()`；
5. `/r/{vid}/index.html` 没有生成，因此点击详情页 404。

## 修改内容

### `audit-web-astro/src/lib/manifest.ts`

- 新增 `.env` 文件读取逻辑：
  - 优先读取当前进程环境变量；
  - 再读取项目根目录 `.env`；
  - 再读取 `VIDAUDIT_ENV_FILE` 指向文件；
  - 最后读取 `~/srv/vidaudit/etc/.env`。
- `REPORTS_DIR` / `AUDIT_REPORTS_DIR` 解析方式与后端/Python 同步脚本保持一致。
- 支持 `~/` 路径展开和相对路径解析。
- 保留默认回退到 `audit-web-astro/public/reports`，保证本地开发不受影响。
- 同步补全 manifest 归一化字段：
  - `submitted_title`
  - `report_generated_at`

## 验证结果

### 本地验证

- `ReadLints` 检查 `manifest.ts` 无报错。
- `cd audit-web-astro && npm run build` 成功。
- 本地构建正常生成报告详情页。

### 服务器验证

已部署 `manifest.ts` 到服务器并重新构建。

服务器构建日志确认：

- 报告目录：`/Users/macminim4/srv/vidaudit/data/reports`
- manifest 数量：26
- Astro 构建生成了 `/r/TKx67tVDckE/index.html`
- 最新报告详情页实测：`HTTP 200`

关键验证输出：

```text
REPORTS_DIR /Users/macminim4/srv/vidaudit/data/reports
MANIFEST_COUNT 26
LATEST_VID TKx67tVDckE
DETAIL_PAGE_EXISTS True /Users/macminim4/srv/vidaudit/code/VidAudit/audit-web-astro/dist/r/TKx67tVDckE/index.html
HTTP_DETAIL 200 TKx67tVDckE
```

## 后续建议

- 更新/部署后如果报告列表能看到 VID，但详情页 404，优先检查 Astro 构建日志是否包含对应 `/r/{vid}/index.html`。
- 任务完成链路本身已有 `_verify_synced_report_bundle()` 校验详情页存在；本次主要修复的是手动更新/重新构建时构建侧读取目录不一致的问题。
