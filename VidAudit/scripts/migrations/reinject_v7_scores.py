#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from lib.common_utils import CACHE_DIR, atomic_write_json, extract_comment_json
from lib.db import sync_video
from lib.score_grading import compute_score_v7, grade_from_final_score
from scripts.build_frontend_assets import sync_reports

REPORT_DIR = CACHE_DIR

SCORE_ROW_RE = re.compile(
    r'^\|\s*(钩子|秒懂|内容回报|台词引导|节奏|沉浸|传播)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$',
    re.M,
)
ONELINER_RE = re.compile(r'(^##\s*快速定位\s*$\n+)(.+?)(?=\n\n|\n目标受众：|\Z)', re.M | re.S)
PIPELINE_MODELS_RE = re.compile(r'<!--pipeline-models:(.*?)-->', re.DOTALL)
AUDIT_VERDICT_RE = re.compile(r'<!--audit-verdict:(.*?)-->', re.DOTALL)

DIMENSION_MAP = {
    "钩子": "G1",
    "秒懂": "G2",
    "内容回报": "B1",
    "台词引导": "L1",
    "节奏": "R1",
    "沉浸": "M1",
    "传播": "M2",
}
ORDERED_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
LEGACY_SCORE_KEYS = ["final_score_v7", "grade_v7", "v7_base", "v7_rhythm_adj", "v7_burst", "v7_ceiling"]


@dataclass
class ReinjectionResult:
    vid: str
    before_score: float | None
    after_score: float | None
    before_grade: str
    after_grade: str
    changed: bool


def _safe_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_optional_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        payload = _read_json(path)
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _write_json(path: Path, payload: dict) -> None:
    atomic_write_json(path, payload)


def _parse_scores_from_scoring_md(text: str) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.split("|") if cell.strip()]
        if len(cells) < 4:
            continue
        dim_text = cells[0]
        dim_match = re.search(r'(G1|G2|B1|L1|R1|M1|M2)', dim_text)
        if not dim_match:
            continue
        score = _safe_float(cells[2])
        if score is not None:
            parsed[dim_match.group(1)] = score
    return parsed


def _format_score(value: float | None) -> str:
    if value is None:
        return "—"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _rewrite_overview_table(text: str, scores_payload: dict) -> str:
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        matched = SCORE_ROW_RE.match(line)
        if not matched:
            continue
        label, _old_score, evidence, comment = matched.groups()
        key = DIMENSION_MAP[label]
        lines[idx] = f"| {label} | {_format_score(scores_payload.get(key))} | {evidence.strip()} | {comment.strip()} |"
    rebuilt = "\n".join(lines)
    return rebuilt + ("\n" if text.endswith("\n") else "")


def _rewrite_oneliner_grade(text: str, grade: str) -> str:
    def repl(match: re.Match[str]) -> str:
        prefix = match.group(1)
        body = match.group(2).strip()
        updated = re.sub(r'评级\s*(SSS|S|A|B|C|D)', f'评级 {grade}', body, count=1)
        return prefix + updated

    return ONELINER_RE.sub(repl, text, count=1)


def _extract_oneliner(text: str) -> str:
    match = ONELINER_RE.search(text)
    if not match:
        return ""
    return match.group(2).strip()


def _replace_comment(text: str, tag: str, payload: dict) -> str:
    new_comment = f'<!--{tag}:{json.dumps(payload, ensure_ascii=False)}-->'
    old_payload, old_comment = extract_comment_json(text, tag)
    del old_payload
    if old_comment:
        return text.replace(old_comment, new_comment, 1)
    return new_comment + "\n" + text.lstrip()


def _load_regex_comment(pattern: re.Pattern[str], text: str) -> dict:
    match = pattern.search(text)
    if not match:
        return {}
    try:
        payload = json.loads(match.group(1))
    except Exception:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _build_scores_payload(existing_scores: dict, parsed_scores: dict[str, float], computed: dict) -> dict:
    final_score = _safe_float(computed.get("final_score"))
    grade = str(computed.get("grade") or grade_from_final_score(final_score))
    payload = dict(existing_scores or {})
    payload.update(parsed_scores)
    payload.update(
        {
            "final_score": final_score,
            "grade": grade,
            "weighted": final_score,
            "d2": parsed_scores.get("G1"),
            "d3": parsed_scores.get("G2"),
            "d6": parsed_scores.get("M2"),
        }
    )
    for key in LEGACY_SCORE_KEYS:
        payload.pop(key, None)
    return payload


