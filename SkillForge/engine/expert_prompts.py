"""SkillForge 多专家提示词工厂。

别把所有活都塞给一个 AI。
这里把不同专家要看的重点拆开：
- 剧情专家：看哪里会嗨、哪里会冷
- 诊断专家：抓最强点和最大问题
- 评分专家：按知识包尺子打分
- 改稿专家：把能改的地方说清楚
- 总编专家：最后把东西整理成能给同事看的正文
"""
from __future__ import annotations

import json
from textwrap import dedent


def _fmt_list(items: list[str], fallback: str = "暂无") -> str:
    clean = [str(item).strip() for item in items or [] if str(item).strip()]
    if not clean:
        return f"- {fallback}"
    return "\n".join(f"- {item}" for item in clean)


def _skill_block(skill: dict) -> str:
    meta = skill.get("meta", {}) if isinstance(skill.get("meta"), dict) else {}
    profile = skill.get("profile", {}) if isinstance(skill.get("profile"), dict) else {}
    playbook = skill.get("playbook", {}) if isinstance(skill.get("playbook"), dict) else {}
    routing = skill.get("routing", {}) if isinstance(skill.get("routing"), dict) else {}

    return dedent(
        f"""
        【当前知识包】
        - 名字：{meta.get('name', meta.get('id', '通用分析'))}
        - ID：{meta.get('id', '_base')}
        - 内容类型：{profile.get('content_type', '通用内容')}
        - 典型时长：{profile.get('typical_duration', '不限')}
        - 风格标签：{', '.join(profile.get('style_tags', [])) or '暂无'}
        - 叙事模式：{profile.get('narrative_pattern', '暂无')}
        - 开场打法：{profile.get('hook_pattern', '暂无')}
        - 节奏特征：{profile.get('pacing', '暂无')}

        【这个知识包的经验画像】
        { _fmt_list(profile.get('signature_traits', []), '暂无特征画像') }

        【这个知识包常用打法】
        开场常用：
        { _fmt_list(playbook.get('openings', []), '暂无') }

        中段常用：
        { _fmt_list(playbook.get('bridge_patterns', []), '暂无') }

        高光常用：
        { _fmt_list(playbook.get('payoff_patterns', []), '暂无') }

        常见爽点：
        { _fmt_list(playbook.get('hot_triggers', []), '暂无') }

        常见翻车点：
        { _fmt_list(playbook.get('common_failures', []), '暂无') }

        路由提示词：
        频道关键词：{', '.join(routing.get('channel_keywords', [])) or '暂无'}
        标题关键词：{', '.join(routing.get('title_keywords', [])) or '暂无'}
        正文关键词：{', '.join(routing.get('text_keywords', [])) or '暂无'}
        """
    ).strip()


def _input_block(context: dict) -> str:
    source_type = context.get("source_type", "text")
    if source_type in ("text", "script_file"):
        extra = "这是脚本/文字，不是成片。你要做的是预测观众体验，不要假装看过真实热力图。没有时间戳时，允许你用 [S1-S2] 这种段落编号。"
    elif source_type == "youtube":
        extra = "这是成片或公开视频。你主要根据字幕、标题、频道和元数据做判断。除非材料里真的给了热力图，否则不要装作看过真实热力图。"
    elif source_type == "video_file":
        extra = "这是本地视频输入。当前可能只有转写文本或部分素材，别装作已经看到了完整画面。"
    elif source_type == "image_file":
        extra = "这是封面图片输入。别装作看过正文。重点看点击冲动、信息是否一眼能懂。"
    else:
        extra = "按当前拿到的材料来分析，别脑补没给你的证据。"

    return dedent(
        f"""
        【输入材料】
        - 输入类型：{source_type}
        - 标题：{context.get('title', '')}
        - 频道：{context.get('channel', '')}
        - 时长：{context.get('duration', 0)} 秒
        - 元数据：{context.get('meta', {}) or '暂无'}
        - 正文/字幕：
        {context.get('text', '')[:12000] or '[暂无正文]'}

        【重要限制】
        - {extra}
        - 只基于手头材料说话，别发明额外事实。
        - 说人话，别写论文腔。
        """
    ).strip()


