from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CALIBRATION_PATH = BASE_DIR / "audit-web-astro" / "public" / "reports" / "heatmap-calibration.json"


def _fmt_ts(sec: float) -> str:
    total = max(int(sec), 0)
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _short_text(text: str, limit: int = 18) -> str:
    src = str(text or "").strip().replace("\n", " ")
    if len(src) <= limit:
        return src
    return src[:limit].rstrip() + "…"


def build_few_shot_block(top_k: int = 2, max_hits_per_video: int = 3) -> str:
    """从校准数据中构建 few-shot 文本块，供编剧阶段追加到 user_msg。"""
    if top_k <= 0 or max_hits_per_video <= 0:
        return ""
    if not CALIBRATION_PATH.exists():
        return ""

    try:
        data = json.loads(CALIBRATION_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""

    if not isinstance(data, list):
        return ""

    candidates = []
    for item in data:
        if not isinstance(item, dict):
            continue
        hits = item.get("hits") or []
        if not isinstance(hits, list):
            continue
        f1 = float(item.get("f1") or 0)
        if f1 < 0.6 or len(hits) < 3:
            continue
        candidates.append(item)

    candidates.sort(key=lambda x: float(x.get("f1") or 0), reverse=True)
    picked = candidates[:top_k]
    if not picked:
        return ""

    lines = [
        "## 参考样本：高命中重播热点",
        "下面是历史上对齐 heatmap 较好的样本。请注意：要学的是“观众会回看哪种瞬间”，不是“故事上哪里重要”。",
    ]

    for item in picked:
        title = _short_text(item.get("title", "未命名视频"), limit=28)
        f1 = float(item.get("f1") or 0)
        lines.append(f"\n### 参考视频：《{title}》 F1={f1:.0%}")

        shown = 0
        for hit in item.get("hits", []):
            if shown >= max_hits_per_video:
                break
            if not isinstance(hit, dict) or not hit.get("hit"):
                continue
            start = hit.get("start")
            end = hit.get("end")
            if start is None or end is None:
                continue
            hm = float(hit.get("heatmap_value") or 0)
            title_text = _short_text(hit.get("title", "未命名片段"), limit=20)
            lines.append(
                f"- ✅命中 [{_fmt_ts(float(start))}-{_fmt_ts(float(end))}] heatmap={hm:.2f} | {title_text}"
            )
            shown += 1

    lines.extend(
        [
            "",
            "输出重播热点时，优先选择更短、更独立、更有情绪爆点或答案揭晓感的瞬间。",
        ]
    )
    return "\n".join(lines)
