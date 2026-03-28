# UI 设计偏好 — 基于 Stitch 设计稿反馈

> 版本：v1 | 日期：2026-03-23
> 来源：Stitch 项目「极简工业仪表盘 (Vercel Style) - PRD」(ID: 487567378672731712)
> 用途：记录已确认的设计偏好，作为前端实现的参考标准

---

## 一、总体方向

深色模式为主力，浅色模式为辅。整体风格：**Vercel 式极简工业风**。
- 字体：Inter (标题/正文) + Space Grotesk (标签) + JetBrains Mono (等宽/数据)
- 圆角：几乎为零（0px ~ 2px），方正硬朗
- 间距：紧凑但有呼吸感，不拥挤也不浪费
- 强调色：深色模式用 `#00F2FF` 青色，浅色模式用 `#006a70` 深青色

---

## 二、各设计稿喜好点（已确认）

### 1. droid-dashboard — 列表/卡片网格

**喜欢的点：列表布局**

参考文件：`docs/设计稿/heatmap-detail-view/droid-dashboard.html`

具体偏好：
- **Kinetic Grid 卡片布局**：`grid-template-columns: repeat(auto-fill, minmax(320px, 1fr))`，卡片之间用 2px 间隙分隔
- 每张卡片：缩略图 + 标题 + 描述 + 底部元数据栏（时长、播放量、错误数）
- 缩略图右上角有状态标签（SSS/WNG/FLR）
- 左下角有 LIVE 指示灯 + 时间戳
- 渐变遮罩 `from-black/80 to-transparent` 让文字可读
- hover 时缩略图 `scale-105`，卡片背景变亮

适用页面：**审计列表页**

### 2. compare-dark — 对比矩阵

**喜欢的点：对比视图思路**
**改进建议：对比维度不够丰富，目前只能看到分数，需要更多维度**

参考文件：`docs/设计稿/heatmap-detail-view/compare-dark.html`

具体偏好：
- **固定左侧 Metric 列 + 横向滚动数据列**的矩阵布局
- 左侧固定列用 `sticky left-0` + 阴影分隔
- 每列顶部有缩略图 + 标题，下面逐行展示指标
- **Delta 高亮系统**：正向用 `delta-positive`（青色内阴影+边框），负向用 `delta-negative`（红色系）
- 指标既有数值又有 Delta 变化量
- 列 hover 时整列微亮 `bg-white/[0.02]`
- 侧边栏（auto-hide）自动收起，hover 展开 `w-[56px] hover:w-[240px]`

需要增强的地方：
- 增加更多对比维度：不只是分数，要有**节奏曲线对比**、**关键时刻对比**、**封面 A/B 对比**
- 支持逐段对比，不只是整体总分
- 可以展开某一行看详细的子指标

适用页面：**对比页**

### 3. audit-dashboard-dark — 仪表盘布局

**喜欢的点：菜单栏自动隐藏、右侧预览面板**

参考文件：`docs/设计稿/heatmap-detail-view/audit-dashboard-dark.html`

具体偏好：
- **侧边栏自动收起**：默认 56px 宽只显示图标，hover 时展开到 240px 显示文字
  ```css
  w-[56px] hover:w-[240px] transition-all duration-300 ease-in-out
  ```
- 展开时用 `opacity-0 group-hover:opacity-100` 渐显文字标签
- 背景用 `bg-[#050505]/80 backdrop-blur-xl` 毛玻璃效果
- **右侧 Quick Inspector 面板**（占 1/3 宽度）：
  - 视频缩略图 + 播放按钮
  - 留存率迷你柱状图
  - 关键错误日志列表
  - 底部"导出 PDF"操作按钮
- 左侧 2/3 是卡片网格，可滚动
- 顶部导航栏只有 40px 高，极度紧凑

适用页面：**全局布局框架**（侧边栏 + 主内容 + 预览面板）

### 4. audit-report-light — 浅色报告详情

**喜欢的点：色彩搭配、组件和排版**
**改进建议：左右栏的布局比例和尺寸有问题**

参考文件：`docs/设计稿/heatmap-detail-view/audit-report-light.html`

