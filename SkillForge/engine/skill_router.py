"""风格匹配器。

现在先走“规则优先，AI 兜底”。
原因很简单：
- 已知风格（像 Maizen）其实有很强的频道名和角色名信号
- 这些信号直接命中时，用规则比让 AI 瞎猜更稳
- 规则不够时，再让 AI 补一刀
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable

from engine.llm_client import chat
from engine.skill_loader import list_skills, load_skill


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _keyword_hits(text: str, keywords: Iterable[str]) -> list[str]:
    hay = _normalize(text)
    hits: list[str] = []
    for kw in keywords or []:
        key = _normalize(str(kw or ""))
        if key and key in hay:
            hits.append(str(kw))
    return hits


def _score_skill(skill: dict, *, title: str, channel: str, text_preview: str) -> tuple[int, list[str]]:
    routing = skill.get("routing", {}) if isinstance(skill.get("routing"), dict) else {}
    profile = skill.get("profile", {}) if isinstance(skill.get("profile"), dict) else {}

    score = 0
    reasons: list[str] = []

    channel_hits = _keyword_hits(channel, routing.get("channel_keywords", []))
    if channel_hits:
        score += 12 + max(0, len(channel_hits) - 1) * 3
        reasons.append(f"频道命中 {', '.join(channel_hits[:3])}")

    title_hits = _keyword_hits(title, routing.get("title_keywords", []))
    if title_hits:
        score += min(12, len(title_hits) * 4)
        reasons.append(f"标题命中 {', '.join(title_hits[:4])}")

    text_hits = _keyword_hits(text_preview, routing.get("text_keywords", []))
    if text_hits:
        score += min(10, len(text_hits) * 2)
        reasons.append(f"正文命中 {', '.join(text_hits[:4])}")

    # 双人角色名这种强信号单独抬权重
    hay = _normalize(" ".join([title, channel, text_preview]))
    if "jj" in hay and "mikey" in hay:
        style_tags = [str(x).lower() for x in profile.get("style_tags", [])]
        skill_id = str(skill.get("meta", {}).get("id", "")).lower()
        if "maizen" in skill_id or "maizen" in style_tags:
            score += 8
            reasons.append("JJ + Mikey 双人信号很强")

    return score, reasons


def _ai_route(active_skills: list[dict], *, title: str, channel: str, text_preview: str, duration: float) -> dict:
    skill_lines = []
    for skill in active_skills:
        profile = skill.get("profile", {}) if isinstance(skill.get("profile"), dict) else {}
        meta = skill.get("meta", {}) if isinstance(skill.get("meta"), dict) else {}
        skill_lines.append(
            f"- {meta.get('id', '')}: {meta.get('name', '')} | 内容类型: {profile.get('content_type', '未知')} | 风格标签: {', '.join(profile.get('style_tags', []))}"
        )

    prompt = f"""你是 SkillForge 的风格路由专家。根据输入内容，帮我从下面的知识包里选最贴近的一个。

输入信息：
- 标题：{title}
- 频道：{channel}
- 时长：{duration} 秒
- 正文预览：{text_preview[:500]}

候选知识包：
{chr(10).join(skill_lines)}

只返回 JSON：
{{
  "skill_id": "知识包ID或_base",
  "confidence": "high/medium/low",
  "reason": "一句话说明你为什么这么选"
}}

如果没有明显贴合的，就返回 _base。
不要写 JSON 以外的任何话。"""

    resp = chat(
        [
            {"role": "system", "content": "你专门做风格归类，先看证据再下结论。"},
            {"role": "user", "content": prompt},
        ],
        stage="story",
        temperature=0.1,
        max_tokens=300,
        retries=2,
        timeout=180,
    )
    text = resp.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    payload = json.loads(text)
    return {
        "skill_id": payload.get("skill_id", "_base"),
        "confidence": payload.get("confidence", "low"),
        "reason": payload.get("reason", "AI 没给出原因"),
    }


def route_skill(*, title: str = "", channel: str = "", text_preview: str = "", duration: float = 0, force_skill: str = "") -> dict:
    """给内容挑最合适的知识包。"""
    if force_skill:
        return {"skill_id": force_skill, "confidence": "manual", "reason": "用户手动指定"}

    available = list_skills()
    active_skill_defs = []
    for item in available:
        if item.get("status") != "active":
            continue
        skill_id = str(item.get("id") or "")
        if not skill_id or skill_id == "_base":
            continue
        try:
            active_skill_defs.append(load_skill(skill_id))
        except Exception:
            continue

    if not active_skill_defs:
        return {"skill_id": "_base", "confidence": "fallback", "reason": "没有可用的专用知识包，先用通用分析"}

    ranked: list[tuple[int, dict, list[str]]] = []
    for skill in active_skill_defs:
        score, reasons = _score_skill(skill, title=title, channel=channel, text_preview=text_preview)
        ranked.append((score, skill, reasons))
    ranked.sort(key=lambda item: item[0], reverse=True)

    best_score, best_skill, best_reasons = ranked[0]
    second_score = ranked[1][0] if len(ranked) > 1 else -1
    best_id = str(best_skill.get("meta", {}).get("id", "_base"))

    if best_score >= 10 and best_score >= second_score + 3:
        return {
            "skill_id": best_id,
            "confidence": "high",
            "reason": "；".join(best_reasons) or "规则命中最强",
        }

    if best_score > 0 and second_score <= 0:
        return {
            "skill_id": best_id,
            "confidence": "medium",
            "reason": "；".join(best_reasons) or "规则初步命中",
        }

    try:
        ai_result = _ai_route(active_skill_defs, title=title, channel=channel, text_preview=text_preview, duration=duration)
        if ai_result.get("skill_id") and ai_result["skill_id"] != "_base":
            return ai_result
    except Exception as exc:
        if best_score > 0:
            return {
                "skill_id": best_id,
                "confidence": "fallback",
                "reason": f"AI 路由没走通，先按规则命中：{'；'.join(best_reasons) or str(exc)}",
            }
        return {"skill_id": "_base", "confidence": "fallback", "reason": f"AI 路由失败：{exc}"}

    if best_score > 0:
        return {
            "skill_id": best_id,
            "confidence": "fallback",
            "reason": "AI 没挑出更明确的风格，先按规则最像的来",
        }
    return {"skill_id": "_base", "confidence": "fallback", "reason": "暂时看不出明显风格，先用通用分析"}
