"""benchmark_store 单测。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.benchmark_store import load_benchmarks, match_benchmarks, format_benchmark_block


def test_load_not_empty():
    items = load_benchmarks()
    assert len(items) >= 12, f"benchmarks.json 只加载了 {len(items)} 条，路径可能不对或数据未补齐到 12 条基线"


def test_match_by_content_type():
    items = match_benchmarks(content_type="A")
    assert len(items) >= 1
    assert all(b["content_type"] == "A" for b in items)


def test_match_by_premise_type():
    items = match_benchmarks(premise_type="猎奇禁忌")
    assert len(items) >= 1


def test_exclude_vid():
    items = match_benchmarks(content_type="A", exclude_vid="-7AhPzV6yi8")
    assert all(b["vid"] != "-7AhPzV6yi8" for b in items)


def test_no_match_returns_empty():
    items = match_benchmarks(content_type="Z")
    assert items == []


def test_format_block_has_structure():
    items = match_benchmarks(content_type="A", limit=1)
    block = format_benchmark_block(items)
    assert "## 同类标杆参考" in block
    assert "标杆1" in block


def test_format_empty_returns_empty():
    assert format_benchmark_block([]) == ""


def test_limit_respected():
    items = match_benchmarks(content_type="D", limit=1)
    assert len(items) <= 1


def test_content_type_coverage_is_wide_enough():
    items = load_benchmarks()
    content_types = {str(item.get("content_type") or "").strip() for item in items}
    assert len(content_types) >= 4, f"content_type 只有 {sorted(content_types)}，覆盖不足 4 种"
    assert "C" in content_types, "缺少 C 类（教程/How-to）benchmark"
    assert "A+B" in content_types, "缺少混合类型（A+B）benchmark"


def test_premise_type_coverage_has_required_cases():
    items = load_benchmarks()
    premise_types = {str(item.get("premise_type") or "").strip() for item in items}
    assert "教学型前提" in premise_types, "缺少教学型前提 benchmark"
    assert "社交实验型" in premise_types, "缺少社交实验型 benchmark"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