具体偏好：
- **色彩系统**（浅色模式标杆）：
  - 背景 `#050505` → 浅色应改为 `#fafafa ~ #ffffff`
  - 主色 `#006a70`（深青），强调且不刺眼
  - 警告色 `#854d0e`（深琥珀），在白底上对比度好
  - 边框 `#e4e4e7`（极浅灰），不抢视线
- **排版组件**：
  - 标题用 `border-l-4 border-primary pl-4` 左侧竖线强调
  - KPI sticky 头部（分数/覆盖率/问题数），滚动时固定可见
  - 报告正文是杂志式排版，`max-w-[800px]` 居中
  - 表格干净利落：`font-mono text-xs`，状态列用颜色区分
  - 右下角固定目录导航（On This Page）

需要改进的地方：
- 左侧面板（视频回放 + 锚点导航）占了 280px，太窄了，体验不好
- 右侧报告区域的宽度受限于左侧面板
- **建议**：左侧面板改成可折叠，或者放到报告正文上方

适用页面：**审计报告详情页**

### 5. variant-light — 浅色变体

**喜欢的点：排版思路和 UI 整体感**

参考文件：`docs/设计稿/heatmap-detail-view/variant-light.html`

具体偏好：
- 浅色模式的 token 系统很好：
  - `surface: #ffffff` → `surface-container: #f4f4f5` → `surface-container-high: #e4e4e7` 层级分明
  - 文字 `on-surface: #09090b`（近黑），`on-surface-variant: #3f3f46`（深灰辅助）
- 固定顶部导航 + 左侧永驻侧边栏的经典布局
- 排版节奏清晰：section 标题 → 正文段落 → 数据块 → 表格

适用页面：**浅色模式全局参考**

---

## 三、确认的设计模式

| 模式 | 来源 | 说明 |
|------|------|------|
| 自动收起侧边栏 | audit-dashboard-dark | 56px → 240px hover 展开 |
| 卡片网格列表 | droid-dashboard | auto-fill 320px 最小宽度 |
| 矩阵对比 | compare-dark | 固定左列 + 横向滚动 |
| 杂志式报告排版 | audit-report-light | 居中 800px + 左线标题 |
| 右侧预览面板 | audit-dashboard-dark | 1/3 宽度固定面板 |
| Delta 色彩编码 | compare-dark | 正向=青色，负向=红色 |
| KPI 吸顶条 | audit-report-light | sticky 顶部关键指标 |
| 状态标签系统 | droid-dashboard | SSS/WNG/FLR 三级 |

---

## 四、Design Token 汇总

### 深色模式 (Primary)

```css
--surface:                #0a0a0a ~ #0e0e0e
--surface-container-low:  #131313
--surface-container:      #1a1919 ~ #201f1f
--surface-container-high: #2a2a2a
--surface-container-highest: #353534
--primary:                #00F2FF (青色强调)
--secondary:              #FEB700 (黄色警告)
--error:                  #FF716C ~ #FFB4AB
--on-surface:             #FFFFFF ~ #E5E2E1
--on-surface-variant:     #AAAAAA ~ #B9CACB
--outline:                #767575 ~ #849495
--outline-variant:        #3a494b ~ #484847
--border-subtle:          #3a3a3a
```

### 浅色模式 (Secondary)

```css
--surface:                #FFFFFF
--surface-container-low:  #FAFAFA
--surface-container:      #F4F4F5
--surface-container-high: #E4E4E7
--surface-container-highest: #D4D4D8
--primary:                #006A70 (深青)
--secondary:              #854D0E (深琥珀)
--on-surface:             #09090B
--on-surface-variant:     #3F3F46
--outline:                #71717A
--outline-variant:        #E4E4E7
```

### 字体

```css
--font-headline: "Inter", sans-serif
--font-body:     "Inter", sans-serif
--font-label:    "Space Grotesk", sans-serif
--font-mono:     "JetBrains Mono", monospace
```

### 圆角

```css
--radius-default: 0px
--radius-lg:      0px ~ 2px
--radius-xl:      4px ~ 8px
--radius-full:    9999px (仅用于状态指示灯)
```
