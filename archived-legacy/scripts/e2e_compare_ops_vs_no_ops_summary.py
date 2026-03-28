#!/usr/bin/env python3
"""
汇总 Step 3 有 ops / 无 ops 烟雾结果，输出基础自动指标对比。

当前聚焦：
1. 亮点命中率（亮点时间段是否覆盖 heatmap 高峰）
2. 问题命中率（问题时间段是否覆盖 cold zone）
3. 结构完整度（关键章节是否齐全）
4. 报告长度（字符数）

说明：
- 这是烟雾阶段的“自动筛查器”，不是最终人工盲评替代品
- 只比较 Step 3 对照输出：
  - docs/.sub_cache/<vid>.step3.with_ops.md
  - docs/.sub_cache/<vid>.step3.no_ops.md

用法：
  python3 scripts/e2e_compare_ops_vs_no_ops_summary.py
  python3 scripts/e2e_compare_ops_vs_no_ops_summary.py --input <smoke_summary.json>
  python3 scripts/e2e_compare_ops_vs_no_ops_summary.py --input <smoke_summary.json> --write-per-video
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.common_utils import atomic_write_json
from lib.heatmap import detect_cold_zones, load_heatmap_points
from scripts.heatmap_calibrate import extract_highlights
from scripts.ops_train_analyze import parse_time_ranges

CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
ANALYSIS_DIR = TRAINING_DIR / "analysis_step3"

REQUIRED_SECTIONS = [
    "## 总评总览",
    "## 快速定位",
    "## 故事速览",
    "## 故事线×观众体验",
    "## 亮点深拆",
    "## 问题诊断",
    "## 可复用的认知",
    "## 延伸参考",
    "<!--meta:",
    "<!--scores:",
]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def latest_smoke_summary() -> Path:
    files = sorted(ANALYSIS_DIR.glob("step3_ops_vs_no_ops_smoke_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError("找不到 step3 smoke summary 文件")
    return files[0]


def overlap(a_start: float, a_end: float, b_start: float, b_end: float, tolerance: float = 0.0) -> bool:
    return not (a_end < b_start - tolerance or b_end < a_start - tolerance)


def score_highlight_hits(vid: str, report_text: str) -> dict:
    highlights = extract_highlights(report_text)
    points = load_heatmap_points(vid)
    peaks = [p for p in points if float(p[2] or 0) > 0.35 and float(p[0] or 0) > 30]

    total = len(highlights)
    hits = 0
    detailed = []
    for hl in highlights:
        start = float(hl.get("start") or 0)
        end = float(hl.get("end") or start)
        hit = any(overlap(start, end, float(p[0]), float(p[1]), tolerance=20.0) for p in peaks)
        if hit:
            hits += 1
        detailed.append({
            "start": start,
            "end": end,
            "hit": hit,
        })

    return {
        "hit_rate": round(hits / total, 3) if total else -1,
        "total": total,
        "hits": hits,
        "peak_count": len(peaks),
        "details": detailed,
    }


def score_problem_hits(report_text: str, cold_zones: list) -> dict:
    problem_ranges = parse_time_ranges(
        report_text,
        section_marker="**3）问题认知归因**",
        stop_markers=["**4）可复用的认知提炼**", "**5）标题优化", "## 可复用的认知", "## 延伸参考"],
    )
    if not problem_ranges:
        problem_ranges = parse_time_ranges(
            report_text,
            section_marker="## 问题诊断",
            stop_markers=["## 可复用的认知", "## 延伸参考"],
        )

    total = len(problem_ranges)
    hits = 0
    detailed = []
    for start, end in problem_ranges:
        hit = any(overlap(start, end, float(cz.start_sec), float(cz.end_sec), tolerance=20.0) for cz in cold_zones)
        if hit:
            hits += 1
        detailed.append({
            "start": start,
            "end": end,
            "hit": hit,
        })

    return {
        "hit_rate": round(hits / total, 3) if total else -1,
        "total": total,
        "hits": hits,
        "cold_zone_count": len(cold_zones),
        "details": detailed,
    }


def score_structure(report_text: str) -> dict:
    present = {marker: (marker in report_text) for marker in REQUIRED_SECTIONS}
    score = round(sum(1 for ok in present.values() if ok) / len(REQUIRED_SECTIONS), 3)
    return {
        "score": score,
        "present": present,
    }


def extract_meta_bits(report_text: str) -> dict:
    report_scores = {}
    scores_match = re.search(r'<!--scores:(.*?)-->', report_text)
    if scores_match:
        try:
            report_scores = json.loads(scores_match.group(1))
        except json.JSONDecodeError:
            report_scores = {}
    report_meta = {}
    meta_match = re.search(r'<!--meta:(.*?)-->', report_text)
    if meta_match:
        try:
            report_meta = json.loads(meta_match.group(1))
        except json.JSONDecodeError:
            report_meta = {}
    return {
        "score": report_meta.get("score", "—"),
        "weighted": report_scores.get("weighted"),
        "char_count": len(report_text),
    }


def evaluate_variant(vid: str, report_path: Path, cold_zones: list) -> dict:
    report_text = read_text(report_path)
    return {
        "path": str(report_path),
        "highlight": score_highlight_hits(vid, report_text),
        "problem": score_problem_hits(report_text, cold_zones),
        "structure": score_structure(report_text),
        "meta": extract_meta_bits(report_text),
    }


def summarize_numeric(values: list[float]) -> float:
    valid = [v for v in values if isinstance(v, (int, float)) and v >= 0]
    if not valid:
        return -1
    return round(sum(valid) / len(valid), 3)


def aggregate(per_video: list[dict]) -> dict:
    with_ops_hl = summarize_numeric([item["with_ops"]["highlight"]["hit_rate"] for item in per_video])
    no_ops_hl = summarize_numeric([item["no_ops"]["highlight"]["hit_rate"] for item in per_video])
    with_ops_prob = summarize_numeric([item["with_ops"]["problem"]["hit_rate"] for item in per_video])
    no_ops_prob = summarize_numeric([item["no_ops"]["problem"]["hit_rate"] for item in per_video])
    with_ops_struct = summarize_numeric([item["with_ops"]["structure"]["score"] for item in per_video])
    no_ops_struct = summarize_numeric([item["no_ops"]["structure"]["score"] for item in per_video])
    with_ops_chars = summarize_numeric([float(item["with_ops"]["meta"]["char_count"]) for item in per_video])
    no_ops_chars = summarize_numeric([float(item["no_ops"]["meta"]["char_count"]) for item in per_video])

    preference = {
        "highlight_better_with_ops": sum(
            1 for item in per_video
            if item["with_ops"]["highlight"]["hit_rate"] > item["no_ops"]["highlight"]["hit_rate"]
        ),
        "problem_better_with_ops": sum(
            1 for item in per_video
            if item["with_ops"]["problem"]["hit_rate"] > item["no_ops"]["problem"]["hit_rate"]
        ),
        "structure_better_with_ops": sum(
            1 for item in per_video
            if item["with_ops"]["structure"]["score"] > item["no_ops"]["structure"]["score"]
        ),
        "total_videos": len(per_video),
    }

    return {
        "avg_highlight_hit_rate": {
            "with_ops": with_ops_hl,
            "no_ops": no_ops_hl,
            "delta": round(with_ops_hl - no_ops_hl, 3) if with_ops_hl >= 0 and no_ops_hl >= 0 else None,
        },
        "avg_problem_hit_rate": {
            "with_ops": with_ops_prob,
            "no_ops": no_ops_prob,
            "delta": round(with_ops_prob - no_ops_prob, 3) if with_ops_prob >= 0 and no_ops_prob >= 0 else None,
        },
        "avg_structure_score": {
            "with_ops": with_ops_struct,
            "no_ops": no_ops_struct,
            "delta": round(with_ops_struct - no_ops_struct, 3) if with_ops_struct >= 0 and no_ops_struct >= 0 else None,
        },
        "avg_char_count": {
            "with_ops": with_ops_chars,
            "no_ops": no_ops_chars,
            "delta": round(with_ops_chars - no_ops_chars, 1) if with_ops_chars >= 0 and no_ops_chars >= 0 else None,
        },
        "preference_counts": preference,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="汇总 Step3 有 ops / 无 ops 烟雾结果")
    parser.add_argument("--input", type=str, default="", help="指定 smoke summary.json；默认取最新一份")
    parser.add_argument("--write-per-video", action="store_true", help="额外为每个视频写一份逐项对比 json")
    args = parser.parse_args()

    smoke_path = Path(args.input) if args.input else latest_smoke_summary()
    smoke = read_json(smoke_path)
    selected_videos = smoke.get("selected_videos") or []

    if not selected_videos:
        print(f"❌ smoke summary 中没有 selected_videos: {smoke_path}")
        sys.exit(1)

    per_video: list[dict] = []
    skipped: list[dict] = []
    for item in selected_videos:
        vid = str(item.get("vid") or "").strip()
        if not vid:
            continue
        with_ops_path = CACHE_DIR / f"{vid}.step3.with_ops.md"
        no_ops_path = CACHE_DIR / f"{vid}.step3.no_ops.md"
        if not with_ops_path.exists() or not no_ops_path.exists():
            skipped.append({"vid": vid, "reason": "missing_compare_reports"})
            continue

        cold_zones = detect_cold_zones(load_heatmap_points(vid))
        row = {
            "vid": vid,
            "title": item.get("title", vid),
            "rank_group": item.get("rank_group", "unknown"),
            "with_ops": evaluate_variant(vid, with_ops_path, cold_zones),
            "no_ops": evaluate_variant(vid, no_ops_path, cold_zones),
        }
        per_video.append(row)

        if args.write_per_video:
            detail_path = ANALYSIS_DIR / f"{vid}.ops_vs_no_ops.detail.json"
            atomic_write_json(detail_path, row)

    summary = {
        "ts": datetime.now().isoformat(),
        "kind": "step3_ops_vs_no_ops_auto_summary",
        "source_smoke_summary": str(smoke_path),
        "sample_size": len(selected_videos),
        "evaluated": len(per_video),
        "skipped": skipped,
        "aggregate": aggregate(per_video),
        "per_video": per_video,
    }

    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = ANALYSIS_DIR / f"step3_ops_vs_no_ops_auto_summary_{ts_tag}.json"
    atomic_write_json(out_path, summary)

    agg = summary["aggregate"]
    print(f"\n{'═' * 64}")
    print("Step 3 有 ops / 无 ops 自动汇总")
    print(f"{'═' * 64}")
    print(f"来源: {smoke_path}")
    print(f"评估样本: {summary['evaluated']} / {summary['sample_size']}")
    print(f"亮点命中: with_ops={agg['avg_highlight_hit_rate']['with_ops']} | no_ops={agg['avg_highlight_hit_rate']['no_ops']} | delta={agg['avg_highlight_hit_rate']['delta']}")
    print(f"问题命中: with_ops={agg['avg_problem_hit_rate']['with_ops']} | no_ops={agg['avg_problem_hit_rate']['no_ops']} | delta={agg['avg_problem_hit_rate']['delta']}")
    print(f"结构完整: with_ops={agg['avg_structure_score']['with_ops']} | no_ops={agg['avg_structure_score']['no_ops']} | delta={agg['avg_structure_score']['delta']}")
    print(f"报告长度: with_ops={agg['avg_char_count']['with_ops']} | no_ops={agg['avg_char_count']['no_ops']} | delta={agg['avg_char_count']['delta']}")
    pref = agg["preference_counts"]
    print(f"with_ops 更优计数: 亮点={pref['highlight_better_with_ops']} | 问题={pref['problem_better_with_ops']} | 结构={pref['structure_better_with_ops']} / {pref['total_videos']}")
    print(f"结果: {out_path}")
    print(f"{'═' * 64}\n")


if __name__ == "__main__":
    main()
