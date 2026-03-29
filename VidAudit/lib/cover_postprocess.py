#!/usr/bin/env python3
"""封面报告后处理：按红线规则做评级瀑布降档。"""
from __future__ import annotations

import json
import re

try:
    from lib.common_utils import BASE_DIR
except ModuleNotFoundError:
    from common_utils import BASE_DIR


def _load_red_lines_config() -> dict:
    cfg_path = BASE_DIR / "prompts" / "cover" / "red_lines.json"
    if not cfg_path.exists():
        return {}
    try:
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _is_item_checked(text: str, name: str) -> bool:
    return re.search(rf"-\s*\[[xX✓✔]\]\s*{re.escape(name)}", text) is not None


def _update_hit_count_line(text: str, label: str, count: int) -> str:
    pattern = rf"({re.escape(label)}[：:][ \t]*\*{{0,2}}[ \t]*)\d+([ \t]*\*{{0,2}}[ \t]*条)"
    return re.sub(pattern, rf"\g<1>{count}\g<2>", text, count=1)


def waterfall_grade(report_md: str, vid: str, profile: str) -> str:
    """封面报告后处理：强红线降 2 档，普通红线降 1 档。"""
    del vid  # 兼容旧签名，当前逻辑不需要视频 ID。

    grade_order = ["SSS", "S", "A", "B", "C", "D"]
    text = re.sub(r"\s*\[已硬裁剪至[^\]]+\]", "", report_md or "")
    text = re.sub(r"\s*\[瀑布裁剪[^\]]+\]", "", text)
    text = re.sub(r"\s*\[红线降档[^\]]+\]", "", text)
    text = re.sub(r"\s*\[兜底降档[^\]]+\]", "", text)

    cfg = _load_red_lines_config()
    profile_cfg = cfg.get(profile, cfg.get("generic", {})) if isinstance(cfg, dict) else {}
    hard_items = profile_cfg.get("hard", []) if isinstance(profile_cfg, dict) else []
    normal_items = profile_cfg.get("normal", []) if isinstance(profile_cfg, dict) else []

    hard_names = [str(item.get("name", "")).strip() for item in hard_items if isinstance(item, dict)]
    normal_names = [str(item.get("name", "")).strip() for item in normal_items if isinstance(item, dict)]

    hard_count = sum(1 for name in hard_names if name and _is_item_checked(text, name))
    normal_count = sum(1 for name in normal_names if name and _is_item_checked(text, name))

    text = re.sub(
        r"(红线命中[^\n]*?强[^\d]*?)\d+([^\d]*?条[^\n]*?普通[^\d]*?)\d+([^\d]*?条)",
        r"\g<1>" + str(hard_count) + r"\g<2>" + str(normal_count) + r"\g<3>",
        text,
        count=1,
    )
    text = _update_hit_count_line(text, "命中硬红线", hard_count)

    grade_match = re.search(
        r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(SSS|S|[A-D][+-]?)(?:/[^\s]*)?[ \t]*(?:级)?",
        text,
    )
    if not grade_match:
        return text

    current = grade_match.group(1)
    try:
        current_idx = grade_order.index(current)
    except ValueError:
        current_idx = 0

    total_drop = 2 * hard_count + normal_count
    drop = min(total_drop, len(grade_order) - 1 - current_idx)
    final_grade = grade_order[min(current_idx + drop, len(grade_order) - 1)]

    text = re.sub(
        r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(?:SSS|S|[A-D][+-]?)(?:/[^\s]*)?[ \t]*(?:级)?[ \t]*\*{0,2}",
        "**总评**：" + final_grade + "级",
        text,
        count=1,
    )

    if final_grade != current:
        detail: list[str] = []
        if hard_count:
            detail.append(f"强{hard_count}条")
        if normal_count:
            detail.append(f"普通{normal_count}条")
        text = re.sub(
            r"(\*\*总评\*\*[：:][^\n]+)",
            r"\1 [红线降档：" + "·".join(detail) + f"，降{drop}档]",
            text,
            count=1,
        )

    return text


__all__ = ["waterfall_grade"]