def build_story_prompt(skill: dict, context: dict) -> str:
    return dedent(
        f"""
        你现在是“剧情专家 + 小朋友脑内模拟器”。
        你的任务不是打分，而是判断：哪里会让目标观众兴奋，哪里会冷，哪里会被记住。

        {_skill_block(skill)}

        {_input_block(context)}

        【你的输出目标】
        帮团队先把“观众体验地图”画出来。重点不是文学结构，而是：
        - 观众为什么会继续看
        - 哪里开始掉耐心
        - 哪个桥段最有记忆点
        - 这条内容到底在卖什么

        【输出格式】
        直接输出 Markdown，严格包含下面这些一级标题：

        ## 目标观众判断
        - 目标观众：
        - 他们最在乎的东西：
        - 他们最容易划走的原因：

        ## 一句话卖点
        - 一句话卖点：

        ## 逐段爽感地图
        每一段都要写：
        - 发生了什么：
        - 爽感等级：嗨 / 平 / 冷
        - 触发器：
        - 脑内OS：
        - 判断：

        ## 记忆锚点
        选 3-5 个最可能被记住或被传播的点。

        ## 冷场预警
        只写真正危险的地方，别凑数。

        ## 回报节奏诊断
        固定写：
        - 爽点大概集中在：
        - 最长无明显回报间隔：
        - 节奏判断：紧 / 中等 / 松
        - 一句话结论：

        直接输出正文，不要写“好的”或“以下是分析”。
        """
    ).strip()


def build_diagnosis_prompt(skill: dict, context: dict, story_report: str) -> str:
    return dedent(
        f"""
        你现在是“诊断专家”。
        你的任务是：根据剧情专家的观察，把这条内容最强的地方和最伤的地方抓出来。
        你不是来重新复述材料的，而是来下判断：
        - 这条内容主要是题目强、执行弱？
        - 还是题目一般，但做法还行？
        - 还是两边都强？

        {_skill_block(skill)}

        {_input_block(context)}

        【剧情专家材料】
        {story_report}

        【输出格式】
        直接输出 Markdown，严格包含下面这些一级标题：

        ## 总判断
        - 核心判断：前提问题 / 执行问题 / 混合问题
        - 一句话结论：

        ## 最强点
        - 最强点：
        - 证据：
        - 为什么它值钱：

        ## 最大问题
        - 最大问题：
        - 证据：
        - 为什么它最伤：

        ## 关键亮点
        至少 2 个，最多 3 个。每个亮点都要写：
        - 亮点名：
        - 证据：
        - 为什么有效：
        - 适合复用在：

        ## 关键问题
        至少 2 个，最多 3 个。每个问题都要写：
        - 问题名：
        - 类型：策划层 / 执行层
        - 证据：
        - 根因：
        - 该怎么改：

        ## 只改一件事
        - 改哪里：
        - 怎么改：
        - 为什么这件事优先级最高：

        直接输出正文，不要打分，不要写套话。
        """
    ).strip()


def build_scoring_prompt(skill: dict, context: dict, story_report: str, diagnosis_report: str) -> str:
    dims = skill.get("dimensions", []) or []
    dims_desc = "\n".join(
        f"- {item.get('key')} | {item.get('label')} | {item.get('description', '')} | 好的表现: {item.get('good_signal', '')} | 差的表现: {item.get('bad_signal', '')}"
        for item in dims
    )
    dim_keys = [item.get("key") for item in dims if item.get("key")]
    skeleton = {
        "dimensions": [
            {"key": key, "score": 7, "evidence": "一句证据", "comment": "一句点评"}
            for key in dim_keys
        ],
        "highlights": ["亮点1", "亮点2"],
        "issues": ["问题1", "问题2"],
        "suggestions": ["建议1", "建议2"],
        "one_liner": "一句话总结"
    }

    return dedent(
        f"""
        你现在是“评分专家”。
        你要按知识包自己的尺子来打分，不要发明新维度。

        {_skill_block(skill)}

        {_input_block(context)}

        【剧情专家材料】
        {story_report}

        【诊断专家材料】
        {diagnosis_report}

        【打分维度】
        {dims_desc}

        【规则】
        - 每个维度都必须给分
        - 分数范围 1-10
        - evidence 必须是一句具体证据
        - comment 必须是一句人话点评
        - highlights / issues / suggestions 各给 2-4 条
        - 你只负责维度分和摘要，不要自己算总分，我后端会算

        【输出格式】
        只返回 JSON，不要其他话。格式必须像下面这样：
        {json.dumps(skeleton, ensure_ascii=False, indent=2)}
        """
    ).strip()


