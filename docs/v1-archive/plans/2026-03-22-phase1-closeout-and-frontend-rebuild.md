# AI 剧本审计 — 第一阶段收尾 + 前端重构 总纲领

> **For Claude:** 本文件是总纲领。每次开始新批次任务时，必须先重读本文件确认上下文。
> 每个分支由独立 agent 执行，agent 开始工作前必须阅读本纲领 + 自己分支的详细计划。

**Goal:** 闭环第一阶段管线训练，完成压测验收，然后用 Astro + Svelte 对前端做全面重构——紧凑阅读体验、1920x1080 优化、伪静态化支持分享链接。

**Tech Stack:**
- 后端/管线：Python 3 + `http.server`（`serve_settings.py`）
- 前端框架：**Astro 5.x**（静态生成 + 按需水合）
- 交互组件：**Svelte 5.x**（Islands Architecture）
- 样式：Tailwind CSS 4.x
- 构建：Astro CLI（替代原有 `build_frontend_assets.py` 的前端部分）

**当前日期:** 2026-03-22

---

## 全局约束

1. 每个分支 / 每批次任务开始前，**必须重读本纲领**。
2. 所有 prompt 文件修改必须更新版本标记头。
3. Python 脚本的 LLM 并发遵守 `lib/llm_client.py` 的 `get_llm_call_policy()` + `DOWNSTREAM_SPEC.md`。
4. 前端所有页面必须在 **1920x1080** 分辨率下验证。
5. Astro 页面默认输出 **纯静态 HTML**，只有需要交互的部分用 Svelte Island（`client:load` / `client:visible`）。
6. 三个分支的合并顺序：**A 先合 → B 合（可能需要解决与 A 的冲突） → C 合（基于 B 的组件结构）**。

---

## 分支架构

```
main
 ├── branch-A: backend-closeout     （后端 + 数据 + 文档）
 ├── branch-B: astro-scaffold       （Astro 框架 + 路由 + 组件迁移）
 └── branch-C: ui-redesign          （UI/UX 紧凑化 + 视觉设计）
```

三个分支可以并行工作，产出物互不冲突：

| 分支 | 改动范围 | 不碰什么 |
|------|---------|---------|
| A | `pipeline.py`、`scripts/`、`lib/`、`docs/`、`model-settings.json` | `audit-web/` 的 HTML/JS/CSS |
| B | `audit-web-astro/`（新目录）、`serve_settings.py`（API 兼容层） | `docs/`、`pipeline.py`、训练脚本 |
| C | `audit-web-astro/src/styles/`、Svelte 组件的样式部分、设计稿 | 后端代码、管线逻辑、API 路由 |

---

## Branch A：后端收尾（独立，无前端依赖）

### A1：Step 1C 跑批收尾 + 对比报告

- 盯住当前 Claude-S46-F / Gemini-3-Flash-F 跑批完成
- 4 模型同口径汇总（离线复算 Gemini-3-Flash + nv-kimi-k2-instruct，在线跑完 Claude-S46-F + Gemini-3-Flash-F）
- 生成对比报告 HTML，输出选型结论
- 更新 `model-settings.json` 的 `current.ops`
- **产出：** `docs/.replay_training/ops_model_compare_report_v2.html`

### A2：训练总结归档（3 份）

按 `Step3-训练总结归档.md` 的格式，为 Step 1A/1B/1C 各写一份：

| 归档文件 | 数据来源 |
|---------|---------|
| `Step1A-编剧分析-训练总结归档.md` | `story_model_compare_report.html` + `TRAINING_SUMMARY_step1a.md` |
| `Step1B-数据分析-训练总结归档.md` | `data_insight_v3.md` |
| `Step1C-运营综合-训练总结归档.md` | A1 的对比报告 |

每份包含：参赛模型、跑分、选定模型+理由、prompt 版本、fallback 链、遗留问题。

### A3：锁定生产配置

- 确认 `model-settings.json` 每个 stage 都有数据支撑
- 更新 `模型调用规范-全环节必读.md`
- 确认所有 prompt 文件版本标记头正确

### A4：E2E 压测（20 样本）

- 从 bench50 选 20 个样本（覆盖不同内容类型和播放量级）
- `pipeline.py -j 2` 跑完整 E2E
- 收集指标：成功率、各阶段耗时、fallback 触发率、token 消耗
- **产出：** `docs/阶段发现/10-当前有效/Phase1-压测报告-2026-03-XX.md`

