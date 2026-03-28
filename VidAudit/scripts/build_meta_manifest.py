#!/usr/bin/env python3
"""Sync subtitle meta files to audit-web and build manifest."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "docs" / ".sub_cache"
DST = BASE / "audit-web-astro" / "public" / "meta"
MANIFEST = DST / "manifest.json"

SUBTITLE_KEYS = {
    "default_lang",
    "selected_lang",
    "blocked_reason",
    "strategy",
    "ytdlp_error",
    "api_error",
    "browser_error",
    "yta_version",
    "video_id",
    "title",
    "channel",
    "upload_date",
    "duration",
    "duration_sec",
    "view_count",
    "like_count",
    "comment_count",
    "thumbnail",
    "thumbnail_url",
    "thumbnails",
}


def load_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def is_subtitle_meta(data: dict[str, Any]) -> bool:
    return any(k in data for k in SUBTITLE_KEYS)


def derive_video_id(name: str) -> str:
    base = name
    if base.endswith(".meta.json"):
        base = base[: -len(".meta.json")]
    if base.endswith(".default-only"):
        base = base[: -len(".default-only")]
    return base


def rank_for_filename(filename: str) -> int:
    if ".default-only." in filename:
        return 3
    if filename.endswith(".meta.json"):
        return 2
    return 1


def main() -> None:
    DST.mkdir(parents=True, exist_ok=True)

    desired_files: set[str] = set()
    selected: dict[str, tuple[int, str]] = {}

    for path in SRC.glob("*.meta.json"):
        data = load_json(path)
        if not data or not is_subtitle_meta(data):
            continue
        vid = data.get("video_id") or derive_video_id(path.name)
        filename = path.name
        desired_files.add(filename)
        if not vid:
            continue
        rank = rank_for_filename(filename)
        prev = selected.get(vid)
        if prev is None or rank > prev[0]:
            selected[vid] = (rank, filename)

    for dst_file in DST.glob("*.meta.json"):
        if dst_file.name == "manifest.json":
            continue
        if dst_file.name not in desired_files:
            dst_file.unlink()

    for filename in desired_files:
        src_file = SRC / filename
        if src_file.exists():
            shutil.copyfile(src_file, DST / filename)

    manifest = {
        "meta": {
            vid: f"meta/{fname}"
            for vid, (_, fname) in sorted(selected.items(), key=lambda x: x[0])
        }
    }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2), encoding="utf-8"
    )

    print(f"✅ synced {len(desired_files)} meta files")
    print(f"✅ manifest entries: {len(manifest['meta'])}")


if __name__ == "__main__":
    main()
