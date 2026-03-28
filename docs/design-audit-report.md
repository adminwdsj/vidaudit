# AI 剧本审计系统 — 设计审计报告 & 重构方案

> 审计日期：2026-03-12  
> 范围：`audit-web/`（前端）+ `pipeline.py` + `lib/`（后端）+ 数据层  
> 目标：从**用户场景合理性**、**架构可维护性**、**模块可扩展性**三个维度进行批判性评估，并输出可落地的重构路线图。

---

## 一、执行摘要

| 维度 | 现状评级 | 核心问题 |
|------|---------|---------|
| 功能完整度 | ⭐⭐⭐⭐ | 已覆盖完整的"提交→分析→报告→对比→桥段"链路，功能丰富 |
| 架构可维护性 | ⭐⭐ | 前端零构建 Vanilla JS，单文件 5395 行（report-list.js），紧耦合严重 |
| 可扩展性 | ⭐⭐ | 后端 pipeline 已模块化，但前端无法独立增删功能页面 |
| 代码一致性 | ⭐⭐ | 存在 v1/v2 双轨（report-list.js vs report-list.v2.js），shared-ui.js 被各页面部分重复 |
| 可定制性 | ⭐⭐⭐ | 设置页已支持 Endpoint/模型/Preset 管理；但分析规则和 Prompt 未暴露 |

**一句话结论：系统功能完成度高，但前端是典型的"Prototype 膨胀为 Production"路径——需要一次有计划的模块化拆分才能持续迭代。**

---

## 二、按场景的设计评审

### 2.1 场景：提交视频/文本进行分析

**流程：** 首页 `index.html` → 三种输入方式 → `POST /api/analyze` 或 `/api/analyze-text` → 跳转报告页

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 用户体验 | ✅ 良好 | 三 Tab 切换（URL / 上传 / 粘贴）清晰，提交后自动跳转 |
| 错误处理 | ⚠️ 薄弱 | 只有 `toast` 报错，无重试引导、无队列状态预览 |
| 提交追踪 | ✅ 有 | `saveReportMeta` 记录了 `submitted_at` 和 `created_by` |
| 批量提交 | ❌ 缺失 | 前端无批量 URL 粘贴能力（CLI 有 `--file`） |

### 2.2 场景：报告列表筛选 & 分页

**流程：** `report-list.html` + `report-list.js`

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 筛选能力 | ✅ 丰富 | 搜索、受众、案例分类（靓题/错题）、排序多维 |
| 性能 | ⚠️ 存在瓶颈 | `backfillListSummaries` 在 manifest 缺字段时逐个 fetch 报告 MD + meta JSON，首次加载慢 |
| 代码膨胀 | 🔴 严重 | `report-list.js` 5395 行，混合了列表、详情、播放器、字幕、热力图、任务流、回收站、分页、封面分析展示等全部逻辑 |
| 可读性 | 🔴 差 | 全局变量 30+（`ALL, LIST, CUR, UI, TASKS, TRASH, PURGED, player, subTimer...`），函数平铺无分组 |

### 2.3 场景：打开报告详情

**流程：** 点击卡片 → `openDetailByVid()` → fetch `.report.md` + `.meta.json` → 渲染 Markdown → 展示视频播放器 + 字幕同步 + 热力图

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 功能性 | ✅ 强大 | 时间戳跳转、字幕高亮、热力图覆盖、阶段结果展示 |
| 耦合度 | 🔴 极高 | 详情渲染和列表逻辑在同一文件、共享全局状态 |
| 可测试性 | ❌ 无 | 无任何单元测试或 E2E 测试 |

### 2.4 场景：A/B 对比

**流程：** `compare.html` → 选两个视频 → 拉 manifest → 四维对比（总分、Hook、节奏、改进点）

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 功能性 | ✅ 好 | 支持预设对比 Pair、搜索选择、四维评分差异 |
| 扩展性 | ⚠️ 一般 | 对比维度硬编码，无法自定义 |

### 2.5 场景：Pipeline 控制台

**流程：** `pipeline-workflow.html` → 可视化 DAG → 运行/观察阶段

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 可视化 | ✅ 优秀 | 节点 + 连线 + 实时状态（running/done/error），Canvas 可缩放拖拽 |
| 职责边界 | ⚠️ 模糊 | 与 Settings 页存在"谁管模型配置"的定位冲突（设置页明确说"Pipeline 只读取"，但 Pipeline 节点也有 select） |

### 2.6 场景：设置

