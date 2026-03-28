# 05 后续待做清单（Backlog）

按优先级排序。每完成一项在前面打勾。

---

## 当前阶段：提示词打磨

- [x] Step 1 发散分析提示词（v9 最终版，已验证）
- [x] Step 3 蒸馏报告提示词（v1 已验证）
- [x] Step 2 ROI 决策提示词（v4 已验证，6组输出质量OK）
- [ ] 思考模式（thinking mode）调用验证（可选）

## ~~下一阶段~~已完成：Python 工作流优化

- [x] Python 串联完整流水线：翻译 → Step1 双模型并行 → Step2 双模型 → Step3 蒸馏
- [x] 输出：Markdown 报告 + `<!--meta:{...}-->`，落盘到 `docs/.sub_cache/<vid>.report.md`
- [x] 共享模块 `llm_client.py`（env加载、LLM调用、提示词模板渲染、元数据加载）
- [x] 统一入口 `pipeline.py`（单视频/多视频/--all）
- [x] pipeline.py 支持 URL 输入 + `--file urls.txt` 批量模式（自动调 ingest 入库）
- ~~工作流稳定后再考虑迁到 Rust~~ 暂不需要

## ~~当前阶段~~已完成：前端改造

- [x] 引入 marked.js（Markdown 渲染器）— report-auto.html 已使用
- [x] 时间戳自动识别 `[MM:SS]` → 可点击（视觉上是文本+下划线，不是按钮）
- [x] 新建 report-list.html 报告列表页（卡片式，评分/观众/改进点一目了然）
- [x] 报告列表页从 meta JSON + report meta 读取评分/状态
- [x] 同步脚本：build_frontend_assets.py 自动同步 .report.md 到 audit-web/reports/
- [x] 更新 index.html 入口页导航（审计报告为推荐入口）
- [x] 详情页改版为"视频分析工作台"：左右分栏（视频区 sticky + 报告区 scroll）
- [x] YouTube IFrame API 嵌入播放器 + 时间戳点击 seekTo 跳转
- [x] 热力图 Canvas 可视化（YouTube 实际热力 + 模型预测叠加 + 点击跳转 + 播放位置指示线）
- [x] 字幕面板：中文字幕实时高亮跟随播放进度 + 点击跳转
- [x] 校准徽章：命中率/覆盖率/F1 显示在报告头部
- [ ] 新报告走 Markdown 渲染，旧报告走原有 JSON 渲染（report-auto.html 适配单视频格式）

## 后续工程

- [x] 好桥段知识库
  - [x] 从 .report.md 自动提取好桥段（build_patterns_db.py）
  - [x] 输出 patterns.json（去重、归类、可检索）
  - [x] 前端 patterns.html（按模式/按情绪/平铺三视图，搜索过滤，来源视频链接）
  - [x] pipeline.py 产出报告后自动同步知识库
  - [ ] 向量库（Qdrant）或 SQLite 表（可选，当前 JSON 已够用）

- [x] 热力图校准
  - [x] YouTube 热力图数据获取（yt-dlp heatmap 字段，100 个等分区间，value 0-1）
  - [x] ingest.py 入库时自动保存热力图到 meta.json
  - [x] heatmap_calibrate.py：模型预测精彩段落 vs YouTube 实际热力高峰量化对比
  - [x] 前端热力图可视化（Canvas 绘制 + 预测叠加 + 点击跳转 + 播放位置指示线）
  - **当前基线**：命中率 18%、覆盖率 36%、F1 24%（3 个视频平均）
  - **核心发现**：模型挑的是"叙事转折点"，观众重播的是"情绪爆发点 + 结局揭晓"
  - [x] 优化提示词：区分"叙事关键点"和"观众重播热点"两个概念
    - 三方案对比：A-减噪prompt(F1=41%) > C-多模态storyboard(31%) > B-文本信号+LLM精排(27%)
    - 选定方案A：宁缺毋滥（3-5个高置信段落）+ 6种热力类型 + 必须扫描到结尾
    - F1 从 28% → 41%（提升 46%），WARDENS 覆盖率 100%
    - 纯字幕天花板约 40-50%，创作类视频（LEGO）需人工补充
  - [x] 扩大样本量（11 视频）+ 校准规则优化
    - 阈值 0.4→0.35，新增回溯匹配（前推45秒有高峰也算命中）
    - 11 视频 F1：旧规则 18% → 新规则 33%（+15pp）
    - 回溯命中（🔄）贡献显著：LEGO 0→44%、WARDENS 0→32%、DEMON KING 50→75%
    - 仍有 2 个视频 F1=0%（sEXJWhEIPk4、2C6omXxIcyE），需进一步分析
  - [ ] 继续优化：分析 F1=0% 的视频，找出失败原因

- [x] 批量审计流程
  - [x] pipeline.py 支持 URL 输入（自动调 ingest 入库）
  - [x] `--file urls.txt` 批量模式（每行一个 URL 或 vid）
  - [x] 排队处理 + 进度输出
  - [ ] 批量对比报告生成

- [ ] 多模型策略优化
  - 验证：Gemini 做 Step 1 + GPT 做 Step 2 + Gemini 做 Step 3 是否是最优组合
  - 或者全程用一个模型但用不同温度/思考模式

- [x] 代码健壮性审计
  - [x] pipeline.py：原子写入 meta.json、f.result() 异常捕获、re 重复导入修复
  - [x] ingest.py：TimeoutExpired/FileNotFoundError 处理、VTT 解析去标签去重、URL 格式全覆盖
  - [x] build_patterns_db.py：章节匹配兼容多种格式、JSON 解码异常处理
  - [x] report-list.html：esc() 补引号防 XSS、重复 CSS 清理

---

## 更新记录

| 日期 | 更新内容 |
|------|---------|
| 2026-02-17 | 创建，Step 1 完成后整理 |
| 2026-02-22 | 批量审计、热力图校准、详情页工作台改版、代码审计 |
| 2026-02-23 | 热力图提示词优化完成（F1 24%→41%），方案A胜出 |