### A5：前端 API 调用规范

整理 `serve_settings.py` 的 17 个 API 端点：
- 端点列表（方法、路径、参数、返回格式）
- 数据模型定义（manifest.json、report_summary.json、meta.json）
- 静态资源文件命名规则
- SSE 协议（事件类型、payload、重连策略）
- **产出：** `docs/阶段发现/10-当前有效/前端API调用规范-v1-2026-03-XX.md`

---

## Branch B：Astro 框架搭建 + 组件迁移

### B1：Astro 项目初始化

在 `audit-web-astro/` 目录创建 Astro 项目：

```
audit-web-astro/
  astro.config.mjs
  package.json
  tsconfig.json
  src/
    layouts/
      Base.astro          # 全局布局（head、nav、footer）
    pages/
      index.astro         # 报告列表页（SSG）
      r/[vid].astro       # 报告详情页（SSG，每个报告一个 HTML）
      compare.astro       # 对比页
      settings.astro      # 设置页
    components/
      svelte/             # Svelte 交互岛屿
      astro/              # 纯 Astro 静态组件
    lib/
      api.ts              # fetch 封装 + API 类型定义
      manifest.ts         # manifest.json 数据加载
      markdown.ts         # marked 渲染 + 时间戳链接
    styles/
      global.css          # Tailwind 入口
    content/              # Astro Content Collections（可选，报告数据源）
  public/
    assets/               # 图标等静态资源
```

技术要点：
- `output: 'static'`（纯静态生成）
- `@astrojs/svelte` 集成
- `@astrojs/tailwind` 集成
- Astro Content Collections 读取 `reports/` 目录的 JSON/MD 文件

### B2：数据层 — Astro 读取报告数据

Astro 的 `getStaticPaths()` 读取 `manifest.json` + 报告 MD 文件：

- `src/pages/index.astro`：构建时读取 `manifest.json`，预渲染列表页
- `src/pages/r/[vid].astro`：构建时为每个 vid 生成独立 HTML，包含：
  - 完整 `<head>` meta + og:title / og:description / og:image
  - 报告正文从 markdown 预渲染成 HTML
  - 不依赖 JS 即可阅读完整报告

### B3：Svelte 交互岛屿

需要交互的部分用 Svelte 组件（`client:load` 或 `client:visible`）：

| Svelte 组件 | 功能 | 水合策略 |
|------------|------|---------|
| `ReportList.svelte` | 列表筛选、排序、分页、搜索 | `client:load` |
| `VideoPlayer.svelte` | YouTube 播放器 + 字幕同步 | `client:visible` |
| `HeatmapBar.svelte` | 热力图可视化 + 精彩段标记 | `client:visible` |
| `TaskDrawer.svelte` | 任务提交 + SSE 实时进度 | `client:load` |
| `CoverCard.svelte` | 封面分析卡片（交互展开） | `client:visible` |
| `StageResults.svelte` | 阶段结果浮窗 | `client:visible` |
| `KpiRow.svelte` | 详情页 KPI 指标行 | `client:load` |
| `SettingsPanel.svelte` | 模型配置管理 | `client:load` |

### B4：API 兼容层

`serve_settings.py` 改造：
- 静态文件服务指向 `audit-web-astro/dist/`（Astro 构建产物）
- `/api/*` 路由保持不变
- 新增 `astro build` 触发接口（可选）
- 构建流程：`pipeline.py` 跑完 → `build_frontend_assets.py` 同步数据 → `astro build` 重新生成 HTML

### B5：路由与分享链接

| URL | Astro 页面 | 说明 |
|-----|-----------|------|
| `/` | `pages/index.astro` | 报告列表（静态 HTML + Svelte 列表岛屿） |
| `/r/{vid}` | `pages/r/[vid].astro` | 报告详情（静态 HTML + 可选交互增强） |
| `/compare` | `pages/compare.astro` | 对比页 |
| `/settings` | `pages/settings.astro` | 设置页（纯客户端） |

nginx 配置：
- Astro 生成的文件直出（`/r/xxx.html` → `/r/xxx`）
- `/api/*` 反代到 Python 服务（端口 4100）
- SPA fallback 不需要（每个页面都是独立 HTML）

