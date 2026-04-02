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


def test_market_signal_normalization_accepts_aliases_and_percentages():
    module = _load_module(ROOT / "services" / "learning" / "market_signals.py", "market_signals_contract_test")
    normalized = module.normalize_market_signal_row(
        {
            "vid": "demo_vid",
            "source": "yt",
            "window": "7",
            "captured_at": "2026-04-02T00:00:00Z",
            "click_through_rate": 12,
            "completion": 45,
            "engagement": 3,
        }
    )

    assert normalized["content_id"] == "demo_vid"
    assert normalized["source"] == "youtube"
    assert normalized["window"] == "7d"
    assert normalized["ctr"] == 0.12
    assert normalized["completion_rate"] == 0.45
    assert normalized["engagement_rate"] == 0.03


def test_market_signal_import_reports_rejections(monkeypatch):
    module = _load_module(ROOT / "services" / "learning" / "market_signals.py", "market_signals_import_test")
    monkeypatch.setattr(module, "store_market_signal_rows", lambda rows: len(rows))

    result = module.import_market_signals(
        [
            {"vid": "ok_vid", "source": "manual", "window": "1d", "captured_at": "2026-04-02T00:00:00Z", "ctr": 0.1},
            {"source": "manual", "window": "1d", "captured_at": "2026-04-02T00:00:00Z", "ctr": 0.1},
        ]
    )

    assert result["received"] == 2
    assert result["accepted"] == 1
    assert result["inserted"] == 1
    assert result["rejected"] == 1
    assert result["errors"]
