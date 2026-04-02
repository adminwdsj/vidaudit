#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.learning.market_signals import import_market_signals


def _load_rows(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if path.suffix.lower() == ".jsonl":
        rows = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
        return rows
    payload = json.loads(raw)
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        rows = payload.get("rows")
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
        return [payload]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="导入市场结果信号到学习索引层")
    parser.add_argument("path", help="JSON 或 JSONL 文件路径")
    args = parser.parse_args()

    path = Path(args.path).expanduser().resolve()
    rows = _load_rows(path)
    result = import_market_signals(rows)
    print(json.dumps({"path": str(path), **result}, ensure_ascii=False, indent=2))
    return 0 if result.get("rejected", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