---

## Branch C：UI/UX 紧凑化改版

### C1：设计规范制定

**目标分辨率：** 1920x1080（主力）/ 1440x900（兼容）

| 规范项 | 值 |
|--------|---|
| 正文字号 | 14px |
| 辅助信息 | 12px |
| 行高 | 1.6（正文）/ 1.4（标签） |
| 卡片间距 | 12px |
| 卡片内边距 | 14px |
| 最大内容宽度 | 1400px |
| 侧边栏宽度 | 48px（收起）/ 220px（展开） |
| 详情页分栏 | 左 440px（视频+字幕）/ 右自适应（报告正文） |
| 列表页一屏卡片数 | >= 6 个（1920x1080 下） |
| 配色 | 暖色中性调，深色模式支持 |

### C2：列表页改版

- 卡片从大缩略图改成紧凑行/小卡片混合模式
- 顶部工具栏：搜索 + 筛选 + 排序 + 视图切换（卡片/列表）
- 底部分页改成虚拟滚动或 "加载更多"
- 评分标签内联显示，不占独立行

### C3：详情页改版

- 左右分栏固定布局（左 440px / 右自适应）
- 左侧：视频 embed + 热力图 + 字幕面板（垂直堆叠）
- 右侧：报告正文（markdown 渲染）+ 章节导航 rail
- KPI 从独立卡片改成顶部内联横条
- 热点校准补充用视觉区分（虚线边框 + 淡紫底色，已实现）

### C4：全局样式与 Tailwind 配置

- `tailwind.config.js` 配置设计 token（颜色、间距、字号）
- 深色模式：`darkMode: 'class'`
- Typography 插件配置报告正文的 prose 样式
- 响应式断点：1920 / 1440 / 1024

---

## 分支合并顺序与检查点

```
时间轴（并行）：

  Branch A ──[A1]──[A2]──[A3]──[A4]──[A5]──→ merge to main
                                               ↓
  Branch B ──[B1]──[B2]──[B3]──[B4]──[B5]───→ merge to main (resolve conflicts with A)
                                               ↓
  Branch C ──[C1]──[C2]──[C3]──[C4]────────→ merge to main (apply on B's components)
                                               ↓
                                         Phase 4: 交付验收
```

### Branch A 完成检查

- [ ] Step 1C 对比报告已生成，运营模型已选定
- [ ] 3 份训练归档已写入 `docs/阶段发现/10-当前有效/`
- [ ] `model-settings.json` 已锁定
- [ ] 20 样本压测通过（成功率 >= 90%）
- [ ] 压测报告已生成
- [ ] API 调用规范已输出

### Branch B 完成检查

- [ ] `audit-web-astro/` 项目可以 `astro build` 成功
- [ ] `/` 列表页静态 HTML 包含全部报告卡片
- [ ] `/r/{vid}` 详情页不依赖 JS 可阅读完整报告
- [ ] og:title / og:description / og:image 在社交平台预览正确
- [ ] Svelte 交互岛屿全部可用（列表筛选、播放器、热力图、任务提交）
- [ ] `serve_settings.py` 可以正确提供 Astro 构建产物
- [ ] SSE 实时推送在新架构下正常工作

### Branch C 完成检查

- [ ] 1920x1080 下列表页一屏 >= 6 个卡片
- [ ] 详情页左右分栏布局正确
- [ ] 深色模式基本可用
- [ ] 字号、间距、卡片尺寸符合设计规范
- [ ] 报告正文的 prose 排版阅读舒适

### Phase 4：交付验收（三分支合并后）

- [ ] 全链路冒烟测试（提交任务 → 查看报告 → 分享链接）
- [ ] 1920x1080 视觉走查
- [ ] 部署文档输出

---

## 总工作量估算

| 分支/阶段 | 预计工时 | 可并行 |
|----------|---------|--------|
| Branch A | 2-3 天 | 独立 |
| Branch B | 3-4 天 | 与 A 并行 |
| Branch C | 1-2 天 | 与 A/B 并行（C1 可先行，C2-C4 等 B1 完成后） |
| Phase 4 | 0.5 天 | 顺序（三分支合并后） |
| **总计（含并行）** | **约 4-5 天** | — |
