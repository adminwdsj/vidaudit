#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.learning.service import run_shadow_cycle


def main() -> int:
    parser = argparse.ArgumentParser(description="运行学习副链影子周期：抽特征并生成候选提案")
    parser.add_argument("--limit", type=int, default=100, help="最大处理 active attempts 数量")
    parser.add_argument("--market-window", default="7d", help="消费哪一档市场窗口，例如 1d / 7d / 30d")
    args = parser.parse_args()

    result = run_shadow_cycle(limit=max(1, int(args.limit)), market_window=str(args.market_window or "7d"))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
