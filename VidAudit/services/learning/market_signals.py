from __future__ import annotations

from lib.db import latest_market_signal_map, store_market_signal_rows


def import_market_signals(rows: list[dict]) -> int:
    """写入市场信号，返回成功 upsert 的行数。"""
    return store_market_signal_rows(rows)


def latest_signals(*, window: str = "") -> dict[str, dict]:
    """按 content_id 返回最新一条市场信号。"""
    return latest_market_signal_map(window=window)
