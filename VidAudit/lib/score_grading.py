#!/usr/bin/env python3
"""报告评分自动修正与偏离告警模块。"""
from __future__ import annotations

import json
import re

_SCORES_RE = re.compile(r'<!--scores:(.*?)-->')
_META_RE = re.compile(r'<!--meta:(.*?)-->')
_QUICK_LOC_RE = re.compile(r'(##\s*快速定位\s*\n)(.*?)(?=\n##\s|\Z)', re.S)
_DEVIATION_ITEMS = [
    ("d2_hook", "d2", "开头钩子(d2)"),
    ("d4_emotion", "d4", "情绪拉扯×承诺兑现(d4)"),
    ("d5_reward", "d5", "每分钟回报密度(d5)"),
]

_GRADE_MAP = [
    (9.0, "SSS"),
    (8.2, "S"),
    (7.2, "A"),
    (5.5, "B"),
    (3.5, "C"),
]

_GRADE_ORDER = ["D", "C", "B", "A", "S", "SSS"]


def _safe_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_scores(report: str) -> dict | None:
    scores_match = _SCORES_RE.search(report)
    if not scores_match:
        return None
    try:
        scores = json.loads(scores_match.group(1))
    except json.JSONDecodeError:
        return None
    return scores if isinstance(scores, dict) else None


def grade_from_score(score_num: float | None) -> str:
    if score_num is None:
        return ""
    for threshold, token in _GRADE_MAP:
        if score_num >= threshold:
            return token
    return "D"


def cap_grade_by_gate(grade: str, *gate_values: float | None) -> str:
    valid_values = [value for value in gate_values if value is not None]
    if not valid_values or grade not in _GRADE_ORDER:
        return grade

    gate_cap = None
    if any(value < 3 for value in valid_values):
        gate_cap = "B"
    elif any(value < 5 for value in valid_values):
        gate_cap = "A"

    if gate_cap is None:
        return grade

    cap_idx = _GRADE_ORDER.index(gate_cap)
    grade_idx = _GRADE_ORDER.index(grade)
    return gate_cap if grade_idx > cap_idx else grade


def _format_deviation_section(alerts: list[dict]) -> str:
    label_map = {dimension: label for dimension, _, label in _DEVIATION_ITEMS}
    lines = [
        "## ⚠ 评分偏离告警",
        "",
        "| 维度 | 锚点分 | LLM评分 | 偏离 |",
        "|------|--------|---------|------|",
    ]
    for alert in alerts:
        label = label_map.get(alert.get("dimension", ""), alert.get("dimension", ""))
        lines.append(
            f"| {label} | {alert['anchor']:.1f} | {alert['llm_score']:.1f} | {alert['deviation']:+.1f} ⚠️ |"
        )
    lines.extend([
        "",
        "> 偏离超过 ±2.0 的维度已标记。锚点分基于 heatmap 客观计算，偏离不一定是错误，但需要人工复核。",
    ])
    return "\n".join(lines)


def auto_fix_score_grade(report: str) -> str:
    """自动修正：Step 3 报告评级与 v7 分数不一致时，以 v7 为准。"""
    scores = _load_scores(report)
    meta_match = _META_RE.search(report)
    if scores is None or not meta_match:
        return report

    try:
        meta_obj = json.loads(meta_match.group(1))
    except json.JSONDecodeError:
        return report

    final_score = _safe_float(scores.get("final_score"))
    weighted = _safe_float(scores.get("weighted"))
    score_num = final_score if final_score is not None else weighted

    correct_grade = str(scores.get("grade") or "").upper()
    if score_num is not None:
        g1 = _safe_float(scores.get("G1"))
        g2 = _safe_float(scores.get("G2"))
        d2 = _safe_float(scores.get("d2"))
        d3 = _safe_float(scores.get("d3"))
        correct_grade = grade_from_score(score_num)
        correct_grade = cap_grade_by_gate(correct_grade, g1, g2, d2, d3)

    if correct_grade not in _GRADE_ORDER:
        return report

    changed = False

    old_grade = meta_obj.get("score", "")
    if old_grade != correct_grade:
        basis = score_num if score_num is not None else correct_grade
        print(f"    ⚡ 评级自动修正(meta): {old_grade} → {correct_grade}（basis={basis}）", flush=True)
        meta_obj["score"] = correct_grade
        new_meta_str = f'<!--meta:{json.dumps(meta_obj, ensure_ascii=False)}-->'
        report = report.replace(meta_match.group(0), new_meta_str)
        changed = True

    old_scores_grade = str(scores.get("grade") or "")
    if old_scores_grade != correct_grade:
        scores["grade"] = correct_grade
        scores_match = _SCORES_RE.search(report)
        if scores_match:
            new_scores_str = f'<!--scores:{json.dumps(scores, ensure_ascii=False)}-->'
            report = report.replace(scores_match.group(0), new_scores_str)
            changed = True

    body_match = _QUICK_LOC_RE.search(report)
    if body_match:
        quick_loc_body = body_match.group(2)
        lines = quick_loc_body.splitlines()
        first_idx = next((i for i, line in enumerate(lines) if line.strip()), -1)
        if first_idx >= 0:
            first_line = lines[first_idx]
            updated_line = first_line

            updated_line = re.sub(
                r'(^\s*[-*]\s*)(SSS|S|A|B|C|D)(\s*[|｜])',
                rf'\1{correct_grade}\3',
                updated_line,
                count=1,
            )

            if updated_line == first_line:
                updated_line = re.sub(
                    r'(评级[：:]\s*\**)(SSS|S|A|B|C|D)(\**)',
                    rf'\1{correct_grade}\3',
                    updated_line,
                    count=1,
                )

            if updated_line == first_line:
                updated_line = re.sub(
                    r'(^\s*[-*]\s*\**)(SSS|S|A|B|C|D)(\**)(?=\s)',
                    rf'\1{correct_grade}\3',
                    updated_line,
                    count=1,
                )

            if updated_line == first_line:
                updated_line = re.sub(
                    r'(?<![A-Za-z0-9])(SSS|S|A|B|C|D)(?![A-Za-z0-9])',
                    correct_grade,
                    updated_line,
                    count=1,
                )

            if updated_line != first_line:
                body_grade_m = re.search(r'([A-Z][+-]?)', first_line)
                body_grade = body_grade_m.group(1) if body_grade_m else "?"
                if body_grade != correct_grade:
                    print(f"    ⚡ 评级自动修正(body): {body_grade} → {correct_grade}", flush=True)
                lines[first_idx] = updated_line
                new_body = "\n".join(lines)
                report = report.replace(quick_loc_body, new_body, 1)
                changed = True

    if changed:
        print("    ✅ 评级一致性已修正（meta + 正文）", flush=True)

    return report


