#!/usr/bin/env python3
"""聚合 docs/.sub_cache 下的报告/指标文件，输出批跑汇总表和 CSV。"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "docs" / ".sub_cache"
OUT = CACHE / "run_summary.csv"

CSV_COLUMNS = [
    "vid",
    "source_kind",
    "has_report",
    "grade",
    "weighted",
    "report_improvement_count",
    "audit_issue_count",
    "verdict",
    "alert_count",
    "term_consistency",
    "timestamp_validity",
    "has_pipeline_metrics",
    "total_sec",
    "manifest_status",
    "manifest_elapsed",
]

TABLE_COLUMNS = [
    ("vid", "vid"),
    ("source_kind", "kind"),
    ("grade", "grade"),
    ("weighted", "weight"),
    ("report_improvement_count", "improve"),
    ("audit_issue_count", "audit_issues"),
    ("verdict", "verdict"),
    ("alert_count", "alert"),
    ("term_consistency", "term_con"),
    ("timestamp_validity", "ts_valid"),
    ("total_sec", "total_s"),
    ("manifest_status", "status"),
]


def safe_load_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def extract_html_comment_json(text: str, tag: str) -> dict[str, Any] | None:
    if not text:
        return None
    marker = f"<!--{tag}:"
    start = text.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = text.find("-->", start)
    if end < 0:
        return None
    try:
        data = json.loads(text[start:end])
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def count_report_improvements(meta_obj: dict[str, Any]) -> int:
    if meta_obj.get("improvement_count") not in (None, ""):
        value = meta_obj.get("improvement_count")
    else:
        value = meta_obj.get("issues")
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0


def count_audit_issues(audit_obj: dict[str, Any]) -> int:
    issues = audit_obj.get("issues", [])
    return len(issues) if isinstance(issues, list) else 0


def load_manifest_latest(cache_dir: Path) -> dict[str, dict[str, Any]]:
    manifest_path = cache_dir / "run_manifest.json"
    data = safe_load_json(manifest_path)
    runs = data.get("runs", []) if data else []
    latest: dict[str, dict[str, Any]] = {}
    if not isinstance(runs, list):
        return latest
    for item in runs:
        if not isinstance(item, dict):
            continue
        vid = str(item.get("vid") or "").strip()
        if not vid:
            continue
        latest[vid] = {
            "manifest_status": str(item.get("status") or ""),
            "manifest_elapsed": item.get("elapsed_sec", ""),
        }
    return latest


def discover_vids(cache_dir: Path) -> list[str]:
    vids: set[str] = set()
    suffixes = [
        ".report.md",
        ".translation_metrics.json",
        ".pipeline_metrics.json",
        ".alert.json",
    ]
    for suffix in suffixes:
        for path in cache_dir.glob(f"*{suffix}"):
            name = path.name
            if name.endswith(suffix):
                vids.add(name[: -len(suffix)])
    vids.update(load_manifest_latest(cache_dir).keys())
    return sorted(vids)


def extract_report_fields(cache_dir: Path, vid: str) -> dict[str, Any]:
    row = {
        "grade": "",
        "weighted": "",
        "report_improvement_count": 0,
        "audit_issue_count": 0,
        "verdict": "",
        "has_report": 0,
    }
    path = cache_dir / f"{vid}.report.md"
    if not path.exists():
        return row
    text = path.read_text(encoding="utf-8")
    row["has_report"] = 1

    meta_obj = extract_html_comment_json(text, "meta") or {}
    scores_obj = extract_html_comment_json(text, "scores") or {}
    audit_obj = extract_html_comment_json(text, "audit-verdict") or {}

    row["grade"] = str(meta_obj.get("score") or "")
    row["weighted"] = scores_obj.get("weighted", "")
    row["report_improvement_count"] = count_report_improvements(meta_obj)
    row["audit_issue_count"] = count_audit_issues(audit_obj)
    row["verdict"] = str(audit_obj.get("verdict") or "")
    return row


def load_translation_metrics(cache_dir: Path, vid: str) -> dict[str, Any]:
    path = cache_dir / f"{vid}.translation_metrics.json"
    data = safe_load_json(path)
    if not data:
        return {
            "term_consistency": "",
            "timestamp_validity": "",
        }
    return {
        "term_consistency": data.get("term_consistency", ""),
        "timestamp_validity": data.get("timestamp_validity", ""),
    }


def load_pipeline_metrics(cache_dir: Path, vid: str) -> dict[str, Any]:
    path = cache_dir / f"{vid}.pipeline_metrics.json"
    data = safe_load_json(path)
    if not data:
        return {
            "has_pipeline_metrics": 0,
            "total_sec": "",
        }
    return {
        "has_pipeline_metrics": 1,
        "total_sec": data.get("total_sec", ""),
    }


def load_alert_count(cache_dir: Path, vid: str) -> int:
    path = cache_dir / f"{vid}.alert.json"
    data = safe_load_json(path)
    if not data:
        return 0
    alerts = data.get("alerts", [])
    return len(alerts) if isinstance(alerts, list) else 0


def source_kind_for_vid(vid: str) -> str:
    return "text" if vid.startswith("txt_") else "video"


def build_rows(cache_dir: Path) -> list[dict[str, Any]]:
    manifest_latest = load_manifest_latest(cache_dir)
    rows: list[dict[str, Any]] = []
    for vid in discover_vids(cache_dir):
        row: dict[str, Any] = {
            "vid": vid,
            "source_kind": source_kind_for_vid(vid),
            "alert_count": load_alert_count(cache_dir, vid),
        }
        row.update(extract_report_fields(cache_dir, vid))
        row.update(load_translation_metrics(cache_dir, vid))
        row.update(load_pipeline_metrics(cache_dir, vid))
        row.update(manifest_latest.get(vid, {"manifest_status": "", "manifest_elapsed": ""}))
        rows.append(row)
    return rows


def format_float(value: Any, digits: int = 2) -> str:
    if value in (None, ""):
        return ""
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def format_rows_for_table(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    formatted: list[dict[str, str]] = []
    for row in rows:
        formatted.append(
            {
                "vid": str(row.get("vid", "")),
                "source_kind": str(row.get("source_kind", "")),
                "grade": str(row.get("grade", "")),
                "weighted": format_float(row.get("weighted")),
                "report_improvement_count": str(row.get("report_improvement_count", 0)),
                "audit_issue_count": str(row.get("audit_issue_count", 0)),
                "verdict": str(row.get("verdict", "")),
                "alert_count": str(row.get("alert_count", 0)),
                "term_consistency": format_float(row.get("term_consistency")),
                "timestamp_validity": format_float(row.get("timestamp_validity")),
                "total_sec": format_float(row.get("total_sec")),
                "manifest_status": str(row.get("manifest_status", "")),
                "manifest_elapsed": format_float(row.get("manifest_elapsed")),
                "has_report": str(row.get("has_report", 0)),
                "has_pipeline_metrics": str(row.get("has_pipeline_metrics", 0)),
            }
        )
    return formatted


def _avg(values: list[float]) -> str:
    if not values:
        return ""
    return f"{sum(values) / len(values):.2f}"


def build_summary_line(rows: list[dict[str, Any]]) -> str:
    def collect_float(key: str) -> list[float]:
        vals: list[float] = []
        for row in rows:
            value = row.get(key)
            if value in (None, ""):
                continue
            try:
                vals.append(float(value))
            except (TypeError, ValueError):
                continue
        return vals

    weighted_avg = _avg(collect_float("weighted"))
    term_avg = _avg(collect_float("term_consistency"))
    ts_avg = _avg(collect_float("timestamp_validity"))
    total_sec_avg = _avg(collect_float("total_sec"))
    improvement_sum = sum(int(row.get("report_improvement_count", 0) or 0) for row in rows)
    audit_issue_sum = sum(int(row.get("audit_issue_count", 0) or 0) for row in rows)
    alert_sum = sum(int(row.get("alert_count", 0) or 0) for row in rows)

    verdict_counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "UNKNOWN": 0, "blank": 0}
    for row in rows:
        verdict = str(row.get("verdict", "")).strip().upper()
        if not verdict:
            verdict_counts["blank"] += 1
        elif verdict in verdict_counts:
            verdict_counts[verdict] += 1
        else:
            verdict_counts["UNKNOWN"] += 1

    status_counts = {"success": 0, "failed": 0, "blank": 0}
    for row in rows:
        status = str(row.get("manifest_status", "")).strip().lower()
        if not status:
            status_counts["blank"] += 1
        elif status in status_counts:
            status_counts[status] += 1
        else:
            status_counts["blank"] += 1

    return (
        f"TOTALS: rows={len(rows)} | weighted_avg={weighted_avg or '-'}"
        f" | term_avg={term_avg or '-'} | ts_avg={ts_avg or '-'}"
        f" | total_sec_avg={total_sec_avg or '-'}"
        f" | improve_sum={improvement_sum} | audit_issue_sum={audit_issue_sum} | alerts={alert_sum}"
        f" | verdict(P/W/F/U/blank)={verdict_counts['PASS']}/{verdict_counts['WARN']}/"
        f"{verdict_counts['FAIL']}/{verdict_counts['UNKNOWN']}/{verdict_counts['blank']}"
        f" | status(ok/fail/blank)={status_counts['success']}/{status_counts['failed']}/{status_counts['blank']}"
    )


def print_table(rows: list[dict[str, Any]]) -> None:
    formatted = format_rows_for_table(rows)
    widths: dict[str, int] = {}
    for key, header in TABLE_COLUMNS:
        widths[key] = len(header)
    for row in formatted:
        for key, _ in TABLE_COLUMNS:
            widths[key] = max(widths[key], len(row.get(key, "")))

    header = " | ".join(header.ljust(widths[key]) for key, header in TABLE_COLUMNS)
    sep = "-+-".join("-" * widths[key] for key, _ in TABLE_COLUMNS)

    print(f"📊 Run Summary ({len(rows)} vids)")
    print(header)
    print(sep)
    for row in formatted:
        print(" | ".join(row.get(key, "").ljust(widths[key]) for key, _ in TABLE_COLUMNS))
    print(sep)
    print(build_summary_line(rows))


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in CSV_COLUMNS})


def main() -> None:
    rows = build_rows(CACHE)
    print_table(rows)
    write_csv(rows, OUT)
    print(f"✅ csv: {OUT}")


if __name__ == "__main__":
    main()
