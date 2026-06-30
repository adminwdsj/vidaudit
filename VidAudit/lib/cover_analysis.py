#!/usr/bin/env python3
"""封面分析模块：结构指标 + 视觉模型分析。"""
from __future__ import annotations

import logging

YT_THUMB_URL_TEMPLATE = "https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
YT_THUMB_SD_URL_TEMPLATE = "https://i.ytimg.com/vi/{vid}/sddefault.jpg"

log = logging.getLogger(__name__)

try:
    from lib.cover_benchmark_store import build_cover_benchmark_block
    from lib.common_utils import BASE_DIR, normalize_cover_mode
    from lib.llm_client import (
        llm_chat,
        llm_chat_vision,
        load_title,
        resolve_cover_prompt_for_video,
        format_duration,
    )
except ModuleNotFoundError:
    from cover_benchmark_store import build_cover_benchmark_block
    from common_utils import BASE_DIR, normalize_cover_mode
    from llm_client import (
        llm_chat,
        llm_chat_vision,
        load_title,
        resolve_cover_prompt_for_video,
        format_duration,
    )


def _thumb_metrics_pipeline(vid: str) -> dict[str, float] | None:
    try:
        from PIL import Image
        import io
        import math
        import ssl
        import urllib.request

        context = ssl._create_unverified_context()
        thumb_url = YT_THUMB_URL_TEMPLATE.format(vid=vid)
        data = urllib.request.urlopen(thumb_url, timeout=20, context=context).read()
        image = Image.open(io.BytesIO(data)).convert("RGB").resize((168, 94))

        width, height = image.size
        rgb_values = list(image.getdata())
        gray_values = list(image.convert("L").getdata())

        def _gradient_density(vals: list[int], w: int, h: int, threshold: float = 28.0) -> float:
            count = 0
            for y in range(h):
                for x in range(w):
                    idx = y * w + x
                    curr = vals[idx]
                    left = vals[y * w + (x - 1 if x > 0 else x)]
                    top = vals[((y - 1 if y > 0 else y) * w) + x]
                    if math.hypot(curr - left, curr - top) > threshold:
                        count += 1
            return count / (w * h) if w * h else 0.0

        def _quantized_color_count(vals: list[tuple[int, int, int]], step: int = 48) -> int:
            return len({(r // step, g // step, b // step) for r, g, b in vals})

        split_x = width // 2
        rgb_left: list[tuple[int, int, int]] = []
        rgb_right: list[tuple[int, int, int]] = []
        gray_left: list[int] = []
        gray_right: list[int] = []
        for y in range(height):
            for x in range(width):
                idx = y * width + x
                (rgb_left if x < split_x else rgb_right).append(rgb_values[idx])
                (gray_left if x < split_x else gray_right).append(gray_values[idx])

        return {
            "grad_t": _gradient_density(gray_values, width, height),
            "grad_l": _gradient_density(gray_left, split_x, height),
            "grad_r": _gradient_density(gray_right, width - split_x, height),
            "uq_l": float(_quantized_color_count(rgb_left)),
            "uq_r": float(_quantized_color_count(rgb_right)),
        }
    except Exception as e:
        log.warning("缩略图指标提取失败 vid=%s err=%s", vid, e)
        return None


def _load_cover_red_lines() -> dict:
    import json

    cfg_path = BASE_DIR / "prompts" / "cover" / "red_lines.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def _get_cover_thresholds(profile: str) -> dict:
    cfg = _load_cover_red_lines()
    profile_cfg = cfg.get(profile, cfg.get("generic", {}))
    profile_thresholds = profile_cfg.get("thresholds", {}) if isinstance(profile_cfg, dict) else {}
    generic_thresholds = cfg.get("generic", {}).get("thresholds", {}) if isinstance(cfg, dict) else {}

    def _value(name: str, default: float) -> float:
        val = profile_thresholds.get(name, generic_thresholds.get(name, default))
        try:
            return float(val)
        except Exception:
            return default

    return {
        "edge_density_clutter": _value("edge_density_clutter", 0.28),
        "color_fragments_noisy": _value("color_fragments_noisy", 170),
        "edge_density_clean": _value("edge_density_clean", 0.18),
        "color_fragments_clean": _value("color_fragments_clean", 85),
    }


def _format_structural_metrics_for_cover(vid: str, profile: str = "generic") -> str:
    metrics = _thumb_metrics_pipeline(vid)
    if not metrics:
        return ""

    thresholds = _get_cover_thresholds(profile)
    clutter_edge = thresholds["edge_density_clutter"]
    noisy_colors = int(thresholds["color_fragments_noisy"])
    clean_edge = thresholds["edge_density_clean"]
    clean_colors = int(thresholds["color_fragments_clean"])

    edge_total = metrics["grad_t"]
    edge_left = metrics["grad_l"]
    edge_right = metrics["grad_r"]
    colors_left = int(metrics["uq_l"])
    colors_right = int(metrics["uq_r"])
    colors_total = colors_left + colors_right

    if edge_total >= clutter_edge:
        edge_label = "high (dense/clutter likely)"
    elif edge_total >= (clean_edge + 0.02):
        edge_label = "medium"
    else:
        edge_label = "low (clean)"

    if colors_total >= noisy_colors:
        color_label = "high (fragmented, noisy)"
    elif colors_total >= clean_colors:
        color_label = "medium"
    else:
        color_label = "low (clean)"

    balance_label = "unbalanced" if abs(edge_left - edge_right) >= 0.10 else "balanced"

    lines = [
        f"## structural metrics (auto, profile={profile})",
        f"- profile: {profile}",
        f"- edge_density: {edge_total:.3f} -> {edge_label}",
        f"- edge L/R: {edge_left:.3f}/{edge_right:.3f} -> {balance_label}",
        f"- color_fragments: L={colors_left} R={colors_right} total={colors_total} -> {color_label}",
        "",
        "⚠️ 重要：以下数字仅供参考，你必须以肉眼观察为准。",
        "渐变色/3D光影会导致 color_fragments 虚高，干净封面也可能数字偏大。",
        "如果你看到画面整洁、主体清晰，就不要因为数字超阈值而触发红线。",
        "反之，如果画面数字很低但缺乏吸引力（平淡/无情绪钩子），也不能因为数字干净就给高分。",
        "",
        f"参考阈值: edge≥{clutter_edge:.2f} 且 colors≥{noisy_colors} → 复查杂乱（但以视觉为准）",
        f"参考阈值: edge≤{clean_edge:.2f} 且 colors≤{clean_colors} → 可能极简（但仍需视觉确认吸引力）",
    ]
    return "\n".join(lines)


def _fallback_hard_redline_check(text: str, profile: str) -> str:
    """瀑布评分失败时的简化兜底：仅扫描强红线命中并做基本降档。"""
    import re

    cfg = _load_cover_red_lines()
    p = cfg.get(profile, cfg.get("generic", {}))
    hard_names = [str(r.get("name", "")) for r in p.get("hard", []) if isinstance(r, dict)]

    hard_hits = sum(1 for n in hard_names if n and re.search(rf"-\s*\[[xX✓✔]\]\s*{re.escape(n)}", text))
    if hard_hits == 0:
        return text

    grade_order = ["SSS", "S", "A", "B", "C", "D"]
    m = re.search(r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(SSS|S|[A-D][+-]?)", text)
    if not m:
        return text

    try:
        idx = grade_order.index(m.group(1))
    except ValueError:
        return text

    drop = min(2 * hard_hits, len(grade_order) - 1 - idx)
    final = grade_order[min(idx + drop, len(grade_order) - 1)]
    if final != m.group(1):
        text = re.sub(
            r"(\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*)(?:SSS|S|[A-D][+-]?)",
            r"\g<1>" + final,
            text,
            count=1,
        )
        text = re.sub(
            r"(\*\*总评\*\*[：:][^\n]+)",
            r"\1 [兜底降档：强红线" + str(hard_hits) + "条]",
            text,
            count=1,
        )
    return text


def _cover_mode_label(cover_mode: str) -> str:
    return {
        "v10": "v10",
        "v10_5": "v10.5",
        "v11a": "v11a",
        "v11b": "v11b",
    }.get(cover_mode, cover_mode)


def _cover_text_limit(name: str, default: int) -> int:
    import os

    raw = os.environ.get(f"VIDAUDIT_COVER_{name.upper()}_CHARS", "")
    try:
        return max(100, int(raw or default))
    except Exception:
        return default


def _cover_compact(text: str | None, limit: int) -> str:
    src = str(text or "").strip()
    if len(src) <= limit:
        return src
    head = max(80, int(limit * 0.75))
    tail = max(40, limit - head)
    return src[:head].rstrip() + f"\n……（稳定模式省略 {len(src) - head - tail} 字）……\n" + src[-tail:].lstrip()


def _build_cover_user_msg(
    *,
    title: str,
    channel: str,
    duration: int | float,
    cover_profile: str,
    cover_prompt_name: str,
    struct_info: str,
    subtitle_first_30s: str | None,
    benchmark_block: str = "",
    cover_mode: str = "v10",
    stage_label: str = "评分阶段",
    diagnosis_out: str = "",
) -> str:
    mode_label = _cover_mode_label(cover_mode)
    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(duration)}\n"
        f"- 封面路由: {cover_profile}\n"
        f"- 提示词: {cover_prompt_name}\n"
        f"- 评分模式: {mode_label}\n"
        f"- 当前阶段: {stage_label}\n\n"
    )
    if struct_info:
        user_msg += struct_info + "\n\n"
    if benchmark_block:
        user_msg += _cover_compact(benchmark_block, _cover_text_limit("benchmark", 1200)) + "\n\n"
    if subtitle_first_30s and subtitle_first_30s.strip():
        user_msg += (
            "## 视频开头（约30秒）字幕\n\n"
            f"{_cover_compact(subtitle_first_30s, _cover_text_limit('subtitle', 900))}\n\n"
        )
    if diagnosis_out.strip():
        user_msg += f"## 封面诊断结论\n\n{_cover_compact(diagnosis_out, _cover_text_limit('diagnosis', 900))}\n\n"
    if stage_label == "诊断阶段":
        user_msg += "请结合封面图、标题与（如有）开头字幕，先做封面诊断，不要打分。"
    else:
        user_msg += f"请结合封面图、标题与（如有）开头字幕，按 {mode_label} 评分体系分析并打分。"
    return user_msg


def _record_cover_metric(
    metrics_sink: dict[str, dict] | None,
    metric_key: str,
    elapsed: float,
    usage: dict,
    model: str,
    primary: dict,
) -> None:
    if metrics_sink is None:
        return
    metrics_sink[metric_key] = {
        "sec": round(float(elapsed), 3),
        "tokens": usage.get("total_tokens", "?"),
        "used_model": str(usage.get("_used_model") or model),
        "used_endpoint": str(usage.get("_used_endpoint") or primary.get("endpoint") or ""),
        "used_base_url": str(usage.get("_used_base_url") or primary.get("base_url") or ""),
        "candidate_index": usage.get("_candidate_index", 0),
    }


def _record_cover_failure_metric(
    metrics_sink: dict[str, dict] | None,
    metric_key: str,
    model: str,
    primary: dict,
    error: Exception,
) -> None:
    if metrics_sink is None:
        return
    metrics_sink[metric_key] = {
        "failed": True,
        "error": str(error),
        "attempted_model": str(model or ""),
        "attempted_endpoint": str(primary.get("endpoint") or ""),
        "attempted_base_url": str(primary.get("base_url") or ""),
        "candidate_index": primary.get("candidate_index", 0),
    }


def _postprocess_cover_output(text: str, vid: str, cover_profile: str) -> str:
    try:
        from lib.cover_postprocess import waterfall_grade

        return waterfall_grade(text, vid=vid, profile=cover_profile)
    except Exception as wf_err:
        print(f"    ⚠ 瀑布评分失败, 启用简化兜底: {wf_err}", flush=True)
        return _fallback_hard_redline_check(text, cover_profile)


def _run_cover_single_stage(
    *,
    vid: str,
    meta: dict,
    cover_candidates: list[dict],
    metrics_sink: dict[str, dict] | None = None,
    subtitle_first_30s: str | None = None,
    cover_mode: str = "v10",
) -> str:
    title = str(meta.get("title") or load_title(vid) or vid).strip()
    thumb_url = YT_THUMB_SD_URL_TEMPLATE.format(vid=vid)
    cover_primary = cover_candidates[0]
    cover_model = str(cover_primary.get("model") or "")
    channel = meta.get("channel", meta.get("uploader", "未知"))
    duration = meta.get("duration", 0)

    system_prompt, cover_profile, cover_prompt_name = resolve_cover_prompt_for_video(
        title,
        meta,
        cover_mode=cover_mode,
        stage="scoring",
    )
    struct_info = _format_structural_metrics_for_cover(vid, cover_profile)
    benchmark_block = ""
    if cover_mode == "v10_5":
        benchmark_block = build_cover_benchmark_block(
            title=title,
            meta=meta,
            profile=cover_profile,
            exclude_vid=vid,
            limit=2,
        )

    user_msg = _build_cover_user_msg(
        title=title,
        channel=channel,
        duration=duration,
        cover_profile=cover_profile,
        cover_prompt_name=cover_prompt_name,
        struct_info=struct_info,
        subtitle_first_30s=subtitle_first_30s,
        benchmark_block=benchmark_block,
        cover_mode=cover_mode,
        stage_label="评分阶段",
    )

    metric_key = "step_01_03_cover" if cover_mode == "v10" else f"step_01_03_cover_{cover_mode}"
    try:
        out, elapsed, usage = llm_chat_vision(
            cover_model,
            system_prompt,
            user_msg,
            thumb_url,
            max_tokens=3000,
            temperature=0.2,
            timeout=180,
            base_url=cover_primary.get("base_url"),
            api_key=cover_primary.get("api_key"),
            candidates=cover_candidates,
        )
        _record_cover_metric(metrics_sink, metric_key, elapsed, usage, cover_model, cover_primary)
        print(
            f"    封面分析[{cover_mode}:{cover_profile}/{cover_prompt_name}] ✓ {len(out)}字 | {elapsed:.1f}s | tokens: {usage.get('total_tokens', '?')}",
            flush=True,
        )
        return _postprocess_cover_output(out, vid, cover_profile)
    except Exception as err:
        _record_cover_failure_metric(metrics_sink, metric_key, cover_model, cover_primary, err)
        print(f"    ⚠ 封面分析失败[{cover_mode}]: {err}", flush=True)
        raise RuntimeError(f"封面分析失败[{cover_mode}]: {err}") from err


def _run_cover_v11(
    *,
    vid: str,
    meta: dict,
    cover_candidates: list[dict],
    metrics_sink: dict[str, dict] | None = None,
    subtitle_first_30s: str | None = None,
    cover_mode: str = "v11a",
) -> str:
    title = str(meta.get("title") or load_title(vid) or vid).strip()
    thumb_url = YT_THUMB_SD_URL_TEMPLATE.format(vid=vid)
    cover_primary = cover_candidates[0]
    cover_model = str(cover_primary.get("model") or "")
    channel = meta.get("channel", meta.get("uploader", "未知"))
    duration = meta.get("duration", 0)

    diagnosis_prompt, cover_profile, diagnosis_prompt_name = resolve_cover_prompt_for_video(
        title,
        meta,
        cover_mode=cover_mode,
        stage="diagnosis",
    )
    scoring_prompt, _, scoring_prompt_name = resolve_cover_prompt_for_video(
        title,
        meta,
        cover_mode=cover_mode,
        stage="scoring",
    )
    struct_info = _format_structural_metrics_for_cover(vid, cover_profile)
    benchmark_block = build_cover_benchmark_block(
        title=title,
        meta=meta,
        profile=cover_profile,
        exclude_vid=vid,
        limit=2,
    )

    diagnosis_user = _build_cover_user_msg(
        title=title,
        channel=channel,
        duration=duration,
        cover_profile=cover_profile,
        cover_prompt_name=diagnosis_prompt_name,
        struct_info=struct_info,
        subtitle_first_30s=subtitle_first_30s,
        benchmark_block=benchmark_block,
        cover_mode=cover_mode,
        stage_label="诊断阶段",
    )

    diagnosis_metric_key = f"step_01_03_cover_{cover_mode}_diagnosis"
    scoring_metric_key = f"step_01_03_cover_{cover_mode}_scoring"
    final_metric_key = f"step_01_03_cover_{cover_mode}"

    try:
        diagnosis_out, diagnosis_elapsed, diagnosis_usage = llm_chat_vision(
            cover_model,
            diagnosis_prompt,
            diagnosis_user,
            thumb_url,
            max_tokens=1800,
            temperature=0.2,
            timeout=180,
            base_url=cover_primary.get("base_url"),
            api_key=cover_primary.get("api_key"),
            candidates=cover_candidates,
        )
        _record_cover_metric(metrics_sink, diagnosis_metric_key, diagnosis_elapsed, diagnosis_usage, cover_model, cover_primary)
        print(
            f"    封面诊断[{cover_mode}:{cover_profile}/{diagnosis_prompt_name}] ✓ {len(diagnosis_out)}字 | {diagnosis_elapsed:.1f}s | tokens: {diagnosis_usage.get('total_tokens', '?')}",
            flush=True,
        )
    except Exception as err:
        _record_cover_failure_metric(metrics_sink, diagnosis_metric_key, cover_model, cover_primary, err)
        _record_cover_failure_metric(metrics_sink, final_metric_key, cover_model, cover_primary, err)
        print(f"    ⚠ 封面诊断失败[{cover_mode}]: {err}", flush=True)
        raise RuntimeError(f"封面诊断失败[{cover_mode}]: {err}") from err

    scoring_user = _build_cover_user_msg(
        title=title,
        channel=channel,
        duration=duration,
        cover_profile=cover_profile,
        cover_prompt_name=scoring_prompt_name,
        struct_info=struct_info,
        subtitle_first_30s=subtitle_first_30s,
        benchmark_block=benchmark_block,
        cover_mode=cover_mode,
        stage_label="评分阶段",
        diagnosis_out=diagnosis_out,
    )

    try:
        if cover_mode == "v11a":
            out, scoring_elapsed, scoring_usage = llm_chat_vision(
                cover_model,
                scoring_prompt,
                scoring_user,
                thumb_url,
                max_tokens=3200,
                temperature=0.2,
                timeout=180,
                base_url=cover_primary.get("base_url"),
                api_key=cover_primary.get("api_key"),
                candidates=cover_candidates,
            )
        else:
            out, scoring_elapsed, scoring_usage = llm_chat(
                cover_model,
                scoring_prompt,
                scoring_user,
                max_tokens=3200,
                temperature=0.2,
                timeout=180,
                base_url=cover_primary.get("base_url"),
                api_key=cover_primary.get("api_key"),
                candidates=cover_candidates,
                min_result_len=600,
            )
        _record_cover_metric(metrics_sink, scoring_metric_key, scoring_elapsed, scoring_usage, cover_model, cover_primary)
        _record_cover_metric(metrics_sink, final_metric_key, diagnosis_elapsed + scoring_elapsed, {
            "total_tokens": (diagnosis_usage.get("total_tokens") or 0) + (scoring_usage.get("total_tokens") or 0),
            "_used_model": scoring_usage.get("_used_model") or cover_model,
            "_used_endpoint": scoring_usage.get("_used_endpoint") or cover_primary.get("endpoint") or "",
            "_used_base_url": scoring_usage.get("_used_base_url") or cover_primary.get("base_url") or "",
            "_candidate_index": scoring_usage.get("_candidate_index", 0),
        }, cover_model, cover_primary)
        print(
            f"    封面评分[{cover_mode}:{cover_profile}/{scoring_prompt_name}] ✓ {len(out)}字 | {scoring_elapsed:.1f}s | tokens: {scoring_usage.get('total_tokens', '?')}",
            flush=True,
        )
        return _postprocess_cover_output(out, vid, cover_profile)
    except Exception as err:
        _record_cover_failure_metric(metrics_sink, scoring_metric_key, cover_model, cover_primary, err)
        _record_cover_failure_metric(metrics_sink, final_metric_key, cover_model, cover_primary, err)
        print(f"    ⚠ 封面评分失败[{cover_mode}]: {err}", flush=True)
        raise RuntimeError(f"封面评分失败[{cover_mode}]: {err}") from err


def step_cover(
    vid: str,
    meta: dict,
    *,
    cover_candidates: list[dict],
    metrics_sink: dict[str, dict] | None = None,
    subtitle_first_30s: str | None = None,
    cover_mode: str = "v10",
    compare_sink: dict[str, str] | None = None,
) -> str:
    """对视频封面进行运营化分析，返回 Markdown 文本。"""
    if not cover_candidates:
        raise RuntimeError("缺少封面模型候选链")
    mode = normalize_cover_mode(cover_mode, default_mode="v10", strict=False)
    if mode == "compare":
        compare_results = {
            "v10": _run_cover_single_stage(
                vid=vid,
                meta=meta,
                cover_candidates=cover_candidates,
                metrics_sink=metrics_sink,
                subtitle_first_30s=subtitle_first_30s,
                cover_mode="v10",
            ),
            "v10_5": _run_cover_single_stage(
                vid=vid,
                meta=meta,
                cover_candidates=cover_candidates,
                metrics_sink=metrics_sink,
                subtitle_first_30s=subtitle_first_30s,
                cover_mode="v10_5",
            ),
        }
        if compare_sink is not None:
            compare_sink.update(compare_results)
        return compare_results["v10_5"] or compare_results["v10"]

    if mode in {"v11a", "v11b"}:
        return _run_cover_v11(
            vid=vid,
            meta=meta,
            cover_candidates=cover_candidates,
            metrics_sink=metrics_sink,
            subtitle_first_30s=subtitle_first_30s,
            cover_mode=mode,
        )

    return _run_cover_single_stage(
        vid=vid,
        meta=meta,
        cover_candidates=cover_candidates,
        metrics_sink=metrics_sink,
        subtitle_first_30s=subtitle_first_30s,
        cover_mode=mode,
    )