def build_rewrite_prompt(skill: dict, context: dict, diagnosis_report: str, scoring_payload: dict) -> str:
    score_text = json.dumps(scoring_payload, ensure_ascii=False, indent=2)
    source_type = context.get("source_type", "text")
    mode_hint = "如果这是脚本/文字，就给改稿动作；如果这是成片，就给改剪辑/改结构动作。"
    if source_type == "youtube":
        mode_hint = "这是成片分析。重点给剪辑、段落顺序、桥段补强、封面兑现这些动作，不要假装能重拍全部。"

    skeleton = {
        "script_fixes": [
            {
                "location": "[S1-S2] 或 [00:00-00:20]",
                "problem": "这里最大的问题",
                "fix": "具体该怎么改",
                "why": "改了以后会发生什么变化"
            }
        ],
        "rewrite_outline": ["动作1", "动作2", "动作3"],
        "rewrite_sample": "只给一小段示例，不要整篇重写"
    }

    return dedent(
        f"""
        你现在是“改稿专家”。
        你的职责不是空泛提建议，而是把改法说到能直接动手。

        {_skill_block(skill)}

        {_input_block(context)}

        【诊断专家材料】
        {diagnosis_report}

        【评分摘要】
        {score_text}

        【要求】
        - {mode_hint}
        - 只挑最值钱的 3-6 个改动
        - fix 一定要具体到“删哪里、挪哪里、补什么、提前什么”
        - rewrite_sample 只写最值得改的那一小段，不要整篇重写

        【输出格式】
        只返回 JSON，不要其他话。格式像这样：
        {json.dumps(skeleton, ensure_ascii=False, indent=2)}
        """
    ).strip()


def build_editor_prompt(
    skill: dict,
    context: dict,
    story_report: str,
    diagnosis_report: str,
    scoring_payload: dict,
    scores: dict,
    rewrite_payload: dict,
) -> str:
    dims_rows = []
    for item in scores.get("dimensions", []):
        dims_rows.append(
            f"| {item.get('label', item.get('key', ''))} | {item.get('score', '')} | {item.get('evidence', '')} | {item.get('comment', '')} |"
        )
    dims_table = "\n".join([
        "| 维度 | 分数 | 证据/内容 | 点评 |",
        "|------|------|-----------|------|",
        *dims_rows,
    ])

    return dedent(
        f"""
        你现在是“总编专家”。
        你的任务不是重新分析，而是把前面几位专家的材料整理成一份真正能给同事看的正文。

        {_skill_block(skill)}

        {_input_block(context)}

        【已经确定的分数】
        - 总分：{scores.get('total_score', '')}
        - 评级：{scores.get('grade', '')}
        - 维度表：
        {dims_table}

        【剧情专家材料】
        {story_report}

        【诊断专家材料】
        {diagnosis_report}

        【评分摘要】
        {json.dumps(scoring_payload, ensure_ascii=False, indent=2)}

        【改稿专家材料】
        {json.dumps(rewrite_payload, ensure_ascii=False, indent=2)}

        【写作要求】
        - 先结论，再解释
        - 用大白话
        - 每条建议都要能落地
        - 保留证据，不要空话
        - 不要再发明新评分体系
        - 这份正文是写给内容同事看的，不是写给模型看的

        【输出格式】
        直接输出 Markdown，一级标题必须按下面顺序来：

        ## 总评总览
        先写 2-4 句总评，再放一张 Markdown 表格。

        ## 快速定位
        这里要写：
        - 内容评级 + 一句话定位
        - 目标受众
        - 这类观众最想得到什么
        - 核心建议（最多 3 条）

        ## 故事速览
        用 5-8 句话把这条内容讲清楚。

        ## 故事线 × 观众体验
        这里必须输出一张表：
        | 时间/段落 | 标签 | 发生了什么 | 观众体验 | 说明 |

        ## 亮点深拆
        只挑最值钱的 2-3 个亮点。

        ## 问题诊断
        只挑最关键的 1-3 个问题。每个问题都要写现象、根因、改法、预期效果。

        ## 如果只改一件事
        只选 ROI 最高的一件事，写改前、改后、可能副作用、一句话结论。

        ## 可复用的认知
        提炼 2-3 条可迁移的原则。

        ## 改稿动作
        把改稿专家给的动作整理成最清晰的执行清单。

        ## 延伸参考
        这里可以放标题备选、桥段参考、下一步试法。

        直接输出最终正文，不要写“以下是报告”。
        """
    ).strip()
