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


try:
    from lib.heatmap_calibration import calibrate_video, classify_failure_mode, extract_highlights, parse_timestamps
except ModuleNotFoundError:
    from heatmap_calibration import calibrate_video, classify_failure_mode, extract_highlights, parse_timestamps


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
