#!/usr/bin/env python3
"""热力图校准核心逻辑：主线与脚本共用的解析与校准函数。"""
from __future__ import annotations

import json
import re

try:
    from lib.common_utils import CACHE_DIR
except ModuleNotFoundError:
    from common_utils import CACHE_DIR


TS_RANGE_RE = r'(?:[\[【])?(\d{1,3}):(\d{2})\s*[-‑‒–—−]\s*(\d{1,3}):(\d{2})(?:[\]】])?'


def parse_timestamps(text: str) -> list[tuple[float, float]]:
    """从文本中提取时间范围 [start_sec, end_sec]（支持带/不带括号）。"""
    ranges = []
    for m in re.finditer(TS_RANGE_RE, text or ""):
        start = int(m.group(1)) * 60 + int(m.group(2))
        end = int(m.group(3)) * 60 + int(m.group(4))
        if end <= start:
            continue
        ranges.append((float(start), float(end)))
    return ranges


def _clean_md_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r'^\s*#{1,6}\s*', '', s)
    s = re.sub(r'^\s*(?:[-*•]+|\d+[\.、)])\s*', '', s)
    s = s.replace('**', '').replace('__', '').strip()
    s = re.sub(r'\s+', ' ', s)
    return s.strip(' |-')


def extract_highlights(report_md: str) -> list[dict]:
    """从报告中提取重播热点及其时间范围（兼容旧标题、bullet、表格、三级标题等格式）。"""
    section = ""
    for heading in ("重播热点预测", "精彩段落", "亮点深拆"):
        m = re.search(
            rf'##\s*(?:\d+[）)\.、]\s*)?{re.escape(heading)}[^\n]*\n(.*?)(?=\n## |\Z)',
            report_md,
            re.DOTALL,
        )
        if m:
            section = m.group(1)
            break
    if not section:
        return []
    lines = section.split('\n')
    highlights: list[dict] = []
    seen: set[tuple[int, int]] = set()

    for i, raw in enumerate(lines):
        row = raw.strip()
        if not row:
            continue

        if row.startswith('|') and row.endswith('|') and '---' not in row:
            cells = [c.strip() for c in row.strip('|').split('|')]
            if len(cells) >= 2:
                ts_idx = -1
                for idx, cell in enumerate(cells):
                    if parse_timestamps(cell):
                        ts_idx = idx
                        break
                if ts_idx >= 0:
                    ranges = parse_timestamps(cells[ts_idx])
                    if ranges:
                        start, end = ranges[0]
                        key = (int(start), int(end))
                        if key in seen:
                            continue
                        seen.add(key)

                        title_source = cells[ts_idx + 1] if ts_idx + 1 < len(cells) else ''
                        reason = cells[ts_idx + 2] if ts_idx + 2 < len(cells) else ''
                        emotion = title_source
                        title = _clean_md_text(re.sub(TS_RANGE_RE, '', title_source).strip())
                        if not title:
                            title = _clean_md_text(reason[:30]) if reason else f"[{int(start//60):02d}:{int(start%60):02d}-{int(end//60):02d}:{int(end%60):02d}] 精彩片段"

                        highlights.append({
                            'start': start,
                            'end': end,
                            'title': title,
                            'emotion': _clean_md_text(emotion),
                        })
                        continue

        ranges = parse_timestamps(row)
        if not ranges:
            continue

        start, end = ranges[0]
        key = (int(start), int(end))
        if key in seen:
            continue
        seen.add(key)

        title_raw = re.sub(TS_RANGE_RE, '', row)
        title_raw = re.sub(r'^(?:时间|改哪里)\s*[：:]', '', title_raw)
        title_raw = re.sub(r'^(?:情绪|情绪变化)\s*[：:]\s*', '', title_raw)
        title = _clean_md_text(title_raw)

        emotion = ''
        for j in range(i, min(i + 4, len(lines))):
            cand = _clean_md_text(lines[j])
            emo_m = re.search(r'情绪(?:变化)?\s*[：:]\s*(.+?)(?:$|\s{2,}|\s*[|。；;])', cand)
            if emo_m:
                emotion = _clean_md_text(emo_m.group(1))
                break

        if (not title) or title in {'情绪', '时间'}:
            for j in range(i + 1, min(i + 5, len(lines))):
                nxt = _clean_md_text(lines[j])
                if not nxt:
                    continue
                if parse_timestamps(nxt):
                    break
                if re.match(r'^(?:时间|情绪|观众反应原因|原因)\s*[：:]', nxt):
                    continue
                title = nxt
                break

        if not title:
            title = f"[{int(start//60):02d}:{int(start%60):02d}-{int(end//60):02d}:{int(end%60):02d}] 精彩片段"

        highlights.append({
            'start': start,
            'end': end,
            'title': title,
            'emotion': emotion,
        })

    return highlights


