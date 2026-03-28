#!/usr/bin/env python3
"""翻译定向返工：失败段定位、分段重写、防死循环。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

try:
    from lib.llm_client import llm_chat
    from lib.text_utils import PUNCT_RE, TS_LINE_RE, line_text_len, normalize_lines
except ModuleNotFoundError:
    from llm_client import llm_chat
    from text_utils import PUNCT_RE, TS_LINE_RE, line_text_len, normalize_lines

REWORK_MAX_ROUNDS = 2
REWORK_TRIGGER_THRESHOLDS = {
    "fragment_ratio_warn_gt": 0.15,
    "timestamp_validity_min": 0.90,
    "term_consistency_min": 0.85,
}


@dataclass
class FailedSegment:
    start: int
    end: int
    issue_rows: list[int] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def _parse_lines_with_meta(text: str) -> list[dict]:
    out: list[dict] = []
    for idx, raw in enumerate(normalize_lines(text)):
        m = TS_LINE_RE.match(raw)
        if m:
            out.append({"idx": idx, "raw": raw, "ts": m.group(1), "content": (m.group(2) or "").strip()})
        else:
            out.append({"idx": idx, "raw": raw, "ts": None, "content": raw.strip()})
    return out


def _timestamp_signature(lines: list[str]) -> list[str]:
    sig: list[str] = []
    for line in lines:
        m = TS_LINE_RE.match(line)
        if m:
            sig.append(m.group(1))
    return sig


def _sanitize_model_output(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        m = re.search(r"```(?:\w+)?\s*([\s\S]*?)\s*```", t)
        if m:
            t = m.group(1).strip()
    return t


def _metrics_snapshot(metrics: dict) -> dict:
    return {
        "term_consistency": round(float(metrics.get("term_consistency", 0.0)), 4),
        "timestamp_validity": round(float(metrics.get("timestamp_validity", 0.0)), 4),
        "fragment_ratio": round(float(metrics.get("fragment_ratio", 0.0)), 4),
        "avg_line_length": round(float(metrics.get("avg_line_length", 0.0)), 2),
    }


def _trigger_reasons(metrics: dict, thresholds: dict[str, float]) -> list[str]:
    reasons: list[str] = []
    if float(metrics.get("fragment_ratio", 0.0)) > float(thresholds["fragment_ratio_warn_gt"]):
        reasons.append(
            f"fragment_ratio>{thresholds['fragment_ratio_warn_gt']:.2f}"
        )
    if float(metrics.get("timestamp_validity", 1.0)) < float(thresholds["timestamp_validity_min"]):
        reasons.append(
            f"timestamp_validity<{thresholds['timestamp_validity_min']:.2f}"
        )
    if float(metrics.get("term_consistency", 1.0)) < float(thresholds["term_consistency_min"]):
        reasons.append(
            f"term_consistency<{thresholds['term_consistency_min']:.2f}"
        )
    return reasons


def _violation_vector(metrics: dict, thresholds: dict[str, float]) -> dict:
    return {
        "fragment": max(0.0, float(metrics.get("fragment_ratio", 0.0)) - float(thresholds["fragment_ratio_warn_gt"])),
        "timestamp": max(0.0, float(thresholds["timestamp_validity_min"]) - float(metrics.get("timestamp_validity", 1.0))),
        "term": max(0.0, float(thresholds["term_consistency_min"]) - float(metrics.get("term_consistency", 1.0))),
    }


def _quality_rank(metrics: dict, thresholds: dict[str, float]) -> tuple:
    v = _violation_vector(metrics, thresholds)
    return (
        round(v["fragment"] + v["timestamp"] + v["term"], 6),
        round(v["timestamp"], 6),
        round(v["fragment"], 6),
        round(v["term"], 6),
        -round(float(metrics.get("term_consistency", 0.0)), 6),
        -round(float(metrics.get("timestamp_validity", 0.0)), 6),
        round(float(metrics.get("fragment_ratio", 0.0)), 6),
    )


def _is_metrics_improved(before: dict, after: dict, thresholds: dict[str, float]) -> bool:
    before_rank = _quality_rank(before, thresholds)
    after_rank = _quality_rank(after, thresholds)
    if after_rank < before_rank:
        return True

    if float(after.get("term_consistency", 0.0)) > float(before.get("term_consistency", 0.0)) + 1e-4:
        return True
    if float(after.get("timestamp_validity", 0.0)) > float(before.get("timestamp_validity", 0.0)) + 1e-4:
        return True
    if float(after.get("fragment_ratio", 1.0)) < float(before.get("fragment_ratio", 1.0)) - 1e-4:
        return True
    return False


def _collect_issue_rows(
    en_meta: list[dict],
    zh_meta: list[dict],
    term_pairs: list[tuple[str, str]],
) -> dict[int, set[str]]:
    issue_rows: dict[int, set[str]] = {}

    for z in zh_meta:
        if z["ts"] is None:
            issue_rows.setdefault(z["idx"], set()).add("缺少时间戳")

    for z in zh_meta:
        content = z["content"]
        if not content:
            continue
        if line_text_len(content) <= 3 and not PUNCT_RE.search(content):
            issue_rows.setdefault(z["idx"], set()).add("碎片行（<=3字且无标点）")

    zh_by_ts: dict[str, list[dict]] = {}
    for z in zh_meta:
        if z["ts"]:
            zh_by_ts.setdefault(z["ts"], []).append(z)

    for e in en_meta:
        ts = e["ts"]
        if not ts:
            continue
        queue = zh_by_ts.get(ts)
        if not queue:
            continue
        z = queue.pop(0)
        en_cf = e["content"].casefold()
        zh_cf = z["content"].casefold()
        for en_term, zh_term in term_pairs:
            en_term = (en_term or "").strip()
            zh_term = (zh_term or "").strip()
            if not en_term or not zh_term:
                continue
            if en_term.casefold() in en_cf and zh_term.casefold() not in zh_cf:
                issue_rows.setdefault(z["idx"], set()).add(f"术语 {en_term}->{zh_term} 未统一")

    return issue_rows


def _build_failed_segments(
    issue_rows: dict[int, set[str]],
    total_lines: int,
    window: int = 2,
    merge_gap: int = 3,
    max_segment_lines: int = 40,
) -> list[FailedSegment]:
    if not issue_rows:
        return []

    expanded: set[int] = set()
    for idx in issue_rows:
        start = max(0, idx - window)
        end = min(total_lines - 1, idx + window)
        expanded.update(range(start, end + 1))

    ordered = sorted(expanded)
    if not ordered:
        return []

    raw_ranges: list[tuple[int, int]] = []
    start = ordered[0]
    prev = ordered[0]
    for cur in ordered[1:]:
        if cur - prev <= merge_gap:
            prev = cur
            continue
        raw_ranges.append((start, prev))
        start = cur
        prev = cur
    raw_ranges.append((start, prev))

    segments: list[FailedSegment] = []
    for seg_start, seg_end in raw_ranges:
        part_start = seg_start
        while part_start <= seg_end:
            part_end = min(part_start + max_segment_lines - 1, seg_end)
            part_issue_rows = sorted([idx for idx in issue_rows if part_start <= idx <= part_end])
            part_reasons = sorted({reason for idx in part_issue_rows for reason in issue_rows[idx]})
            segments.append(
                FailedSegment(
                    start=part_start,
                    end=part_end,
                    issue_rows=part_issue_rows,
                    reasons=part_reasons,
                )
            )
            part_start = part_end + 1

    return segments


def _build_en_segment_for_prompt(en_meta: list[dict], zh_segment_lines: list[str]) -> str:
    en_by_ts: dict[str, list[str]] = {}
    for e in en_meta:
        if e["ts"]:
            en_by_ts.setdefault(e["ts"], []).append(e["content"])

    out: list[str] = []
    for line in zh_segment_lines:
        m = TS_LINE_RE.match(line)
        if not m:
            continue
        ts = m.group(1)
        candidates = en_by_ts.get(ts, [])
        if not candidates:
            continue
        out.append(f"[{ts}] {candidates[0]}")

    if out:
        return "\n".join(out)

    fallback = [e["raw"] for e in en_meta[: min(8, len(en_meta))]]
    return "\n".join(fallback)


def _build_issue_list_for_prompt(
    segment: FailedSegment,
    issue_rows: dict[int, set[str]],
    zh_lines: list[str],
) -> str:
    out: list[str] = []
    for idx in segment.issue_rows:
        local_line = idx - segment.start + 1
        reasons = "；".join(sorted(issue_rows.get(idx, set())))
        snippet = zh_lines[idx]
        if len(snippet) > 80:
            snippet = snippet[:77] + "..."
        out.append(f"- 第{local_line}行：{reasons}；当前：{snippet}")

    if not out:
        return "- 修复该段术语/时间戳/碎片问题，并保持其余内容不变"
    return "\n".join(out)


def build_rework_prompt(en_segment: str, current_zh_segment: str, issue_list: str) -> str:
    return f"""你是字幕校对师。以下是一段已翻译的中文字幕，存在若干问题需要修正。