def _build_summary(updated_report: str, summary: dict, scores_payload: dict, meta_payload: dict, generated_at: str) -> dict:
    rebuilt = dict(summary)
    pipeline_models = rebuilt.get("pipeline_models")
    if not isinstance(pipeline_models, dict):
        pipeline_models = _load_regex_comment(PIPELINE_MODELS_RE, updated_report)
    audit_verdict = rebuilt.get("audit_verdict")
    if not isinstance(audit_verdict, dict):
        audit_verdict = _load_regex_comment(AUDIT_VERDICT_RE, updated_report)

    rebuilt.update(
        {
            "generated_at": generated_at,
            "score": meta_payload.get("score", rebuilt.get("score", "—")),
            "audience": meta_payload.get("audience", rebuilt.get("audience", "")),
            "title_zh": meta_payload.get("title_zh", rebuilt.get("title_zh", "")),
            "confidence": meta_payload.get("confidence", rebuilt.get("confidence")),
            "improvement_count": meta_payload.get("improvement_count", rebuilt.get("improvement_count", 0)),
            "oneliner": _extract_oneliner(updated_report) or rebuilt.get("oneliner", ""),
            "audit_mode": "programmatic_fix",
            "audit_label": "程序修正",
            "audit_changed": True,
            "pipeline_models": pipeline_models or rebuilt.get("pipeline_models", {}),
            "audit_verdict": audit_verdict or rebuilt.get("audit_verdict", {}),
            "scores": dict(scores_payload),
            "weighted": scores_payload.get("weighted"),
            "d2": scores_payload.get("d2"),
            "d3": scores_payload.get("d3"),
            "d6": scores_payload.get("d6"),
        }
    )
    rebuilt.pop("final_score_v7", None)
    rebuilt.pop("grade_v7", None)
    return rebuilt


def _rewrite_scored_markdown(text: str, scores_payload: dict, meta_payload: dict) -> str:
    updated = _rewrite_overview_table(text, scores_payload)
    updated = _rewrite_oneliner_grade(updated, str(meta_payload.get("score") or ""))
    updated = _replace_comment(updated, "scores", scores_payload)
    updated = _replace_comment(updated, "meta", meta_payload)
    return updated


def _write_grade_fix_stage(path: Path, *, changed: bool, before_grade: str, before_score: float | None, after_grade: str, after_score: float | None) -> None:
    before_grade_text = before_grade or "—"
    before_score_text = "—" if before_score is None else f"{before_score:.2f}"
    after_grade_text = after_grade or "—"
    after_score_text = "—" if after_score is None else f"{after_score:.2f}"
    content = (
        "## Step 03.05 评级格式修正\n\n"
        "本阶段由程序直接校正评级格式，不调用 LLM。\n\n"
        f"- 执行结果：{'已按统一 V7 口径重算并回填' if changed else '分数与评级已符合统一 V7 口径'}\n"
        f"- 修正前：{before_grade_text} / {before_score_text}\n"
        f"- 修正后：{after_grade_text} / {after_score_text}\n"
        "- 作用范围：同步更新 report.md、step-03-01-distill.md、report_summary.json，并回写数据库/前端产物\n"
    )
    path.write_text(content, encoding="utf-8")


def _sync_database(vid: str, updated_report: str) -> None:
    meta = _read_optional_json(REPORT_DIR / f"{vid}.meta.json") or {}
    pipeline_metrics = _read_optional_json(REPORT_DIR / f"{vid}.pipeline_metrics.json")
    translation_metrics = _read_optional_json(REPORT_DIR / f"{vid}.translation_metrics.json")
    sync_video(
        vid=vid,
        meta=meta,
        report_text=updated_report,
        pipeline_metrics=pipeline_metrics,
        translation_metrics=translation_metrics,
    )


