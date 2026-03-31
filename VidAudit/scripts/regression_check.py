#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path

from prompt_fingerprint import check_prompt_fingerprints

BASE = Path(__file__).resolve().parent.parent
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip()
CACHE_DIR = Path(_cache_override) if _cache_override else (BASE / "docs" / ".sub_cache")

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
    """评级 C 及以下不走 V7 评分和对赌预测，字段为 null 是设计预期。"""
    grade = str(summary.get("score") or "").strip().upper()
    return grade in _LOW_GRADES


def _check_summary(sample: dict, summary: dict) -> list[str]:
    errors: list[str] = []

    if not str(summary.get("score") or "").strip():
        errors.append("score 为空")

    low_grade = _is_low_grade(summary)

    if not low_grade:
        final_score_v7 = summary.get("final_score_v7")
        if final_score_v7 is None:
            final_score_v7 = _nested_get(summary, "scores", "final_score_v7")
        if not _is_number(final_score_v7):
            errors.append("final_score_v7 缺失或不是数字")

        grade_v7 = summary.get("grade_v7")
        if grade_v7 is None:
            grade_v7 = _nested_get(summary, "scores", "grade_v7")
        if not str(grade_v7 or "").strip():
            errors.append("grade_v7 为空")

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
        return True, f"grade={grade} (低评级，跳过V7) | architecture={architecture}"

    final_score_v7 = summary.get("final_score_v7")
    if final_score_v7 is None:
        final_score_v7 = _nested_get(summary, "scores", "final_score_v7")
    grade_v7 = summary.get("grade_v7")
    if grade_v7 is None:
        grade_v7 = _nested_get(summary, "scores", "grade_v7")
    return True, f"grade_v7={grade_v7} | final_score_v7={final_score_v7} | architecture={architecture}"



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
