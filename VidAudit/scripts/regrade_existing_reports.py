#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from lib.score_grading import auto_fix_score_grade, cap_grade_by_gate, grade_from_score

BASE = Path(__file__).resolve().parent.parent
PUBLIC_REPORT_DIR = BASE / "audit-web-astro" / "public" / "reports"
ARCHIVE_REPORT_DIR = BASE.parent / "docs" / ".sub_cache_v1_archive"
SUMMARY_SUFFIX = ".report_summary.json"
REPORT_SUFFIX = ".report.md"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _to_float(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except Exception:
        return None


def get_report_dirs(include_archive: bool = False) -> list[Path]:
    dirs = [PUBLIC_REPORT_DIR]
    if include_archive:
        dirs.append(ARCHIVE_REPORT_DIR)
    return dirs


def _effective_grade(score_num: float | None, scores: dict) -> str:
    grade = grade_from_score(score_num)
    if not grade:
        return ""

    g1 = _to_float(scores.get("G1"))
    g2 = _to_float(scores.get("G2"))
    d2 = _to_float(scores.get("d2"))
    d3 = _to_float(scores.get("d3"))
    return cap_grade_by_gate(grade, g1, g2, d2, d3)


def _update_summary(path: Path) -> tuple[bool, str, str, str, str]:
    summary = _read_json(path)
    scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}

    weighted = _to_float(summary.get("weighted"))
    if weighted is None:
        weighted = _to_float(scores.get("weighted"))
    if weighted is None:
        weighted = _to_float(scores.get("final_score"))

    final_score_v7 = _to_float(summary.get("final_score_v7"))
    if final_score_v7 is None:
        final_score_v7 = _to_float(scores.get("final_score_v7"))

    old_grade = str(summary.get("score") or scores.get("grade") or "").strip().upper()
    old_grade_v7 = str(summary.get("grade_v7") or scores.get("grade_v7") or "").strip().upper()
    new_grade = _effective_grade(weighted, scores)
    new_grade_v7 = grade_from_score(final_score_v7)
    if not new_grade and not new_grade_v7:
        return False, old_grade, old_grade, old_grade_v7, old_grade_v7

    changed = False
    if new_grade and summary.get("score") != new_grade:
        summary["score"] = new_grade
        changed = True

    if new_grade_v7 and summary.get("grade_v7") != new_grade_v7:
        summary["grade_v7"] = new_grade_v7
        changed = True

    oneliner = str(summary.get("oneliner") or "")
    if oneliner and old_grade and new_grade:
        updated_oneliner = oneliner
        updated_oneliner = updated_oneliner.replace(f"评级 {old_grade}", f"评级 {new_grade}")
        updated_oneliner = updated_oneliner.replace(f"**{old_grade} 级", f"**{new_grade} 级")
        if updated_oneliner != oneliner:
            summary["oneliner"] = updated_oneliner
            changed = True

    if isinstance(scores, dict):
        if new_grade and scores.get("grade") != new_grade:
            scores["grade"] = new_grade
            changed = True
        if new_grade_v7 and scores.get("grade_v7") != new_grade_v7:
            scores["grade_v7"] = new_grade_v7
            changed = True
        summary["scores"] = scores

    if changed:
        _write_json(path, summary)
    return changed, old_grade, new_grade or old_grade, old_grade_v7, new_grade_v7 or old_grade_v7


def _update_report(path: Path) -> bool:
    original = path.read_text(encoding="utf-8")
    fixed = auto_fix_score_grade(original)
    if fixed == original:
        return False
    path.write_text(fixed, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="按当前阈值批量重算报告评级")
    parser.add_argument("--include-archive", action="store_true", help="同时处理 docs/.sub_cache_v1_archive 历史归档")
    args = parser.parse_args()

    changed_summaries = 0
    changed_reports = 0

    for report_dir in get_report_dirs(include_archive=args.include_archive):
        if not report_dir.exists():
            continue
        for summary_path in sorted(report_dir.glob(f"*{SUMMARY_SUFFIX}")):
            changed, old_grade, new_grade, old_grade_v7, new_grade_v7 = _update_summary(summary_path)
            if changed:
                changed_summaries += 1
                print(
                    f"SUMMARY {summary_path.relative_to(report_dir.parent)}: "
                    f"score {old_grade or '—'} -> {new_grade or '—'} | "
                    f"grade_v7 {old_grade_v7 or '—'} -> {new_grade_v7 or '—'}"
                )

            report_path = report_dir / summary_path.name.replace(SUMMARY_SUFFIX, REPORT_SUFFIX)
            if report_path.exists() and _update_report(report_path):
                changed_reports += 1
                print(f"REPORT  {report_path.relative_to(report_dir.parent)}: 已同步正文评级")

    print(f"DONE summaries={changed_summaries} reports={changed_reports}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