def check_score_deviation(report: str, anchors: dict) -> tuple[list[dict], str]:
    """比较锚点分与 LLM 评分，偏离超过阈值时插入告警段。"""
    mode = anchors.get("mode")
    confidence = _safe_float(anchors.get("confidence"))
    if mode != "video" or confidence is None or confidence <= 0.3:
        return [], report

    scores = _load_scores(report)
    if scores is None:
        return [], report

    alerts: list[dict] = []
    for anchor_key, score_key, _ in _DEVIATION_ITEMS:
        anchor_obj = anchors.get(anchor_key)
        if not isinstance(anchor_obj, dict):
            continue
        anchor_score = _safe_float(anchor_obj.get("anchor"))
        llm_score = _safe_float(scores.get(score_key))
        if anchor_score is None or llm_score is None:
            continue
        deviation = round(llm_score - anchor_score, 1)
        if abs(deviation) <= 2.0:
            continue
        alerts.append({
            "dimension": anchor_key,
            "anchor": round(anchor_score, 1),
            "llm_score": round(llm_score, 1),
            "deviation": deviation,
            "reason": str(anchor_obj.get("reason") or ""),
        })

    if not alerts:
        return [], report

    section = _format_deviation_section(alerts)
    return alerts, report.rstrip() + "\n\n---\n\n" + section + "\n"


def compute_score_v7(scores: dict) -> dict:
    """V7 加法公式：短板决定 + 长板加成。与 v6 乘法公式双轨运行。"""
    b1 = _safe_float(scores.get("B1"))
    r1 = _safe_float(scores.get("R1"))
    m1 = _safe_float(scores.get("M1"))
    m2 = _safe_float(scores.get("M2"))
    g1 = _safe_float(scores.get("G1"))
    g2 = _safe_float(scores.get("G2"))

    if None in (b1, r1, m1, m2):
        return {"final_score_v7": None, "grade_v7": ""}

    if r1 >= 8:
        rhythm_adj = (r1 - 7) * 0.3
    elif r1 >= 5:
        rhythm_adj = 0.0
    else:
        rhythm_adj = -(5 - r1) * 0.4

    burst = min(max(0, m1 - 5) * 0.15 + max(0, m2 - 5) * 0.15, 1.5)

    raw = max(1.0, min(b1 + rhythm_adj + burst, 10.0))

    gate_vals = [v for v in [g1, g2] if v is not None]
    gate = min(gate_vals) if gate_vals else 10.0
    if gate < 3:
        ceiling = 4.5
    elif gate < 5:
        ceiling = 4.5 + (gate - 3) * 0.75
    else:
        ceiling = 10.0

    final = round(min(raw, ceiling), 2)

    grade = grade_from_score(final)

    return {
        "final_score_v7": final,
        "grade_v7": grade,
        "v7_base": b1,
        "v7_rhythm_adj": round(rhythm_adj, 3),
        "v7_burst": round(burst, 3),
        "v7_ceiling": ceiling,
    }
