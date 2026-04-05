#!/usr/bin/env python3
"""锚点分预计算与格式化。"""
from __future__ import annotations

import re

try:
    from lib.common_utils import CACHE_DIR
    from lib.heatmap import detect_cold_zones, load_heatmap_points
    from lib.scoring_dims import ANCHOR_DIMS, hook_window_sec
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from heatmap import detect_cold_zones, load_heatmap_points
    from scoring_dims import ANCHOR_DIMS, hook_window_sec

# ── G1 吸附力阈值 ──
G1_STRONG = 0.80
G1_OK = 0.50
G1_WEAK = 0.30

# ── B1 回报力：峰值与曲线检测 ──
PEAK_THRESHOLD = 0.15
PEAK_MIN_COUNT = 5

# ── R1 节奏控制力 ──
COLD_THRESHOLD = 0.04
COLD_RATIO_TIERS = [(0.05, 9.0), (0.12, 8.0), (0.20, 7.0), (0.30, 6.0)]
COLD_STREAK_SEVERE = 300
COLD_STREAK_MODERATE = 180
HIGH_VIEW_50M = 50_000_000
HIGH_VIEW_10M = 10_000_000

# ── 纯文本/无数据默认值 ──
DEFAULT_ANCHOR = 6.0
DEFAULT_ADJUSTABLE = 2.0
VIDEO_ADJUSTABLE = 1.5


def _text_fallback(vid: str) -> dict:
    scene_path = CACHE_DIR / f"{vid}.scene.txt"
    scene_count = 0
    if scene_path.exists():
        scene_text = scene_path.read_text(encoding="utf-8")
        scene_count = len(re.findall(r"\[S\d+\]", scene_text))
    return {
        "G1": {"anchor": DEFAULT_ANCHOR, "reason": "纯文本无 heatmap，默认中性", "adjustable": DEFAULT_ADJUSTABLE},
        "B1": {"anchor": DEFAULT_ANCHOR, "reason": f"纯文本 {scene_count} 个分镜，需结合承诺兑现与回报密度判断", "adjustable": DEFAULT_ADJUSTABLE},
        "R1": {"anchor": DEFAULT_ANCHOR, "reason": "纯文本无留存曲线，只给节奏中性参考", "adjustable": DEFAULT_ADJUSTABLE},
        "confidence": 0.3,
        "mode": "text",
    }


def _no_heatmap_fallback() -> dict:
    return {
        "G1": {"anchor": DEFAULT_ANCHOR, "reason": "无 heatmap 数据", "adjustable": DEFAULT_ADJUSTABLE},
        "B1": {"anchor": DEFAULT_ANCHOR, "reason": "无 heatmap 数据", "adjustable": DEFAULT_ADJUSTABLE},
        "R1": {"anchor": DEFAULT_ANCHOR, "reason": "无 heatmap 数据", "adjustable": DEFAULT_ADJUSTABLE},
        "confidence": 0.2,
        "mode": "video_no_heatmap",
    }


def _compute_g1(hook_vals: list[float], first_val: float, hook_win: int) -> tuple[float, str]:
    hook_avg = (sum(hook_vals) / len(hook_vals)) if hook_vals else first_val
    if hook_avg >= G1_STRONG:
        return 9.0, f"钩子窗口 {hook_win}s 均值={hook_avg:.2f}，开场吸附力极强"
    if hook_avg >= G1_OK:
        return 7.0, f"钩子窗口 {hook_win}s 均值={hook_avg:.2f}，开场吸附力合格"
    if hook_avg >= G1_WEAK:
        return 5.5, f"钩子窗口 {hook_win}s 均值={hook_avg:.2f}，开场吸附力偏弱"
    return 4.0, f"钩子窗口 {hook_win}s 均值={hook_avg:.2f}，开场很难把人留住"


def _compute_b1(points: list[tuple[float, float, float]], total_duration: float) -> tuple[float, str, str]:
    values = [v for _, _, v in points]
    first_val = values[0]
    avg_val = sum(values) / len(values)

    peak_points = [(s, e, v) for s, e, v in points if v >= PEAK_THRESHOLD]
    first_half_vals = [v for s, _, v in points if s < total_duration * 0.5]
    second_half_vals = [v for s, _, v in points if s >= total_duration * 0.5]
    first_half_avg = (sum(first_half_vals) / len(first_half_vals)) if first_half_vals else 0.0
    second_half_avg = (sum(second_half_vals) / len(second_half_vals)) if second_half_vals else 0.0

    has_multi_peaks = len(peak_points) >= PEAK_MIN_COUNT
    late_recovery = second_half_avg > first_half_avg * 0.8 and has_multi_peaks
    cliff = first_val > 0.3 and first_half_avg < first_val * 0.15 and second_half_avg < 0.05
    seabed = avg_val < 0.03 and len(points) >= 5 and any(v >= 0.5 for _, _, v in points[-5:])

    if seabed:
        return 4.0, "海底型曲线，全程极低 + 结尾孤峰，主体回报明显不足", "海底型"
    if cliff:
        return 5.0, "悬崖型曲线，钩子后很快断链，承诺兑现能力偏弱", "悬崖型"
    if late_recovery:
        return 8.0, f"山脉型曲线，{len(peak_points)} 个互动峰，核心段持续给回报", "山脉型"
    return 6.0, "平原型曲线，无明显高峰低谷，内容回报稳定但不够炸", "平原型"


