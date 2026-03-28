#!/usr/bin/env python3
"""
replay_summary.py — 汇总三轮 replay-training 抓取结果
扫描 docs/.replay_training/{round}/ 实际文件，与 manifest 对照，
生成最终 summary 和训练就绪清单。

输出：
  docs/.replay_training/status/final_summary.json
  docs/.replay_training/training_ready.json   — 可直接用于后续训练的视频清单
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
MANIFEST_PATH = TRAINING_DIR / "manifest.all.json"
STATUS_DIR = TRAINING_DIR / "status"


def scan_round(round_name: str, manifest_videos: list[dict]) -> list[dict]:
    """扫描某轮目录，返回每个 vid 的实际文件状态。"""
    rdir = TRAINING_DIR / round_name
    round_vids = [v for v in manifest_videos if v["round"] == round_name]
    results = []

    for v in round_vids:
        vid = v["vid"]
        meta_path = rdir / f"{vid}.meta.json"
        heatmap_path = rdir / f"{vid}.heatmap.json"
        subs_path = rdir / f"{vid}.subs.txt"

        meta_ok = meta_path.exists()
        heatmap_ok = heatmap_path.exists()
        subs_ok = subs_path.exists()

        meta_data = {}
        if meta_ok:
            try:
                meta_data = json.loads(meta_path.read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                pass

        heatmap_points = 0
        if heatmap_ok:
            try:
                hm = json.loads(heatmap_path.read_text("utf-8"))
                heatmap_points = len(hm.get("points", []))
            except (json.JSONDecodeError, OSError):
                pass

        subs_len = 0
        if subs_ok:
            try:
                subs_len = len(subs_path.read_text("utf-8"))
            except OSError:
                pass

        results.append({
            "vid": vid,
            "round": round_name,
            "rank_group": v.get("rank_group", ""),
            "title": v.get("title", meta_data.get("title", "")),
            "channel": v.get("channel", meta_data.get("channel", "")),
            "daily_views": v.get("daily_views", 0),
            "duration": meta_data.get("duration", v.get("duration", 0)),
            "has_meta": meta_ok,
            "has_heatmap": heatmap_ok,
            "heatmap_points": heatmap_points,
            "has_subs": subs_ok,
            "subs_chars": subs_len,
            "training_ready": meta_ok and (heatmap_ok or subs_ok),
        })

    return results


def main():
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    all_videos = manifest["videos"]

    all_results = []
    for rnd in ("round1", "round2", "round3"):
        results = scan_round(rnd, all_videos)
        all_results.extend(results)

    total = len(all_results)
    has_meta = sum(1 for r in all_results if r["has_meta"])
    has_heatmap = sum(1 for r in all_results if r["has_heatmap"])
    has_subs = sum(1 for r in all_results if r["has_subs"])
    training_ready = sum(1 for r in all_results if r["training_ready"])
    no_meta = [r["vid"] for r in all_results if not r["has_meta"]]

    round_breakdown = {}
    for rnd in ("round1", "round2", "round3"):
        rr = [r for r in all_results if r["round"] == rnd]
        round_breakdown[rnd] = {
            "total": len(rr),
            "has_meta": sum(1 for r in rr if r["has_meta"]),
            "has_heatmap": sum(1 for r in rr if r["has_heatmap"]),
            "has_subs": sum(1 for r in rr if r["has_subs"]),
            "training_ready": sum(1 for r in rr if r["training_ready"]),
        }

    summary = {
        "total": total,
        "has_meta": has_meta,
        "has_heatmap": has_heatmap,
        "has_subs": has_subs,
        "training_ready": training_ready,
        "missing_meta_vids": no_meta,
        "round_breakdown": round_breakdown,
        "ts": datetime.now().isoformat(),
    }

    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = STATUS_DIR / "final_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    ready_list = [r for r in all_results if r["training_ready"]]
    ready_path = TRAINING_DIR / "training_ready.json"
    ready_path.write_text(
        json.dumps({"total": len(ready_list), "videos": ready_list}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"\n{'═' * 60}")
    print(f"  Replay Training 最终汇总")
    print(f"{'═' * 60}")
    print(f"  总视频数:       {total}")
    print(f"  有元数据:       {has_meta}")
    print(f"  有热力图:       {has_heatmap}")
    print(f"  有字幕:         {has_subs}")
    print(f"  训练就绪:       {training_ready} ({training_ready*100//total}%)")
    if no_meta:
        print(f"  缺失元数据:     {len(no_meta)} → {no_meta}")
    print()
    for rnd, info in round_breakdown.items():
        t = info["total"]
        print(f"  {rnd}: {t} 个  meta={info['has_meta']}  heatmap={info['has_heatmap']}  subs={info['has_subs']}  ready={info['training_ready']}")
    print()
    print(f"  最终汇总:  {summary_path}")
    print(f"  训练清单:  {ready_path}")
    print(f"{'═' * 60}\n")


if __name__ == "__main__":
    main()
