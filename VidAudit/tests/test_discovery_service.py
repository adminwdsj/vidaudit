from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_discovery_service_selects_top_candidates(monkeypatch):
    module = _load_module(ROOT / "services" / "discovery" / "service.py", "discovery_service_test")
    monkeypatch.setattr(module, "insert_discovery_run", lambda **kwargs: None)
    monkeypatch.setattr(module, "replace_discovery_candidates", lambda **kwargs: None)
    monkeypatch.setattr(
        module,
        "search_videos",
        lambda **kwargs: {
            "items": [
                {"id": {"videoId": "vidAAA00001"}},
                {"id": {"videoId": "vidBBB00002"}},
            ]
        },
    )
    monkeypatch.setattr(
        module,
        "get_video_details",
        lambda ids: [
            {
                "id": "vidAAA00001",
                "snippet": {"title": "A", "channelTitle": "ChanA", "publishedAt": "2026-03-20T00:00:00Z"},
                "contentDetails": {"duration": "PT10M"},
                "statistics": {"viewCount": "100000"},
                "status": {"privacyStatus": "public"},
            },
            {
                "id": "vidBBB00002",
                "snippet": {"title": "B", "channelTitle": "ChanB", "publishedAt": "2026-03-25T00:00:00Z"},
                "contentDetails": {"duration": "PT5M"},
                "statistics": {"viewCount": "300000"},
                "status": {"privacyStatus": "public"},
            },
        ],
    )

    result = module.discover_keyword_candidates(
        queries=["minecraft"],
        max_results_per_query=5,
        select_top_n=1,
    )

    assert result["discovered_count"] == 2
    assert result["selected_count"] == 1
    assert result["selected"][0]["video_id"] == "vidBBB00002"
    assert result["selected"][0]["selected_for_learning"] is True
