#!/usr/bin/env python3
"""翻译质量度量：纯 Python 指标计算与落盘。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

try:
    from lib.common_utils import CACHE_DIR
    from lib.text_utils import PUNCT_RE, TS_LINE_RE, line_text_len, normalize_lines
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from text_utils import PUNCT_RE, TS_LINE_RE, line_text_len, normalize_lines


def _strip_timestamp(line: str) -> tuple[str, bool]:
    match = TS_LINE_RE.match(line)
    if not match:
        return line.strip(), False
    return match.group(2).strip(), True


def _count_substring_casefold(text: str, needle: str) -> int:
    if not needle:
        return 0
    return text.casefold().count(needle.casefold())


def compute_translation_metrics(
    en_text: str,
    zh_text: str,
    term_pairs: list[tuple[str, str]] | None = None,
) -> dict:
    lines = normalize_lines(zh_text)
    total_lines = len(lines)

    if total_lines == 0:
        return {
            "term_consistency": 1.0,
            "timestamp_validity": 1.0,
            "avg_line_length": 0.0,
            "fragment_ratio": 0.0,
            "line_count": 0,
            "timestamp_line_count": 0,
            "short_line_count": 0,
            "long_line_count": 0,
            "fragment_line_count": 0,
            "term_expected_count": 0,
            "term_matched_count": 0,
            "term_count": 0,
            "term_details": [],
            "thresholds": {
                "timestamp_validity_min": 0.95,
                "line_length_short_lt": 3,
                "line_length_long_gt": 25,
                "fragment_ratio_warn_gt": 0.15,
                "term_consistency_min": 0.85,
            },
        }

    ts_ok = 0
    lengths: list[int] = []
    short_line_count = 0
    long_line_count = 0
    fragment_line_count = 0

    for line in lines:
        content, has_ts = _strip_timestamp(line)
        if has_ts:
            ts_ok += 1

        line_len = line_text_len(content)
        lengths.append(line_len)

        if line_len < 3:
            short_line_count += 1
        if line_len > 25:
            long_line_count += 1

        if line_len <= 3 and content and not PUNCT_RE.search(content):
            fragment_line_count += 1

    avg_line_length = sum(lengths) / len(lengths)
    timestamp_validity = ts_ok / total_lines
    fragment_ratio = fragment_line_count / total_lines

    term_pairs = term_pairs or []
    term_expected_count = 0
    term_matched_count = 0
    term_details: list[dict] = []

    for en, zh in term_pairs:
        if not en or not zh:
            continue
        expected = _count_substring_casefold(en_text, en)
        if expected <= 0:
            continue

        matched = _count_substring_casefold(zh_text, zh)
        hit = min(expected, matched)
        coverage = hit / expected if expected else 1.0

        term_expected_count += expected
        term_matched_count += hit
        term_details.append(
            {
                "en": en,
                "zh": zh,
                "expected": expected,
                "matched": matched,
                "coverage": round(coverage, 4),
            }
        )

    term_consistency = 1.0 if term_expected_count == 0 else term_matched_count / term_expected_count

    return {
        "term_consistency": round(term_consistency, 4),
        "timestamp_validity": round(timestamp_validity, 4),
        "avg_line_length": round(avg_line_length, 2),
        "fragment_ratio": round(fragment_ratio, 4),
        "line_count": total_lines,
        "timestamp_line_count": ts_ok,
        "short_line_count": short_line_count,
        "long_line_count": long_line_count,
        "fragment_line_count": fragment_line_count,
        "term_expected_count": term_expected_count,
        "term_matched_count": term_matched_count,
        "term_count": len(term_details),
        "term_details": term_details,
        "thresholds": {
            "timestamp_validity_min": 0.95,
            "line_length_short_lt": 3,
            "line_length_long_gt": 25,
            "fragment_ratio_warn_gt": 0.15,
            "term_consistency_min": 0.85,
        },
    }


def _metrics_cache_path(vid: str, out_suffix: str = "", cache_dir: Path = CACHE_DIR) -> Path:
    return cache_dir / (f"{vid}{out_suffix}.translation_metrics.json" if out_suffix else f"{vid}.translation_metrics.json")


def save_translation_metrics(
    vid: str,
    metrics: dict,
    en_text: str,
    zh_text: str,
    out_suffix: str = "",
    cache_dir: Path = CACHE_DIR,
    rework_meta: dict | None = None,
    used_model: str = "",
    used_endpoint: str = "",
) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _metrics_cache_path(vid, out_suffix=out_suffix, cache_dir=cache_dir)

    payload = {
        "vid": vid,
        "generated_at": datetime.now().isoformat(),
        "source_signature": {
            "en_len": len(en_text),
            "zh_len": len(zh_text),
        },
        "used_model": used_model,
        "used_endpoint": used_endpoint,
        **metrics,
    }
    if rework_meta:
        payload.update(rework_meta)

    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
