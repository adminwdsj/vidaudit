#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path
from statistics import mean, median

BASE = Path(__file__).resolve().parent.parent
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip()



def _build_candidate_cache_dirs() -> list[Path]:
    candidates: list[Path] = []
    if _cache_override:
        candidates.append(Path(_cache_override))
    candidates.append(BASE / "docs" / ".sub_cache")
    candidates.append(BASE / "audit-web-astro" / "public" / "reports")
    for ancestor in BASE.parents:
        candidates.append(ancestor / "VidAudit" / "docs" / ".sub_cache")
        candidates.append(ancestor / "VidAudit" / "audit-web-astro" / "public" / "reports")
    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


CANDIDATE_CACHE_DIRS = _build_candidate_cache_dirs()
GRADE_ORDER = ["SSS", "S", "A", "B", "C", "D", "E", "F"]


def _iter_summary_paths() -> list[Path]:
    by_vid: dict[str, Path] = {}
    for cache_dir in CANDIDATE_CACHE_DIRS:
        if not cache_dir or not cache_dir.exists():
            continue
        for path in sorted(cache_dir.glob("*.report_summary.json")):
            vid = path.name.removesuffix(".report_summary.json")
            by_vid.setdefault(vid, path)
    return sorted(by_vid.values(), key=lambda p: p.name)



def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))



def _to_float(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except Exception:
        return None



def _normalize_grade(value) -> str:
    return str(value or "").strip().upper()



def _grade_sort_key(value: str) -> int:
    grade = _normalize_grade(value)
    try:
        return GRADE_ORDER.index(grade)
    except ValueError:
        return len(GRADE_ORDER)



def _collect_rows() -> list[dict]:
    rows: list[dict] = []
    for path in _iter_summary_paths():
        try:
            summary = _read_json(path)
        except Exception:
            continue

        scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
        final_score = _to_float(summary.get("weighted"))
        if final_score is None:
            final_score = _to_float(scores.get("final_score"))
        grade = _normalize_grade(summary.get("score") or scores.get("grade"))
        if final_score is None and not grade:
            continue

        rows.append(
            {
                "vid": summary.get("vid") or path.name.removesuffix(".report_summary.json"),
                "title_zh": str(summary.get("title_zh") or "").strip(),
                "final_score": round(final_score, 2) if final_score is not None else None,
                "grade": grade,
                "source": str(path.parent),
            }
        )

    rows.sort(
        key=lambda item: (
            item["final_score"] is None,
            -(item["final_score"] or 0.0),
            _grade_sort_key(item["grade"]),
            item["vid"],
        )
    )
    return rows



def _format_table(rows: list[dict]) -> str:
    headers = ["vid", "title_zh", "分数", "评级"]
    body = [
        [
            row["vid"],
            row["title_zh"] or "—",
            f"{row['final_score']:.2f}" if isinstance(row["final_score"], (int, float)) else "—",
            row["grade"] or "—",
        ]
        for row in rows
    ]
    widths = [len(h) for h in headers]
    for line in body:
        for idx, cell in enumerate(line):
            widths[idx] = max(widths[idx], len(cell))

    def fmt(line: list[str]) -> str:
        return " | ".join(cell.ljust(widths[idx]) for idx, cell in enumerate(line))

    parts = [fmt(headers), "-+-".join("-" * width for width in widths)]
    parts.extend(fmt(line) for line in body)
    return "\n".join(parts)



def _format_distribution(rows: list[dict]) -> list[str]:
    total = len(rows)
    dist = Counter(row["grade"] or "—" for row in rows)
    ordered = [grade for grade in GRADE_ORDER if dist.get(grade)]
    ordered.extend(sorted(grade for grade in dist if grade not in GRADE_ORDER))
    return [
        f"{grade}: {dist[grade]} ({dist[grade] / total:.1%})"
        for grade in ordered
    ]



def _format_summary(rows: list[dict]) -> str:
    if not rows:
        return "无可分析样本。"

    scored_rows = [row for row in rows if isinstance(row["final_score"], (int, float))]
    score_values = [row["final_score"] for row in scored_rows]
    lines = [
        f"样本数: {len(rows)}",
        f"可用分数样本: {len(scored_rows)}",
    ]

    if score_values:
        lines.extend(
            [
                f"平均分: {mean(score_values):.2f}",
                f"中位数: {median(score_values):.2f}",
                f"最高分样本: {scored_rows[0]['vid']} | {scored_rows[0]['title_zh'] or '—'} | {scored_rows[0]['final_score']:.2f} | {scored_rows[0]['grade'] or '—'}",
                f"最低分样本: {scored_rows[-1]['vid']} | {scored_rows[-1]['title_zh'] or '—'} | {scored_rows[-1]['final_score']:.2f} | {scored_rows[-1]['grade'] or '—'}",
            ]
        )

    lines.append("等级分布:")
    lines.extend(f"- {item}" for item in _format_distribution(rows))
    return "\n".join(lines)



def main() -> int:
    rows = _collect_rows()
    print("当前统一评分分布（已移除 V7 双轨）")
    print()
    print(_format_table(rows))
    print()
    print(_format_summary(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
