from __future__ import annotations

import hashlib

from lib.db import insert_learning_proposal, list_attempts
from services.learning.feature_extractor import build_feature_payload, extract_active_attempts
from services.learning.market_signals import _normalize_window


def _proposal_candidates(limit: int, *, market_window: str) -> list[dict]:
    proposals: list[dict] = []
    attempts = list_attempts(only_active=True, limit=limit)
    for attempt in attempts:
        vid = str(attempt.get("vid") or "").strip()
        attempt_id = str(attempt.get("attempt_id") or "")
        if not vid or not attempt_id:
            continue
        payload = build_feature_payload(vid, market_window=market_window)
        market = payload.get("market_signal") or {}
        weighted = payload.get("weighted")
        completion_rate = market.get("completion_rate")
        ctr = market.get("ctr")
        if weighted is None or completion_rate is None:
            continue

        summary = ""
        kind = "score_market_mismatch"
        confidence = "medium"
        if weighted >= 8 and completion_rate < 0.3:
            summary = "模型评分偏高，但市场完播偏低，建议复盘高分样本的节奏与兑现判断。"
            confidence = "high"
        elif weighted <= 6 and completion_rate >= 0.45:
            summary = "模型评分偏低，但市场完播不差，建议回看是否低估了受众承接或节奏兑现。"
            confidence = "high"
        elif ctr is not None and weighted is not None and ctr < 0.03 and weighted >= 7.5:
            summary = "模型认为内容质量较高，但点击率偏弱，建议检查封面/前提吸附力与评分的一致性。"
        if not summary:
            continue

        proposals.append(
            {
                "proposal_id": hashlib.sha256(f"proposal:{attempt_id}:{kind}".encode("utf-8")).hexdigest()[:24],
                "based_on_attempt_id": attempt_id,
                "content_id": vid,
                "proposal_kind": kind,
                "title": f"{vid} 市场信号失配复盘",
                "summary": summary,
                "confidence": confidence,
                "payload": {
                    "attempt": attempt,
                    "feature_payload": payload,
                },
            }
        )
    return proposals


def run_shadow_cycle(limit: int = 100, *, market_window: str = "7d") -> dict:
    normalized_window = _normalize_window(market_window)
    extracted = extract_active_attempts(limit=limit, market_window=normalized_window)
    proposals = _proposal_candidates(limit, market_window=normalized_window)
    for proposal in proposals:
        insert_learning_proposal(status="draft", **proposal)
    return {
        "market_window": normalized_window,
        "extracted_count": len(extracted),
        "proposal_count": len(proposals),
        "proposals": [
            {
                "proposal_id": proposal["proposal_id"],
                "content_id": proposal["content_id"],
                "proposal_kind": proposal["proposal_kind"],
                "confidence": proposal["confidence"],
            }
            for proposal in proposals
        ],
    }
