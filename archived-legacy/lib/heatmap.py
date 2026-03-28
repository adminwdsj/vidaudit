#!/usr/bin/env python3
"""热力图读取、冷区检测与摘要生成。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

try:
    from lib.common_utils import CACHE_DIR
except ModuleNotFoundError:
    from common_utils import CACHE_DIR


HeatmapPoint = tuple[float, float, float]


@dataclass(frozen=True)
class ColdZone:
    start_sec: float
    end_sec: float
    avg_value: float


def sec_to_mmss(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def _parse_standard_heatmap_list(raw_list) -> list[HeatmapPoint]:
    points: list[HeatmapPoint] = []
    if not isinstance(raw_list, list):
        return points
    for p in raw_list:
        if not isinstance(p, dict):
            continue
        try:
            start = float(p.get("start_time", 0.0))
            end = float(p.get("end_time", start))
            value = float(p.get("value", 0.0))
        except (TypeError, ValueError):
            continue
        points.append((start, max(end, start), value))
    return points


def _parse_heatmap_payload(raw) -> list[HeatmapPoint]:
    points: list[HeatmapPoint] = []

    if isinstance(raw, dict) and isinstance(raw.get("points"), list):
        points = _parse_standard_heatmap_list(raw.get("points"))
    elif isinstance(raw, dict) and isinstance(raw.get("heatMarkers"), list):
        for p in raw["heatMarkers"]:
            if not isinstance(p, dict):
                continue
            try:
                start = float(p.get("startMillis", 0.0)) / 1000.0
                end = float(p.get("endMillis", start * 1000.0)) / 1000.0
                value = float(p.get("intensityScoreNormalized", 0.0))
            except (TypeError, ValueError):
                continue
            points.append((start, max(end, start), value))
    elif isinstance(raw, dict) and isinstance(raw.get("heatmap"), list):
        points = _parse_standard_heatmap_list(raw.get("heatmap"))
    elif isinstance(raw, list):
        points = _parse_standard_heatmap_list(raw)

    points.sort(key=lambda x: x[0])
    return points


def load_heatmap_points(vid: str, cache_dir: Path = CACHE_DIR) -> list[HeatmapPoint]:
    """读取并标准化 heatmap 点位，兼容历史/新版 JSON 结构，并回退读取 meta.json 内的 heatmap。"""
    candidate_paths = [
        cache_dir / f"{vid}.heatmap.json",
        cache_dir / f"{vid}.meta.json",
    ]

    for path in candidate_paths:
        if not path.exists():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        points = _parse_heatmap_payload(raw)
        if points:
            return points

    return []


def build_text_structure_summary(vid: str, cache_dir: Path = CACHE_DIR) -> str:
    """纯文本模式：基于分镜结构生成摘要，替代 heatmap。"""
    scene_path = cache_dir / f"{vid}.scene.txt"
    if not scene_path.exists():
        return "- 纯文本模式：无 YouTube 热力图数据，无分镜稿。"
    scene_text = scene_path.read_text(encoding="utf-8")
    scene_count = len(re.findall(r'\[S\d+\]', scene_text))
    if scene_count == 0:
        return "- 纯文本模式：无 YouTube 热力图数据，分镜稿为空。"
    total_chars = len(scene_text.strip())
    avg_chars = total_chars // max(scene_count, 1)
    t1 = max(scene_count // 3, 1)
    t2 = t1 * 2
    return (
        f"- 纯文本模式：无 YouTube 热力图数据，以下为分镜结构信息\n"
        f"- 分镜总数: {scene_count}\n"
        f"- 平均每分镜字数: {avg_chars}\n"
        f"- 前段: [S01-S{t1:02d}] | 中段: [S{t1+1:02d}-S{t2:02d}] | 后段: [S{t2+1:02d}-S{scene_count:02d}]\n"
        f'- ⚠ 请对每个分镜做"钩子/回报/铺垫/冷场"功能标注，检测"预测冷区"并审视精彩段落位置是否被冷区埋没。'
    )


def _merge_cold_zones(cold_zones: list[ColdZone], merge_gap_sec: float) -> list[ColdZone]:
    if not cold_zones:
        return []
    merged: list[ColdZone] = [cold_zones[0]]
    for zone in cold_zones[1:]:
        prev = merged[-1]
        if zone.start_sec - prev.end_sec < merge_gap_sec:
            prev_len = max(prev.end_sec - prev.start_sec, 0.0)
            zone_len = max(zone.end_sec - zone.start_sec, 0.0)
            total_len = prev_len + zone_len
            merged_avg = (
                ((prev.avg_value * prev_len) + (zone.avg_value * zone_len)) / total_len
                if total_len > 0
                else prev.avg_value
            )
            merged[-1] = ColdZone(prev.start_sec, zone.end_sec, merged_avg)
        else:
            merged.append(zone)
    return merged


def detect_cold_zones(
    points: list[HeatmapPoint],
    low_threshold: float = 0.04,
    window_sec: float = 30.0,
    merge_gap_sec: float = 0.0,
) -> list[ColdZone]:
    """滑动窗口检测冷区；可选合并相邻冷区。"""
    if not points:
        return []

    cold_zones: list[ColdZone] = []
    i = 0
    while i < len(points):
        j = i
        window_vals = []
        window_end = points[i][0] + window_sec
        while j < len(points) and points[j][0] < window_end:
            window_vals.append(points[j][2])
            j += 1
        if not window_vals:
            i += 1
            continue

        win_avg = sum(window_vals) / len(window_vals)
        if win_avg < low_threshold:
            while j < len(points):
                ext_vals = [points[k][2] for k in range(max(j - 2, i), min(j + 1, len(points)))]
                if sum(ext_vals) / len(ext_vals) < low_threshold:
                    j += 1
                else:
                    break
            zone_start = points[i][0]
            zone_end = points[min(j - 1, len(points) - 1)][1]
            cold_zones.append(ColdZone(zone_start, zone_end, win_avg))
            i = j
        else:
            i += 1

    if merge_gap_sec > 0:
        return _merge_cold_zones(cold_zones, merge_gap_sec)
    return cold_zones


def build_heatmap_summary(vid: str, view_count: int = 0, cache_dir: Path = CACHE_DIR) -> str:
    """构建可直接喂给 LLM 的热力图摘要（视频模式）或分镜结构摘要（纯文本模式）。"""
    if vid.startswith("txt_"):
        return build_text_structure_summary(vid, cache_dir=cache_dir)

    points = load_heatmap_points(vid, cache_dir=cache_dir)
    if not points:
        return "- 无可用热力图数据（按字幕与内容语义分析，不做留存校准）。"

    peak_threshold = 0.15
    low_threshold = 0.04

    values = [v for _, _, v in points]
    first_val = values[0]
    avg_val = sum(values) / len(values)

    total_duration = max((end for _, end, _ in points), default=0.0)
    mid_start = total_duration * 0.3
    mid_end = total_duration * 0.7
    mid_values = [
        v for start, end, v in points
        if end > mid_start and start < mid_end
    ]
    mid_avg = (sum(mid_values) / len(mid_values)) if mid_values else 0.0

    peak_points = [(start, end, value) for start, end, value in points if value >= peak_threshold]

    merged_cold = detect_cold_zones(
        points,
        low_threshold=low_threshold,
        window_sec=30.0,
        merge_gap_sec=15.0,
    )
    total_cold_sec = sum(z.end_sec - z.start_sec for z in merged_cold)
    longest_cold = max(merged_cold, key=lambda x: x.end_sec - x.start_sec, default=None)

    bucket_sec = 120.0
    buckets: list[tuple[str, float]] = []
    t = 0.0
    while t < total_duration:
        bucket_end = min(t + bucket_sec, total_duration)
        bvals = [v for s, e, v in points if e > t and s < bucket_end]
        bavg = (sum(bvals) / len(bvals)) if bvals else 0.0
        label = f"{sec_to_mmss(t)}-{sec_to_mmss(bucket_end)}"
        buckets.append((label, bavg))
        t = bucket_end

    first_half_vals = [v for s, e, v in points if s < total_duration * 0.5]
    second_half_vals = [v for s, e, v in points if s >= total_duration * 0.5]
    first_half_avg = (sum(first_half_vals) / len(first_half_vals)) if first_half_vals else 0.0
    second_half_avg = (sum(second_half_vals) / len(second_half_vals)) if second_half_vals else 0.0
    survival_rate = (first_half_avg / first_val * 100) if first_val > 0 else 0.0

    last_q_vals = [v for s, e, v in points if s >= total_duration * 0.75]
    last_q_avg = (sum(last_q_vals) / len(last_q_vals)) if last_q_vals else 0.0
    rebound_rate = (last_q_avg / mid_avg * 100) if mid_avg > 0 else 0.0

    has_multi_peaks = len(peak_points) >= 5
    late_recovery = second_half_avg > first_half_avg * 0.8 and has_multi_peaks
    cliff_pattern = first_val > 0.3 and first_half_avg < first_val * 0.15 and second_half_avg < 0.05
    seabed_pattern = avg_val < 0.03 and any(v >= 0.5 for _, _, v in points[-5:]) if len(points) >= 5 else False

    if seabed_pattern:
        curve_type = "海底型（全程极低+结尾孤峰，观众在跳结局）"
    elif cliff_pattern:
        curve_type = "悬崖型（开局峰后持续下降，钩子后断链）"
    elif late_recovery:
        curve_type = "山脉型（多峰起伏，后段回升，留存健康）"
    else:
        curve_type = "平原型（无明显高峰低谷，互动平稳）"

    break_points = []
    for idx in range(1, len(buckets)):
        prev_val = buckets[idx - 1][1]
        curr_val = buckets[idx][1]
        if prev_val > 0.02 and curr_val < prev_val * 0.4:
            break_points.append(f"{buckets[idx][0]}（从{prev_val:.3f}骤降至{curr_val:.3f}）")

    hot_segments = sorted(peak_points, key=lambda x: x[2], reverse=True)[:8]

    strongest_peaks = sorted(peak_points, key=lambda x: x[2], reverse=True)[:3]
    peak_text = (
        "；".join(
            f"[{sec_to_mmss(s)}-{sec_to_mmss(e)}] value={v:.2f}"
            for s, e, v in strongest_peaks
        )
        if strongest_peaks else "无"
    )

    lines = [
        f"- 分段数: {len(points)}",
        f"- 开头互动值(首段): {first_val:.2f}",
        f"- 全片平均互动值: {avg_val:.3f}",
        f"- 中段平均互动值(30%-70%): {mid_avg:.3f}",
        f"- 前半段平均: {first_half_avg:.3f} | 后半段平均: {second_half_avg:.3f}",
        f"- 高互动峰数量(value>={peak_threshold}): {len(peak_points)}",
        f"- 冷区数量(滑动窗口30s均值<{low_threshold}): {len(merged_cold)}",
        f"- 冷区总时长: {int(total_cold_sec)}秒",
    ]

    if longest_cold:
        lines.append(
            f"- 最长冷区: [{sec_to_mmss(longest_cold.start_sec)}-{sec_to_mmss(longest_cold.end_sec)}]（{int(longest_cold.end_sec - longest_cold.start_sec)}秒）"
        )
    else:
        lines.append("- 最长冷区: 无")

    lines.append(f"- 最强3个互动峰: {peak_text}")

    lines.append("")
    lines.append("### 留存链诊断")
    lines.append(f"- 曲线类型: {curve_type}")
    lines.append(f"- 前半段存活率: {survival_rate:.0f}%（前50%均值/开头值）")
    lines.append(f"- 后段回弹率: {rebound_rate:.0f}%（后25%均值/中段均值）")
    if break_points:
        lines.append(f"- 断链点: {'; '.join(break_points)}")
    else:
        lines.append("- 断链点: 无明显断链")

    lines.append("")
    lines.append("### 观众互动曲线（每2分钟均值）")
    bar_max = max((b[1] for b in buckets), default=0.01)
    for label, bavg in buckets:
        bar_len = int(bavg / max(bar_max, 0.001) * 15)
        bar = "█" * bar_len
        lines.append(f"  {label} | {bavg:.3f} {bar}")

    if hot_segments:
        lines.append("")
        lines.append("### 热门片段（精彩段落候选推荐，请优先审视）")
        for s, e, v in hot_segments:
            lines.append(f"  - [{sec_to_mmss(s)}-{sec_to_mmss(e)}] value={v:.2f}")

    if view_count >= 50_000_000:
        lines.append("")
        lines.append("### ⚠ 高基数效应提示（播放量>5000万）")
        lines.append("- heatmap value 是归一化相对值：开头越强，后续衰减幅度在图上看起来越大，但实际观众绝对数量远超同类视频。")
        lines.append(f"- 本片中段归一化值{mid_avg:.3f}，在高播放量背景下仍代表大量活跃观众，不应视为'留存差'。")
        if len(peak_points) >= 15:
            lines.append(f"- 高互动峰多达{len(peak_points)}个，说明全片回报密度极高，冷区约束应放宽。")
        if first_val >= 0.80:
            lines.append("- 开头互动值≥0.80，说明封面×标题×钩子联合体极强，这本身是卓越维度表现。")
    elif view_count >= 10_000_000:
        lines.append("")
        lines.append("### ⚠ 高基数效应提示（播放量>1000万）")
        lines.append("- heatmap value 是归一化相对值，高播放量视频开头互动值通常很高，后续自然衰减幅度大——这不代表内容差。")
        lines.append(f"- 本片中段归一化值{mid_avg:.3f}，在千万级播放量背景下仍代表大量活跃观众。")
        if len(peak_points) >= 10:
            lines.append(f"- 高互动峰{len(peak_points)}个，回报密度在同类视频中偏高，冷区约束可适当放宽。")

    return "\n".join(lines)
