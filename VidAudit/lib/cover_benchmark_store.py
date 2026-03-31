"""封面标杆库：为 v10.5 提供极简 benchmark 注入。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

try:
    from lib.llm_client import detect_cover_prompt_profile
except ModuleNotFoundError:
    from llm_client import detect_cover_prompt_profile

BASE = Path(__file__).resolve().parent.parent


def _resolve_cover_benchmarks_path() -> Path:
    override = os.environ.get("VIDAUDIT_DATA_DIR", "").strip()
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override) / "cover_benchmarks.json")
    candidates.append(BASE / "data" / "cover_benchmarks.json")
    for ancestor in BASE.parents:
        candidates.append(ancestor / "VidAudit" / "data" / "cover_benchmarks.json")
    return next((path for path in candidates if path.exists()), candidates[0])


_BENCHMARKS_PATH = _resolve_cover_benchmarks_path()
_cache: list[dict] | None = None

_TAG_RULES: dict[str, tuple[str, ...]] = {
    "对抗": (" vs ", "vs.", "battle", "fight", "security", "对抗", "对决", "攻防"),
    "逃脱": ("escape", "escaped", "police", "trapped", "locked", "bunker", "逃", "越狱", "受困"),
    "巨物": ("giant", "huge", "largest", "monster", "warden", "dragon", "巨型", "最大", "boss"),
    "反差": ("1 vs", "$1", "$1000", "100 ", "million", "rich", "poor", "pro", "hacker", "最强"),
    "恐怖": ("scary", "horror", "dark", "backrooms", "evil", "haunted", "恐怖", "怪物"),
    "奖励": ("diamond", "treasure", "secret", "admin", "wins", "reward", "奖励", "宝藏", "钻石"),
    "剧情": ("pregnant", "baby", "story", "bullied", "family", "adopted", "宝宝", "剧情", "逆袭"),
    "成长": ("grow", "garden", "upgrade", "level", "变强", "成长", "收集", "经营"),
}

_GRADE_BONUS = {"S": 3, "A+": 2, "A": 1, "B+": 0}


def load_cover_benchmarks() -> list[dict]:
    global _cache
    if _cache is not None:
        return _cache
    if not _BENCHMARKS_PATH.exists():
        _cache = []
        return _cache
    try:
        data = json.loads(_BENCHMARKS_PATH.read_text(encoding="utf-8"))
        _cache = data.get("benchmarks", []) if isinstance(data, dict) else []
    except (json.JSONDecodeError, OSError):
        _cache = []
    return _cache


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _extract_tags(*parts: str) -> set[str]:
    text = _normalize_text(" ".join(part for part in parts if part))
    tags: set[str] = set()
    for tag, patterns in _TAG_RULES.items():
        if any(p in text for p in patterns):
            tags.add(tag)
    return tags


def _same_channel(left: str, right: str) -> bool:
    return bool(left and right and _normalize_text(left) == _normalize_text(right))


def _title_text(title: str = "", meta: dict | None = None) -> str:
    meta_obj = meta or {}
    return str(title or meta_obj.get("title") or "").strip()


def _collect_item_tags(item: dict) -> set[str]:
    tags = _extract_tags(
        item.get("title", ""),
        item.get("premise_type", ""),
        item.get("pattern", ""),
        " ".join(str(x) for x in item.get("keywords", [])),
    )
    premise = str(item.get("premise_type", "")).strip()
    if premise:
        tags.add(premise)
    return tags


def match_cover_benchmarks(
    *,
    title: str = "",
    meta: dict | None = None,
    profile: str = "",
    premise_type: str = "",
    content_type: str = "",
    exclude_vid: str = "",
    limit: int = 2,
) -> list[dict]:
    items = load_cover_benchmarks()
    if not items:
        return []

    meta_obj = meta or {}
    current_title = _title_text(title, meta_obj)
    current_profile = (profile or detect_cover_prompt_profile(current_title, meta_obj) or "generic").strip().lower()
    current_channel = str(meta_obj.get("channel") or meta_obj.get("uploader") or "").strip()
    current_content_type = str(content_type or meta_obj.get("content_type") or "").strip().upper()
    current_tags = _extract_tags(current_title, premise_type, current_channel)
    if premise_type:
        current_tags.add(str(premise_type).strip())

    scored: list[tuple[int, int, dict]] = []
    for item in items:
        if exclude_vid and item.get("vid") == exclude_vid:
            continue

        score = 0
        item_profile = str(item.get("profile") or "generic").strip().lower()
        item_channel = str(item.get("channel") or "").strip()
        item_content_type = str(item.get("content_type") or "").strip().upper()
        item_tags = _collect_item_tags(item)

        if item_profile == current_profile:
            score += 6
        elif item_profile == "generic":
            score += 1

        if _same_channel(current_channel, item_channel):
            score += 4

        if current_content_type and item_content_type == current_content_type:
            score += 2

        if premise_type and premise_type == item.get("premise_type"):
            score += 3

        overlap = len(current_tags & item_tags)
        score += min(overlap * 2, 6)

        if score <= 0:
            continue

        scored.append((score, _GRADE_BONUS.get(str(item.get("thumbnail_grade") or ""), 0), item))

    scored.sort(key=lambda pair: (pair[0], pair[1], str(pair[2].get("title") or "")), reverse=True)
    return [item for _, _, item in scored[: max(1, int(limit or 1))]]


def _build_gap_hint(item: dict, *, title: str = "", meta: dict | None = None) -> str:
    meta_obj = meta or {}
    current_channel = str(meta_obj.get("channel") or meta_obj.get("uploader") or "").strip()
    current_tags = _extract_tags(_title_text(title, meta_obj), current_channel)
    item_tags = _collect_item_tags(item)
    overlap = sorted(tag for tag in current_tags & item_tags if len(tag) >= 2)
    if overlap:
        return f"当前方向接近，但还要把「{overlap[0]}」做成更大的主体、更清楚的事件，不要只剩题材说明。"
    if _same_channel(current_channel, str(item.get("channel") or "")):
        return "同频道对比下，当前还需要把主刺激点做得更集中、更像一眼能懂的点击问题。"
    pattern = str(item.get("pattern") or "").strip()
    if pattern:
        return f"当前更需要向「{pattern}」这种一眼可读的表达靠拢，而不是停留在普通展示。"
    return "当前更需要把点击理由做成一眼能懂的大主体、强关系或明确后果。"


def format_cover_benchmark_block(items: list[dict], *, title: str = "", meta: dict | None = None) -> str:
    if not items:
        return ""

    lines = ["## 同类标杆参考"]
    for idx, item in enumerate(items, start=1):
        lines.append(f"### 标杆{idx}")
        lines.append(f"- 标题：{item.get('title', '未知')}")
        lines.append(f"- 核心封面模式：{item.get('pattern', item.get('premise_type', '未知'))}")
        lines.append(
            f"- 当前封面与标杆的关键差异：{_build_gap_hint(item, title=title, meta=meta)}"
        )
    return "\n".join(lines)


def build_cover_benchmark_block(
    *,
    title: str = "",
    meta: dict | None = None,
    profile: str = "",
    premise_type: str = "",
    content_type: str = "",
    exclude_vid: str = "",
    limit: int = 2,
) -> str:
    items = match_cover_benchmarks(
        title=title,
        meta=meta,
        profile=profile,
        premise_type=premise_type,
        content_type=content_type,
        exclude_vid=exclude_vid,
        limit=limit,
    )
    return format_cover_benchmark_block(items, title=title, meta=meta)


__all__ = [
    "build_cover_benchmark_block",
    "format_cover_benchmark_block",
    "load_cover_benchmarks",
    "match_cover_benchmarks",
]
