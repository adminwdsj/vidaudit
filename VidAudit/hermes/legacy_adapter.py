from __future__ import annotations

"""Hermes 结果转老前端产物。

report_summary.json 不能少的字段清单，来自 `audit-web-astro/src/lib/report.ts`
和 `audit-web-astro/src/lib/report-types.ts` 的当前读取口径：

- `report_schema_version`：摘要 schema 版本
- `vid` / `generated_at`
- `score` / `audience` / `title_zh` / `confidence`
- `improvement_count` / `oneliner`
- `cover_grade` / `cover_model`
- `audit_verdict`
- `pipeline_models` / `pipeline_used_models`
- `scores`（至少含 `G1/G2/B1/L1/R1/M1/M2/final_score/weighted/grade`）
- `weighted` / `d2` / `d3` / `d6`
- `architecture` / `total_sec`
- `content_kind` / `task_kind` / `visibility`
- `created_by` / `submitted_at` / `source_type` / `text_length`

这里不重新发明格式：只做老详情页真正会吃的摘要字段，和能被
`parseOverviewScoreRows` 读懂的总评表。
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from lib.llm_client import load_metadata

from .contracts import CanonicalResult, CanonicalStep, DimScore

REPORT_SCHEMA_VERSION = "1.0.0"
DEFAULT_ARCHITECTURE = "hermes_m0"
DIMENSION_ORDER = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
DIMENSION_LABELS = {
    "G1": "钩子",
    "G2": "秒懂",
    "B1": "内容回报",
    "L1": "台词引导",
    "R1": "节奏",
    "M1": "沉浸",
    "M2": "传播",
}


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None



def _json_comment(tag: str, payload: dict[str, Any]) -> str:
    return f"<!--{tag}:{json.dumps(payload, ensure_ascii=False)}-->"



def _extract_step(result: CanonicalResult, step_key: str) -> CanonicalStep | None:
    return next((step for step in result.steps if step.key == step_key), None)



def _extract_step_text(result: CanonicalResult, step_key: str) -> str:
    step = _extract_step(result, step_key)
    if not step:
        return ""
    output = dict(step.output or {})
    return str(output.get("markdown") or output.get("text") or step.raw_text or "").strip()



def _build_pipeline_models(result: CanonicalResult) -> dict[str, str]:
    models: dict[str, str] = {}
    for step in result.steps:
        key = str(step.key or "").strip()
        model = str(step.model_used or "").strip()
        if key and model:
            models[key] = model
    return models



def _normalize_cover_grade(raw_text: str) -> str:
    text = str(raw_text or "")
    match = re.search(r"总评[^A-ZS]*([SABCDEF]{1,3}[+-]?)级", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).upper()
    match = re.search(r"\*\*总评\*\*[:：]\s*([SABCDEF]{1,3}[+-]?)级", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).upper()
    return "未评"



def _build_audit_verdict(result: CanonicalResult) -> dict[str, Any]:
    issues = [
        {
            "field": step.key,
            "severity": "中等",
            "detail": str(step.error or "步骤失败"),
        }
        for step in result.steps
        if step.status == "error"
    ]
    return {
        "verdict": "WARN" if issues else "PASS",
        "issues": issues,
    }



def _count_improvement_points(markdown: str) -> int:
    diagnosis_match = re.search(
        r"##\s*问题诊断([\s\S]*?)(?:\n##\s|$)",
        markdown or "",
        flags=re.MULTILINE,
    )
    if not diagnosis_match:
        return 0
    section = diagnosis_match.group(1)
    return len(re.findall(r"^\s*[-*]\s+", section, flags=re.MULTILINE))



def _build_confidence(result: CanonicalResult) -> str:
    if any(step.status == "error" for step in result.steps):
        return "中"
    if any(step.status == "fallback" for step in result.steps):
        return "中"
    return "高"



def _format_score(value: float | None) -> str:
    if value is None:
        return "—"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.1f}"



def _dimension_score(result: CanonicalResult, key: str) -> float | None:
    dim = result.dimensions.get(key)
    if not isinstance(dim, DimScore):
        return None
    return _safe_float(dim.score)



def _build_scores_payload(result: CanonicalResult) -> dict[str, Any]:
    scores = {key: _dimension_score(result, key) for key in DIMENSION_ORDER}
    scores["final_score"] = _safe_float(result.total_score)
    scores["weighted"] = _safe_float(result.total_score)
    scores["grade"] = result.grade
    return scores



def _build_overview_rows(result: CanonicalResult) -> list[dict[str, Any]]:
    raw_rows = list(result.legacy_compat.score_rows or [])
    by_dim = {
        str(row.get("dim") or "").strip(): row
        for row in raw_rows
        if isinstance(row, dict) and str(row.get("dim") or "").strip()
    }
    rows: list[dict[str, Any]] = []
    for key in DIMENSION_ORDER:
        source = by_dim.get(key, {})
        dim = result.dimensions.get(key)
        score = _safe_float(source.get("score"))
        if score is None and isinstance(dim, DimScore):
            score = _safe_float(dim.score)
        evidence = str(source.get("evidence") or getattr(dim, "evidence", None) or "")
        comment = str(source.get("comment") or getattr(dim, "comment", None) or "")
        rows.append(
            {
                "key": key,
                "label": DIMENSION_LABELS[key],
                "score": score,
                "evidence": evidence,
                "comment": comment,
            }
        )
    return rows



def _build_oneliner(result: CanonicalResult, improvement_count: int) -> str:
    grade = str(result.grade or "未评级")
    total_score = _safe_float(result.total_score)
    if total_score is None:
        return f"**{grade}**｜先看七维表和主编顾问，当前结果还没有稳定总分。"
    if improvement_count > 0:
        return f"**{grade}**｜当前总分 {total_score:.2f}，已识别 {improvement_count} 个优先处理点，建议先看总评表和问题诊断。"
    return f"**{grade}**｜当前总分 {total_score:.2f}，整体可读，建议先看七维证据表再看主编顾问。"



def _build_story_summary(result: CanonicalResult) -> str:
    story_text = _extract_step_text(result, "story")
    if story_text:
        return story_text
    premise_text = _extract_step_text(result, "premise")
    if premise_text:
        return premise_text
    return "暂无故事速览。"



def canonical_to_report_summary(result: CanonicalResult) -> dict[str, Any]:
    meta = dict(load_metadata(result.vid) or {})
    pipeline_models = _build_pipeline_models(result)
    cover_text = _extract_step_text(result, "cover")
    cover_step = _extract_step(result, "cover")
    total_sec = round(sum(max(0, int(step.duration_ms or 0)) for step in result.steps) / 1000, 2)
    improvement_count = _count_improvement_points(result.distill_markdown)
    scores = _build_scores_payload(result)

    return {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "vid": result.vid,
        "generated_at": result.created_at,
        "score": str(result.grade or "—"),
        "audience": str(meta.get("audience") or meta.get("target_audience") or "—"),
        "title_zh": str(meta.get("title_zh") or meta.get("title") or result.vid),
        "confidence": _build_confidence(result),
        "improvement_count": improvement_count,
        "oneliner": _build_oneliner(result, improvement_count),
        "cover_grade": _normalize_cover_grade(cover_text),
        "cover_model": str(cover_step.model_used if cover_step else ""),
        "audit_verdict": _build_audit_verdict(result),
        "pipeline_models": pipeline_models,
        "pipeline_used_models": dict(pipeline_models),
        "scores": scores,
        "weighted": _safe_float(result.total_score),
        "d2": None,
        "d3": None,
        "d6": None,
        "architecture": DEFAULT_ARCHITECTURE,
        "total_sec": total_sec,
        "content_kind": str(meta.get("content_kind") or ("text" if str(result.vid).startswith("txt_") else "video")),
        "task_kind": str(meta.get("task_kind") or "business"),
        "visibility": str(meta.get("visibility") or "default"),
        "created_by": str(meta.get("created_by") or ""),
        "submitted_at": str(meta.get("submitted_at") or ""),
        "source_type": str(meta.get("source_type") or ""),
        "text_length": meta.get("text_length"),
    }



def canonical_to_report_md(result: CanonicalResult) -> str:
    summary = canonical_to_report_summary(result)
    meta = dict(load_metadata(result.vid) or {})
    overview_rows = _build_overview_rows(result)
    pipeline_models = dict(summary.get("pipeline_models") or {})
    architecture = str(summary.get("architecture") or DEFAULT_ARCHITECTURE)
    audience = str(summary.get("audience") or "—")
    story_summary = _build_story_summary(result)
    cover_text = _extract_step_text(result, "cover")
    distill_markdown = str(result.distill_markdown or "").strip()

    table_lines = ["| 维度 | 分数 | 证据/内容 | 点评 |", "|---|---:|---|---|"]
    for row in overview_rows:
        table_lines.append(
            f"| {row['label']} | {_format_score(row['score'])} | {row['evidence'] or '—'} | {row['comment'] or '—'} |"
        )

    score_comment = {
        key: summary["scores"].get(key)
        for key in [*DIMENSION_ORDER, "final_score", "weighted", "grade"]
    }
    meta_comment = {
        "score": summary["score"],
        "audience": summary["audience"],
        "improvement_count": summary["improvement_count"],
        "confidence": summary["confidence"],
        "title_zh": summary["title_zh"],
    }
    lines = [
        _json_comment("pipeline-models", {**pipeline_models, "architecture": architecture}),
        _json_comment("audit-verdict", dict(summary.get("audit_verdict") or {})),
        f"- 架构: {architecture}",
        "",
        "━━━ 元数据 ━━━",
        _json_comment("meta", meta_comment),
        "",
        "━━━ 正文 ━━━",
        "",
        "## 总评总览",
        "",
        str(summary.get("oneliner") or "暂无总评。"),
        "",
        *table_lines,
        "",
        "## 快速定位",
        str(summary.get("oneliner") or "暂无快速定位。") + "  ",
        f"**目标受众**：{audience}  ",
        f"**核心结论**：当前总分 {summary.get('weighted') if summary.get('weighted') is not None else '—'}，综合评级 {summary.get('score') or '—'}。",
        "",
        "## 故事速览",
        "",
        story_summary,
        "",
        _json_comment("scores", score_comment),
        "",
    ]

    if distill_markdown:
        lines.extend([distill_markdown, ""])

    if cover_text:
        lines.extend([
            "## 封面分析",
            "",
            cover_text,
            "",
        ])

    if not any(line.startswith("## 问题诊断") for line in lines):
        diagnosis_text = _extract_step_text(result, "diagnosis")
        if diagnosis_text:
            lines.extend(["## 问题诊断", "", diagnosis_text, ""])

    return "\n".join(lines).strip() + "\n"


__all__ = ["canonical_to_report_md", "canonical_to_report_summary"]
