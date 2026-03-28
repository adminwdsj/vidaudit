# 02-report-contract

## 目标
定义“Markdown 自动适配仪表盘”的最小契约，确保前端解析稳定。

## 结构契约（必须满足）
1) **视频块 H1**
格式：`# <title> (`<video_id>`)` 或 `# <title> (<video_id>)`

2) **分隔线**
报告块之间使用 `====`（70 个 `=`）或 `---` 分隔

3) **小节 H2**
必须使用 `##` 标注小节标题

4) **字幕来源块（必需）**
包含：
```
## 字幕来源
- 来源: <zh | source:default | source:en | source:legacy>
- 文件: <filename>
```

## 解析规则（v0）
- `H1` 作为视频卡片根节点
- `H2` 作为模块标题
- 模块映射（关键词匹配）：
  - 精彩段落/别动这些 → HighlightBlock
  - 最佳改法/推荐组合/锦上添花 → ActionBlock
  - 标题备选 → TitleBlock
  - 目标观众/数据解读/内核路线 → ContextBlock
- 未识别模块 → GenericBlock

## 容错规则
- 标题中 video_id 允许带反引号
- H2 标题允许变体（同义词匹配）
- 若缺少字幕来源块，Provenance 显示 Unknown

## 输出约束
- 自动适配不得改写原文，只做结构化展示
- Raw/Dashboard 必须内容一致
