from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lib.common_utils import CACHE_DIR

TRASH_DIR = CACHE_DIR / "_trash"
TRASH_INDEX_PATH = TRASH_DIR / "trash-index.json"
REPORT_SUFFIXES = (
    ".report.md",
    ".meta.json",
    ".report_summary.json",
    ".pipeline_metrics.json",
    ".translation_metrics.json",
    ".alert.json",
    ".zh.txt",
    ".en.txt",
    ".scene.txt",
    ".default-only.txt",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_trash_index() -> dict[str, dict]:
    if not TRASH_INDEX_PATH.exists():
        return {}
    try:
        payload = json.loads(TRASH_INDEX_PATH.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def save_trash_index(index: dict[str, dict]) -> None:
    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    TRASH_INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_report_files(vid: str) -> list[Path]:
    vid = str(vid or "").strip()
    if not vid:
        return []

    matched: list[Path] = []
    for suffix in REPORT_SUFFIXES:
        candidate = CACHE_DIR / f"{vid}{suffix}"
        if candidate.exists():
            matched.append(candidate)

    for path in sorted(CACHE_DIR.glob(f"{vid}.*.md")):
        if path.name.endswith(".report.md"):
            continue
        if path not in matched:
            matched.append(path)

    return matched


def move_report_to_trash(vid: str) -> dict:
    files = collect_report_files(vid)
    if not files:
        raise FileNotFoundError(f"未找到报告产物：{vid}")

    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    target_dir = TRASH_DIR / vid
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    moved_files = []
    for file_path in files:
        destination = target_dir / file_path.name
        shutil.move(str(file_path), str(destination))
        moved_files.append(destination.name)

    index = load_trash_index()
    index[vid] = {
        "vid": vid,
        "trashed_at": _utc_now_iso(),
        "files": moved_files,
    }
    save_trash_index(index)
    return index[vid]


def restore_report_from_trash(vid: str) -> dict:
    index = load_trash_index()
    entry = index.get(vid)
    if not entry:
        raise FileNotFoundError(f"回收站中未找到报告：{vid}")

    source_dir = TRASH_DIR / vid
    if not source_dir.exists():
        raise FileNotFoundError(f"回收站文件夹缺失：{vid}")

    restored = []
    for file_name in entry.get("files", []):
        source = source_dir / file_name
        if not source.exists():
            continue
        destination = CACHE_DIR / file_name
        shutil.move(str(source), str(destination))
        restored.append(file_name)

    if source_dir.exists():
        shutil.rmtree(source_dir, ignore_errors=True)

    index.pop(vid, None)
    save_trash_index(index)
    return {"vid": vid, "files": restored, "restored_at": _utc_now_iso()}


def delete_report_forever(vid: str, *, from_trash: bool = False) -> dict:
    deleted = []
    if from_trash:
        source_dir = TRASH_DIR / vid
        index = load_trash_index()
        entry = index.pop(vid, None)
        if source_dir.exists():
            for path in source_dir.iterdir():
                deleted.append(path.name)
            shutil.rmtree(source_dir, ignore_errors=True)
        save_trash_index(index)
        return {"vid": vid, "files": deleted or list((entry or {}).get("files", [])), "deleted_at": _utc_now_iso()}

    for file_path in collect_report_files(vid):
        deleted.append(file_path.name)
        file_path.unlink(missing_ok=True)
    return {"vid": vid, "files": deleted, "deleted_at": _utc_now_iso()}


def list_trash_items() -> list[dict]:
    index = load_trash_index()
    items = []
    for vid, entry in index.items():
        items.append(
            {
                "vid": vid,
                "trashed_at": entry.get("trashed_at", ""),
                "file_count": len(entry.get("files", [])),
                "files": entry.get("files", []),
            }
        )
    items.sort(key=lambda item: item.get("trashed_at", ""), reverse=True)
    return items


def cleanup_expired_trash(days: int = 30) -> list[str]:
    index = load_trash_index()
    now = datetime.now(timezone.utc)
    removed: list[str] = []

    for vid, entry in list(index.items()):
        trashed_at_raw = str(entry.get("trashed_at") or "")
        try:
            trashed_at = datetime.fromisoformat(trashed_at_raw.replace("Z", "+00:00"))
        except Exception:
            trashed_at = now - timedelta(days=days + 1)
        if now - trashed_at >= timedelta(days=days):
            delete_report_forever(vid, from_trash=True)
            removed.append(vid)
            index.pop(vid, None)

    save_trash_index(index)
    return removed
