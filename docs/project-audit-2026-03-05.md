# 项目审计报告 — AI 剧本审计系统
> 日期: 2026-03-05 | 审计人: Claude Opus 4.6

## 一、项目概览

YouTube 视频脚本审计系统，面向 6-12 岁儿童向 MC/Roblox 频道。
核心流程：字幕提取 → 翻译 → 三角架构分析（编剧+数据+运营） → 蒸馏报告 → 封面评级 → 自审 → Web UI 展示。

| 组件 | 文件 | 行数 | 说明 |
|------|------|------|------|
| 管线主体 | `pipeline.py` | 1385 | 全流程编排，step0→step1→step2→step3→cover→audit |
| LLM 客户端 | `lib/llm_client.py` | 623 | API 调用、提示词加载、模型路由、元数据管理 |
| 翻译模块 | `lib/translate_subtitles.py` | 620 | 字幕翻译（分块+润色） |
| 管线守卫 | `lib/pipeline_guard.py` | 206 | 输入校验、字幕完整性检查 |
| 数据摄入 | `ingest.py` | 325 | yt-dlp 下载字幕+元数据 |
| 封面重跑 | `scripts/rerun_cover_coder.py` | 646 | 独立封面评级（含 PIL+瀑布式评分） |
| Web 服务 | `serve_settings.py` | 908 | HTTP 服务器+任务队列+SSE 推送 |
| 前端 | `audit-web/` | ~5000 | 报告列表、设置页、管线工作流页 |

## 二、模型配置现状（model-settings.json）

| 阶段 | 当前模型 | 端点 | 状态 |
|------|---------|------|------|
| translate | `gemini-3-flash` | mcfan | ❌ 已不可用 |
| step1_a（编剧） | `gpt-oss-120b-medium` | mcfan | ✅ |
| step1_b（数据） | `gemini-3-flash` | mcfan | ❌ 已不可用 |
| ops（运营） | `openai/gpt-oss-120b` | mcfan | ✅ |
| step3（蒸馏） | `gemini-3-flash` | mcfan | ❌ 已不可用 |
| cover（封面） | `gemini-3-flash` | mcfan | ❌ 已不可用（重跑脚本用 gpt-5.2 覆盖） |
| audit（自审） | `gpt-5.3-codex` | mcfan | ✅ |

**gemini-3-flash 出现 4 次，全部需要替换为 `nv/gpt-oss-120b`。**

## 三、已发现 Bug 清单

### P0 — 阻塞上线

| # | Bug | 位置 | 影响 | 修复方案 |
|---|-----|------|------|----------|
| 1 | **gemini-3-flash 已不可用** | `model-settings.json` 行 16/24/32/36 | 管线 4 个阶段全部会失败 | 替换为 `nv/gpt-oss-120b` |
| 2 | **前端模型列表含 gemini-3-flash** | `settings.html:148`, `pipeline-workflow.html:261` | 用户可选到不可用模型 | 替换/移除 |
| 3 | **pipeline.py 封面 PIL 用硬编码阈值** | `pipeline.py:918` `_format_structural_metrics_for_cover()` | 不读 red_lines.json 的 per-profile 阈值，与 rerun_cover_coder.py 不一致 | 同步为 per-profile 版本 |
| 4 | **pipeline.py 封面无瀑布评分** | `pipeline.py:937` `step_cover()` | 生产管线跑封面时不走 `waterfall_grade()`，只有 rerun 脚本走 | 在 step_cover 末尾加 waterfall_grade 调用 |

### P1 — 影响质量

| # | Bug | 位置 | 影响 | 修复方案 |
|---|-----|------|------|----------|
| 5 | **Pillow `getdata()` 已废弃** | `rerun_cover_coder.py:208-209`, `pipeline.py:897` | Pillow 14 (2027-10) 移除后会崩溃 | 改为 `list(img.getdata())` → `list(img.get_flattened_data())` |
| 6 | **PIL 异常静默吞掉** | `rerun_cover_coder.py:251`, `pipeline.py` | Pillow 未装/网络失败时 PIL 层完全失效，无任何日志 | 加 `except Exception as e: print(f"PIL warning: {e}")` |
| 7 | **翻译提示词无 nv/gpt-oss-120b 专属目录** | `prompts/translate/` | 翻译阶段会 fallback 到通用提示词，可能质量下降 | 创建 `prompts/translate/nv/gpt-oss-120b/` 或复用 `gpt-5.2` 目录 |

### P2 — 优化项

| # | 问题 | 位置 | 建议 |
|---|------|------|------|
| 8 | SSL workaround 散落多处 | `rerun_cover_coder.py:25-30` | 统一到 `lib/llm_client.py` 顶部 |
| 9 | `_thumbnail_metrics()` 重复实现 | `rerun_cover_coder.py:196` + `pipeline.py:889` | 提取到 `lib/` 共享 |
| 10 | 前端 `report-list.js` 评分正则已修复但 `report-list.v2.js` 未同步 | `audit-web/` | 检查 v2 版本是否也需要修 |
| 11 | presets 中仍引用 gemini-3-flash | `model-settings.json:50-91` | 更新 presets |

