# 06 会话交接文档（2026-02-22）

新标签页接手时，先读这个文件。

## 当前状态：6模型热力图对比完成（czyd kimi F1=56% 最优）；下一步集成到 pipeline

## 已完成的事

### Step 1 发散分析（v9 最终版）
- **架构**：Gemini + GPT 并行跑，蒸馏时取各自优势板块
- **Gemini 取**：数据消化、观众画像、标题和开头
- **GPT 取**：整体感觉+内核路线、精彩段落、改法+ROI
- **提示词**：`prompt_test_step1.py` 中的 COMMON_PROMPT / GEMINI_PROMPT / GPT_PROMPT
- **正式文档**：`prompts/step1-final-v9.md`

### Step 3 蒸馏报告（v1）
- **架构**：Gemini 做蒸馏（表达自然），合并两份 Step 1 输出
- **提示词**：`prompt_test_step3.py` 中的 STEP3_PROMPT
- **关键约束**：精彩段落必须全部保留，一个不能丢
- **参数**：temperature=0.35, max_tokens=5000
- **正式文档**：`prompts/step3-distiller-draft.md`

### Step 2（已取消独立步骤）
- ROI 决策已融入 Step 1 的"需要改的地方+改法+ROI"章节
- 选题标签+好桥段提取待后续独立处理

### 字幕翻译（已通过）
- 已切到「二配台本」模式：音画同步 > 中文表达 > 场景理解
- 4 模型实测排序：**Gemini-3-Pro > GPT-5.3-Codex > Gemini-3-Flash > GPT-5.2**
- 脚本：`translate_subtitles.py`（支持 --model 切换、--compare 对比模式）

### 批量审计流水线（已完成）
- `pipeline.py`：URL 输入 → 自动入库 → 翻译 → Step1/2/3 → 报告
- `--file urls.txt` 批量模式，排队处理，进度输出
- `ingest.py`：YouTube URL/vid → 字幕 + meta + 热力图 → .sub_cache
- 原子写入 meta.json，f.result() 异常捕获，URL 格式全覆盖（9 种格式）

### 热力图校准（11视频，6模型对比）
- YouTube 热力图数据：yt-dlp heatmap 字段，100 个等分区间，value 0-1
- `heatmap_calibrate.py` / `prompt_test_heatmap.py`：模型预测精彩段落 vs YouTube 实际热力高峰
- **校准规则**：阈值 0.35 + 回溯匹配前推 45 秒 + 容忍度 ±15 秒
- **6 模型对比**（11 视频）：
  - `kimi` (czyd:25301)：F1=56%，命中=53%，覆盖=59% 🏆
  - `G-5-3-C` (mcfan Gemini)：F1=52%，命中=58%，覆盖=47%
  - `gemini-3.0-pro` (czyd:25301)：F1=49%，命中=66%，覆盖=40%（速度最快 16s）
  - `kimi-thinking` (czyd:25301)：F1=48%，命中=43%，覆盖=55%
  - `kimi-k2` (mcfan)：F1=44%，命中=46%，覆盖=43%
  - `coder-model`：F1=41%，命中=40%，覆盖=41%
- **czyd API**：`http://czyd.mcfun.tv:25301/v1`，key=见环境变量 `CZYD_API_KEY`
  - kimi 需要带实际 prompt 内容才能正常返回（短消息会返回空）
- **结论**：czyd kimi 综合最优（F1 最高 + 命中/覆盖均衡）

### 前端工作台（已上线）
- `report-list.html`：列表页（3 个视频卡片）+ 详情页（左右分栏工作台）
- **左侧**：YouTube iframe 播放器 + 热力图 Canvas（实际热力 + 预测叠加 + 点击跳转 + 播放位置线）+ 字幕面板（中文实时高亮跟随 + 点击跳转）
- **右侧**：封面分析 + 校准徽章（命中率/覆盖率/F1）+ 审计报告章节
- 时间戳点击 → player.seekTo() 联动
- `patterns.html`：好桥段知识库（14 个桥段，按模式/情绪/平铺三视图）

### 代码健壮性审计（已完成）
- pipeline.py：原子写入、异常捕获、重复导入修复
- ingest.py：超时处理、VTT 解析去标签去重、部分缓存状态处理
- build_patterns_db.py：章节匹配兼容多格式、JSON 异常处理
- report-list.html：esc() 防 XSS（含引号转义）、CSS 去重

## 下一步做什么

### 优先级 1：将 Kimi 模型集成到 pipeline
- Kimi K2 在热力图校准上 F1=52%，显著优于 coder-model 的 41%
- 考虑将精彩段落预测改用 Kimi，或双模型取交集/并集
- 需要验证 Kimi 在完整 pipeline（Step1→Step2→Step3）中的表现

### 优先级 2：多模型策略优化
- 验证不同模型组合对热力图命中率的影响
- 当前 coder-model 跑的方案A，试试 gpt-5.2 和 gemini 的表现

## 关键文件索引

| 文件 | 用途 |
|------|------|
| `pipeline.py` | 统一审计流水线入口 |
| `ingest.py` | YouTube 入库（字幕 + meta + 热力图） |
| `translate_subtitles.py` | 字幕翻译（二配台本模式） |
| `heatmap_calibrate.py` | 热力图校准（模型预测 vs YouTube 实际） |
| `build_frontend_assets.py` | 前端资源同步 |
| `build_patterns_db.py` | 好桥段知识库构建 |
| `llm_client.py` | LLM 调用共享模块 |
| `pipeline_guard.py` | 流水线配置（模型、路径、语言模式） |
| `audit-web-astro/src/pages/index.astro` | Astro 报告首页 |
| `audit-web-astro/src/pages/r/[vid].astro` | Astro 静态详情页 |
| `guidelines/05-backlog.md` | 完整待做清单 |

## 测试视频

| ID | 标题 | 时长 | 播放量 |
|----|------|------|--------|
| ZyVjEdcFSO0 | LEGO Video Game ARCADE | 12分 | 6.8M |
| -7AhPzV6yi8 | WARDENS vs. Most Secure House | 14分 | 17.4M |
| Dh5VQs0G37o | PREGNANT with ULTIMA TWINS | 19分 | 36.3M |

## 服务端口
- Web 前端：`127.0.0.1:4100`（`serve_settings.py`，默认静态根目录已切到 `audit-web-astro/dist`）

## 迭代历程简表

| 版本 | 核心改动 | 结论 |
|------|---------|------|
| v1 | 初版三轮提示词 | GPT精准但生硬，Gemini通俗但漏问题 |
| v2 | 两套模型特化提示词 | GPT捕获反派段落，但问题列9个太多 |
| v3 | 钝感约束 | 问题降到3-4个 |
| v3b | 传入视频时长 | Gemini不再用短视频标准 |
| v4 | 传入元数据+尊重市场 | 模型姿态从找茬变学习 |
| v5 | +内核路线+选题+桥段 | 全面但问题和改法拆开了 |
| v6 | 问题+改法+ROI合并 | 结构更清晰 |
| v7 | 中文翻译字幕 | 分析质量更稳 |
| v8 | 精彩类型扩展 | Gemini捕获率提升 |
| v9 | Gemini自省+心电图模式 | Gemini到天花板 |
| 最终 | 双模型并行+蒸馏合并 | Gemini画像+GPT改法 |
