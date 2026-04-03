#!/usr/bin/env python3
"""锚点分预计算与格式化。"""
from __future__ import annotations

import re

try:
    from lib.common_utils import CACHE_DIR
    from lib.heatmap import detect_cold_zones, load_heatmap_points
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from heatmap import detect_cold_zones, load_heatmap_points


def compute_anchor_scores(vid: str, meta: dict) -> dict:
    """用 heatmap + meta 预计算关键锚点分，供 LLM 在合理范围内校准。"""
    view_count = meta.get("view_count") or 0
    is_text = vid.startswith("txt_")

    if is_text:
        scene_path = CACHE_DIR / f"{vid}.scene.txt"
        if scene_path.exists():
            scene_text = scene_path.read_text(encoding="utf-8")
            scene_count = len(re.findall(r"\[S\d+\]", scene_text))
        else:
            scene_count = 0
        return {
            "G1": {"anchor": 6.0, "reason": "纯文本无 heatmap，默认中性", "adjustable": 2.0},
            "B1": {"anchor": 6.0, "reason": f"纯文本 {scene_count} 个分镜，需结合承诺兑现与回报密度判断", "adjustable": 2.0},
            "R1": {"anchor": 6.0, "reason": "纯文本无留存曲线，只给节奏中性参考", "adjustable": 2.0},
            "confidence": 0.3,
            "mode": "text",
        }

    points = load_heatmap_points(vid)
    if not points:
        return {
            "G1": {"anchor": 6.0, "reason": "无 heatmap 数据", "adjustable": 2.0},
            "B1": {"anchor": 6.0, "reason": "无 heatmap 数据", "adjustable": 2.0},
            "R1": {"anchor": 6.0, "reason": "无 heatmap 数据", "adjustable": 2.0},
            "confidence": 0.2,
            "mode": "video_no_heatmap",
        }

    values = [v for _, _, v in points]
    first_val = values[0]
    total_duration = max((end for _, end, _ in points), default=0.0)

    duration = meta.get("duration") or total_duration
    if duration < 300:
        hook_window_sec = 15
    elif duration <= 900:
        hook_window_sec = 30
    else:
        hook_window_sec = 45

    hook_vals = [v for s, _, v in points if s < hook_window_sec]
    hook_avg = (sum(hook_vals) / len(hook_vals)) if hook_vals else first_val

    if hook_avg >= 0.80:
        g1 = 9.0
        g1_reason = f"钩子窗口 {hook_window_sec}s 均值={hook_avg:.2f}，开场吸附力极强"
    elif hook_avg >= 0.50:
        g1 = 7.0
        g1_reason = f"钩子窗口 {hook_window_sec}s 均值={hook_avg:.2f}，开场吸附力合格"
    elif hook_avg >= 0.30:
        g1 = 5.5
        g1_reason = f"钩子窗口 {hook_window_sec}s 均值={hook_avg:.2f}，开场吸附力偏弱"
    else:
        g1 = 4.0
        g1_reason = f"钩子窗口 {hook_window_sec}s 均值={hook_avg:.2f}，开场很难把人留住"

    avg_val = sum(values) / len(values)
    peak_points = [(s, e, v) for s, e, v in points if v >= 0.15]
    first_half_vals = [v for s, _, v in points if s < total_duration * 0.5]
    second_half_vals = [v for s, _, v in points if s >= total_duration * 0.5]
    first_half_avg = (sum(first_half_vals) / len(first_half_vals)) if first_half_vals else 0.0
    second_half_avg = (sum(second_half_vals) / len(second_half_vals)) if second_half_vals else 0.0
    has_multi_peaks = len(peak_points) >= 5
    late_recovery = second_half_avg > first_half_avg * 0.8 and has_multi_peaks
    cliff = first_val > 0.3 and first_half_avg < first_val * 0.15 and second_half_avg < 0.05
    seabed = avg_val < 0.03 and len(points) >= 5 and any(v >= 0.5 for _, _, v in points[-5:])

    if seabed:
        b1, curve = 4.0, "海底型"
        b1_reason = "海底型曲线，全程极低 + 结尾孤峰，主体回报明显不足"
    elif cliff:
        b1, curve = 5.0, "悬崖型"
        b1_reason = "悬崖型曲线，钩子后很快断链，承诺兑现能力偏弱"
    elif late_recovery:
        b1, curve = 8.0, "山脉型"
        b1_reason = f"山脉型曲线，{len(peak_points)} 个互动峰，核心段持续给回报"
    else:
        b1, curve = 6.0, "平原型"
        b1_reason = "平原型曲线，无明显高峰低谷，内容回报稳定但不够炸"

    low_threshold = 0.04
    cold_zones = detect_cold_zones(
        points,
        low_threshold=low_threshold,
        window_sec=30.0,
        merge_gap_sec=0.0,
    )
    cold_sec = sum(z.end_sec - z.start_sec for z in cold_zones)
    cold_ratio = cold_sec / total_duration if total_duration > 0 else 0.0
    if cold_ratio < 0.05:
        r1 = 9.0
    elif cold_ratio < 0.12:
        r1 = 8.0
    elif cold_ratio < 0.20:
        r1 = 7.0
    elif cold_ratio < 0.30:
        r1 = 6.0
    else:
        r1 = 4.5
    r1_reason = f"冷区占比 {cold_ratio:.0%}（{int(cold_sec)} 秒/{int(total_duration)} 秒）"

    max_cold_streak = 0.0
    streak_start = -1
    for idx_p in range(len(points)):
        if points[idx_p][2] < low_threshold:
            if streak_start < 0:
                streak_start = idx_p
        else:
            if streak_start >= 0:
                streak_len = points[idx_p][0] - points[streak_start][0]
                max_cold_streak = max(max_cold_streak, streak_len)
                streak_start = -1
    if streak_start >= 0:
        streak_len = points[-1][1] - points[streak_start][0]
        max_cold_streak = max(max_cold_streak, streak_len)

    if max_cold_streak > 300:
        r1 = max(r1 - 2.0, 1.0)
        r1_reason += f"；最长连续冷段 {int(max_cold_streak)} 秒 (>300s) 惩罚 -2"
    elif max_cold_streak > 180:
        r1 = max(r1 - 1.0, 1.0)
        r1_reason += f"；最长连续冷段 {int(max_cold_streak)} 秒 (>180s) 惩罚 -1"

    if view_count >= 50_000_000:
        r1 = min(r1 + 1.0, 9.0)
        r1_reason += f"；高基数校准 +1（{view_count // 1_000_000}M 播放）"
    elif view_count >= 10_000_000:
        r1 = min(r1 + 0.5, 9.0)
        r1_reason += f"；高基数校准 +0.5（{view_count // 1_000_000}M 播放）"

    return {
        "G1": {"anchor": g1, "reason": g1_reason, "adjustable": 1.5},
        "B1": {"anchor": b1, "reason": b1_reason, "adjustable": 1.5},
        "R1": {"anchor": r1, "reason": r1_reason, "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
        "curve_type": curve,
        "max_cold_streak_sec": int(max_cold_streak),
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
        "两者可以一致也可以不一致——一致说明数据和内容判断吻合，不一致说明可能存在“好内容但数据不好看”或“数据好看但内容一般”的情况。",
        "如果你的评分和参考线偏离超过 2 分，请说清楚为什么你认为内容判断和数据表现不一致：",
    ]
    for key, label in [
        ("G1", "前奏吸附力(G1)"),
        ("B1", "内容回报力(B1)"),
        ("R1", "节奏控制力(R1)"),
    ]:
        item = anchors.get(key) or {}
        lines.append(
            f"- {label}: 锚点 {float(item.get('anchor') or 0):.1f}/10（{item.get('reason') or '无说明'}，可调±{float(item.get('adjustable') or 0):.1f}）"
        )
    lines.append("- 其余维度（G2 / L1 / M1 / M2）请结合故事、诊断与文本本身独立判断。")
    cold_streak = anchors.get("max_cold_streak_sec", 0)
    if cold_streak > 0:
        lines.append(f"- 最长连续冷段: {cold_streak} 秒")
    return "\n".join(lines)