【对应英文原文】
{en_segment}

【当前译文】
{current_zh_segment}

【需修正的问题】
{issue_list}

【修正要求】
1) 仅修正上述问题，其余译文保持原样
2) 保留所有 [MM:SS] 时间戳，不增不减、不改顺序
3) 不新增解释，不输出额外说明
4) 输出格式与输入一致
"""


def _adaptive_rework_tokens(segment_text: str) -> int:
    n = max(1, len(segment_text))
    return max(1200, min(4500, int(n * 1.2)))


def _rewrite_segment(
    *,
    model: str,
    candidates: list[dict] | None,
    en_segment: str,
    zh_segment_lines: list[str],
    issue_list: str,
) -> tuple[list[str] | None, str]:
    prompt = build_rework_prompt(
        en_segment=en_segment,
        current_zh_segment="\n".join(zh_segment_lines),
        issue_list=issue_list,
    )

    try:
        out, elapsed, _usage = llm_chat(
            model,
            "你是严谨的字幕返工校对师。",
            prompt,
            max_tokens=_adaptive_rework_tokens("\n".join(zh_segment_lines)),
            temperature=0.15,
            min_result_len=20,
            retries=2,
            candidates=candidates,
        )
    except Exception as e:
        return None, f"LLM异常: {e}"

    normalized_out = normalize_lines(_sanitize_model_output(out))
    if not normalized_out:
        return None, "返回空文本"

    before_sig = _timestamp_signature(zh_segment_lines)
    after_sig = _timestamp_signature(normalized_out)
    if before_sig != after_sig:
        return None, "时间戳结构不一致"
    if len(normalized_out) != len(zh_segment_lines):
        return None, "行数不一致"

    return normalized_out, f"ok {elapsed:.1f}s"


def run_targeted_rework(
    *,
    vid: str,
    model: str,
    candidates: list[dict] | None = None,
    en_text: str,
    zh_text: str,
    term_pairs: list[tuple[str, str]],
    baseline_metrics: dict,
    postprocess_and_measure: Callable[[str], tuple[str, dict]],
    trigger_thresholds: dict[str, float] | None = None,
    max_rounds: int = REWORK_MAX_ROUNDS,
) -> tuple[str, dict, dict]:
    thresholds = dict(REWORK_TRIGGER_THRESHOLDS)
    if trigger_thresholds:
        thresholds.update(trigger_thresholds)

    before_snapshot = _metrics_snapshot(baseline_metrics)
    initial_reasons = _trigger_reasons(baseline_metrics, thresholds)

    metadata = {
        "rework_triggered": bool(initial_reasons),
        "rework_reasons": initial_reasons,
        "rework_rounds": [],
        "before_after": {
            "before": before_snapshot,
            "final": before_snapshot,
            "selected": "baseline",
            "best_round": 0,
            "stop_reason": "not_triggered" if not initial_reasons else "running",
            "trigger_thresholds": thresholds,
        },
    }

    if not initial_reasons:
        return zh_text, baseline_metrics, metadata

    en_meta = _parse_lines_with_meta(en_text)

    current_text = zh_text
    current_metrics = dict(baseline_metrics)
    best_text = current_text
    best_metrics = current_metrics
    best_rank = _quality_rank(best_metrics, thresholds)
    best_round = 0
    prev_segment_signature: list[tuple[int, int]] | None = None
    stop_reason = "max_rounds_reached"

    for round_idx in range(1, max_rounds + 1):
        round_reasons = _trigger_reasons(current_metrics, thresholds)
        if not round_reasons:
            stop_reason = "thresholds_met"
            break

        zh_lines = normalize_lines(current_text)
        zh_meta = _parse_lines_with_meta(current_text)
        issue_rows = _collect_issue_rows(en_meta, zh_meta, term_pairs)
        segments = _build_failed_segments(issue_rows, total_lines=len(zh_meta))

        segment_signature = [(seg.start, seg.end) for seg in segments]
        if not segments:
            stop_reason = "no_failed_segments"
            break
        if prev_segment_signature == segment_signature:
            stop_reason = "same_failed_segments"
            break
        prev_segment_signature = segment_signature

        replacements: dict[tuple[int, int], list[str]] = {}
        skipped_segments: list[dict] = []

        for seg in segments:
            zh_segment_lines = zh_lines[seg.start : seg.end + 1]
            en_segment = _build_en_segment_for_prompt(en_meta, zh_segment_lines)
            issue_list = _build_issue_list_for_prompt(seg, issue_rows, zh_lines)

            rewritten_lines, status = _rewrite_segment(
                model=model,
                candidates=candidates,
                en_segment=en_segment,
                zh_segment_lines=zh_segment_lines,
                issue_list=issue_list,
            )
            if rewritten_lines is None:
                skipped_segments.append(
                    {
                        "start": seg.start + 1,
                        "end": seg.end + 1,
                        "status": status,
                    }
                )
                continue

            replacements[(seg.start, seg.end)] = rewritten_lines

        round_meta = {
            "round": round_idx,
            "trigger_reasons": round_reasons,
            "failed_segment_count": len(segments),
            "failed_segments": [
                {
                    "start": seg.start + 1,
                    "end": seg.end + 1,
                    "issue_count": len(seg.issue_rows),
                    "reasons": seg.reasons,
                }
                for seg in segments
            ],
            "applied_segment_count": len(replacements),
            "skipped_segments": skipped_segments,
            "before": _metrics_snapshot(current_metrics),
        }

        if not replacements:
            round_meta["after"] = _metrics_snapshot(current_metrics)
            round_meta["improved"] = False
            round_meta["stop_reason"] = "no_segments_applied"
            metadata["rework_rounds"].append(round_meta)
            stop_reason = "no_segments_applied"
            break

        candidate_lines = list(zh_lines)
        for (start, end), replacement in sorted(replacements.items(), key=lambda item: item[0][0], reverse=True):
            candidate_lines[start : end + 1] = replacement
        candidate_text = "\n".join(candidate_lines)

        post_text, post_metrics = postprocess_and_measure(candidate_text)
        round_meta["after"] = _metrics_snapshot(post_metrics)

        improved = _is_metrics_improved(current_metrics, post_metrics, thresholds)
        round_meta["improved"] = improved

        candidate_rank = _quality_rank(post_metrics, thresholds)
        if candidate_rank < best_rank:
            best_rank = candidate_rank
            best_text = post_text
            best_metrics = post_metrics
            best_round = round_idx

        metadata["rework_rounds"].append(round_meta)

        if not improved:
            round_meta["stop_reason"] = "no_improvement"
            stop_reason = "no_improvement"
            break

        current_text = post_text
        current_metrics = post_metrics

    metadata["before_after"]["final"] = _metrics_snapshot(best_metrics)
    metadata["before_after"]["best_round"] = best_round
    metadata["before_after"]["selected"] = "baseline" if best_round == 0 else f"round_{best_round}"
    metadata["before_after"]["stop_reason"] = stop_reason

    return best_text, best_metrics, metadata
