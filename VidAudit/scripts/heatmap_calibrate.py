#!/usr/bin/env python3
"""
heatmap_calibrate.py — 热力图校准：模型预测重播热点 vs YouTube 实际热力高峰

输出：
  1. 每个视频的命中率（模型预测的段落是否落在热力高峰区间）
  2. 每个视频的覆盖率（热力高峰区间是否被模型预测覆盖）
  3. 汇总统计
  4. 热力图 + 预测叠加的 JSON 数据（供前端可视化）

用法：
  python3 heatmap_calibrate.py                    # 校准所有已有报告的视频
  python3 heatmap_calibrate.py -7AhPzV6yi8        # 校准单个视频
"""
from __future__ import annotations

import json, re, subprocess, sys
from datetime import date, datetime
from pathlib import Path
from urllib.request import urlopen

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
OUT_DIR = BASE_DIR / "audit-web-astro" / "public" / "reports"
YT_DLP_CHECK_PATH = CACHE_DIR / "yt_dlp_version_check.json"
PYPI_YT_DLP_URL = "https://pypi.org/pypi/yt-dlp/json"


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


def _load_daily_check_state() -> dict:
    if not YT_DLP_CHECK_PATH.exists():
        return {}
    try:
        data = json.loads(YT_DLP_CHECK_PATH.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _save_daily_check_state(data: dict) -> None:
    YT_DLP_CHECK_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def _get_local_ytdlp_version() -> str:
    try:
        result = subprocess.run(['yt-dlp', '--version'], capture_output=True, text=True, timeout=20)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ''
    if result.returncode != 0:
        return ''
    return str(result.stdout or '').strip()


def _get_latest_ytdlp_version() -> str:
    with urlopen(PYPI_YT_DLP_URL, timeout=20) as resp:
        payload = json.loads(resp.read().decode('utf-8'))
    info = payload.get('info') if isinstance(payload, dict) else {}
    return str((info or {}).get('version') or '').strip()


def maybe_check_ytdlp_update_once_per_day() -> None:
    today = date.today().isoformat()
    state = _load_daily_check_state()
    if state.get('checked_on') == today:
        return

    local_version = _get_local_ytdlp_version()
    latest_version = ''
    error = ''
    try:
        latest_version = _get_latest_ytdlp_version()
    except Exception as e:
        error = str(e)

    if local_version and latest_version:
        if local_version == latest_version:
            print(f'ℹ️ yt-dlp 已是最新版本：{local_version}', flush=True)
        else:
            print(f'⚠️ yt-dlp 可更新：当前 {local_version}，最新 {latest_version}', flush=True)
    elif local_version:
        print(f'ℹ️ yt-dlp 当前版本：{local_version}（本次未拿到最新版信息）', flush=True)
    else:
        print('⚠️ 未检测到可用的 yt-dlp 命令', flush=True)

    state.update({
        'checked_on': today,
        'checked_at': datetime.now().isoformat(),
        'local_version': local_version,
        'latest_version': latest_version,
        'error': error,
    })
    _save_daily_check_state(state)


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

        # 表格行：兼容旧格式（时间|情绪|原因）和新格式（序号|时间范围|重播类型|触发点...）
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

        # 情绪优先从当前行/后续行提取
        emotion = ''
        for j in range(i, min(i + 4, len(lines))):
            cand = _clean_md_text(lines[j])
            emo_m = re.search(r'情绪(?:变化)?\s*[：:]\s*(.+?)(?:$|\s{2,}|\s*[|。；;])', cand)
            if emo_m:
                emotion = _clean_md_text(emo_m.group(1))
                break

        # 标题兜底：向后找最近的说明行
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


def compute_overlap(pred_start: float, pred_end: float,
                    hm_start: float, hm_end: float) -> float:
    """计算两个区间的重叠比例（相对于预测区间）。"""
    overlap_start = max(pred_start, hm_start)
    overlap_end = min(pred_end, hm_end)
    if overlap_start >= overlap_end:
        return 0.0
    pred_len = max(pred_end - pred_start, 1.0)
    return (overlap_end - overlap_start) / pred_len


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

    # 热力高峰：value > 阈值（排除开头 30 秒的自然高峰）
    threshold = 0.35
    backtrace_window = 45  # 前推45秒检查回溯高峰
    peaks = [h for h in heatmap if h["value"] > threshold and h["start_time"] > 30]

    # 1. 命中率：每个预测段落，检查是否落在热力高峰区间
    hits = []
    for hl in highlights:
        # 正向匹配：扩展预测区间 ±15 秒
        expanded_start = max(0, hl["start"] - 15)
        expanded_end = hl["end"] + 15

        max_hm_value = 0.0
        for p in heatmap:
            if p["start_time"] < expanded_end and p["end_time"] > expanded_start:
                max_hm_value = max(max_hm_value, p["value"])
        forward_hit = max_hm_value > threshold

        # 回溯匹配：重播热点前推 backtrace_window 秒有热力高峰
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

    # 2. 覆盖率：每个热力高峰，检查是否被预测覆盖（含回溯）
    covered = 0
    for p in peaks:
        for hl in highlights:
            expanded_start = max(0, hl["start"] - 15)
            expanded_end = hl["end"] + 15
            if p["start_time"] < expanded_end and p["end_time"] > expanded_start:
                covered += 1
                break
            # 回溯覆盖
            bt_start = max(0, hl["start"] - backtrace_window - 15)
            bt_end = hl["start"]
            if bt_end > bt_start and p["start_time"] < bt_end and p["end_time"] > bt_start:
                covered += 1
                break

    coverage = covered / len(peaks) if peaks else 0

    # 3. 精度分数（F1-like）
    if hit_rate + coverage > 0:
        f1 = 2 * hit_rate * coverage / (hit_rate + coverage)
    else:
        f1 = 0

    result = {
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

    return result


def print_report(results: list[dict]):
    """打印校准报告。"""
    print(f"\n{'═' * 70}")
    print(f"  热力图校准报告")
    print(f"{'═' * 70}\n")

    total_hits = 0
    total_preds = 0
    total_covered = 0
    total_peaks = 0

    for r in results:
        hit_count = sum(1 for h in r["hits"] if h["hit"])
        print(f"📺 {r['title'][:50]}")
        print(f"   预测段落: {r['num_highlights']} | 热力高峰: {r['num_peaks']}")
        print(f"   命中率: {r['hit_rate']:.0%} ({hit_count}/{r['num_highlights']})")
        print(f"   覆盖率: {r['coverage']:.0%}")
        print(f"   F1: {r['f1']:.0%}")
        print()

        for h in r["hits"]:
            m1, s1 = divmod(int(h["start"]), 60)
            m2, s2 = divmod(int(h["end"]), 60)
            ht = h.get("hit_type", "miss")
            if ht == "forward":
                icon = "✅"
            elif ht == "backtrace":
                icon = "🔄"
            else:
                icon = "❌"
            bt_info = f" bt={h.get('backtrace_value',0):.3f}" if h.get("backtrace_value",0) > 0.2 else ""
            print(f"   {icon} [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] "
                  f"heatmap={h['heatmap_value']:.3f}{bt_info} | {h['title'][:30]}")

        print()
        total_hits += hit_count
        total_preds += r["num_highlights"]
        total_covered += int(r["coverage"] * r["num_peaks"])
        total_peaks += r["num_peaks"]

    # 汇总
    avg_hit = total_hits / total_preds if total_preds else 0
    avg_cov = total_covered / total_peaks if total_peaks else 0
    avg_f1 = 2 * avg_hit * avg_cov / (avg_hit + avg_cov) if (avg_hit + avg_cov) > 0 else 0

    print(f"{'─' * 70}")
    print(f"  汇总: {len(results)} 个视频")
    print(f"  总命中率: {avg_hit:.0%} ({total_hits}/{total_preds})")
    print(f"  总覆盖率: {avg_cov:.0%} ({total_covered}/{total_peaks})")
    print(f"  总 F1: {avg_f1:.0%}")
    print(f"{'─' * 70}")


def main():
    maybe_check_ytdlp_update_once_per_day()
    vids = sys.argv[1:] if len(sys.argv) > 1 else []

    if not vids:
        # 自动发现所有有报告的视频
        for f in sorted(CACHE_DIR.glob("*.report.md")):
            vid = f.stem.replace(".report", "")
            vids.append(vid)

    if not vids:
        print("❌ 没有找到可校准的视频")
        sys.exit(1)

    print(f"🔬 热力图校准: {len(vids)} 个视频\n")

    results = []
    for vid in vids:
        print(f"  处理: {vid}...", flush=True)
        r = calibrate_video(vid)
        if r:
            results.append(r)

    if not results:
        print("❌ 没有可用的校准结果")
        sys.exit(1)

    print_report(results)

    # 输出 JSON 供前端可视化
    out_path = OUT_DIR / "heatmap-calibration.json"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_data = []
    for r in results:
        out_data.append({
            "vid": r["vid"],
            "title": r["title"],
            "duration": r["duration"],
            "hit_rate": r["hit_rate"],
            "coverage": r["coverage"],
            "f1": r["f1"],
            "failure_mode": r.get("failure_mode", "unknown"),
            "predictability": r.get("predictability", "unknown"),
            "hits": r["hits"],
            "heatmap": r["heatmap"],
        })
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), "utf-8")
    print(f"\n📊 校准数据已写入: {out_path}")


if __name__ == "__main__":
    main()
