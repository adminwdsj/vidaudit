from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from lib.db import insert_discovery_run, replace_discovery_candidates
from lib.youtube_data_api import build_watch_url, get_video_details, published_after_from_days, search_videos

_MIN_DURATION_SEC = 61


def _parse_iso_duration(iso: str) -> int:
    match = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", iso or "", re.I)
    if not match:
        return 0
    return int(match.group(1) or 0) * 3600 + int(match.group(2) or 0) * 60 + int(match.group(3) or 0)


def _compute_daily_views(view_count: int, published_at: str) -> float:
    try:
        pub = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        age_days = max(1, (datetime.now(timezone.utc) - pub).days)
        return round(view_count / age_days, 4)
    except Exception:
        return 0.0


def _discovery_score(*, view_count: int, daily_views: float, age_days: int) -> float:
    freshness_boost = 1.5 if age_days <= 7 else 1.2 if age_days <= 30 else 1.0
    return round((daily_views * freshness_boost) + (view_count / 100000), 4)


def _load_fixture_if_any() -> dict | None:
    fixture = os.environ.get("VIDAUDIT_DISCOVERY_FIXTURE", "").strip()
    if not fixture:
        return None
    path = Path(fixture)
    if not path.exists():
        raise RuntimeError(f"discovery fixture 不存在: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def discover_keyword_candidates(
    *,
    queries: list[str],
    max_results_per_query: int = 10,
    order: str = "relevance",
    region_code: str = "",
    relevance_language: str = "",
    lookback_days: int = 30,
    select_top_n: int = 5,
) -> dict:
    normalized_queries = [str(item or "").strip() for item in queries if str(item or "").strip()]
    published_after = published_after_from_days(lookback_days)
    discovery_run_id = hashlib.sha256(
        f"youtube:{'|'.join(normalized_queries)}:{order}:{region_code}:{relevance_language}:{published_after}:{max_results_per_query}".encode("utf-8")
    ).hexdigest()[:24]

    fixture_result = _load_fixture_if_any()
    if fixture_result is not None:
        fixture_candidates = [dict(item) for item in (fixture_result.get("candidates") or []) if isinstance(item, dict)]
        fixture_selected = []
        for item in fixture_candidates:
            item.setdefault("candidate_id", hashlib.sha256(f"{discovery_run_id}:{item.get('video_id') or item.get('vid') or ''}".encode("utf-8")).hexdigest()[:24])
            item.setdefault("video_url", build_watch_url(str(item.get("video_id") or item.get("vid") or "")))
            item.setdefault("selected_for_learning", False)
            if item.get("selected_for_learning"):
                fixture_selected.append(item)
        result = {
            "discovery_run_id": discovery_run_id,
            "source": "youtube_data_api_v3",
            "queries": normalized_queries,
            "order": order,
            "region_code": region_code,
            "relevance_language": relevance_language,
            "published_after": published_after,
            "discovered_count": len(fixture_candidates),
            "selected_count": len(fixture_selected),
            "candidates": fixture_candidates,
            "selected": fixture_selected,
        }
        insert_discovery_run(
            discovery_run_id=discovery_run_id,
            source="youtube_data_api_v3",
            query=" | ".join(normalized_queries),
            order_by=order,
            region_code=region_code,
            relevance_language=relevance_language,
            published_after=published_after,
            max_results=max_results_per_query,
            discovered_count=len(fixture_candidates),
            selected_count=len(fixture_selected),
            status="completed",
            result_summary=result,
        )
        replace_discovery_candidates(discovery_run_id=discovery_run_id, candidates=fixture_candidates)
        return result

    raw_ids: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for query in normalized_queries:
        response = search_videos(
            query=query,
            max_results=max_results_per_query,
            order=order,
            region_code=region_code,
            relevance_language=relevance_language,
            published_after=published_after,
        )
        for item in response.get("items", []):
            video_id = str(item.get("id", {}).get("videoId") or "").strip()
            if not video_id or video_id in seen_ids:
                continue
            seen_ids.add(video_id)
            raw_ids.append((query, video_id))

    details = {str(item.get("id") or "").strip(): item for item in get_video_details([video_id for _, video_id in raw_ids])}
    candidates: list[dict] = []
    for query, video_id in raw_ids:
        detail = details.get(video_id) or {}
        snippet = detail.get("snippet") or {}
        statistics = detail.get("statistics") or {}
        content_details = detail.get("contentDetails") or {}
        status = detail.get("status") or {}
        duration_sec = _parse_iso_duration(str(content_details.get("duration") or ""))
        if duration_sec < _MIN_DURATION_SEC:
            continue
        if status.get("privacyStatus") not in (None, "public"):
            continue

        published_at = str(snippet.get("publishedAt") or "")
        view_count = int(statistics.get("viewCount") or 0)
        daily_views = _compute_daily_views(view_count, published_at)
        try:
            pub = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            age_days = max(1, (datetime.now(timezone.utc) - pub).days)
        except Exception:
            age_days = 9999
        discovery_score = _discovery_score(view_count=view_count, daily_views=daily_views, age_days=age_days)
        candidates.append(
            {
                "candidate_id": hashlib.sha256(f"{discovery_run_id}:{video_id}".encode("utf-8")).hexdigest()[:24],
                "video_id": video_id,
                "video_url": build_watch_url(video_id),
                "query": query,
                "title": str(snippet.get("title") or ""),
                "channel_title": str(snippet.get("channelTitle") or ""),
                "published_at": published_at,
                "duration_sec": duration_sec,
                "view_count": view_count,
                "daily_views": daily_views,
                "discovery_score": discovery_score,
                "selected_for_learning": False,
            }
        )

    candidates.sort(key=lambda item: (item.get("discovery_score") or 0, item.get("view_count") or 0), reverse=True)
    selected = []
    for item in candidates[: max(1, select_top_n)]:
        item["selected_for_learning"] = True
        selected.append(item)

    result = {
        "discovery_run_id": discovery_run_id,
        "source": "youtube_data_api_v3",
        "queries": normalized_queries,
        "order": order,
        "region_code": region_code,
        "relevance_language": relevance_language,
        "published_after": published_after,
        "discovered_count": len(candidates),
        "selected_count": len(selected),
        "candidates": candidates,
        "selected": selected,
    }
    insert_discovery_run(
        discovery_run_id=discovery_run_id,
        source="youtube_data_api_v3",
        query=" | ".join(normalized_queries),
        order_by=order,
        region_code=region_code,
        relevance_language=relevance_language,
        published_after=published_after,
        max_results=max_results_per_query,
        discovered_count=len(candidates),
        selected_count=len(selected),
        status="completed",
        result_summary=result,
    )
    replace_discovery_candidates(discovery_run_id=discovery_run_id, candidates=candidates)
    return result
