from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from lib.common_utils import load_env_value

YT_API_BASE = "https://www.googleapis.com/youtube/v3"
_YT_REQUEST_TIMEOUT_SEC = 30


def _api_key() -> str:
    key = load_env_value("YOUTUBE_API_KEY", default="")
    if not key:
        raise RuntimeError("缺少 YOUTUBE_API_KEY")
    return key


def _api_get(endpoint: str, params: dict) -> dict:
    query = urllib.parse.urlencode({**params, "key": _api_key()})
    url = f"{YT_API_BASE}/{endpoint}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "VidAudit-Discovery/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=_YT_REQUEST_TIMEOUT_SEC) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code >= 500 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raise RuntimeError(f"YouTube API {exc.code}: {body}")
        except Exception as exc:
            if attempt < 2:
                time.sleep(1 + attempt)
                continue
            raise RuntimeError(f"YouTube API 请求失败: {exc}") from exc


def build_watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def search_videos(
    *,
    query: str,
    max_results: int = 25,
    order: str = "relevance",
    page_token: str = "",
    region_code: str = "",
    relevance_language: str = "",
    published_after: str = "",
    video_duration: str = "medium",
) -> dict:
    params = {
        "part": "snippet",
        "type": "video",
        "q": query,
        "maxResults": max(1, min(50, int(max_results))),
        "order": order,
        "videoEmbeddable": "true",
        "videoDuration": video_duration,
    }
    if page_token:
        params["pageToken"] = page_token
    if region_code:
        params["regionCode"] = region_code
    if relevance_language:
        params["relevanceLanguage"] = relevance_language
    if published_after:
        params["publishedAfter"] = published_after
    return _api_get("search", params)


def get_video_details(video_ids: list[str]) -> list[dict]:
    if not video_ids:
        return []
    results: list[dict] = []
    for index in range(0, len(video_ids), 50):
        batch = video_ids[index : index + 50]
        data = _api_get(
            "videos",
            {
                "part": "snippet,contentDetails,statistics,status",
                "id": ",".join(batch),
            },
        )
        results.extend(data.get("items", []))
    return results


def published_after_from_days(days: int) -> str:
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, int(days)))
    return cutoff.isoformat(timespec="seconds").replace("+00:00", "Z")
