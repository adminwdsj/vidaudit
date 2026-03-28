#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CANDIDATE_CACHE_DIRS = [
    BASE / "docs" / ".sub_cache",
    BASE.parent / "docs" / ".sub_cache",
]



def _iter_summary_paths() -> list[Path]:
    by_vid: dict[str, Path] = {}
    for cache_dir in CANDIDATE_CACHE_DIRS:
        if not cache_dir.exists():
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



def _collect_rows() -> list[dict]:
    rows: list[dict] = []
    for path in _iter_summary_paths():
        try:
            summary = _read_json(path)
        except Exception:
            continue

        scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
        v6 = _to_float(summary.get("weighted"))
        if v6 is None:
            v6 = _to_float(scores.get("final_score"))
        v7 = _to_float(summary.get("final_score_v7"))
        if v7 is None:
            v7 = _to_float(scores.get("final_score_v7"))
        if v6 is None or v7 is None:
            continue

        grade_v6 = _normalize_grade(summary.get("score") or scores.get("grade"))
        grade_v7 = _normalize_grade(summary.get("grade_v7") or scores.get("grade_v7"))
        drift = round(v7 - v6, 2)
        rows.append(
            {
                "vid": summary.get("vid") or path.name.removesuffix(".report_summary.json"),
                "title_zh": str(summary.get("title_zh") or "").strip(),
                "v6": round(v6, 2),
                "v7": round(v7, 2),
                "drift": drift,
                "abs_drift": abs(drift),
                "grade_v6": grade_v6,
                "grade_v7": grade_v7,
                "grade_same": grade_v6 == grade_v7,
                "source": str(path.parent),
            }
        )
    rows.sort(key=lambda item: (-item["abs_drift"], item["vid"]))
    return rows



def _format_table(rows: list[dict]) -> str:
    headers = ["vid", "title_zh", "V6", "V7", "偏离", "grade_v6", "grade_v7", "等级一致"]
    body = [
        [
            row["vid"],
            row["title_zh"] or "—",
            f"{row['v6']:.2f}",
            f"{row['v7']:.2f}",
            f"{row['drift']:+.2f}",
            row["grade_v6"] or "—",
            row["grade_v7"] or "—",
            "是" if row["grade_same"] else "否",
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



def _format_summary(rows: list[dict]) -> str:
    if not rows:
        return "无可分析样本。"
    avg_drift = sum(row["drift"] for row in rows) / len(rows)
    avg_abs_drift = sum(row["abs_drift"] for row in rows) / len(rows)
    grade_mismatch = sum(1 for row in rows if not row["grade_same"])
    max_row = max(rows, key=lambda row: row["abs_drift"])
    return "\n".join(
        [
            f"样本数: {len(rows)}",
            f"平均偏离(V7-V6): {avg_drift:+.2f}",
            f"平均绝对偏离: {avg_abs_drift:.2f}",
            f"等级不一致数量: {grade_mismatch}",
            f"最大偏离样本: {max_row['vid']} | {max_row['title_zh'] or '—'} | {max_row['drift']:+.2f}",
        ]
    )



def main() -> int:
    rows = _collect_rows()
    print(_format_table(rows))
    print()
    print(_format_summary(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
