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


def test_update_learning_proposal_review_persists_status_and_note(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDAUDIT_DB_PATH", str(tmp_path / "audit.db"))
    module = _load_module(ROOT / "lib" / "db.py", "learning_proposal_review_test")

    module.insert_learning_proposal(
        proposal_id="proposal-1",
        based_on_attempt_id="att-1",
        content_id="demo_vid",
        proposal_kind="l1_gold_mismatch",
        title="demo",
        summary="summary",
        confidence="high",
        payload={"foo": "bar"},
        status="draft",
    )

    updated = module.update_learning_proposal_review(proposal_id="proposal-1", status="accepted", review_note="这个判断对")

    assert updated is not None
    assert updated["status"] == "accepted"
    proposals = module.list_learning_proposals(status="accepted", proposal_kind="l1_gold_mismatch", limit=10)
    assert proposals and proposals[0]["proposal_id"] == "proposal-1"
    reviews = module.list_learning_samples(sample_class="proposal_review", source_label="proposal_review", limit=10)
    assert reviews and reviews[0]["sample_id"] == "proposal_review::proposal-1"