def classify_failure_mode(hits: list[dict], peaks: list[dict], meta: dict) -> str:
    """分类重播热点预测失败模式。"""
    if not hits:
        return "no_predictions"

    misses = [h for h in hits if isinstance(h, dict) and not h.get("hit")]
    duration = float(meta.get("duration") or 0)

    uncovered_peaks = []
    for peak in peaks:
        covered = any(
            abs(float(peak.get("start_time") or 0) - float(hit.get("start") or 0)) < 30
            for hit in hits
            if isinstance(hit, dict) and hit.get("hit")
        )
        if not covered:
            uncovered_peaks.append(peak)

    if not misses and not uncovered_peaks:
        return "none"

    if duration > 0 and misses:
        miss_positions = [float(h.get("start") or 0) / duration for h in misses]
        if miss_positions and all(pos > 0.6 for pos in miss_positions):
            return "late_segment_bias"

    miss_hm_values = [float(h.get("heatmap_value") or 0) for h in misses]
    if misses and miss_hm_values and all(val < 0.1 for val in miss_hm_values):
        return "narrative_vs_replay"

    if duration > 0 and uncovered_peaks and all(float(p.get("start_time") or 0) > duration * 0.8 for p in uncovered_peaks):
        return "ending_miss"

    return "mixed"


def calibrate_video(
    vid: str,
    *,
    report_text: str | None = None,
    meta_dict: dict | None = None,
) -> dict | None:
    """对单个视频做热力图校准。"""
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    report_path = CACHE_DIR / f"{vid}.report.md"

    if meta_dict is None and not meta_path.exists():
        print(f"  ⚠ 缺少文件: {vid}")
        return None
    if report_text is None and not report_path.exists():
        print(f"  ⚠ 缺少文件: {vid}")
        return None

    meta = meta_dict if meta_dict is not None else json.loads(meta_path.read_text("utf-8"))
    heatmap = meta.get("heatmap", [])
    if not heatmap:
        heatmap_path = CACHE_DIR / f"{vid}.heatmap.json"
        if heatmap_path.exists():
            try:
                heatmap_raw = json.loads(heatmap_path.read_text("utf-8"))
                if isinstance(heatmap_raw, dict):
                    heatmap = heatmap_raw.get("points") or heatmap_raw.get("heatmap") or []
                elif isinstance(heatmap_raw, list):
                    heatmap = heatmap_raw
            except (json.JSONDecodeError, OSError):
                heatmap = []
    if not heatmap:
        print(f"  ⚠ 无热力图数据: {vid}")
        return None

    report = report_text if report_text is not None else report_path.read_text("utf-8")
    highlights = extract_highlights(report)
    if not highlights:
        print(f"  ⚠ 无重播热点: {vid}")
        return None

    duration = meta.get("duration", 0)
    title = meta.get("title", vid)

    threshold = 0.35
    backtrace_window = 45
    peaks = [h for h in heatmap if h["value"] > threshold and h["start_time"] > 30]

    hits = []
    for hl in highlights:
        expanded_start = max(0, hl["start"] - 15)
        expanded_end = hl["end"] + 15

        max_hm_value = 0.0
        for p in heatmap:
            if p["start_time"] < expanded_end and p["end_time"] > expanded_start:
                max_hm_value = max(max_hm_value, p["value"])
        forward_hit = max_hm_value > threshold

        backtrace_hm = 0.0
        bt_start = max(0, hl["start"] - backtrace_window - 15)
        bt_end = hl["start"]
        if bt_end > bt_start:
            for p in heatmap:
                if p["start_time"] < bt_end and p["end_time"] > bt_start:
                    backtrace_hm = max(backtrace_hm, p["value"])
        backtrace_hit = backtrace_hm > threshold

        hit = forward_hit or backtrace_hit
        hits.append({
            **hl,
            "heatmap_value": round(max_hm_value, 3),
            "backtrace_value": round(backtrace_hm, 3),
            "hit": hit,
            "hit_type": "forward" if forward_hit else ("backtrace" if backtrace_hit else "miss"),
        })

    hit_rate = sum(1 for h in hits if h["hit"]) / len(hits) if hits else 0

    covered = 0
    for p in peaks:
        for hl in highlights:
            expanded_start = max(0, hl["start"] - 15)
            expanded_end = hl["end"] + 15
            if p["start_time"] < expanded_end and p["end_time"] > expanded_start:
                covered += 1
                break
            bt_start = max(0, hl["start"] - backtrace_window - 15)
            bt_end = hl["start"]
            if bt_end > bt_start and p["start_time"] < bt_end and p["end_time"] > bt_start:
                covered += 1
                break

    coverage = covered / len(peaks) if peaks else 0
    if hit_rate + coverage > 0:
        f1 = 2 * hit_rate * coverage / (hit_rate + coverage)
    else:
        f1 = 0

    return {
        "vid": vid,
        "title": title,
        "duration": duration,
        "num_highlights": len(highlights),
        "num_peaks": len(peaks),
        "hit_rate": round(hit_rate, 3),
        "coverage": round(coverage, 3),
        "f1": round(f1, 3),
        "failure_mode": classify_failure_mode(hits, peaks, meta),
        "predictability": "high" if f1 >= 0.6 else ("medium" if f1 >= 0.3 else "low"),
        "hits": hits,
        "heatmap": heatmap,
    }


__all__ = [
    "TS_RANGE_RE",
    "parse_timestamps",
    "extract_highlights",
    "classify_failure_mode",
    "calibrate_video",
]
