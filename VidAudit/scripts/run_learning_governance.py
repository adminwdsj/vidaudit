#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.learning.governance import run_learning_governance_suite


def main() -> int:
    parser = argparse.ArgumentParser(description="运行学习副链第一版治理门禁")
    parser.add_argument("--include-cover-benchmark", action="store_true", help="附带运行 cover benchmark")
    parser.add_argument("--include-heatmap", action="store_true", help="附带运行热力图校准")
    parser.add_argument("--proposal-id", default="", help="可选：把这次治理结果挂到某个 proposal_id 下")
    args = parser.parse_args()

    result = run_learning_governance_suite(
        include_cover_benchmark=args.include_cover_benchmark,
        include_heatmap=args.include_heatmap,
        proposal_id=args.proposal_id,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