def reinject_one(vid: str, *, dry_run: bool = False) -> ReinjectionResult:
    scoring_path = REPORT_DIR / f"{vid}.step-01-06-scoring.md"
    report_path = REPORT_DIR / f"{vid}.report.md"
    summary_path = REPORT_DIR / f"{vid}.report_summary.json"
    distill_path = REPORT_DIR / f"{vid}.step-03-01-distill.md"
    grade_fix_path = REPORT_DIR / f"{vid}.step-03-05-grade-fix.md"

    for required_path in [scoring_path, report_path, summary_path]:
        if not required_path.exists():
            raise FileNotFoundError(f"缺少历史产物: {required_path.name}")

    scoring_text = scoring_path.read_text(encoding="utf-8")
    report_text = report_path.read_text(encoding="utf-8")
    summary = _read_json(summary_path)

    parsed_scores = _parse_scores_from_scoring_md(scoring_text)
    missing = [key for key in ORDERED_KEYS if key not in parsed_scores]
    if missing:
        raise ValueError(f"{vid} 缺少七维分数: {missing}")

    computed = compute_score_v7(parsed_scores)
    final_score = _safe_float(computed.get("final_score"))
    if final_score is None:
        raise ValueError(f"{vid} 无法计算最终分")
    grade = str(computed.get("grade") or grade_from_final_score(final_score))

    existing_scores, _ = extract_comment_json(report_text, "scores")
    existing_meta, _ = extract_comment_json(report_text, "meta")
    before_score = _safe_float((existing_scores or {}).get("final_score") or summary.get("weighted"))
    before_grade = str((existing_scores or {}).get("grade") or summary.get("score") or "")

    scores_payload = _build_scores_payload(existing_scores, parsed_scores, computed)
    meta_payload = dict(existing_meta or {})
    meta_payload["score"] = grade

    updated_report = _rewrite_scored_markdown(report_text, scores_payload, meta_payload)
    generated_at = datetime.now().isoformat()
    updated_summary = _build_summary(updated_report, summary, scores_payload, meta_payload, generated_at)

    updated_distill = None
    if distill_path.exists():
        distill_text = distill_path.read_text(encoding="utf-8")
        updated_distill = _rewrite_scored_markdown(distill_text, scores_payload, meta_payload)

    changed = (
        round(before_score or -1.0, 4) != round(final_score, 4)
        or before_grade != grade
        or updated_report != report_text
        or (updated_distill is not None and distill_path.read_text(encoding="utf-8") != updated_distill)
    )

    if not dry_run:
        report_path.write_text(updated_report, encoding="utf-8")
        _write_json(summary_path, updated_summary)
        if updated_distill is not None:
            distill_path.write_text(updated_distill, encoding="utf-8")
        _write_grade_fix_stage(
            grade_fix_path,
            changed=changed,
            before_grade=before_grade,
            before_score=before_score,
            after_grade=grade,
            after_score=final_score,
        )
        _sync_database(vid, updated_report)

    return ReinjectionResult(
        vid=vid,
        before_score=before_score,
        after_score=final_score,
        before_grade=before_grade,
        after_grade=grade,
        changed=changed,
    )


def _collect_vids(explicit_vids: list[str]) -> list[str]:
    if explicit_vids:
        return explicit_vids
    vids: list[str] = []
    for path in sorted(REPORT_DIR.glob("*.step-01-06-scoring.md")):
        vid = path.name.removesuffix(".step-01-06-scoring.md")
        if (REPORT_DIR / f"{vid}.report.md").exists() and (REPORT_DIR / f"{vid}.report_summary.json").exists():
            vids.append(vid)
    return vids


def _grade_or_dash(value: str) -> str:
    return value or "—"


def main() -> int:
    parser = argparse.ArgumentParser(description="按统一 V7 口径回灌历史报告分数")
    parser.add_argument("vids", nargs="*", help="指定要回灌的 vid；不传则扫描全部历史产物")
    parser.add_argument("--dry-run", action="store_true", help="只计算，不写文件")
    parser.add_argument("--skip-sync", action="store_true", help="回灌后不刷新前端产物")
    args = parser.parse_args()

    vids = _collect_vids(args.vids)
    if not vids:
        print("未找到可回灌的历史样本")
        return 1

    changed_count = 0
    for vid in vids:
        result = reinject_one(vid, dry_run=args.dry_run)
        state = "CHANGED" if result.changed else "UNCHANGED"
        before_score = "—" if result.before_score is None else f"{result.before_score:.2f}"
        after_score = "—" if result.after_score is None else f"{result.after_score:.2f}"
        print(
            f"{state} {vid} | {_grade_or_dash(result.before_grade)} {before_score} -> {_grade_or_dash(result.after_grade)} {after_score}"
        )
        if result.changed:
            changed_count += 1

    print(f"回灌完成：共 {len(vids)} 个，发生变更 {changed_count} 个")

    if not args.dry_run and not args.skip_sync:
        sync_reports()
        print("前端报告产物已同步")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
