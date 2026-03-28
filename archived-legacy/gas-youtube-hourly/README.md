# gas-youtube-hourly

Google Apps Script 子项目：每 30–60 分钟抓取 YouTube 视频（Minecraft / Roblox / Miniworld / Trending），去重后写入 Google Sheets，并在单页展示。支持热门池、潜力挖掘功能。

## 1. 功能说明

### 1.1 抓取（每 30–60 分钟）

- `Minecraft` 搜索 50 条
- `Roblox` 搜索 50 条
- `Mini World` 搜索 50 条
- 当地热门 `Most Popular` 50 条
- 以 `videoId` 去重后，批量拉取元信息并写入 `Videos` 表
- 覆盖写入（快照模式）：每次仅保留最新一轮抓取结果

### 1.2 数据增强

- **Shorts 过滤**：自动排除时长 ≤180s 或标题含 #shorts 的视频
- **分类标签**：自动推导 category（sandbox_minecraft / sandbox_roblox / sandbox_miniworld / trending / mixed）
- **地区限制标记**：解析 regionRestriction，显示 blocked/allowed 地区
- **会员/付费标记**：识别 paid、subscription 视频
- **限制说明**：生成人类可读的限制描述

### 1.3 历史存储

- **MetricsHistory**：每次抓取后追加播放量到历史表（append-only）
- 用于后续热门池计算和潜力挖掘

### 1.4 热门池（每日更新）

- **TrendingPool**：按北京时区（UTC+8）计算日/周/15天/月播放量
- 支持播放量排序和增速排序
- 便于选材团队快速找到当前热门视频

### 1.5 潜力挖掘（每周更新）

- **LateBloomers**：计算 3/7/14/30/60/90 天多节点播放量
- 筛选「低基数高增长」的视频
- 识别 90天慢热型爆发视频
- 便于版权团队发现潜力内容

### 1.6 Web 展示

- 提供 Web App 页面：筛选来源、排序、关键字搜索
- 支持热门池和潜力视频 Tab 切换

## 2. 文件结构

- `Code.gs`：抓取逻辑、写表逻辑、触发器逻辑、页面接口
- `index.html`：展示页面
- `integration-contract.md`：对接契约（供外部系统读取 Google Sheets）
- `README.md`：使用说明

## 3. 配置项（Code.gs）

`CONFIG` 内关键项：

- `REGION_CODE`：热门视频地区（如 `US`、`JP`、`TW`）
- `SOURCES`：来源清单（minecraft / roblox / miniworld / trending）
- `WRITE_MODE`：固定为 `snapshot_overwrite`
- `DEFAULT_SORT`：默认 `viewCountDesc`
- `SHORTS_MAX_SECONDS`：Shorts 判定时长（默认 180 秒）

## 4. 必需密钥配置

在 Apps Script 项目中设置 Script Properties：

- Key: `YOUTUBE_API: 你的 YouTube Data API v3 Key

路径：

- Apps Script 编辑器 -> Project Settings -> Script properties_KEY`
- Value -> Add script property

## 5. 工作表说明

| 工作表 | 用途 | 写入策略 |
|--------|------|----------|
| `Videos` | 最新视频快照 | 覆盖写入 |
| `MetricsHistory` | 播放量历史 | 追加写入 |
| `TrendingPool` | 热门池 | 覆盖写入 |
| `LateBloomers` | 潜力视频 | 覆盖写入 |

## 6. 初始化与触发器

### 6.1 首次一键初始化（推荐）

执行函数：`setupHourlyTriggerAndRunNow()`

作用：

1. 删除已有 `runHourlySync` 触发器（幂等）
2. 创建每小时触发器（可改为 30 分钟）
3. 立即执行一次抓取，验证全链路

### 6.2 热门池每日更新触发器（可选）

执行函数：`runDailyTrendingPoolUpdate()`

作用：

- 每日计算热门池数据
- 可通过 `setupDailyTrendingPoolTrigger()` 创建每日触发器

### 6.3 潜力挖掘每周触发器（可选）

执行函数：`setupWeeklyPotentialMiningTrigger()`

作用：

- 每周一凌晨执行潜力挖掘
- 识别慢热型爆发视频

### 6.4 手动执行

| 函数 | 作用 |
|------|------|
| `runHourlySync()` | 立即抓取并写入 Videos + MetricsHistory |
| `runDailyTrendingPoolUpdate()` | 立即更新热门池 |
| `runWeeklyPotentialMining()` | 立即执行潜力挖掘 |

## 7. Web App 部署

1. 确保脚本绑定在目标 Google Sheet（包含 `Videos` 表）
2. Apps Script -> Deploy -> New deployment
3. 选择类型 `Web app`
4. Execute as: `Me`
5. Who has access: 按需选择（测试可 `Anyone with the link`）
6. 部署后访问 URL，即可查看页面

## 8. API 接口

| 函数 | 返回 | 说明 |
|------|------|------|
| `getVideos()` | `{fetchedAt, count, videos}` | 获取 Videos 列表 |
| `getTrendingPool()` | `{count, videos}` | 获取热门池 |
| `getLateBloomers()` | `{count, videos}` | 获取潜力视频 |

## 9. 验收清单

- [ ] 能成功执行 `runHourlySync()`
- [ ] `Videos` 表有新增的 category、regionRestricted、membershipOnly、restrictionNote 列
- [ ] `MetricsHistory` 表正确追加播放量历史
- [ ] `TrendingPool` 能按北京时区计算日/周/15天/月播放量
- [ ] `LateBloomers` 能识别多节点（3/7/14/30/60/90天）爆发视频
- [ ] 每小时/每天/每周触发器存在且仅 1 个
- [ ] 前端代码中不包含 API Key

## 10. 常见问题排查

- 报错 `Missing script property YOUTUBE_API_KEY`
  - 说明未设置脚本属性或 key 为空
- 报错 YouTube API 4xx/5xx
  - 检查 key、配额、`REGION_CODE`
- TrendingPool / LateBloomers 无数据
  - 需要先运行几次 `runHourlySync()` 积累历史数据
  - 查看 Execution Log 中的错误信息
