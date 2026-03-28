#!/usr/bin/env python3
"""
合并三轮封面训练 dataset.json → replay_training manifest.all.json
按 vid 去重，保留训练元字段。
"""
from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
COVER_DIR = BASE_DIR / "docs" / ".cover_training"
OUT_DIR = BASE_DIR / "docs" / ".replay_training"

ROUNDS = [
    ("round1", COVER_DIR / "dataset.json"),
    ("round2", COVER_DIR / "round2" / "dataset.json"),
    ("round3", COVER_DIR / "round3" / "dataset.json"),
]


def main():
    seen: dict[str, dict] = {}
    round_stats: dict[str, int] = {}

    for round_name, path in ROUNDS:
        if not path.exists():
            print(f"  跳过 {round_name}: {path} 不存在")
            continue
        data = json.loads(path.read_text("utf-8"))
        videos = data.get("videos", [])
        count = 0
        for v in videos:
            vid = v.get("vid", "")
            if not vid:
                continue
            if vid not in seen:
                seen[vid] = {
                    "vid": vid,
                    "title": v.get("title", ""),
                    "channel": v.get("channel", ""),
                    "round": round_name,
                    "rank_group": v.get("rank_group", ""),
                    "daily_views": v.get("daily_views", 0),
                    "view_count": v.get("view_count", 0),
                    "duration": v.get("duration", 0),
                    "published_at": v.get("published_at", ""),
                    "source_dataset": str(path.relative_to(BASE_DIR)),
                }
                count += 1
        round_stats[round_name] = count
        print(f"  {round_name}: {len(videos)} 条 → 新增 {count} (去重后)")

    manifest = {
        "total": len(seen),
        "round_stats": round_stats,
        "videos": list(seen.values()),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "manifest.all.json"
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n合并完成: {len(seen)} 个视频 → {out_path}")
    for rn, c in round_stats.items():
        print(f"  {rn}: {c}")


if __name__ == "__main__":
    main()
