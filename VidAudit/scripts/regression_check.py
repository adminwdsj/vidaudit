#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path

from prompt_fingerprint import check_prompt_fingerprints

BASE = Path(__file__).resolve().parent.parent
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip()



def _has_report_summaries(path: Path | None) -> bool:
    return bool(path and path.exists() and any(path.glob("*.report_summary.json")))



def _build_cache_candidates() -> list[Path]:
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


CACHE_CANDIDATES = _build_cache_candidates()
CACHE_DIR = next((path for path in CACHE_CANDIDATES if _has_report_summaries(path)), BASE / "docs" / ".sub_cache")

SAMPLES = [
    {
        "vid": "-7AhPzV6yi8",
        "kind": "video",
        "label": "强前提对抗视频",
    },
    {
        "vid": "Dh5VQs0G37o",
        "kind": "video",
        "label": "猎奇禁忌视频",
    },
    {
        "vid": "as_aJ40JyWQ",
        "kind": "video",
        "label": "常规竞技视频",
    },
    {
        "vid": "txt_9fe011950538_013112",
        "kind": "text",
        "label": "固定文本样本",
    },
]

VIDEO_SCORE_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))



def _nested_get(data: dict, *keys: str):
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current



def _is_number(value) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return True
    try:
        float(value)
        return True
    except Exception:
        return False



_LOW_GRADES = {"C", "D", "E", "F"}


def _is_low_grade(summary: dict) -> bool:
    """评级 C 及以下跳过扩展预测校验，字段为 null 是设计预期。"""
    grade = str(summary.get("score") or "").strip().upper()
    return grade in _LOW_GRADES


def _extract_primary_score(summary: dict):
    final_score = summary.get("weighted")
    if final_score is None:
        final_score = _nested_get(summary, "scores", "final_score")
    return final_score


def _extract_primary_grade(summary: dict):
    grade = summary.get("score")
    if not str(grade or "").strip():
        grade = _nested_get(summary, "scores", "grade")
    return grade


def _check_summary(sample: dict, summary: dict) -> list[str]:
    errors: list[str] = []

    if not str(summary.get("score") or "").strip():
        errors.append("score 为空")

    low_grade = _is_low_grade(summary)

    if not low_grade:
        final_score = _extract_primary_score(summary)
        if not _is_number(final_score):
            errors.append("final_score 缺失或不是数字")

        grade = _extract_primary_grade(summary)
        if not str(grade or "").strip():
            errors.append("grade 为空")

        channel_rank = _nested_get(summary, "predictions", "channel_rank")
        if not str(channel_rank or "").strip():
            errors.append("predictions.channel_rank 缺失")

    architecture = summary.get("architecture") or _nested_get(summary, "pipeline_models", "architecture")
    if architecture != "triangle_v2":
        errors.append(f"architecture 异常: {architecture!r}")

    if sample["kind"] == "video":
        scores = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
        for key in VIDEO_SCORE_KEYS:
            if not _is_number(scores.get(key)):
                errors.append(f"scores.{key} 缺失")

    return errors



def check_sample(sample: dict) -> tuple[bool, str]:
    summary_path = CACHE_DIR / f"{sample['vid']}.report_summary.json"
    if not summary_path.exists():
        return False, f"缺少 report_summary.json（{sample['label']}）"

    try:
        summary = _read_json(summary_path)
    except Exception as exc:
        return False, f"report_summary.json 解析失败: {exc}"

    errors = _check_summary(sample, summary)
    if errors:
        return False, "；".join(errors)

    architecture = summary.get("architecture") or _nested_get(summary, "pipeline_models", "architecture")
    if _is_low_grade(summary):
        grade = str(summary.get("score") or "").strip()
        return True, f"grade={grade} (低评级，跳过扩展预测校验) | architecture={architecture}"

    final_score = _extract_primary_score(summary)
    grade = _extract_primary_grade(summary)
    return True, f"grade={grade} | final_score={final_score} | architecture={architecture}"



def main() -> int:
    prompt_ok, changed = check_prompt_fingerprints(quiet=True)
    if not prompt_ok:
        print("WARNING 检测到 prompt 指纹变化，请跑一次完整回归：")
        for item in changed:
            print(f"- {item}")

    failed = 0
    for sample in SAMPLES:
        ok, message = check_sample(sample)
        status = "PASS" if ok else "FAIL"
        print(f"{status} {sample['vid']} - {message}")
        if not ok:
            failed += 1
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
