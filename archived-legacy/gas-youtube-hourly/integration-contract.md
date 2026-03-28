# Google Sheets 对接契约（integration-contract）

该子项目对外的系统整合边界是 **Google Sheets 直连读取**。

## 1. 对接方式

- 外部系统读取同一份 Google Sheets（工作表：`Videos`、`MetricsHistory`、`TrendingPool`、`LateBloomers`）
- 不承诺额外 HTTP API 的稳定兼容（Web 页面仅用于展示）

## 2. 刷新机制与时效

- 刷新频率：每 30–60 分钟（可配置）
- 写入策略：
  - `Videos`：`snapshot_overwrite`（覆盖快照）
  - `MetricsHistory`：`append`（追加写入）
  - `TrendingPool`：`snapshot_overwrite`（覆盖快照）
  - `LateBloomers`：`snapshot_overwrite`（覆盖写入）

## 3. 表结构

### 3.1 Videos（最新快照）

| 列名 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `videoId` | string | YouTube 视频唯一标识（主键语义） | `dQw4w9WgXcQ` |
| `title` | string | 视频标题 | `Minecraft Hardcore Day 1` |
| `channelTitle` | string | 频道名 | `MyChannel` |
| `publishedAt` | string(ISO) | YouTube 发布时间 | `2026-02-26T08:22:00Z` |
| `description` | string | 描述（可能截断） | `...` |
| `thumbnailUrl` | string(URL) | 缩略图地址 | `https://i.ytimg.com/...` |
| `duration` | string(ISO8601) | 时长 | `PT12M33S` |
| `viewCount` | number | 播放量 | `183920` |
| `dailyViewIncrease` | number | 日增播放量（估算） | `1523` |
| `likeCount` | number | 点赞量 | `8201` |
| `commentCount` | number | 评论量 | `376` |
| `url` | string(URL) | 视频链接 | `https://www.youtube.com/watch?v=...` |
| `sources` | string(csv) | 来源标签，逗号分隔 | `minecraft,trending` |
| `category` | string | 分类标签 | `sandbox_minecraft`, `trending`, `mixed` |
| `regionRestricted` | string | 地区限制标记 | `blocked:CN,RU` 或 `allowed:US` |
| `membershipOnly` | string | 会员/付费标记 | `paid`, `subscription` |
| `restrictionNote` | string | 限制说明 | `blocked in CN,RU; licensed content` |
| `fetchedAt` | string(ISO) | 本轮抓取时间 | `2026-02-26T09:00:00Z` |

### 3.2 MetricsHistory（播放量历史）

| 列名 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `videoId` | string | YouTube 视频唯一标识 | `dQw4w9WgXcQ` |
| `publishedAt` | string(ISO) | YouTube 发布时间 | `2026-02-01T00:00:00Z` |
| `viewCount` | number | 播放量 | `183920` |
| `likeCount` | number | 点赞量 | `8201` |
| `commentCount` | number | 评论量 | `376` |
| `fetchedAt` | string(ISO) | 本次抓取时间 | `2026-02-26T09:00:00Z` |

### 3.3 TrendingPool（热门池）

| 列名 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `videoId` | string | YouTube 视频唯一标识 | `dQw4w9WgXcQ` |
| `title` | string | 视频标题 | `Minecraft Hardcore Day 1` |
| `channelTitle` | string | 频道名 | `MyChannel` |
| `publishedAt` | string(ISO) | YouTube 发布时间 | `2026-02-26T08:22:00Z` |
| `views_day` | number | 今日播放量（北京时区） | `15230` |
| `views_week` | number | 本周播放量（北京时区） | `89420` |
| `views_15d` | number | 15天播放量（北京时区） | `156000` |
| `views_month` | number | 本月播放量（北京时区） | `312000` |
| `growth_day` | number | 今日增速（(今日-昨日)/昨日） | `0.23` |
| `growth_week` | number | 本周增速（(本周-上周)/上周） | `0.45` |
| `sources` | string(csv) | 来源标签 | `minecraft,trending` |
| `category` | string | 分类标签 | `sandbox_minecraft` |
| `regionRestricted` | string | 地区限制标记 | `blocked:CN` |
| `membershipOnly` | string | 会员/付费标记 | `paid` |
| `url` | string(URL) | 视频链接 | `https://www.youtube.com/watch?v=...` |

### 3.4 LateBloomers（潜力视频）

| 列名 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `videoId` | string | YouTube 视频唯一标识 | `dQw4w9WgXcQ` |
| `title` | string | 视频标题 | `Minecraft Hardcore Day 1` |
| `channelTitle` | string | 频道名 | `MyChannel` |
| `publishedAt` | string(ISO) | YouTube 发布时间 | `2026-01-15T00:00:00Z` |
| `views_at_3d` | number | 发布3天时的播放量 | `1200` |
| `views_at_7d` | number | 发布7天时的播放量 | `3500` |
| `views_at_14d` | number | 发布14天时的播放量 | `8900` |
| `views_at_30d` | number | 发布30天时的播放量 | `45000` |
| `views_at_60d` | number | 发布60天时的播放量 | `156000` |
| `views_at_90d` | number | 发布90天时的播放量 | `520000` |
| `growthPattern` | string | 增长模式 | `30d-burst`, `90d-slow` |
| `url` | string(URL) | 视频链接 | `https://www.youtube.com/watch?v=...` |
| `fetchedAt` | string(ISO) | 计算时间 | `2026-02-26T02:00:00Z` |

## 4. 数据语义约定

### 4.1 sources（来源标签）

- `minecraft`：Minecraft 关键词搜索
- `roblox`：Roblox 关键词搜索
- `miniworld`：Mini World 关键词搜索
- `trending`：热门榜单 Most Popular

### 4.2 category（分类标签）

- `sandbox_minecraft`：Minecraft 专属
- `sandbox_roblox`：Roblox 专属
- `sandbox_miniworld`：Mini World 专属
- `trending`：仅来自热门榜单
- `mixed`：混合来源

### 4.3 regionRestricted（地区限制）

- `blocked:CN,RU`：在中国、俄罗斯被封锁
- `allowed:US`：仅在美国可用

### 4.4 membershipOnly（会员标记）

- `paid`：付费视频
- `subscription`：需要订阅

## 5. 外部系统读取建议

- 增量检测：优先比较 `fetchedAt` 是否变化
- 主键处理：以 `videoId` 为主键去重/更新
- 字段容错：`likeCount` / `commentCount` 可能为 0
- 时区：热门池时间基于北京时间（UTC+8）

## 6. 兼容性说明

- 若新增列，会尽量追加在尾部，不破坏已有列顺序
- 若变更不可兼容，会先更新本文件并标注版本变更

## 7. 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| 2.0 | 2026-02-26 | 新增 category、regionRestricted、membershipOnly、restrictionNote 列；新增 MetricsHistory、TrendingPool、LateBloomers 工作表 |
| 1.0 | - | 初始版本 |