| 评价项 | 判定 | 说明 |
|--------|------|------|
| 配置模型 | ✅ 有 | Endpoint + 阶段模型 + 预设保存 |
| 配置分析规则 | ❌ 无 | Prompt 模板完全硬编码在 `prompts/` 目录，无 UI 暴露 |

---

## 三、架构诊断

### 3.1 前端：单体膨胀

```
report-list.js    5,395 行 ← 🔴 God Object
report-list.v2.js 2,878 行 ← 残留旧版，增加混淆
shared-ui.js        271 行 ← 公共层太薄
model-registry.js   320 行 ← 独立好
```

**问题根因：**  
前端零构建（无 Webpack/Vite/esbuild），不得不用 IIFE + 全局变量。随着功能增长，所有逻辑平铺到一个 `.js` 文件里。

**影响：**
1. 新增一个报告维度（比如"节奏分析"）需要改 `report-list.js` 的 3 个以上位置
2. 无法做 Tree-shaking 或按需加载
3. 多人协作冲突风险极高

### 3.2 前后端接口层

```
前端                     后端
index.html ──→ POST /api/analyze       → pipeline.py
             → POST /api/analyze-text  → pipeline.py
report-list ──→ GET /reports/manifest.json
             → GET /reports/<vid>.report.md
             → GET /reports/<vid>.meta.json
             → GET /api/tasks/events (SSE)
settings   ──→ GET/POST /api/settings
pipeline   ──→ POST /api/run-pipeline
```

**问题：** 接口无文档、无 Schema 校验、无版本化。前端直接假设 JSON 字段结构。

### 3.3 后端：已有模块化雏形，但仍有隐患

```
lib/
├── llm_client.py      930 行 ← 偏大，混合了模型路由 + prompt 加载 + 用量计算
├── translate_subtitles 617 行
├── translation_rework  483 行
├── db.py               371 行
├── heatmap.py          330 行
├── ...
pipeline.py           1,386 行 ← 主编排，阶段注册表 + 运行逻辑
```

**优点：**
- `STAGE_REGISTRY` 数组驱动阶段依赖 → 良好的声明式模式
- `_resolve_models()` 动态加载模型配置 → 解耦
- 每个阶段有独立的验证函数（`_validate_ops_output` / `_validate_step3_output`）

**问题：**
- `llm_client.py` 承担太多职责（需拆分 prompt/model-routing/usage-tracking）
- 阶段执行逻辑在 `pipeline.py` 中用 if/elif 硬编码，而非通过注册表自动分发
- 无 retry 策略统一层（各阶段各自处理）

### 3.4 数据层

| 存储介质 | 内容 | 问题 |
|---------|------|------|
| localStorage | 用户认证、报告 meta、回收站 | Demo 级别，不可共享 |
| 静态 JSON（manifest.json） | 报告索引 | 无增量更新，每次全量读取 |
| 文件系统 `.report.md` | 报告正文 | 依赖文件名约定，无版本管理 |
| `run_manifest.json` | 批跑记录 | 最简文件锁，多进程下有竞态风险 |

---

## 四、重构方案

### 阶段一：前端模块拆分（优先级 P0，2-3 天）

**目标：将 `report-list.js` 拆成可维护的模块。**

**方案：引入 ES Modules + 轻量构建（esbuild 或 Vite）。**

```
audit-web/src/
├── main-report-list.js          # 入口：初始化 + 路由
├── modules/
│   ├── list-filter.js           # 筛选/排序/分页逻辑
│   ├── list-render.js           # 列表卡片渲染
│   ├── detail-view.js           # 详情面板（MD 渲染 + 章节导航）
│   ├── player.js                # YouTube 播放器 + 字幕同步
│   ├── heatmap.js               # 热力图 Canvas 绘制
│   ├── task-monitor.js          # SSE 任务流监控
│   ├── trash-manager.js         # 回收站 CRUD
│   ├── stage-results.js         # 阶段结果展开/收起
│   └── auth.js                  # 认证 UI（从 shared-ui 扩展）
├── shared/
│   ├── ui-utils.js              # 当前 shared-ui.js 内容
│   ├── score-utils.js           # 评分/等级/语义标签
│   ├── format.js                # fmtN, fmtDur, fmtDate, esc
│   └── icons.js                 # ICON_SVG 常量
```

**迁移策略：**
1. 用 esbuild 做 bundle（`esbuild src/main-report-list.js --bundle --outfile=report-list.bundle.js`）
2. HTML 只引用 bundle，保持零框架
3. 先按文件拆，再逐步消除全局变量

