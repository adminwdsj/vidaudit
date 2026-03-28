"""cover_benchmark_store 单测。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.cover_benchmark_store import (
    build_cover_benchmark_block,
    format_cover_benchmark_block,
    load_cover_benchmarks,
    match_cover_benchmarks,
)


def test_load_cover_benchmarks_not_empty():
    items = load_cover_benchmarks()
    assert len(items) >= 10


def test_match_minecraft_title_prefers_minecraft_items():
    items = match_cover_benchmarks(
        title="IF YOU CHOOSE THE WRONG STAIR, YOU DIE! - Minecraft",
        meta={"channel": "Maizen"},
        limit=2,
    )
    assert items
    assert items[0]["profile"] == "minecraft"


def test_exclude_vid_works():
    items = match_cover_benchmarks(
        title="WARDENS vs. The Most Secure House",
        meta={"channel": "Maizen"},
        exclude_vid="-7AhPzV6yi8",
        limit=2,
    )
    assert all(item["vid"] != "-7AhPzV6yi8" for item in items)


def test_format_block_contains_gap_hint():
    items = match_cover_benchmarks(
        title="ROBLOX ESCAPE POLICE FOR BRAINROTS..",
        meta={"channel": "LankyBox"},
        limit=1,
    )
    block = format_cover_benchmark_block(items, title="ROBLOX ESCAPE POLICE FOR BRAINROTS..", meta={"channel": "LankyBox"})
    assert "## 同类标杆参考" in block
    assert "当前封面与标杆的关键差异" in block


def test_build_cover_benchmark_block_returns_short_markdown():
    block = build_cover_benchmark_block(
        title="Best Fish Tank Wins $1,000!",
        meta={"channel": "Stay Wild"},
        limit=1,
    )
    assert "## 同类标杆参考" in block
    assert "### 标杆1" in block


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
