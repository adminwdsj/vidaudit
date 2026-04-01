"""评分阶段上下文解析。"""
from __future__ import annotations

import re

from lib.score_grading import compute_score_v7


def safe_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_first_score(text: str) -> float | None:
    match = re.search(r'(?<![A-Za-z])(10(?:\.0+)?|[1-9](?:\.\d+)?)\b', str(text or ""))
    if not match:
        return None
    value = float(match.group(1))
    return value if 1 <= value <= 10 else None


_OPS_V7_DIM_LABELS = [
    ("G1", ["前奏吸附力", "吸附力", "G1", "开头钩子", "钩子"]),
    ("G2", ["认知门槛", "G2", "秒懂"]),
    ("B1", ["内容回报力", "B1", "回报力", "回报密度"]),
    ("L1", ["台词引导力", "L1", "台词推进", "对白推进", "对白引导", "台词带动"]),
    ("R1", ["节奏控制力", "R1", "节奏"]),
    ("M1", ["沉浸拉力", "M1", "沉浸"]),
    ("M2", ["社交弹药", "M2", "弹药", "社交"]),
]


def match_ops_v7_dim(dim_text: str) -> str | None:
    normalized = str(dim_text or "").strip()
    marker = re.search(r'\((G[12]|B1|L1|R1|M[12])\)', normalized, re.I)
    if marker:
        return marker.group(1).upper()
    for dim_key, keywords in _OPS_V7_DIM_LABELS:
        if any(keyword in normalized for keyword in keywords):
            return dim_key
    return None


def parse_ops_v7_scores(text: str) -> dict[str, float]:
    scores: dict[str, float] = {}
    for line in str(text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) < 4:
            continue
        dim_key = match_ops_v7_dim(cells[1] if len(cells) > 1 else "")
        if not dim_key:
            continue
        for cell in cells[2:]:
            value = extract_first_score(cell)
            if value is not None:
                scores[dim_key] = value
                break
    return scores


def compute_v7_grade(final_score: float, g1: float | None, g2: float | None) -> str:
    grade = "D"
    for threshold, token in [(9.0, "SSS"), (8.2, "S"), (7.2, "A"), (5.5, "B"), (3.5, "C")]:
        if final_score >= threshold:
            grade = token
            break
    grade_order = ["D", "C", "B", "A", "S", "SSS"]
    gate_vals = [value for value in [g1, g2] if value is not None]
    if any(value < 3 for value in gate_vals):
        return "B" if grade_order.index(grade) > grade_order.index("B") else grade
    if any(value < 5 for value in gate_vals):
        return "A" if grade_order.index(grade) > grade_order.index("A") else grade
    return grade


def extract_predictions(text: str) -> dict:
    predictions: dict[str, str] = {}
    rank_match = re.search(r'频道表现排名\s*\|\s*(Top\s*\d+%|中位\s*\d+%|Bottom\s*\d+%)', text, re.I)
    if rank_match:
        predictions["channel_rank"] = rank_match.group(1).strip()
    completion_match = re.search(r'完播表现\s*\|\s*([><]?\s*\d+%?\s*(?:[-/]\s*\d+%)?)', text, re.I)
    if completion_match:
        predictions["completion"] = completion_match.group(1).strip()
    replay_match = re.search(r'重播概率\s*\|\s*([><]?\s*\d+%?\s*(?:[-/]\s*\d+%)?)', text, re.I)
    if replay_match:
        predictions["replay"] = replay_match.group(1).strip()
    bottom_match = re.search(r'Bottom\s*30%.*?最可能.*?原因.*?[：:？?]\s*(.+?)(?:\n|$)', text, re.I | re.S)
    if bottom_match:
        predictions["bottom_reason"] = bottom_match.group(1).strip()[:200]
    return predictions if predictions else {}


def extract_scoring_v7_context(text: str) -> dict[str, object]:
    """从 ops 原文里提取评分结论，并优先委托共享公式重算最终分与评级。"""
    scores = parse_ops_v7_scores(text)
    text_str = str(text or "")

    v7 = compute_score_v7(scores)
    base_score = v7.get("base")
    rhythm_factor = v7.get("rhythm")
    burst_factor = v7.get("burst")
    final_score = v7.get("final_score")
    grade = str(v7.get("grade") or "")

    if final_score is None:
        for pattern in [
            r'最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'=\s*最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'最终分\s*=\s*.*?=\s*(\d+(?:\.\d+)?)\s*(?:→|\n|$)',
            r'基础分[：:]\s*\d+(?:\.\d+)?\s*×\s*节奏[：:]\s*\d+(?:\.\d+)?\s*×\s*爆发[：:]\s*\d+(?:\.\d+)?\s*=\s*最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'底盘分[：:]\s*\d+(?:\.\d+)?\s*×\s*节奏[：:]\s*\d+(?:\.\d+)?\s*×\s*爆发[：:]\s*\d+(?:\.\d+)?\s*=\s*最终分[：:]\s*(\d+(?:\.\d+)?)',
        ]:
            matches = re.findall(pattern, text_str, re.DOTALL)
            if matches:
                final_score = float(matches[-1])
                break
        if final_score is None and scores:
            print("    ⚠ ops 输出缺少关键维度，且未找到可解析的最终分，跳过分数直通", flush=True)

    if not grade and final_score is not None:
        g1 = safe_float(scores.get("G1"))
        g2 = safe_float(scores.get("G2"))
        grade = compute_v7_grade(final_score, g1, g2)
    if not grade and scores:
        print("    ⚠ ops 输出中未找到可解析的评级，跳过评级直通", flush=True)

    predictions = extract_predictions(text_str)

    return {
        "scores": scores,
        "final_score": final_score,
        "grade": grade,
        "weighted": final_score,
        "base_score": base_score,
        "rhythm_factor": rhythm_factor,
        "burst_factor": burst_factor,
        "d2": scores.get("G1"),
        "d3": scores.get("G2"),
        "d6": scores.get("M2"),
        "predictions": predictions,
    }
