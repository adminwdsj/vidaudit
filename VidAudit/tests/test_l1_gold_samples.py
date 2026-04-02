from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_l1_gold_samples_load_and_sync(monkeypatch, tmp_path):
    db_path = tmp_path / "audit.db"
    sample_path = tmp_path / "l1_gold_samples.json"
    sample_path.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "id": "sample_high",
                        "band": "high",
                        "mode": "video",
                        "title": "高分例子",
                        "excerpt": "哦不，房子炸了！快去补墙！",
                        "rationale": "纯听也能知道画面和下一步动作。",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("VIDAUDIT_DB_PATH", str(db_path))
    monkeypatch.setenv("L1_GOLD_SAMPLES_FILE", str(sample_path))
    module = _load_module(ROOT / "services" / "learning" / "l1_gold.py", "l1_gold_samples_test")

    loaded = module.load_l1_gold_samples()
    synced = module.sync_l1_gold_samples()
    listed = module.list_l1_gold_samples(limit=10)

    assert loaded[0]["id"] == "sample_high"
    assert synced["count"] == 1
    assert listed[0]["band"] == "high"
