from __future__ import annotations

import hashlib

from lib.db import insert_learning_proposal, list_attempts
from services.learning.feature_extractor import build_feature_payload, extract_active_attempts
from services.learning.l1_gold import list_l1_gold_samples
from services.learning.market_signals import _normalize_window


def _best_l1_reference(samples: list[dict], *, band: str) -> dict:
    for sample in samples:
        if str(sample.get("band") or "") == band:
            return sample
    return samples[0] if samples else {}


def _proposal_candidates(limit: int, *, market_window: str) -> list[dict]:
    proposals: list[dict] = []
    attempts = list_attempts(only_active=True, limit=limit)
    l1_gold_samples = list_l1_gold_samples(limit=20)
    for attempt in attempts:
        vid = str(attempt.get("vid") or "").strip()
        attempt_id = str(attempt.get("attempt_id") or "")
        if not vid or not attempt_id:
            continue
        payload = build_feature_payload(vid, market_window=market_window)
        scores = payload.get("scores") or {}
        l1_score = scores.get("L1")
        l1_signal = payload.get("l1_signal") or {}
        heuristic_score = l1_signal.get("heuristic_score")
        market = payload.get("market_signal") or {}
        weighted = payload.get("weighted")
        completion_rate = market.get("completion_rate")
        ctr = market.get("ctr")
        if weighted is not None and completion_rate is not None:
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
            if summary:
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
        if l1_score is None or heuristic_score is None:
            continue
        l1_summary = ""
        l1_confidence = "medium"
        l1_band = "mid"
        if l1_score >= 8 and heuristic_score <= 0:
            l1_summary = "当前 L1 打得偏高，但字幕里更像施工讲解/补说明，建议对照低分反例复核台词是否真的能让观众只听就跟上画面。"
            l1_confidence = "high"
            l1_band = "low"
        elif l1_score <= 5 and heuristic_score >= 2:
            l1_summary = "当前 L1 打得偏低，但字幕里持续出现风险、动作和下一步提示，建议对照高分样本复核是否低估了台词的画面替代感。"
            l1_confidence = "high"
            l1_band = "high"
        if not l1_summary:
            continue
        proposals.append(
            {
                "proposal_id": hashlib.sha256(f"proposal:{attempt_id}:l1_gold_mismatch".encode("utf-8")).hexdigest()[:24],
                "based_on_attempt_id": attempt_id,
                "content_id": vid,
                "proposal_kind": "l1_gold_mismatch",
                "title": f"{vid} 的 L1 判分复核",
                "summary": l1_summary,
                "confidence": l1_confidence,
                "payload": {
                    "attempt": attempt,
                    "feature_payload": payload,
                    "l1_score": l1_score,
                    "l1_signal": l1_signal,
                    "reference_sample": _best_l1_reference(l1_gold_samples, band=l1_band),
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
