#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.learning.feature_extractor import extract_active_attempts, extract_attempt_by_id


def main() -> int:
    parser = argparse.ArgumentParser(description="从 active attempts / 指定 attempt 抽取学习特征")
    parser.add_argument("--attempt-id", action="append", default=[], help="指定 attempt_id，可多次传入")
    parser.add_argument("--limit", type=int, default=100, help="默认抽取 active attempts 数量上限")
    args = parser.parse_args()

    results: list[dict] = []
    if args.attempt_id:
        for attempt_id in args.attempt_id:
            row = extract_attempt_by_id(str(attempt_id).strip())
            if row:
                results.append(row)
    else:
        results = extract_active_attempts(limit=max(1, int(args.limit)))

    print(json.dumps({"count": len(results), "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