def _compute_r1(
    points: list[tuple[float, float, float]],
    total_duration: float,
    view_count: int,
) -> tuple[float, str, float]:
    cold_zones = detect_cold_zones(points, low_threshold=COLD_THRESHOLD, window_sec=30.0, merge_gap_sec=0.0)
    cold_sec = sum(z.end_sec - z.start_sec for z in cold_zones)
    cold_ratio = cold_sec / total_duration if total_duration > 0 else 0.0

    r1 = 4.5
    for threshold, score in COLD_RATIO_TIERS:
        if cold_ratio < threshold:
            r1 = score
            break
    reason = f"冷区占比 {cold_ratio:.0%}（{int(cold_sec)} 秒/{int(total_duration)} 秒）"

    max_cold_streak = _max_cold_streak(points)

    if max_cold_streak > COLD_STREAK_SEVERE:
        r1 = max(r1 - 2.0, 1.0)
        reason += f"；最长连续冷段 {int(max_cold_streak)} 秒 (>300s) 惩罚 -2"
    elif max_cold_streak > COLD_STREAK_MODERATE:
        r1 = max(r1 - 1.0, 1.0)
        reason += f"；最长连续冷段 {int(max_cold_streak)} 秒 (>180s) 惩罚 -1"

    if view_count >= HIGH_VIEW_50M:
        r1 = min(r1 + 1.0, 9.0)
        reason += f"；高基数校准 +1（{view_count // 1_000_000}M 播放）"
    elif view_count >= HIGH_VIEW_10M:
        r1 = min(r1 + 0.5, 9.0)
        reason += f"；高基数校准 +0.5（{view_count // 1_000_000}M 播放）"

    return r1, reason, max_cold_streak


def _max_cold_streak(points: list[tuple[float, float, float]]) -> float:
    best = 0.0
    streak_start = -1
    for idx in range(len(points)):
        if points[idx][2] < COLD_THRESHOLD:
            if streak_start < 0:
                streak_start = idx
        else:
            if streak_start >= 0:
                best = max(best, points[idx][0] - points[streak_start][0])
                streak_start = -1
    if streak_start >= 0:
        best = max(best, points[-1][1] - points[streak_start][0])
    return best


def compute_anchor_scores(vid: str, meta: dict) -> dict:
    """用 heatmap + meta 预计算关键锚点分，供 LLM 在合理范围内校准。"""
    if vid.startswith("txt_"):
        return _text_fallback(vid)

    points = load_heatmap_points(vid)
    if not points:
        return _no_heatmap_fallback()

    values = [v for _, _, v in points]
    first_val = values[0]
    total_duration = max((end for _, end, _ in points), default=0.0)
    duration = meta.get("duration") or total_duration
    view_count = meta.get("view_count") or 0

    hook_win = hook_window_sec(duration)
    hook_vals = [v for s, _, v in points if s < hook_win]

    g1, g1_reason = _compute_g1(hook_vals, first_val, hook_win)
    b1, b1_reason, curve = _compute_b1(points, total_duration)
    r1, r1_reason, max_cold = _compute_r1(points, total_duration, view_count)

    return {
        "G1": {"anchor": g1, "reason": g1_reason, "adjustable": VIDEO_ADJUSTABLE},
        "B1": {"anchor": b1, "reason": b1_reason, "adjustable": VIDEO_ADJUSTABLE},
        "R1": {"anchor": r1, "reason": r1_reason, "adjustable": VIDEO_ADJUSTABLE},
        "confidence": 0.85,
        "mode": "video",
        "curve_type": curve,
        "max_cold_streak_sec": int(max_cold),
    }


def format_anchor_scores(anchors: dict) -> str:
    """将锚点分格式化为可注入 user_msg 的文本段。"""
    confidence = float(anchors.get("confidence") or 0)
    if confidence < 0.3:
        return (
            "## 预计算锚点分（置信度: 低，仅供参考）\n"
            "纯文本模式或无 heatmap，以下锚点仅为中性默认值，LLM 可结合故事与诊断自由调整。\n"
        )

    lines = [
        f"## 预计算锚点分（置信度: {confidence:.2f}）",
        "以下是 heatmap 参考线，代表数据层面的表现。你的评分代表内容层面的判断。",
        '两者可以一致也可以不一致——一致说明数据和内容判断吻合，不一致说明可能存在"好内容但数据不好看"或"数据好看但内容一般"的情况。',
        "如果你的评分和参考线偏离超过 2 分，请说清楚为什么你认为内容判断和数据表现不一致：",
    ]
    for d in ANCHOR_DIMS:
        item = anchors.get(d.key) or {}
        lines.append(
            f"- {d.label}: 锚点 {float(item.get('anchor') or 0):.1f}/10（{item.get('reason') or '无说明'}，可调±{float(item.get('adjustable') or 0):.1f}）"
        )
    lines.append("- 其余维度（G2 / L1 / M1 / M2）请结合故事、诊断与文本本身独立判断。")
    cold_streak = anchors.get("max_cold_streak_sec", 0)
    if cold_streak > 0:
        lines.append(f"- 最长连续冷段: {cold_streak} 秒")
    return "\n".join(lines)
