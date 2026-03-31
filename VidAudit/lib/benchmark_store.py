"""最小可用标杆库：JSON 存储 + 简单打分匹配。"""
from __future__ import annotations

import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _resolve_benchmarks_path() -> Path:
    override = os.environ.get("VIDAUDIT_DATA_DIR", "").strip()
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override) / "benchmarks.json")
    candidates.append(BASE / "data" / "benchmarks.json")
    for ancestor in BASE.parents:
        candidates.append(ancestor / "VidAudit" / "data" / "benchmarks.json")
    return next((path for path in candidates if path.exists()), candidates[0])


_BENCHMARKS_PATH = _resolve_benchmarks_path()
_cache: list[dict] | None = None


def load_benchmarks() -> list[dict]:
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


def match_benchmarks(
    *,
    content_type: str = "",
    audience: str = "",
    premise_type: str = "",
    premise_strength: str = "",
    exclude_vid: str = "",
    limit: int = 2,
) -> list[dict]:
    items = load_benchmarks()
    if not items:
        return []

    scored: list[tuple[int, dict]] = []
    for b in items:
        if exclude_vid and b.get("vid") == exclude_vid:
            continue
        score = 0
        if content_type and b.get("content_type", "").upper() == content_type.upper():
            score += 3
        if audience and audience in str(b.get("audience", "")):
            score += 2
        if premise_type and premise_type in str(b.get("premise_type", "")):
            score += 2
        if premise_strength and b.get("premise_strength", "") == premise_strength:
            score += 1
        if score > 0:
            scored.append((score, b))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [b for _, b in scored[:limit]]


def format_benchmark_block(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["## 同类标杆参考\n"]
    for i, b in enumerate(items, 1):
        lines.append(f"### 标杆{i}")
        lines.append(f"- 标题：{b.get('title', '未知')}")
        lines.append(f"- 前提：{b.get('premise', '未知')}")
        strengths = b.get("key_strengths", [])
        if strengths:
            lines.append(f"- 核心特征：{'；'.join(strengths[:3])}")
        pattern = b.get("key_pattern", "")
        if pattern:
            lines.append(f"- 结构模式：{pattern}")
        lines.append(f"- 评级：{b.get('grade', '—')}（{b.get('final_score', '—')}分）")
        lines.append("")
    return "\n".join(lines)
