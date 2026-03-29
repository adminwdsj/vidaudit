"""回收站与报告治理测试。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.common_utils import CACHE_DIR
from lib.report_storage import (
    TRASH_DIR,
    collect_report_files,
    delete_report_forever,
    list_trash_items,
    move_report_to_trash,
    restore_report_from_trash,
)


def _prepare_fake_report(vid: str):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in (".report.md", ".meta.json", ".report_summary.json"):
        (CACHE_DIR / f"{vid}{suffix}").write_text("demo", encoding="utf-8")


def _cleanup_fake_report(vid: str):
    for path in CACHE_DIR.glob(f"{vid}*"):
        path.unlink(missing_ok=True)
    trash_dir = TRASH_DIR / vid
    if trash_dir.exists():
        for path in trash_dir.iterdir():
            path.unlink(missing_ok=True)
        trash_dir.rmdir()


def test_move_and_restore_report():
    vid = "unit_test_demo_vid"
    _cleanup_fake_report(vid)
    _prepare_fake_report(vid)

    files = collect_report_files(vid)
    assert len(files) >= 3

    move_report_to_trash(vid)
    assert not (CACHE_DIR / f"{vid}.report.md").exists()
    assert any(item["vid"] == vid for item in list_trash_items())

    restore_report_from_trash(vid)
    assert (CACHE_DIR / f"{vid}.report.md").exists()

    _cleanup_fake_report(vid)


def test_delete_report_forever():
    vid = "unit_test_delete_vid"
    _cleanup_fake_report(vid)
    _prepare_fake_report(vid)

    result = delete_report_forever(vid)
    assert len(result["files"]) >= 3
    assert not (CACHE_DIR / f"{vid}.report.md").exists()

    _cleanup_fake_report(vid)
