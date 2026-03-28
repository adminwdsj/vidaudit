#!/usr/bin/env python3
"""锚点分预计算与格式化。"""
from __future__ import annotations

import re

try:
    from lib.common_utils import CACHE_DIR
    from lib.heatmap import load_heatmap_points, detect_cold_zones
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from heatmap import load_heatmap_points, detect_cold_zones


def compute_anchor_scores(vid: str, meta: dict) -> dict:
    """用 heatmap + meta 预计算可量化维度的锚点分，供 LLM 在 ±1.5 范围内微调。"""
    view_count = (meta.get("view_count") or 0)
    is_text = vid.startswith("txt_")

    if is_text:
        scene_path = CACHE_DIR / f"{vid}.scene.txt"
        if scene_path.exists():
            scene_text = scene_path.read_text(encoding="utf-8")
            scene_count = len(re.findall(r'\[S\d+\]', scene_text))
        else:
            scene_count = 0
        return {
            "d2_hook": {"anchor": 6.0, "reason": "纯文本无heatmap，默认中性", "adjustable": 2.0},
            "d4_emotion": {"anchor": 6.0, "reason": "纯文本无曲线类型", "adjustable": 2.0},
            "d5_reward": {"anchor": 6.0, "reason": f"纯文本{scene_count}个分镜，需LLM判断回报密度", "adjustable": 2.0},
            "confidence": 0.3,
            "mode": "text",
        }

    points = load_heatmap_points(vid)
    if not points:
        return {
            "d2_hook": {"anchor": 6.0, "reason": "无heatmap数据", "adjustable": 2.0},
            "d4_emotion": {"anchor": 6.0, "reason": "无heatmap数据", "adjustable": 2.0},
            "d5_reward": {"anchor": 6.0, "reason": "无heatmap数据", "adjustable": 2.0},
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
        d2 = 9.0
        d2_reason = f"钩子窗口{hook_window_sec}s均值={hook_avg:.2f}，钩子极强"
    elif hook_avg >= 0.50:
        d2 = 7.0
        d2_reason = f"钩子窗口{hook_window_sec}s均值={hook_avg:.2f}，钩子合格"
    elif hook_avg >= 0.30:
        d2 = 5.5
        d2_reason = f"钩子窗口{hook_window_sec}s均值={hook_avg:.2f}，钩子偏弱"
    else:
        d2 = 4.0
        d2_reason = f"钩子窗口{hook_window_sec}s均值={hook_avg:.2f}，钩子很弱"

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
        d4, curve = 4.0, "海底型"
        d4_reason = "海底型曲线，全程极低+结尾孤峰"
    elif cliff:
        d4, curve = 5.0, "悬崖型"
        d4_reason = "悬崖型曲线，钩子后断链"
    elif late_recovery:
        d4, curve = 8.0, "山脉型"
        d4_reason = f"山脉型曲线，{len(peak_points)}个互动峰"
    else:
        d4, curve = 6.0, "平原型"
        d4_reason = "平原型曲线，无明显高峰低谷"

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
        d5 = 9.0
    elif cold_ratio < 0.12:
        d5 = 8.0
    elif cold_ratio < 0.20:
        d5 = 7.0
    elif cold_ratio < 0.30:
        d5 = 6.0
    else:
        d5 = 4.5
    d5_reason = f"冷区占比{cold_ratio:.0%}（{int(cold_sec)}秒/{int(total_duration)}秒）"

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
        d5 = max(d5 - 2.0, 1.0)
        d5_reason += f"；最长连续冷段{int(max_cold_streak)}秒(>300s)惩罚-2"
    elif max_cold_streak > 180:
        d5 = max(d5 - 1.0, 1.0)
        d5_reason += f"；最长连续冷段{int(max_cold_streak)}秒(>180s)惩罚-1"

    if view_count >= 50_000_000:
        d5 = min(d5 + 1.0, 9.0)
        d5_reason += f"；高基数校准+1（{view_count//1_000_000}M播放）"
    elif view_count >= 10_000_000:
        d5 = min(d5 + 0.5, 9.0)
        d5_reason += f"；高基数校准+0.5（{view_count//1_000_000}M播放）"

    return {
        "d2_hook": {"anchor": d2, "reason": d2_reason, "adjustable": 1.5},
        "d4_emotion": {"anchor": d4, "reason": d4_reason, "adjustable": 1.5},
        "d5_reward": {"anchor": d5, "reason": d5_reason, "adjustable": 1.5},
        "confidence": 0.85,
        "mode": "video",
        "curve_type": curve,
        "max_cold_streak_sec": int(max_cold_streak),
    }


def format_anchor_scores(anchors: dict) -> str:
    """将锚点分格式化为可注入 user_msg 的文本段。"""
    if anchors["confidence"] < 0.3:
        return (
            "## 预计算锚点分（置信度: 低，仅供参考）\n"
            "纯文本模式或无heatmap，以下锚点仅为中性默认值，LLM 可自由调整。\n"
        )
    lines = [
        f"## 预计算锚点分（置信度: {anchors['confidence']:.2f}）",
        "以下是 heatmap 参考线，代表数据层面的表现。你的评分代表内容层面的判断。",
        "两者可以一致也可以不一致——一致说明数据和内容判断吻合，不一致说明可能存在“好内容但数据不好看”或“数据好看但内容一般”的情况。",
        "如果你的评分和参考线偏离超过 2 分，请说清楚为什么你认为内容判断和数据表现不一致：",
    ]
    for key, label in [("d2_hook", "开头钩子(门槛)"), ("d4_emotion", "情绪拉扯×承诺兑现(核心50%)"), ("d5_reward", "每分钟回报密度(核心50%)")]:
        d = anchors[key]
        lines.append(f"- {label}: 锚点 {d['anchor']:.1f}/10（{d['reason']}，可调±{d['adjustable']}）")
    lines.append("- 其余维度（封面穿透力、承诺兑现度、秒懂度、分享驱动力）请自主评分。")
    cold_streak = anchors.get("max_cold_streak_sec", 0)
    if cold_streak > 0:
        lines.append(f"- 最长连续冷段: {cold_streak}秒")
    return "\n".join(lines)
