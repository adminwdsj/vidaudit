#!/usr/bin/env python3
"""为历史 report.md 的 meta 标签补写 improvement_count。"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "docs" / ".sub_cache"
META_RE = re.compile(r"<!--meta:(.*?)-->", re.DOTALL)


def to_int(value, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def migrate_text(text: str) -> tuple[str, bool]:
    match = META_RE.search(text or "")
    if not match:
        return text, False
    try:
        meta_obj = json.loads(match.group(1))
    except Exception:
        return text, False
    if not isinstance(meta_obj, dict):
        return text, False
    if meta_obj.get("improvement_count") not in (None, ""):
        return text, False
    if meta_obj.get("issues") in (None, ""):
        return text, False

    meta_obj["improvement_count"] = to_int(meta_obj.get("issues"), 0)
    new_meta = f"<!--meta:{json.dumps(meta_obj, ensure_ascii=False)}-->"
    return text[: match.start()] + new_meta + text[match.end() :], True


def iter_reports(cache_dir: Path):
    for path in sorted(cache_dir.glob("*.report.md")):
        yield path


def main() -> None:
    parser = argparse.ArgumentParser(description="给历史报告的 meta 标签补写 improvement_count")
    parser.add_argument("--write", action="store_true", help="实际写回文件；默认仅 dry-run")
    args = parser.parse_args()

    changed = 0
    scanned = 0
    for path in iter_reports(CACHE):
        scanned += 1
        text = path.read_text(encoding="utf-8")
        new_text, should_write = migrate_text(text)
        if not should_write:
            continue
        changed += 1
        print(f"MIGRATE {path.name}")
        if args.write:
            path.write_text(new_text, encoding="utf-8")

    mode = "write" if args.write else "dry-run"
    print(f"DONE mode={mode} scanned={scanned} changed={changed}")


if __name__ == "__main__":
    main()
