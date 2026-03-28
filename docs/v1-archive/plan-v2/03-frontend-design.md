# 03-frontend-design

## 信息架构
- 顶部：Subtitle Provenance Bar（模式/来源/门禁/诊断）
- 主区：Dashboard 视图（结构化卡片）
- 右侧：关键行动卡（最佳改法/推荐组合）
- 底部：Raw Markdown 切换

## 视觉原则
- 高信息密度但不拥挤
- 关键动作块（最佳改法/推荐组合）高对比强调
- 观众/数据/内核路线为背景信息，降低视觉权重

## 交互
- 视频切换：Tab
- 视图切换：Dashboard / Raw
- Meta 抽屉：点击“诊断”按钮展开

## 组件
1) ProvenanceBar
2) ReportTabs
3) SectionCard
4) HighlightList
5) ActionList
6) MetaDrawer

## 字体与布局
- 使用现有 `audit-web` 设计基调（轻量、易读）
- 不引入新字体库
