from __future__ import annotations

from lib.db import latest_market_signal_map, list_market_signals, store_market_signal_rows

_WINDOW_ALIASES = {
    "1": "1d",
    "1d": "1d",
    "24h": "1d",
    "day": "1d",
    "1day": "1d",
    "3": "3d",
    "3d": "3d",
    "3day": "3d",
    "7": "7d",
    "7d": "7d",
    "7day": "7d",
    "14": "14d",
    "14d": "14d",
    "14day": "14d",
    "30": "30d",
    "30d": "30d",
    "30day": "30d",
}
_SOURCE_ALIASES = {
    "yt": "youtube",
    "youtube": "youtube",
    "youtube_studio": "youtube",
    "studio": "youtube",
    "manual": "manual",
    "csv": "csv_import",
    "csv_import": "csv_import",
    "spreadsheet": "csv_import",
}
_RATIO_KEYS = ("ctr", "completion_rate", "engagement_rate", "conversion_rate")
_NUMERIC_ALIASES = {
    "click_through_rate": "ctr",
    "watch_time": "avg_watch_time",
    "avg_watch_sec": "avg_watch_time",
    "avg_watch_seconds": "avg_watch_time",
    "completion": "completion_rate",
    "engagement": "engagement_rate",
    "conversion": "conversion_rate",
}


def _normalize_window(value) -> str:
    raw = str(value or "7d").strip().lower().replace("_", "")
    return _WINDOW_ALIASES.get(raw, raw or "7d")


def _normalize_source(value) -> str:
    raw = str(value or "manual").strip().lower()
    return _SOURCE_ALIASES.get(raw, raw or "manual")


def _normalize_ratio(value):
    if value in (None, ""):
        return None
    numeric = float(value)
    if numeric < 0:
        raise ValueError("比例值不能小于 0")
    if numeric > 1:
        if numeric <= 100:
            numeric = numeric / 100
        else:
            raise ValueError("比例值不能大于 100")
    return round(numeric, 6)


def _normalize_float(value):
    if value in (None, ""):
        return None
    return round(float(value), 6)


def normalize_market_signal_row(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError("row 必须是对象")

    content_id = str(row.get("content_id") or row.get("vid") or "").strip()
    if not content_id:
        raise ValueError("缺少 content_id/vid")

    captured_at = str(row.get("captured_at") or row.get("observed_at") or row.get("recorded_at") or "").strip()
    if not captured_at:
        raise ValueError("缺少 captured_at")

    normalized = {
        "content_id": content_id,
        "source": _normalize_source(row.get("source")),
        "window": _normalize_window(row.get("window")),
        "captured_at": captured_at,
        "ctr": None,
        "avg_watch_time": None,
        "completion_rate": None,
        "engagement_rate": None,
        "conversion_rate": None,
        "payload": dict(row),
    }

    merged = dict(row)
    for old_key, new_key in _NUMERIC_ALIASES.items():
        if old_key in merged and new_key not in merged:
            merged[new_key] = merged.get(old_key)

    for key in _RATIO_KEYS:
        normalized[key] = _normalize_ratio(merged.get(key))
    normalized["avg_watch_time"] = _normalize_float(merged.get("avg_watch_time"))
    return normalized


def import_market_signals(rows: list[dict]) -> dict:
    accepted_rows: list[dict] = []
    errors: list[dict] = []
    for index, row in enumerate(rows or []):
        try:
            accepted_rows.append(normalize_market_signal_row(row))
        except Exception as exc:
            errors.append(
                {
                    "index": index,
                    "error": str(exc),
                    "row": row,
                }
            )
    inserted = store_market_signal_rows(accepted_rows)
    return {
        "received": len(rows or []),
        "accepted": len(accepted_rows),
        "inserted": inserted,
        "rejected": len(errors),
        "errors": errors[:20],
    }


def list_signals(*, content_id: str = "", window: str = "", source: str = "", limit: int = 500) -> list[dict]:
    normalized_window = _normalize_window(window) if window else ""
    normalized_source = _normalize_source(source) if source else ""
    return list_market_signals(content_id=content_id, window=normalized_window, source=normalized_source, limit=limit)


def latest_signals(*, window: str = "", source: str = "") -> dict[str, dict]:
    normalized_window = _normalize_window(window) if window else ""
    normalized_source = _normalize_source(source) if source else ""
    return latest_market_signal_map(window=normalized_window, source=normalized_source)
