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


def test_l1_shadow_learning_generates_mismatch_proposal(monkeypatch):
    module = _load_module(ROOT / "services" / "learning" / "service.py", "l1_shadow_learning_test")

    monkeypatch.setattr(module, "list_attempts", lambda **kwargs: [{"vid": "demo_vid", "attempt_id": "att-1", "task_id": "task-1"}])
    monkeypatch.setattr(
        module,
        "build_feature_payload",
        lambda vid, market_window='': {
            "weighted": 7.5,
            "market_signal": {},
            "scores": {"L1": 8.5},
            "l1_signal": {"heuristic_score": -1, "action_hits": 0, "explanation_hits": 3},
            "subtitle_excerpt": "这里我们把腿搭一下，再把肚子补齐。",
        },
    )
    monkeypatch.setattr(
        module,
        "list_l1_gold_samples",
        lambda **kwargs: [
            {"id": "low_case", "band": "low", "excerpt": "这里我们把腿搭一下...", "rationale": "施工讲解"},
            {"id": "high_case", "band": "high", "excerpt": "哦不，房子炸了！", "rationale": "动作连续推进"},
        ],
    )
    monkeypatch.setattr(
        module,
        "list_learning_samples",
        lambda **kwargs: [
            {"payload_json": '{"proposal_kind":"l1_gold_mismatch","direction":"overrated","review":{"status":"accepted"}}'}
        ],
    )

    proposals = module._proposal_candidates(10, market_window='7d')
    kinds = {item["proposal_kind"] for item in proposals}

    assert "l1_gold_mismatch" in kinds
    l1_proposal = next(item for item in proposals if item["proposal_kind"] == "l1_gold_mismatch")
    assert l1_proposal["payload"]["reference_sample"]["band"] == "low"
    assert l1_proposal["payload"]["historical_feedback"]["accepted"] == 1
    assert "人工确认" in l1_proposal["summary"]
