#!/usr/bin/env python3
"""
replay_recalibrate.py — 用 v2 校准算法重新计算已有分析结果的 F1
不调用 LLM，只重新读取 heatmap + 已提取的 highlights，重新计算。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.replay_train_analyze import calibrate, extract_highlights, _atomic_write_json

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
ANALYSIS_DIR = TRAINING_DIR / "analysis"


def recalibrate_model(model: str) -> dict:
    model_dir = ANALYSIS_DIR / model
    results = []

    for rnd in ("round1", "round2", "round3"):
        rdir = model_dir / rnd
        if not rdir.exists():
            continue
        hm_dir = TRAINING_DIR / rnd

        for f in sorted(rdir.glob("*.analysis.json")):
            try:
                old = json.loads(f.read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                continue

            vid = old.get("vid", f.stem.replace(".analysis", ""))
            hm_path = hm_dir / f"{vid}.heatmap.json"
            meta_path = hm_dir / f"{vid}.meta.json"

            if not hm_path.exists():
                results.append({
                    "vid": vid, "round": rnd,
                    "old_f1": old.get("f1", 0), "new_f1": 0,
                    "reason": "no_heatmap_file",
                })
                continue

            try:
                hm_data = json.loads(hm_path.read_text("utf-8"))
                heatmap = hm_data.get("points", [])
            except (json.JSONDecodeError, OSError):
                continue

            view_count = old.get("view_count", 0)
            if not view_count and meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text("utf-8"))
                    view_count = meta.get("view_count", 0)
                except (json.JSONDecodeError, OSError):
                    pass

            duration = old.get("duration", 0)
            llm_output = old.get("llm_output", "")

            highlights = extract_highlights(llm_output) if llm_output else []
            if old.get("hits"):
                highlights = [{"start": h["start"], "end": h["end"], "text": h.get("text", "")}
                              for h in old["hits"]]

            if not heatmap:
                results.append({
                    "vid": vid, "round": rnd,
                    "old_f1": old.get("f1", 0), "new_f1": 0,
                    "reason": "empty_heatmap",
                })
                continue

            cal = calibrate(highlights, heatmap, duration, view_count)

            results.append({
                "vid": vid, "round": rnd,
                "old_f1": old.get("f1", 0),
                "new_f1": cal["f1"],
                "old_hit_rate": old.get("hit_rate", 0),
                "new_hit_rate": cal["hit_rate"],
                "old_coverage": old.get("coverage", 0),
                "new_coverage": cal["coverage"],
                "num_peaks_raw": cal["num_peaks_raw"],
                "num_peaks_content": cal["num_peaks_content"],
                "num_peaks_skipped": cal["num_peaks_skipped"],
                "curve_type": cal["curve_type"],
                "threshold": cal["threshold"],
            })

    return results


def summarize(results: list[dict], model: str) -> dict:
    valid = [r for r in results if "new_f1" in r and r.get("num_peaks_content", 0) >= 1]
    all_with_f1 = [r for r in results if "new_f1" in r]

    old_f1s = [r["old_f1"] for r in all_with_f1]
    new_f1s = [r["new_f1"] for r in all_with_f1]
    old_avg = sum(old_f1s) / len(old_f1s) if old_f1s else 0
    new_avg = sum(new_f1s) / len(new_f1s) if new_f1s else 0

    valid_old = [r["old_f1"] for r in valid]
    valid_new = [r["new_f1"] for r in valid]
    valid_old_avg = sum(valid_old) / len(valid_old) if valid_old else 0
    valid_new_avg = sum(valid_new) / len(valid_new) if valid_new else 0

    curves = {}
    for r in all_with_f1:
        c = r.get("curve_type", "?")
        curves[c] = curves.get(c, 0) + 1

    skipped_total = sum(r.get("num_peaks_skipped", 0) for r in all_with_f1)

    return {
        "model": model,
        "total": len(all_with_f1),
        "valid_content_peaks": len(valid),
        "old_avg_f1_all": round(old_avg, 3),
        "new_avg_f1_all": round(new_avg, 3),
        "delta_all": round(new_avg - old_avg, 3),
        "old_avg_f1_valid": round(valid_old_avg, 3),
        "new_avg_f1_valid": round(valid_new_avg, 3),
        "delta_valid": round(valid_new_avg - valid_old_avg, 3),
        "peaks_skipped_total": skipped_total,
        "curve_distribution": curves,
        "new_f1_dist": {
            ">=0.8": sum(1 for f in valid_new if f >= 0.8),
            "0.6-0.8": sum(1 for f in valid_new if 0.6 <= f < 0.8),
            "0.4-0.6": sum(1 for f in valid_new if 0.4 <= f < 0.6),
            "0.2-0.4": sum(1 for f in valid_new if 0.2 <= f < 0.4),
            "<0.2": sum(1 for f in valid_new if f < 0.2),
        },
    }


def main():
    models = ["gpt-5.4", "Gemini-CS-46", "Gemini-3-Flash"]
    all_summaries = {}

    for model in models:
        model_dir = ANALYSIS_DIR / model
        if not model_dir.exists():
            print(f"  跳过 {model}: 目录不存在")
            continue

        print(f"\n{'═' * 50}")
        print(f"  重新校准: {model}")
        print(f"{'═' * 50}")

        results = recalibrate_model(model)
        s = summarize(results, model)
        all_summaries[model] = s

        print(f"  总数: {s['total']}, 有效(content peaks>=1): {s['valid_content_peaks']}")
        print(f"  旧 F1 (全部): {s['old_avg_f1_all']:.1%}  → 新 F1: {s['new_avg_f1_all']:.1%}  Δ={s['delta_all']:+.1%}")
        print(f"  旧 F1 (有效): {s['old_avg_f1_valid']:.1%}  → 新 F1: {s['new_avg_f1_valid']:.1%}  Δ={s['delta_valid']:+.1%}")
        print(f"  伪高峰过滤总数: {s['peaks_skipped_total']}")
        print(f"  曲线分布: {s['curve_distribution']}")
        print(f"  新F1分布(有效): {s['new_f1_dist']}")

    out_path = ANALYSIS_DIR / "recalibration_comparison.json"
    _atomic_write_json(out_path, {
        "models": all_summaries,
        "ts": datetime.now().isoformat(),
    })
    print(f"\n  对比结果: {out_path}")


if __name__ == "__main__":
    main()