### 阶段二：消除 v1/v2 双轨（P0，0.5 天）

- 删除 `report-list.v2.js`、`report-list.v2.css`、`shared.v2.css`、`settings.v2.html`、`patterns.v2.html`、`pipeline-workflow.v2.html`
- 确认当前线上使用的是 v1 还是 v2，统一到一个版本

### 阶段三：API 接口标准化（P1，1-2 天）

```python
# 定义 API Schema（FastAPI / Pydantic）
class AnalyzeRequest(BaseModel):
    vid: str | None = None
    url: str | None = None
    text: str | None = None
    title: str | None = None
    source_type: Literal["url", "upload", "paste"] = "url"

class AnalyzeResponse(BaseModel):
    vid: str
    task_id: str
    status: Literal["queued", "running", "done", "failed"]
```

- 统一 `/api/analyze` 和 `/api/analyze-text` 为单一端点
- 加上 OpenAPI 文档

### 阶段四：后端 `llm_client.py` 拆分（P1，1 天）

```
lib/
├── llm/
│   ├── client.py          # 纯 HTTP 调用 + 重试
│   ├── prompt_loader.py   # Prompt 模板加载
│   ├── model_router.py    # 模型选择 + 候选链 + fallback
│   └── usage_tracker.py   # Token 用量统计
```

### 阶段五：Pipeline 阶段自动分发（P2，1 天）

当前阶段执行是 if/elif 链。改为注册表驱动：

```python
STAGE_HANDLERS = {
    "step0_translate": step0_translate,
    "step0_5":         step0_5_scene_tag,
    "step0_8":         step0_8_anchors,
    "step1_story":     step1_story,
    "step1_data":      step1_data,
    "step1_cover":     step_cover,
    "step1_ops":       step1_ops,
    "step3":           step3_distill,
    "step3_5":         step3_5_audit,
    "step3_6":         step3_6_autofix,
    "write_report":    write_report,
}

def run_stage(key, context):
    handler = STAGE_HANDLERS[key]
    return handler(context)
```

### 阶段六：Prompt 可定制化 UI（P2，2 天）

- 在设置页新增"分析规则"面板
- 读取 `prompts/` 目录的模板，展示可编辑区
- 保存时写入 `prompts/custom/` 覆盖层，pipeline 优先读 custom

### 阶段七：数据层升级（P3，按需）

- 短期：将 `manifest.json` 改为后端 API 返回（加分页、增量查询）
- 中期：引入 SQLite（`lib/db.py` 已存在，扩展使用）替代文件系统索引
- 长期：用户认证从 localStorage 迁移到后端 Session

---

## 五、优先级路线图

```
Week 1 ──────────────────────────────────────
  [P0] 前端模块拆分（report-list.js → 9 模块）
  [P0] 清理 v1/v2 双轨文件

Week 2 ──────────────────────────────────────
  [P1] API 接口标准化（合并端点 + Schema）
  [P1] llm_client.py 拆分

Week 3 ──────────────────────────────────────
  [P2] Pipeline 阶段自动分发
  [P2] Prompt 可定制化 UI

Week 4+ ─────────────────────────────────────
  [P3] 数据层升级（SQLite + API 分页）
  [P3] E2E 测试覆盖
```

---

## 六、立即可做的 Quick Wins

1. **删除 v2 残留文件**（5 分钟）—— 减少混淆
2. **将 `ICON_SVG` 从 `report-list.js` 提取到 `icons.js`**（10 分钟）—— 减 100 行
3. **将 `SEC_MAP`（章节分类正则表）提取到 `section-map.js`**（10 分钟）—— 减 80 行
4. **统一 `toast()` / `fmtN()` / `scoreGrade()` 等函数入口**（15 分钟）—— report-list.js 里的每个函数都先 `if (SharedUI && SharedUI.xxx)` 判断一遍，完全可以在文件顶部统一 alias

---

## 七、风险提示

| 风险 | 影响 | 缓解 |
|------|------|------|
| 引入构建工具后本地开发流程变化 | 中 | esbuild watch 模式，几乎零配置 |
| 拆分 report-list.js 过程中回归 Bug | 高 | 逐函数迁移 + 每次迁移后手动验证核心流程 |
| `run_manifest.json` 文件锁在多任务时竞态 | 低（当前单进程） | 中期迁移到 SQLite |

---

*本报告为一次性设计审计，建议按路线图分阶段执行，每阶段完成后验证不回归。*
