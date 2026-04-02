#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.discovery.service import discover_keyword_candidates


def main() -> int:
    parser = argparse.ArgumentParser(description="按关键词发现 YouTube 候选视频，并选出学习样本")
    parser.add_argument("queries", nargs="+", help="一个或多个关键词")
    parser.add_argument("--max-results-per-query", type=int, default=10, help="每个关键词最多抓多少条搜索结果")
    parser.add_argument("--order", default="relevance", choices=["relevance", "date", "viewCount", "rating", "title", "videoCount"], help="YouTube search.list 的排序方式")
    parser.add_argument("--region-code", default="", help="可选：区域代码，例如 US")
    parser.add_argument("--relevance-language", default="", help="可选：语言代码，例如 en / zh-CN")
    parser.add_argument("--lookback-days", type=int, default=30, help="只看最近多少天发布的视频")
    parser.add_argument("--select-top-n", type=int, default=5, help="挑多少条进学习池")
    args = parser.parse_args()

    result = discover_keyword_candidates(
        queries=args.queries,
        max_results_per_query=max(1, int(args.max_results_per_query)),
        order=str(args.order),
        region_code=str(args.region_code or "").strip(),
        relevance_language=str(args.relevance_language or "").strip(),
        lookback_days=max(0, int(args.lookback_days)),
        select_top_n=max(1, int(args.select_top_n)),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
