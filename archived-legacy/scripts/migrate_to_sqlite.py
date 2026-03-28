#!/usr/bin/env python3
"""把 docs/.sub_cache 里的现有报告迁移到 SQLite。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from lib.db import sync_video
from lib.pipeline_guard import CACHE_DIR


def safe_load_json(path: Path):
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def main() -> None:
    report_files = sorted(CACHE_DIR.glob("*.report.md"))
    total = len(report_files)
    ok = 0
    failed = 0

    print(f"开始迁移到 SQLite，共 {total} 份报告")
    for report_path in report_files:
        vid = report_path.name.replace(".report.md", "")
        try:
            report_text = report_path.read_text(encoding="utf-8")
            meta = safe_load_json(CACHE_DIR / f"{vid}.meta.json") or {}
            pipeline_metrics = safe_load_json(CACHE_DIR / f"{vid}.pipeline_metrics.json")
            translation_metrics = safe_load_json(CACHE_DIR / f"{vid}.translation_metrics.json")
            sync_video(
                vid=vid,
                meta=meta,
                report_text=report_text,
                pipeline_metrics=pipeline_metrics,
                translation_metrics=translation_metrics,
            )
            ok += 1
            print(f"  ✅ {vid}")
        except Exception as e:
            failed += 1
            print(f"  ⚠️ {vid} 迁移失败: {e}")

    print(f"迁移完成：成功 {ok} / 失败 {failed} / 总计 {total}")


if __name__ == "__main__":
    main()
