#!/usr/bin/env python3
"""
统一审计流水线：翻译 → 内容分析 → 主编顾问 → 校准收口
输出：每个视频一份 Markdown 报告 + <!--meta:{...}-->，落盘到 docs/.sub_cache/<vid>.report.md

用法：
  python3 pipeline.py ZyVjEdcFSO0                          # 单个 vid
  python3 pipeline.py https://www.youtube.com/watch?v=xxx   # URL（自动入库）
  python3 pipeline.py --file urls.txt                       # 批量（每行一个 URL 或 vid）
  python3 pipeline.py --all                                 # 跑默认列表
"""
from __future__ import annotations

import argparse, json, subprocess, sys, time, re, os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from threading import Lock

from lib.pipeline_guard import (
    load_analysis_text, resolve_lang_mode, resolve_analysis_settings,
    ensure_zh_optional, CACHE_DIR, is_valid_subtitle_file,
)
from lib.llm_client import (
    bind_request_context,
    llm_chat,
    llm_request_context,
    load_prompt,
    load_metadata,
    load_title,
    format_count,
    format_duration,
    get_models,
    estimate_duration,
    get_hook_deadline,
    get_rhythm_tolerance,
    get_stage_config,
    get_stage_candidates,
    load_model_settings,
)
from lib.heatmap import build_heatmap_summary
from lib.anchor_scores import compute_anchor_scores, format_anchor_scores
from lib.cover_analysis import step_cover
from lib.score_grading import auto_fix_score_grade, check_score_deviation, compute_score_v7, grade_from_final_score
from lib.common_utils import atomic_write_json, extract_comment_json, normalize_cover_mode, safe_float
from lib.scoring_dims import DIMS, DIM_KEYS, hook_window_sec, match_dim
from lib.few_shot_highlights import build_few_shot_block
from lib.benchmark_store import match_benchmarks, format_benchmark_block
from lib.heatmap_calibration import calibrate_video, extract_highlights

sys.stdout.reconfigure(line_buffering=True)


def _log(message: str) -> None:
    """管线关键节点日志，统一补时间戳。"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


VISUAL_PRE_PROMPT = Path(__file__).resolve().parent / "prompts" / "step-01-04-visual-precheck" / "common.md"

BASE_DIR = Path(__file__).resolve().parent
REPORT_DIR = CACHE_DIR  # 报告落盘到 docs/.sub_cache/

DEFAULT_COVER_MODE = "v10_5"
_ALLOWED_COVER_MODES = {"v10", "v10_5", "compare", "v11a", "v11b"}


def _stable_material_limit(name: str, default: int) -> int:
    raw = os.environ.get(f"VIDAUDIT_STABLE_{name.upper()}_CHARS", "")
    try:
        return max(300, int(raw or default))
    except Exception:
        return default


def _compact_material(text: str, limit: int, *, label: str = "材料") -> str:
    src = str(text or "").strip()
    if len(src) <= limit:
        return src
    head = max(200, int(limit * 0.7))
    tail = max(100, limit - head)
    return (
        src[:head].rstrip()
        + f"\n\n……（{label}过长，稳定模式已压缩，省略 {len(src) - head - tail} 字）……\n\n"
        + src[-tail:].lstrip()
    )


# 展示名 v10.5 ↔ CLI/代码参数值 v10_5，两者等价。
# 默认视频列表
DEFAULT_VIDEOS = [
    "-7AhPzV6yi8",   # WARDENS vs. The Most Secure House
    "Dh5VQs0G37o",   # I'm PREGNANT with ULTIMA TWINS
    "2C6omXxIcyE",   # $1 vs $25,000 Build Challenge
    "81HYjxroLSM",   # Darkmart vs. Security
    "KlLMiN9nuyA",   # Mikey and JJ Found Longest Scary GIANT STAIRS
    "as_aJ40JyWQ",   # I Turned my Smallest Army Into the Biggest
    "dEQRn7XrT-0",   # Having a FAMILY with the DEMON KING!
    "eMekNbFFTdI",   # NOOB vs PRO: SAFEST SECURITY
    "pGndNqqQbaI",   # They BULLIED Him For Being POOR...
    "sEXJWhEIPk4",   # Minecraft but I can BE ANYONE...
    "kJa2kwoZ2a4",   # Vennu Mallesh - It's My Life
    "J9MfwPrTi7w",   # Minecraft NOOB vs PRO: SAFEST VAULT BUILD CHALLENGE
    "Rwg2_4aO5nI",   # 7 Security Build Hacks vs Zombies - Minecraft
]

# ── 轻量阶段注册表 ──
REPORT_SCHEMA_VERSION = "1.1.0"

_INVALID_LLM_PATTERNS = (
    "i am claude, an advanced ai programming assistant",
    "i need to read through all the materials carefully",
    "all materials have been provided directly in the prompt",
    "now composing the report",
    "please let me know what we should work on",
)


def _validate_scoring_output(text: str) -> str:
    src = str(text or "").strip()
    if not src:
        return "评分结果为空"
    lowered = src.lower()
    for bad in _INVALID_LLM_PATTERNS:
        if bad in lowered:
            return "评分结果疑似返回了助手自述/草稿"
    if "| 维度 |" not in src and "|维度|" not in src:
        return "评分结果缺少评分表"

    # ★ 低评级跳过检测：prompt 指示"评级 C 及以下，直接跳到第6步"
    # 如果模型合规跳过了第2-5步，只校验评分表+标题（第1+6步）
    is_low_rating = bool(
        re.search(r'评级[：:]\s*[CD]\b', src)
        or re.search(r'→\s*评级[：:]\s*[CD]\b', src)
        or re.search(r'→\s*[CD]\s*→\s*门槛', src)
        or "不建议继续投入" in src
    )
    is_top_rating = bool(
        re.search(r'评级[：:]\s*S{1,3}\b', src)
        or re.search(r'→\s*评级[：:]\s*S{1,3}\b', src)
        or re.search(r'→\s*S{1,3}\s*$', src)
    )

    is_text_mode = (
        "薄弱段加固建议" in src
        or "整体节奏优化" in src
        or "标题优化 + 选题标签" in src
        or "D7情绪穿透力" in src
    )

    # 低评级时只要求有评分表和标题优化板块
    if is_low_rating:
        has_titles = ("标题优化 + 选题标签" in src or "标题备选" in src
                      or "### 6）" in src or "**6）" in src
                      or "标题优化" in src or "选题标签" in src)
        if not has_titles:
            return "低评级结果缺少标题优化板块"
        return ""

    if is_text_mode:
        has_problems = ("薄弱段加固建议" in src or "问题诊断" in src or "问题分析" in src or "### 3）" in src or "**3）" in src or "3）" in src)
        has_reusable = ("可复用的认知提炼" in src or "可复用" in src or "### 5）" in src or "**5）" in src or "5）" in src)
        has_titles = ("标题优化 + 选题标签" in src or "标题优化" in src or "标题备选" in src or "### 6）" in src or "**6）" in src or "6）" in src)
        has_handoff = True
    else:
        has_problems = ("问题认知归因" in src or "问题诊断" in src or "问题分析" in src or "问题归因" in src or "薄弱段加固建议" in src or "当前问题" in src or "### 3）" in src or "**3）" in src or "3）" in src)
        has_reusable = ("可复用的认知提炼" in src or "可复用的认知" in src or "可复用" in src or "### 4）" in src or "**4）" in src or "4）" in src)
        has_titles = ("标题优化 + 选题标签 + 好桥段" in src or "标题优化" in src or "标题备选" in src or "### 5）" in src or "**5）" in src or "5）" in src)
        has_handoff = ("总编交接卡" in src or "交接卡" in src or "总编" in src)
    has_score_summary = bool(re.search(r'(最终分|最终得分|评级)[：:]?\s*[0-9A-Z\.]*', src))
    if not has_problems and not is_top_rating:
        if has_score_summary and (has_titles or has_handoff or "红线" in src):
            return ""
        return "评分结果缺少问题诊断板块"
    if not has_reusable:
        return "评分结果缺少可复用认知板块"
    if not has_titles:
        return "评分结果缺少标题优化板块"
    if not has_handoff:
        return "评分结果缺少总编交接卡"
    return ""


def _validate_distill_output(text: str) -> str:
    src = str(text or "").strip()
    if not src:
        return "报告输出为空"
    lowered = src.lower()
    for bad in _INVALID_LLM_PATTERNS:
        if bad in lowered:
            return "报告输出疑似返回了助手自述/思考草稿"
    required_sections = [
        "## 总评总览",
        "## 快速定位",
        "## 故事速览",
        "## 故事线×观众体验",
        "## 亮点深拆",
        "## 问题诊断",
        "## 可复用的认知",
        "## 延伸参考",
    ]
    for marker in required_sections:
        if marker not in src:
            return f"报告输出缺少关键结构: {marker}"
    if "| 维度 | 分数 | 证据/内容 | 点评 |" not in src and "|维度|分数|证据/内容|点评|" not in src:
        return "报告输出缺少总评表格"
    return ""

STAGE_REGISTRY = [
    {"key": "step_00_01_translate", "label": "翻译", "depends_on": [], "parallel_group": None},
    {"key": "step_00_05_scene_tag", "label": "分镜标注", "depends_on": ["step_00_01_translate"], "parallel_group": None},
    {"key": "step_00_08_anchor_baseline", "label": "锚点参考线", "depends_on": ["step_00_01_translate"], "parallel_group": None},
    {"key": "step_00_09_premise", "label": "前提解剖", "depends_on": ["step_00_01_translate"], "parallel_group": None},
    {"key": "step_01_01_story", "label": "编剧分析", "depends_on": ["step_00_01_translate", "step_00_08_anchor_baseline"], "parallel_group": "triangle"},
    {"key": "step_01_02_data", "label": "数据分析", "depends_on": ["step_00_01_translate", "step_00_08_anchor_baseline"], "parallel_group": "triangle"},
    {"key": "step_01_03_cover", "label": "封面分析", "depends_on": ["step_00_01_translate"], "parallel_group": "triangle"},
    {"key": "step_01_04_visual_precheck", "label": "画面预评估", "depends_on": ["step_01_01_story", "step_01_02_data"], "parallel_group": None},
    {"key": "step_01_05_diagnosis", "label": "诊断阶段", "depends_on": ["step_01_04_visual_precheck", "step_01_03_cover"], "parallel_group": None},
    {"key": "step_01_06_scoring", "label": "评分阶段", "depends_on": ["step_01_05_diagnosis"], "parallel_group": None},
    {"key": "step_03_01_distill", "label": "主编顾问", "depends_on": ["step_01_06_scoring"], "parallel_group": None},
    {"key": "step_03_05_grade_fix", "label": "评级格式修正", "depends_on": ["step_03_01_distill"], "parallel_group": None},
    {"key": "step_03_07_highlight_calibration", "label": "重播热点校准补充", "depends_on": ["step_03_05_grade_fix"], "parallel_group": None},
    {"key": "write_report", "label": "写入报告", "depends_on": ["step_03_07_highlight_calibration"], "parallel_group": None},
]

# 模型分工 — 从 model-settings.json 动态加载，支持热切换
_stage_cache: dict[str, list[dict]] | None = None
_run_manifest_lock = Lock()


def reload_model_config():
    """清除模型缓存，下次 _resolve_models() 会重新读取 model-settings.json。"""
    global _stage_cache
    _stage_cache = None
    load_model_settings(force=True)


def _resolve_models() -> dict[str, list[dict]]:
    """返回 {stage_key: [candidate,...]}，每个 candidate 含 model/endpoint/base_url/api_key。"""
    global _stage_cache
    if _stage_cache is not None:
        return _stage_cache
    keys = ["translate", "scene_tag", "premise", "story", "data", "cover", "visual_pre", "diagnosis", "scoring", "distill", "audit", "highlight_cal"]
    _stage_cache = {k: get_stage_candidates(k) for k in keys}

    # audit 兼容回退：如果 model-settings 没配 audit，复用 data 候选链
    if (_stage_cache.get("audit") or [{}])[0].get("model") == "coder-model" and (_stage_cache.get("data") or [{}])[0].get("model") != "coder-model":
        _stage_cache["audit"] = list(_stage_cache["data"])

    # scoring 兼容回退：如果 model-settings 没配 scoring，复用 story 候选链
    if (_stage_cache.get("scoring") or [{}])[0].get("model") == "coder-model" and (_stage_cache.get("story") or [{}])[0].get("model") != "coder-model":
        _stage_cache["scoring"] = list(_stage_cache["story"])
    return _stage_cache



def _primary_candidate(stage_key: str) -> dict:
    candidates = _resolve_models().get(stage_key) or []
    if candidates:
        return candidates[0]
    model, base_url, api_key = get_stage_config(stage_key)
    return {"model": model, "base_url": base_url, "api_key": api_key, "endpoint": "", "candidate_index": 0}



def _usage_model_ref(usage: dict | None, default_candidate: dict) -> str:
    usage = usage or {}
    model = str(
        usage.get("used_model")
        or usage.get("_used_model")
        or default_candidate.get("model")
        or ""
    )
    endpoint = str(
        usage.get("used_endpoint")
        or usage.get("_used_endpoint")
        or default_candidate.get("endpoint")
        or ""
    )
    return f"{model}@{endpoint}" if endpoint else model


def _cover_metric_keys_for_mode(cover_mode: str | None) -> list[str]:
    mode = normalize_cover_mode(cover_mode)
    if mode == "compare":
        return ["step_01_03_cover_v10_5", "step_01_03_cover"]
    if mode == "v10":
        return ["step_01_03_cover"]
    return [f"step_01_03_cover_{mode}"]


def _resolve_cover_model_refs(stage_metrics: dict[str, dict] | None, cover_mode: str | None) -> tuple[str, str]:
    metrics = stage_metrics or {}
    for metric_key in _cover_metric_keys_for_mode(cover_mode):
        usage = metrics.get(metric_key)
        if isinstance(usage, dict) and usage:
            return _usage_model_ref(usage, _primary_candidate("cover")), _usage_model_ref(usage, {})
    return _usage_model_ref({}, _primary_candidate("cover")), ""


def _load_translation_model_ref(vid: str) -> str:
    path = REPORT_DIR / f"{vid}.translation_metrics.json"
    if not path.exists():
        return ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return _usage_model_ref(payload, {})


def _read_run_manifest() -> tuple[Path, dict]:
    manifest_path = CACHE_DIR / "run_manifest.json"
    data = {"generated_at": datetime.now().isoformat(), "runs": []}
    if manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update(loaded)
        except (json.JSONDecodeError, OSError):
            pass
    runs = data.get("runs")
    if not isinstance(runs, list):
        data["runs"] = []
    return manifest_path, data



def _update_run_manifest_state(**fields) -> None:
    """更新当前批次运行态，保留历史 runs。"""
    with _run_manifest_lock:
        manifest_path, data = _read_run_manifest()
        data.update(fields)
        data["generated_at"] = datetime.now().isoformat()
        atomic_write_json(manifest_path, data)



def _append_run_manifest(record: dict) -> None:
    """追加写入批跑清单（run_manifest.json），用于失败隔离与重入。"""
    with _run_manifest_lock:
        manifest_path, data = _read_run_manifest()
        runs = data.get("runs")
        if not isinstance(runs, list):
            runs = []
        runs.append(record)
        data["runs"] = runs
        data["generated_at"] = datetime.now().isoformat()
        atomic_write_json(manifest_path, data)


def _load_retry_failed_vids() -> list[str]:
    """从 run_manifest.json 读取可重试失败视频列表（latest-only：只看每个 vid 最新一条记录）。"""
    manifest_path = CACHE_DIR / "run_manifest.json"
    if not manifest_path.exists():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    runs = data.get("runs", [])
    if not isinstance(runs, list):
        return []

    # latest-only：后出现的记录覆盖前面的，只保留每个 vid 的最终状态
    latest: dict[str, dict] = {}
    for item in runs:
        if isinstance(item, dict) and item.get("vid"):
            latest[str(item["vid"]).strip()] = item

    failed = [
        vid for vid, item in latest.items()
        if item.get("status") == "failed"
        and item.get("retryable", True)
    ]

    return failed


# ═══════════════════════════════════════════
# Step 0: 翻译（确保中文字幕存在）
# ═══════════════════════════════════════════

def step0_translate(vid: str) -> tuple[str, str, Path]:
    """确保中文字幕存在，返回 (text, kind, path)。"""
    mode = resolve_lang_mode()
    effective, allow_fb, auto_tr = resolve_analysis_settings(mode)
    translate_candidate = _primary_candidate("translate")
    text, kind, path = load_analysis_text(
        vid,
        model=str(translate_candidate.get("model") or "gpt-5.2"),
        allow_source_fallback=allow_fb,
        auto_translate_if_missing=auto_tr,
        lang_mode=effective,
    )
    return text, kind, path


def _load_scene_tagger_prompt() -> str:
    path = BASE_DIR / "prompts" / "step-00-05-scene-tag" / "common.md"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"缺少分镜标注提示词: {path}")


def _build_scene_tagger_user_msg(vid: str, text: str, meta: dict) -> str:
    title = load_title(vid)
    channel = meta.get("channel", meta.get("uploader", "文本输入"))
    source_type = meta.get("source_type", "paste")
    text_length = meta.get("text_length", len(text or ""))
    return (
        f"## 文案信息\n"
        f"- 标题: {title}\n"
        f"- 来源: {channel}\n"
        f"- 输入方式: {source_type}\n"
        f"- 字数: {text_length}\n"
        f"\n## 原始文案\n\n{text}\n"
    )


def _record_stage_metric(
    metrics: dict[str, dict] | None,
    stage: str,
    *,
    sec: float,
    tokens: int | str | None = None,
    usage: dict | None = None,
) -> None:
    """统一记录阶段耗时、tokens 与实际使用模型。"""
    if metrics is None:
        return
    item = {"sec": round(float(sec), 3)}
    if tokens not in (None, ""):
        item["tokens"] = tokens
    if isinstance(usage, dict):
        used_model = str(usage.get("_used_model") or "").strip()
        used_endpoint = str(usage.get("_used_endpoint") or "").strip()
        used_base_url = str(usage.get("_used_base_url") or "").strip()
        if used_model:
            item["used_model"] = used_model
        if used_endpoint:
            item["used_endpoint"] = used_endpoint
        if used_base_url:
            item["used_base_url"] = used_base_url
        if "_candidate_index" in usage:
            item["candidate_index"] = usage.get("_candidate_index")
    metrics[stage] = item


def _request_meta(stage: str, vid: str, **extra) -> dict:
    payload = {
        "stage": str(stage or ""),
        "vid": str(vid or ""),
    }
    for key, value in extra.items():
        if value in (None, ""):
            continue
        payload[str(key)] = value
    return payload


STAGE_RESULT_KEYS = (
    "step_00_09_premise",
    "step_01_01_story",
    "step_01_02_data",
    "step_01_03_cover",
    "step_01_04_visual_precheck",
    "step_01_05_diagnosis",
    "step_01_06_scoring",
    "step_03_01_distill",
    "step_03_05_grade_fix",
    "step_03_07_highlight_calibration",
)


def _stage_result_path(vid: str, stage_key: str) -> Path:
    return REPORT_DIR / f"{vid}.{stage_key.replace('_', '-')}.md"


def _write_stage_result_files(vid: str, stage_outputs: dict[str, str]) -> None:
    """把关键阶段原始输出单独落盘，供前端浮窗直接读取。"""
    written = 0
    for stage_key in STAGE_RESULT_KEYS:
        path = _stage_result_path(vid, stage_key)
        content = str((stage_outputs or {}).get(stage_key) or "").strip()
        if content:
            path.write_text(content + "\n", encoding="utf-8")
            written += 1
            continue
        if path.exists():
            try:
                path.unlink()
            except OSError as e:
                print(f"  ⚠ 阶段结果旧文件清理失败 {path.name}: {e}", flush=True)
    print(f"  🧩 stage_results 已写入: {written} 个", flush=True)


def _extract_first_score(text: str) -> float | None:
    m = re.search(r'(?<![A-Za-z])(10(?:\.0+)?|[1-9](?:\.\d+)?)\b', str(text or ""))
    if not m:
        return None
    value = float(m.group(1))
    return value if 1 <= value <= 10 else None


def _parse_ops_v7_scores(text: str) -> dict[str, float]:
    scores: dict[str, float] = {}
    for line in str(text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 4:
            continue
        dim_key = match_dim(cells[1] if len(cells) > 1 else "")
        if not dim_key:
            continue
        for cell in cells[2:]:
            value = _extract_first_score(cell)
            if value is not None:
                scores[dim_key] = value
                break
    return scores


def _compute_v7_grade(final_score: float, g1: float | None, g2: float | None) -> str:
    del g1, g2
    return grade_from_final_score(final_score)


def _extract_scoring_v7_context(text: str) -> dict[str, object]:
    """从 ops 原文里提取 7 维评分，并以 compute_score_v7 作为唯一算分口径。"""
    scores = _parse_ops_v7_scores(text)
    text_str = str(text or "")

    g1 = safe_float(scores.get("G1"))
    g2 = safe_float(scores.get("G2"))

    v7 = compute_score_v7(scores) if scores else {"final_score": None, "grade": ""}
    final_score = safe_float(v7.get("final_score"))
    grade = str(v7.get("grade") or "")
    base_score = safe_float(v7.get("base"))
    rhythm_adj = safe_float(v7.get("rhythm_adj"))
    burst_bonus = safe_float(v7.get("burst"))
    ceiling = safe_float(v7.get("ceiling"))

    if final_score is None:
        for pattern in [
            r'最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'=\s*最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'最终分\s*=\s*.*?=\s*(\d+(?:\.\d+)?)\s*(?:→|\n|$)',
            r'原始分[：:]\s*\d+(?:\.\d+)?\s*→\s*门槛上限[：:]\s*\d+(?:\.\d+)?\s*→\s*最终分[：:]\s*(\d+(?:\.\d+)?)',
            r'底盘分[：:]\s*.*?最终分[：:]\s*(\d+(?:\.\d+)?)',
        ]:
            matches = re.findall(pattern, text_str, re.DOTALL)
            if matches:
                final_score = float(matches[-1])
                break
        if final_score is None and scores:
            print("    ⚠ ops 输出缺少关键维度，且未找到可解析的最终分，跳过分数直通", flush=True)

    if not grade and final_score is not None:
        grade = _compute_v7_grade(final_score, g1, g2)
    if not grade and scores:
        print("    ⚠ ops 输出中未找到可解析的评级，跳过评级直通", flush=True)

    predictions = _extract_predictions(text_str)

    return {
        "scores": scores,
        "final_score": final_score,
        "grade": grade,
        "weighted": final_score,
        "base_score": base_score,
        "rhythm_factor": None,
        "burst_factor": None,
        "rhythm_adj": rhythm_adj,
        "burst_bonus": burst_bonus,
        "ceiling": ceiling,
        "d2": scores.get("G1"),
        "d3": scores.get("G2"),
        "d6": scores.get("M2"),
        "predictions": predictions,
    }


def _extract_predictions(text: str) -> dict:
    """从评分阶段输出中解析对赌预测表。"""
    pred: dict[str, str] = {}
    rank_m = re.search(r'频道表现排名\s*\|\s*(Top\s*\d+%|中位\s*\d+%|Bottom\s*\d+%)', text, re.I)
    if rank_m:
        pred["channel_rank"] = rank_m.group(1).strip()
    completion_m = re.search(r'完播表现\s*\|\s*([><]?\s*\d+%?\s*(?:[-/]\s*\d+%)?)', text, re.I)
    if completion_m:
        pred["completion"] = completion_m.group(1).strip()
    replay_m = re.search(r'重播概率\s*\|\s*([><]?\s*\d+%?\s*(?:[-/]\s*\d+%)?)', text, re.I)
    if replay_m:
        pred["replay"] = replay_m.group(1).strip()
    bottom_m = re.search(r'Bottom\s*30%.*?最可能.*?原因.*?[：:？?]\s*(.+?)(?:\n|$)', text, re.I | re.S)
    if bottom_m:
        pred["bottom_reason"] = bottom_m.group(1).strip()[:200]
    return pred if pred else {}


def _extract_report_comment_json(report: str, tag: str) -> tuple[dict, str | None]:
    return extract_comment_json(report, tag)


def _upsert_report_comment(report: str, tag: str, payload: dict) -> str:
    comment = f"<!--{tag}:{json.dumps(payload, ensure_ascii=False)}-->"
    _, old = _extract_report_comment_json(report, tag)
    if old:
        return report.replace(old, comment, 1)
    return comment + "\n" + report.lstrip()


def _infer_improvement_count(report: str) -> int:
    count = len(re.findall(r'^###\s*⚠', str(report or ""), re.M))
    return min(max(count, 0), 3)


def _coerce_improvement_count(value, fallback: int) -> int:
    try:
        return min(max(int(value), 0), 3)
    except (TypeError, ValueError):
        return min(max(int(fallback), 0), 3)


def _extract_redline_section_from_scoring(scoring_text: str) -> str:
    text = str(scoring_text or "").strip()
    if not text or "红线结论" not in text:
        return ""

    heading_match = re.search(r"(?m)^(?:#{1,4}\s*)?(?:\*\*)?(?:\d+[）.)]\s*)?中国平台红线扫描.*$", text)
    if heading_match:
        start = heading_match.start()
        rest = text[heading_match.end():]
        end_match = re.search(r"(?m)^\s*(?:#{1,4}\s+|\*\*\d+[）.)])", rest)
        raw = text[start: heading_match.end() + (end_match.start() if end_match else len(rest))].strip()
        raw = re.sub(r"^(?:#{1,4}\s*)?(?:\*\*)?(?:\d+[）.)]\s*)?中国平台红线扫描(?:\*\*)?.*$", "## 中国平台红线扫描", raw, count=1, flags=re.M)
        return raw.strip()

    conclusion_match = re.search(r"(?m)^\s*-\s*红线结论[：:].*$", text)
    reminder_match = re.search(r"(?m)^\s*-\s*摘要提醒[：:].*$", text)
    if not conclusion_match:
        return ""

    lines = ["## 中国平台红线扫描", ""]
    lines.append(conclusion_match.group(0).strip())
    if reminder_match:
        lines.append(reminder_match.group(0).strip())
    return "\n".join(lines).strip()


def _insert_redline_section_into_report(report: str, redline_section: str) -> str:
    src = str(report or "").rstrip()
    section = str(redline_section or "").strip()
    if not src or not section:
        return report
    if "红线结论" in src or "## 中国平台红线扫描" in src:
        return report

    quick_match = re.search(r"(?m)^##\s*快速定位\s*$", src)
    if quick_match:
        next_heading = re.search(r"(?m)^##\s+", src[quick_match.end():])
        if next_heading:
            insert_at = quick_match.end() + next_heading.start()
            return f"{src[:insert_at].rstrip()}\n\n{section}\n\n{src[insert_at:].lstrip()}"

    story_match = re.search(r"(?m)^##\s*故事速览\s*$", src)
    if story_match:
        insert_at = story_match.start()
        return f"{src[:insert_at].rstrip()}\n\n{section}\n\n{src[insert_at:].lstrip()}"

    return f"{src}\n\n{section}\n"


def _default_redline_section() -> str:
    return (
        "## 中国平台红线扫描\n\n"
        "- 红线结论：本报告生成时未拿到独立红线扫描结果，建议重跑任务生成正式结论。\n"
        "- 摘要提醒：当前仅代表原报告未包含红线审查，不等于内容一定安全；新任务会按中国/抖音类平台审核口径输出正式红线判断。"
    )


def _redline_section_has_location_detail(text: str) -> bool:
    src = str(text or "")
    if "具体踩线" in src or "时间点 | 风险类型" in src or "分镜/时间点" in src:
        return True
    return bool(re.search(r"\[(?:\d{1,2}:\d{2}(?:-\d{1,2}:\d{2})?|S\d{1,3}(?:-S\d{1,3})?)\].{0,80}(?:风险|踩线|红线|危险|低俗|暴力|不确定)", src))


def _replace_redline_section_in_report(report: str, redline_section: str) -> str:
    src = str(report or "").rstrip()
    section = str(redline_section or "").strip()
    if not src or not section:
        return report
    match = re.search(r"(?ms)^##\s*中国平台红线扫描\s*$.*?(?=^##\s+|\Z)", src)
    if not match:
        return _insert_redline_section_into_report(src, section)
    return f"{src[:match.start()].rstrip()}\n\n{section}\n\n{src[match.end():].lstrip()}".rstrip() + "\n"


def _ensure_report_has_redline_section(report: str, scoring_text: str) -> str:
    report_text = str(report or "")
    redline_section = _extract_redline_section_from_scoring(scoring_text)
    if "红线结论" in report_text or "## 中国平台红线扫描" in report_text:
        if _redline_section_has_location_detail(report_text):
            return report
        if redline_section and _redline_section_has_location_detail(redline_section):
            return _replace_redline_section_in_report(report, redline_section)
        return report
    redline_section = redline_section or _default_redline_section()
    return _insert_redline_section_into_report(report, redline_section)


def _normalize_distill_report(
    report: str,
    *,
    scoring_context: dict[str, object] | None = None,
    include_scoring: bool = True,
    vid: str = "",
    meta: dict | None = None,
) -> str:
    llm_meta, _ = _extract_report_comment_json(report, "meta")
    scores_obj, _ = _extract_report_comment_json(report, "scores")
    llm_meta = dict(llm_meta or {})
    scores_obj = dict(scores_obj or {})

    src_meta = dict(meta or {})
    title_zh = src_meta.get("title_zh") or ""
    if not title_zh and vid:
        title_zh = load_title(vid) or ""

    improvement_count = _coerce_improvement_count(
        llm_meta.get("improvement_count"),
        _infer_improvement_count(report),
    )

    if include_scoring and scoring_context:
        score_token = str(scoring_context.get("grade") or llm_meta.get("score") or "—")
        final_score = scoring_context.get("final_score")
        scores = dict(scoring_context.get("scores") or {})

        if final_score is None and scores:
            v7 = compute_score_v7(scores)
            if v7.get("final_score") is not None:
                final_score = v7["final_score"]
                score_token = str(v7.get("grade") or score_token)

        scores_payload = {
            "G1": scores.get("G1"),
            "G2": scores.get("G2"),
            "B1": scores.get("B1"),
            "L1": scores.get("L1"),
            "R1": scores.get("R1"),
            "M1": scores.get("M1"),
            "M2": scores.get("M2"),
            "final_score": final_score,
            "grade": score_token if score_token != "—" else "",
            "weighted": final_score,
            "d2": scoring_context.get("d2"),
            "d3": scoring_context.get("d3"),
            "d6": scoring_context.get("d6"),
        }
        scores_obj.update(scores_payload)
    else:
        score_token = "—"
        scores_obj.update({
            "G1": None, "G2": None, "B1": None, "L1": None,
            "R1": None, "M1": None, "M2": None,
            "final_score": None, "grade": "",
            "weighted": None, "d2": None, "d3": None, "d6": None,
        })

    meta_obj = {
        "score": score_token,
        "audience": llm_meta.get("audience", ""),
        "improvement_count": improvement_count,
        "confidence": llm_meta.get("confidence", ""),
        "title_zh": title_zh,
    }

    report = _upsert_report_comment(report, "meta", meta_obj)
    report = _upsert_report_comment(report, "scores", scores_obj)
    return report


def _distill_compare_path(vid: str, variant: str) -> Path:
    return REPORT_DIR / f"{vid}.distill.{variant}.md"


def _write_distill_compare_output(vid: str, variant: str, content: str, *, include_scoring: bool) -> Path:
    path = _distill_compare_path(vid, variant)
    payload = {
        "variant": variant,
        "include_scoring": include_scoring,
        "kind": "distill_only",
        "generated_at": datetime.now().isoformat(),
    }
    text = str(content or "").strip()
    path.write_text(
        f"<!--distill-compare:{json.dumps(payload, ensure_ascii=False)}-->\n{text}\n",
        encoding="utf-8",
    )
    return path


def _local_scene_tag_text(text: str, *, max_scene_chars: int = 650) -> str:
    """模型网关不可用时的本地兜底分镜：保留原文，只补 [Sxx] 编号。"""
    src = str(text or "").strip()
    if not src:
        return ""

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", src) if p.strip()]
    if len(paragraphs) <= 1:
        normalized = re.sub(r"\s+", " ", src)
        parts = re.split(r"(?<=[。！？!?\.])\s+|(?<=[。！？!?])", normalized)
        paragraphs = [p.strip() for p in parts if p.strip()]

    scenes: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush_current() -> None:
        nonlocal current, current_len
        if current:
            scenes.append("\n".join(current).strip())
            current = []
            current_len = 0

    for para in paragraphs:
        if len(para) > max_scene_chars:
            flush_current()
            sentences = [s.strip() for s in re.split(r"(?<=[。！？!?\.])\s+|(?<=[。！？!?])", para) if s.strip()]
            chunk: list[str] = []
            chunk_len = 0
            for sent in sentences or [para]:
                if chunk and chunk_len + len(sent) > max_scene_chars:
                    scenes.append(" ".join(chunk).strip())
                    chunk = []
                    chunk_len = 0
                chunk.append(sent)
                chunk_len += len(sent)
            if chunk:
                scenes.append(" ".join(chunk).strip())
            continue

        if current and current_len + len(para) > max_scene_chars:
            flush_current()
        current.append(para)
        current_len += len(para)
    flush_current()

    lines: list[str] = []
    for idx, scene in enumerate(scenes, start=1):
        cleaned = re.sub(r"\n{3,}", "\n\n", scene).strip()
        if not cleaned:
            continue
        lines.append(f"[S{idx:02d}]\n{cleaned}")
    return "\n\n".join(lines).strip()


def step0_5_scene_tag(
    vid: str,
    text: str,
    meta: dict,
    metrics_sink: dict[str, dict] | None = None,
    request_observer=None,
) -> tuple[str, Path]:
    """纯文本模式下，为文案补充分镜编号，返回 (scene_text, scene_path)。"""
    scene_path = CACHE_DIR / f"{vid}.scene.txt"
    if scene_path.exists():
        t0 = time.time()
        cached = scene_path.read_text(encoding="utf-8").strip()
        if cached:
            _record_stage_metric(metrics_sink, "step_00_05_scene_tag", sec=time.time() - t0)
            return cached, scene_path

    stages = _resolve_models()
    stage_candidates = stages["scene_tag"]
    primary = stage_candidates[0]
    model = str(primary.get("model") or "")
    prompt = _load_scene_tagger_prompt()
    user_msg = _build_scene_tagger_user_msg(vid, text, meta)
    started = time.time()
    large_text_threshold = int(os.environ.get("VIDAUDIT_LOCAL_SCENE_TAG_THRESHOLD", "30000") or "30000")
    if len(user_msg) >= large_text_threshold and os.environ.get("VIDAUDIT_FORCE_LLM_SCENE_TAG", "0") != "1":
        scene_text = _local_scene_tag_text(text)
        if not scene_text:
            raise RuntimeError("Step0.5 本地分镜兜底返回空内容")
        elapsed = time.time() - started
        scene_path.write_text(scene_text + "\n", encoding="utf-8")
        usage = {"fallback": "local_scene_tag_large_text", "input_chars": len(user_msg), "threshold": large_text_threshold}
        _record_stage_metric(metrics_sink, "step_00_05_scene_tag", sec=elapsed, tokens=0, usage=usage)
        print(
            f"    Step0.5 大文本直接使用本地分镜 ✓ {len(scene_text)}字 | input={len(user_msg)} chars",
            flush=True,
        )
        return scene_text, scene_path

    try:
        out, elapsed, usage = llm_chat(
            model, prompt, user_msg,
            max_tokens=4000, temperature=0.2, timeout=180,
            base_url=primary.get("base_url"), api_key=primary.get("api_key"),
            candidates=stage_candidates,
            request_observer=request_observer,
            request_meta=_request_meta("step_00_05_scene_tag", vid),
        )
        scene_text = (out or "").strip()
        if not scene_text:
            raise RuntimeError("Step0.5 分镜标注返回空内容")
        scene_path.write_text(scene_text + "\n", encoding="utf-8")
        tokens = usage.get("total_tokens", "?")
        _record_stage_metric(metrics_sink, "step_00_05_scene_tag", sec=elapsed, tokens=tokens, usage=usage)
        print(f"    Step0.5 分镜标注 ✓ {len(scene_text)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
        return scene_text, scene_path
    except Exception as exc:
        scene_text = _local_scene_tag_text(text)
        if not scene_text:
            raise
        elapsed = time.time() - started
        scene_path.write_text(scene_text + "\n", encoding="utf-8")
        usage = {"fallback": "local_scene_tag", "error": str(exc)[:500]}
        _record_stage_metric(metrics_sink, "step_00_05_scene_tag", sec=elapsed, tokens=0, usage=usage)
        print(
            f"    Step0.5 分镜标注使用本地兜底 ✓ {len(scene_text)}字 | 原因: {str(exc)[:160]}",
            flush=True,
        )
        return scene_text, scene_path


def _load_premise_prompt() -> str:
    path = BASE_DIR / "prompts" / "step-00-09-premise" / "common.md"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"缺少前提解剖提示词: {path}")


def _build_premise_user_msg(vid: str, sub_text: str, meta: dict) -> str:
    title = load_title(vid)
    channel = meta.get("channel", meta.get("uploader", "未知"))
    dur = meta.get("duration", 0)
    text_preview = (sub_text or "").strip()[:500]
    parts = [
        "## 视频信息",
        f"- 标题: {title}",
        f"- 频道: {channel}",
        f"- 时长: {format_duration(dur)}",
    ]
    if text_preview:
        parts.append(f"\n## 正文前 500 字（仅供参考前提是否被承接，不要用于执行评分）\n\n{text_preview}")
    return "\n".join(parts)


def step_00_09_premise(
    vid: str,
    sub_text: str,
    meta: dict,
    metrics_sink: dict[str, dict] | None = None,
    request_observer=None,
) -> str:
    cache_path = CACHE_DIR / f"{vid}.step-00-09-premise.md"
    if cache_path.exists():
        t0 = time.time()
        cached = cache_path.read_text(encoding="utf-8").strip()
        if cached:
            _record_stage_metric(metrics_sink, "step_00_09_premise", sec=time.time() - t0)
            return cached

    stages = _resolve_models()
    candidates = stages["premise"]
    primary = candidates[0]
    model = str(primary.get("model") or "")
    prompt = _load_premise_prompt()
    user_msg = _build_premise_user_msg(vid, sub_text, meta)

    out, elapsed, usage = llm_chat(
        model, prompt, user_msg,
        max_tokens=1500, temperature=0.2, timeout=120,
        base_url=primary.get("base_url"), api_key=primary.get("api_key"),
        candidates=candidates,
        request_observer=request_observer,
        request_meta=_request_meta("step_00_09_premise", vid),
    )
    premise_text = (out or "").strip()
    if not premise_text:
        raise RuntimeError("Step 00.09 前提解剖返回空内容")

    cache_path.write_text(premise_text + "\n", encoding="utf-8")
    tokens = usage.get("total_tokens", "?")
    _record_stage_metric(metrics_sink, "step_00_09_premise", sec=elapsed, tokens=tokens, usage=usage)
    print(f"    🧠 Step 00.09 前提解剖 [{model}] ✓ {len(premise_text)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
    return premise_text


# ═══════════════════════════════════════════
# Step 1: 三角架构（编剧 + 数据 + 运营，并行→汇总）
# ═══════════════════════════════════════════

def _build_story_user_msg(vid: str, sub_text: str, meta: dict) -> str:
    """编剧视角：只看字幕/剧本，不看数据。"""
    title = load_title(vid)
    is_text_vid = vid.startswith("txt_")
    channel = meta.get("channel", meta.get("uploader", "未知"))
    dur = meta.get("duration", 0) or estimate_duration(sub_text)

    if is_text_vid:
        material = _compact_material(
            sub_text,
            _stable_material_limit("story_source_text", 14000),
            label="纯文本分镜稿",
        )
        return (
            f"## 纯文本/剧本模式\n"
            f"- 标题: {title}\n"
            f"- 来源: {channel}\n"
            f"- 文本已经过分镜整理，段首 `[Sxx]` 可引用。\n"
            f"- 注意：以下为稳定压缩版，保留开头和结尾；中间省略处只代表材料压缩，不代表剧情断裂。\n"
            f"\n## 分镜文案（稳定压缩版）\n\n{material}\n"
        )
    return (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"\n## 完整字幕\n\n{sub_text}\n"
    )


def _build_data_user_msg(vid: str, meta: dict, anchors: dict, sub_text: str = "") -> str:
    """数据视角：视频模式看 heatmap，纯文本模式看分镜稿结构。"""
    title = load_title(vid)

    if vid.startswith("txt_"):
        import re as _re
        scene_count = len(_re.findall(r'\[S\d+\]', sub_text))
        material = _compact_material(
            sub_text,
            _stable_material_limit("data_source_text", 12000),
            label="纯文本分镜稿",
        )
        return (
            f"## 台本结构分析模式\n"
            f"- 标题: {title}\n"
            f"- 分镜数: {scene_count}\n"
            f"- 总字数: {len(sub_text)}\n"
            f"- 注意：以下为稳定压缩版，保留开头和结尾；中间省略处只代表材料压缩，不代表剧情断裂。\n"
            f"\n## 分镜稿（稳定压缩版）\n\n{material}\n"
        )

    views = format_count(meta.get("view_count"))
    likes = format_count(meta.get("like_count"))
    comments = format_count(meta.get("comment_count"))
    dur = meta.get("duration", 0)
    view_count = meta.get("view_count") or 0
    heatmap_summary = build_heatmap_summary(vid, view_count)
    anchor_text = format_anchor_scores(anchors)

    return (
        f"## 视频元数据\n"
        f"- 标题: {title}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"- 播放量: {views}\n"
        f"- 点赞: {likes}\n"
        f"- 评论: {comments}\n"
        f"\n## 热力图数据（YouTube观众互动）\n\n{heatmap_summary}\n"
        f"\n{anchor_text}\n"
    )


def _build_visual_pre_user_msg(vid: str, meta: dict, story_out: str, data_out: str) -> str:
    """构建画面依赖度预评估的 user message。不含市场数据。"""
    title = load_title(vid)
    dur = meta.get("duration", 0)
    channel = meta.get("channel", "")
    story_brief = _compact_material(story_out, _stable_material_limit("visual_story", 1800), label="编剧分析")
    data_brief = _compact_material(data_out, _stable_material_limit("visual_data", 1200), label="数据分析")
    return (
        f"## 视频基本信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"\n## 编剧分析（稳定压缩版）\n\n{story_brief}\n"
        f"\n## 数据分析（稳定压缩版）\n\n{data_brief}\n"
    )


def _build_diagnosis_user_msg(
    vid: str,
    meta: dict,
    story_out: str,
    data_out: str,
    cover_out: str,
    premise_out: str = "",
    visual_pre: str = "",
) -> str:
    title = load_title(vid)
    if vid.startswith("txt_"):
        story_brief = _compact_material(story_out, _stable_material_limit("diagnosis_story_text", 3600), label="编剧分析")
        data_brief = _compact_material(data_out, _stable_material_limit("diagnosis_data_text", 2600), label="结构分析")
        parts = [
            f"## 台本信息\n- 标题: {title}\n\n",
            f"## 编剧分析（稳定压缩版）\n\n{story_brief}\n\n",
            f"## 结构分析（稳定压缩版）\n\n{data_brief}\n",
        ]
        if premise_out:
            parts.append(f"\n## 前提解剖\n\n{_compact_material(premise_out, 1200, label='前提解剖')}\n")
        return "".join(parts)

    views = format_count(meta.get("view_count"))
    dur = meta.get("duration", 0)
    story_brief = _compact_material(story_out, _stable_material_limit("diagnosis_story", 3200), label="编剧分析")
    data_brief = _compact_material(data_out, _stable_material_limit("diagnosis_data", 2200), label="数据分析")
    parts = [
        f"## 视频信息\n- 标题: {title}\n- 时长: {format_duration(dur)}\n- 播放量: {views}\n",
        f"\n## 编剧分析（稳定压缩版）\n\n{story_brief}\n",
        f"\n## 数据分析（稳定压缩版）\n\n{data_brief}\n",
    ]
    if cover_out:
        parts.append(f"\n## 封面分析\n\n{_compact_material(cover_out, 1200, label='封面分析')}\n")
    if premise_out:
        parts.append(f"\n## 前提解剖\n\n{_compact_material(premise_out, 1200, label='前提解剖')}\n")
    if visual_pre:
        parts.append(f"\n## 内容特征预评估\n\n{_compact_material(visual_pre, 900, label='内容特征预评估')}\n")
    return "".join(parts)


def _build_scoring_user_msg(
    vid: str,
    meta: dict,
    story_out: str,
    data_out: str,
    cover_out: str,
    anchors: dict,
    diagnosis_out: str,
    premise_out: str = "",
    visual_pre: str = "",
) -> str:
    title = load_title(vid)

    if vid.startswith("txt_"):
        story_brief = _compact_material(story_out, _stable_material_limit("scoring_story_text", 2800), label="编剧分析")
        data_brief = _compact_material(data_out, _stable_material_limit("scoring_data_text", 2200), label="结构分析")
        diagnosis_brief = _compact_material(diagnosis_out, _stable_material_limit("scoring_diagnosis_text", 2600), label="诊断阶段输出")
        parts = [
            f"## 台本信息\n- 标题: {title}\n\n",
            f"## 编剧分析（稳定压缩版）\n\n{story_brief}\n\n",
            f"## 结构分析（稳定压缩版）\n\n{data_brief}\n\n",
            f"## 诊断阶段输出（稳定压缩版）\n\n{diagnosis_brief}\n",
        ]
        if premise_out:
            parts.append(f"\n## 前提解剖\n\n{_compact_material(premise_out, 1000, label='前提解剖')}\n")
        return "".join(parts)

    views = format_count(meta.get("view_count"))
    dur = meta.get("duration", 0)
    anchor_text = format_anchor_scores(anchors)

    hook_win = hook_window_sec(dur)
    story_brief = _compact_material(story_out, _stable_material_limit("scoring_story", 1400), label="编剧分析")
    data_brief = _compact_material(data_out, _stable_material_limit("scoring_data", 900), label="数据分析")
    diagnosis_brief = _compact_material(diagnosis_out, _stable_material_limit("scoring_diagnosis", 1200), label="诊断阶段输出")

    parts = [
        f"## 视频信息\n- 标题: {title}\n- 时长: {format_duration(dur)}\n- 播放量: {views}\n- 钩子窗口: 前{hook_win}秒\n",
        f"\n{anchor_text}\n",
        f"\n## 编剧分析（稳定压缩版）\n\n{story_brief}\n",
        f"\n## 数据分析（稳定压缩版）\n\n{data_brief}\n",
        f"\n## 诊断阶段输出（稳定压缩版）\n\n{diagnosis_brief}\n",
    ]
    if cover_out:
        parts.append(f"\n## 封面分析\n\n{_compact_material(cover_out, 1000, label='封面分析')}\n")
    if premise_out:
        parts.append(f"\n## 前提解剖\n\n{_compact_material(premise_out, 1000, label='前提解剖')}\n")
    if visual_pre:
        parts.append(f"\n## 内容特征预评估（供 B1 校准参考）\n\n{_compact_material(visual_pre, 800, label='内容特征预评估')}\n")
    return "".join(parts)


def run_stage_01_content_pipeline(
    vid: str,
    sub_text: str,
    meta: dict,
    anchors: dict,
    stage_metrics: dict[str, dict] | None = None,
    premise_out: str = "",
    cover_mode: str = DEFAULT_COVER_MODE,
    phase1_outputs: dict[str, str] | None = None,
    request_observer=None,
) -> dict[str, str]:
    """三角架构：编剧+数据+封面并行 → 运营综合。"""
    stages = _resolve_models()
    results = {}

    story_candidates = stages["story"]
    data_candidates = stages["data"]
    story_primary = story_candidates[0]
    data_primary = data_candidates[0]
    story_model = str(story_primary.get("model") or "")
    data_model = str(data_primary.get("model") or "")

    is_text_vid = vid.startswith("txt_")

    if phase1_outputs is None:
        story_prompt = load_prompt("step-01-01-story", story_model) or load_prompt("step-01-01-story")
        if is_text_vid:
            _text_data_prompt_path = BASE_DIR / "prompts" / "step-01-02-data" / "common_text.md"
            data_prompt = _text_data_prompt_path.read_text(encoding="utf-8") if _text_data_prompt_path.exists() else load_prompt("step-01-02-data")
        else:
            data_prompt = load_prompt("step-01-02-data", data_model) or load_prompt("step-01-02-data")

        story_user = _build_story_user_msg(vid, sub_text, meta)
        if premise_out:
            story_user += f"\n\n## 前提诊断结论（前置阶段产出，请参考）\n\n{premise_out}\n"
        data_user = _build_data_user_msg(vid, meta, anchors, sub_text=sub_text)

        def _data_call():
            return llm_chat(
                data_model, data_prompt, data_user,
                max_tokens=3000, temperature=0.2, timeout=180,
                base_url=data_primary.get("base_url"), api_key=data_primary.get("api_key"),
                candidates=data_candidates,
                request_observer=request_observer,
                request_meta=_request_meta("step_01_02_data", vid),
            )

        _cover_opening = (sub_text or "").strip()[:400] if sub_text else ""

        def _cover_call():
            with llm_request_context(
                request_observer=request_observer,
                request_meta=_request_meta("step_01_03_cover", vid, cover_mode=cover_mode),
            ):
                return step_cover(
                    vid,
                    meta,
                    cover_candidates=stages["cover"],
                    metrics_sink=stage_metrics,
                    subtitle_first_30s=_cover_opening or None,
                    cover_mode=cover_mode,
                )

        internal_parallel = int(os.environ.get("VIDAUDIT_INTERNAL_LLM_PARALLEL", "1") or "1") > 1
        if internal_parallel:
            with ThreadPoolExecutor(max_workers=3) as pool:
                fut_story = pool.submit(
                    bind_request_context(
                        llm_chat,
                        story_model,
                        story_prompt,
                        story_user,
                        max_tokens=4000,
                        temperature=0.2,
                        timeout=180,
                        base_url=story_primary.get("base_url"),
                        api_key=story_primary.get("api_key"),
                        candidates=story_candidates,
                        request_observer=request_observer,
                        request_meta=_request_meta("step_01_01_story", vid),
                    )
                )
                fut_data = pool.submit(bind_request_context(_data_call))
                fut_cover = pool.submit(bind_request_context(_cover_call)) if not is_text_vid else None

                story_out, story_elapsed, story_usage = fut_story.result()
                data_out, data_elapsed, data_usage = fut_data.result()
                cover_out = ""
                if fut_cover:
                    try:
                        cover_out = fut_cover.result()
                    except Exception as exc:
                        print(f"    ⚠ 封面分析失败，已降级为无封面继续生成报告: {exc}", flush=True)
        else:
            story_out, story_elapsed, story_usage = llm_chat(
                story_model,
                story_prompt,
                story_user,
                max_tokens=4000,
                temperature=0.2,
                timeout=180,
                base_url=story_primary.get("base_url"),
                api_key=story_primary.get("api_key"),
                candidates=story_candidates,
                request_observer=request_observer,
                request_meta=_request_meta("step_01_01_story", vid),
            )
            data_out, data_elapsed, data_usage = _data_call()
            cover_out = ""
            if not is_text_vid:
                try:
                    cover_out = _cover_call()
                except Exception as exc:
                    print(f"    ⚠ 封面分析失败，已降级为无封面继续生成报告: {exc}", flush=True)

        story_tokens = story_usage.get('total_tokens', '?')
        _record_stage_metric(stage_metrics, "step_01_01_story", sec=story_elapsed, tokens=story_tokens, usage=story_usage)
        print(f"    📖 编剧 [{story_model}] ✓ {len(story_out)}字 | {story_elapsed:.1f}s | tokens: {story_tokens}", flush=True)
        results["story"] = story_out

        data_tokens = data_usage.get('total_tokens', '?')
        _record_stage_metric(stage_metrics, "step_01_02_data", sec=data_elapsed, tokens=data_tokens, usage=data_usage)
        print(f"    📊 数据 [{data_model}] ✓ {len(data_out)}字 | {data_elapsed:.1f}s | tokens: {data_tokens}", flush=True)
        results["data"] = data_out

        if cover_out:
            print(f"    🖼️ 封面 ✓ {len(cover_out)}字", flush=True)
        results["cover"] = cover_out
    else:
        story_out = str(phase1_outputs.get("story") or "")
        data_out = str(phase1_outputs.get("data") or "")
        cover_out = str(phase1_outputs.get("cover") or "")
        results["story"] = story_out
        results["data"] = data_out
        results["cover"] = cover_out

    # Phase 1.5: 画面依赖度预评估（仅视频模式，失败不阻断主流程）
    visual_pre_out = ""
    if not is_text_vid and VISUAL_PRE_PROMPT.exists():
        try:
            vp_prompt = VISUAL_PRE_PROMPT.read_text(encoding="utf-8")
            vp_user = _build_visual_pre_user_msg(vid, meta, story_out, data_out)
            vp_candidates = stages["visual_pre"]
            vp_primary = vp_candidates[0]
            vp_model = str(vp_primary.get("model") or "")
            vp_out, vp_elapsed, vp_usage = llm_chat(
                vp_model, vp_prompt, vp_user,
                max_tokens=800, temperature=0.2, timeout=60,
                base_url=vp_primary.get("base_url"), api_key=vp_primary.get("api_key"),
                candidates=vp_candidates,
                request_observer=request_observer,
                request_meta=_request_meta("step_01_04_visual_precheck", vid),
            )
            vp_tokens = vp_usage.get('total_tokens', '?')
            _record_stage_metric(stage_metrics, "step_01_04_visual_precheck", sec=vp_elapsed, tokens=vp_tokens, usage=vp_usage)
            print(f"    👁️ 画面预评估 [{vp_model}] ✓ {len(vp_out)}字 | {vp_elapsed:.1f}s | tokens: {vp_tokens}", flush=True)
            visual_pre_out = vp_out
        except Exception as e:
            print(f"    ⚠️ 画面预评估跳过: {e}", flush=True)
    results["visual_pre"] = visual_pre_out

    # Phase 2a: 诊断阶段
    diagnosis_candidates = stages["diagnosis"]
    diagnosis_primary = diagnosis_candidates[0]
    diagnosis_model = str(diagnosis_primary.get("model") or "")
    diagnosis_prompt = load_prompt("step-01-05-diagnosis", diagnosis_model) or load_prompt("step-01-05-diagnosis")
    diagnosis_user = _build_diagnosis_user_msg(
        vid,
        meta,
        story_out,
        data_out,
        cover_out,
        premise_out=premise_out,
        visual_pre=visual_pre_out,
    )
    diagnosis_out, diagnosis_elapsed, diagnosis_usage = llm_chat(
        diagnosis_model,
        diagnosis_prompt,
        diagnosis_user,
        max_tokens=4000,
        temperature=0.2,
        timeout=240,
        base_url=diagnosis_primary.get("base_url"), api_key=diagnosis_primary.get("api_key"),
        candidates=diagnosis_candidates,
        min_result_len=600,
        request_observer=request_observer,
        request_meta=_request_meta("step_01_05_diagnosis", vid),
    )
    diagnosis_tokens = diagnosis_usage.get('total_tokens', '?')
    _record_stage_metric(stage_metrics, "step_01_05_diagnosis", sec=diagnosis_elapsed, tokens=diagnosis_tokens, usage=diagnosis_usage)
    print(f"    🩺 诊断 [{diagnosis_model}] ✓ {len(diagnosis_out)}字 | {diagnosis_elapsed:.1f}s | tokens: {diagnosis_tokens}", flush=True)
    results["diagnosis"] = diagnosis_out

    # Phase 2b: 评分阶段
    ops_candidates = stages["scoring"]
    ops_primary = ops_candidates[0]
    ops_model = str(ops_primary.get("model") or "")
    if is_text_vid:
        _text_ops_prompt_path = BASE_DIR / "prompts" / "step-01-06-scoring" / "common_text.md"
        ops_prompt = _text_ops_prompt_path.read_text(encoding="utf-8") if _text_ops_prompt_path.exists() else load_prompt("step-01-06-scoring")
    else:
        stable_short_enabled = os.environ.get("VIDAUDIT_STABLE_SHORT_SCORING_PROMPT", "1").strip().lower() not in {"0", "false", "no", "off"}
        stable_prompt_path = BASE_DIR / "prompts" / "step-01-06-scoring" / "stable_short.md"
        if stable_short_enabled and stable_prompt_path.exists():
            ops_prompt = stable_prompt_path.read_text(encoding="utf-8")
        else:
            ops_prompt = load_prompt("step-01-06-scoring", ops_model) or load_prompt("step-01-06-scoring")
    ops_user = _build_scoring_user_msg(
        vid,
        meta,
        story_out,
        data_out,
        cover_out,
        anchors,
        diagnosis_out,
        premise_out=premise_out,
        visual_pre=visual_pre_out,
    )

    scoring_min_result_len = 0 if is_text_vid else 1500
    scoring_out, ops_elapsed, ops_usage = llm_chat(
        ops_model, ops_prompt, ops_user,
        max_tokens=8000, temperature=0.2, timeout=300,
        base_url=ops_primary.get("base_url"), api_key=ops_primary.get("api_key"),
        candidates=ops_candidates,
        min_result_len=scoring_min_result_len,
        result_validator=_validate_scoring_output,
        request_observer=request_observer,
        request_meta=_request_meta("step_01_06_scoring", vid),
    )
    ops_tokens = ops_usage.get('total_tokens', '?')
    _record_stage_metric(stage_metrics, "step_01_06_scoring", sec=ops_elapsed, tokens=ops_tokens, usage=ops_usage)
    print(f"    🎯 评分 [{ops_model}] ✓ {len(scoring_out)}字 | {ops_elapsed:.1f}s | tokens: {ops_tokens}", flush=True)
    results["scoring"] = scoring_out

    return results


def _extract_benchmark_dims(premise_out: str, meta: dict, vid: str) -> dict:
    """从前提解剖输出和 meta 中提取标杆匹配维度。"""
    dims: dict[str, str] = {}
    from lib.story_classifier import classify_video
    title = meta.get("title", load_title(vid))
    channel = meta.get("channel", "")
    ct = classify_video(title, channel)
    dims["content_type"] = ct.type_code

    if "6-12" in premise_out or "6-12" in str(meta.get("audience", "")):
        dims["audience"] = "6-12岁"
    elif "3-8" in premise_out:
        dims["audience"] = "3-8岁"

    for pt in ["极限对抗", "猎奇禁忌", "极端反差", "能力幻想", "探索未知", "规则升级", "角色剧情"]:
        if pt in premise_out:
            dims["premise_type"] = pt
            break

    return dims


# ═══════════════════════════════════════════
# Step 3: 主编顾问（基于三角架构的三份材料）
# ═══════════════════════════════════════════

def run_stage_03_01_distill(
    vid: str,
    triangle_outputs: dict[str, str],
    anchors: dict,
    meta: dict | None = None,
    corrections: str | None = None,
    metrics_sink: dict[str, dict] | None = None,
    metrics_stage_name: str = "step_03_01_distill",
    include_scoring: bool = True,
    request_observer=None,
) -> str:
    """主编顾问生成最终报告。材料来源：编剧+数据+运营三角 + 锚点分。"""
    stages = _resolve_models()
    s3_candidates = stages["distill"]
    s3_primary = s3_candidates[0]
    s3_model = str(s3_primary.get("model") or "")

    title = load_title(vid)
    story_out = triangle_outputs.get("story", "")
    data_out = triangle_outputs.get("data", "")
    scoring_out = triangle_outputs.get("scoring", "")
    visual_pre_out = triangle_outputs.get("visual_pre", "")
    cover_out = triangle_outputs.get("cover", "")
    premise_out = triangle_outputs.get("premise", "")
    diagnosis_out = triangle_outputs.get("diagnosis", "")
    scoring_context = _extract_scoring_v7_context(scoring_out) if include_scoring and scoring_out else {}
    story_brief = _compact_material(story_out, _stable_material_limit("distill_story", 2800), label="编剧分析")
    data_brief = _compact_material(data_out, _stable_material_limit("distill_data", 1800), label="数据分析")
    diagnosis_brief = _compact_material(diagnosis_out, _stable_material_limit("distill_diagnosis", 2200), label="诊断阶段")
    scoring_brief = _compact_material(scoring_out, _stable_material_limit("distill_scoring", 2200), label="评分阶段")
    visual_brief = _compact_material(visual_pre_out, 700, label="画面条件备注")
    cover_brief = _compact_material(cover_out, 900, label="封面分析")
    premise_brief = _compact_material(premise_out, 900, label="前提诊断结论")

    is_text_vid = vid.startswith("txt_")
    heatmap_summary = build_heatmap_summary(vid, (meta or {}).get("view_count", 0) or 0)
    anchor_text = format_anchor_scores(anchors)

    if is_text_vid:
        user_parts = [
            f"## 模式：纯台本审稿（无 heatmap / 无封面 / 无播放数据）\n",
            f"## 台本: {title}\n",
            f"\n{anchor_text}\n",
            f"\n---\n\n## 材料A: 编剧分析（稳定压缩版）\n\n{story_brief}\n",
            f"\n## 材料B: 结构分析（稳定压缩版）\n\n{data_brief}\n",
        ]
        if premise_out:
            user_parts.append(f"\n## 材料F: 前提诊断结论\n\n{premise_brief}\n")
        if include_scoring:
            if diagnosis_out:
                user_parts.append(f"\n## 材料C: 诊断阶段（稳定压缩版）\n\n{diagnosis_brief}\n")
            user_parts.append(
                f"\n## 材料D: 评分阶段（稳定压缩版）\n\n{scoring_brief}\n"
            )
    else:
        user_parts = [
            f"## 视频: {title}\n",
            f"\n{anchor_text}\n",
            f"\n## 热力图数据（YouTube观众互动）\n\n{heatmap_summary}\n",
            f"\n---\n\n## 材料A: 编剧分析（稳定压缩版）\n\n{story_brief}\n",
            f"\n## 材料B: 数据分析（稳定压缩版）\n\n{data_brief}\n",
        ]
        if premise_out:
            user_parts.append(f"\n## 材料F: 前提诊断结论\n\n{premise_brief}\n")
        if include_scoring:
            if scoring_context:
                score_lines = [
                    "## 评分最终结论（直接沿用，不要重判）",
                    f"- 最终评级: {scoring_context.get('grade') or '—'}",
                    f"- 最终分: {scoring_context.get('final_score') if scoring_context.get('final_score') is not None else '—'}",
                ]
                score_map = scoring_context.get("scores") or {}
                dims = []
                for key in ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]:
                    if key in score_map:
                        dims.append(f"{key}={score_map.get(key)}")
                if dims:
                    score_lines.append("- 维度分: " + " | ".join(dims))
                user_parts.append("\n" + "\n".join(score_lines) + "\n")
            if visual_pre_out:
                user_parts.append(
                    f"\n## 画面条件备注（直接沿用，不要重判）\n\n{visual_brief}\n"
                )
            if diagnosis_out:
                user_parts.append(
                    f"\n## 材料C: 诊断阶段（稳定压缩版）\n\n{diagnosis_brief}\n"
                )
            user_parts.append(
                f"\n## 材料D: 评分阶段（稳定压缩版）\n\n{scoring_brief}\n"
            )
    if cover_out:
        user_parts.append(f"\n## 材料E: 封面分析\n\n{cover_brief}\n")

    _bench_dims = _extract_benchmark_dims(premise_out, meta or {}, vid)
    bench_items = match_benchmarks(
        content_type=_bench_dims.get("content_type", ""),
        audience=_bench_dims.get("audience", ""),
        premise_type=_bench_dims.get("premise_type", ""),
        exclude_vid=vid,
    )
    bench_block = format_benchmark_block(bench_items)
    if bench_block:
        user_parts.append(f"\n{bench_block}\n")

    if corrections:
        user_parts.append(
            "\n## ⚠ 上轮自审发现以下问题，本轮报告必须逐项修正\n\n"
            "以下问题来自上一轮自审，请在保留原有报告结构与有效内容的前提下逐项修正：\n"
            f"{corrections}\n"
        )

    user_msg = "\n".join(user_parts)

    prompt = load_prompt("step-03-01-distill")
    out, elapsed, usage = llm_chat(
        s3_model, prompt, user_msg,
        temperature=0.2, timeout=300,
        base_url=s3_primary.get("base_url"), api_key=s3_primary.get("api_key"),
        candidates=s3_candidates,
        min_result_len=1600,
        result_validator=_validate_distill_output,
        request_observer=request_observer,
        request_meta=_request_meta(metrics_stage_name, vid),
    )
    tokens = usage.get("total_tokens", "?")
    _record_stage_metric(metrics_sink, metrics_stage_name, sec=elapsed, tokens=tokens, usage=usage)
    print(f"    📋 主编顾问 ✓ {len(out)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
    return out



def _default_audit_prompt() -> str:
    return load_prompt("step-03-03-audit")


def run_stage_03_07_highlight_calibration(
    vid: str,
    report: str,
    meta: dict,
    metrics_sink: dict[str, dict] | None = None,
    request_observer=None,
) -> tuple[str, str]:
    """基于 heatmap 对重播热点做一次保守校准，仅在低命中率时触发。"""
    if vid.startswith("txt_"):
        return report, ""

    cal = calibrate_video(vid, report_text=report, meta_dict=meta)
    if not cal:
        return report, ""

    hit_rate = float(cal.get("hit_rate") or 0)
    if hit_rate >= 0.7:
        print(f"    ✅ 重播热点命中率 {hit_rate:.0%}，无需校准", flush=True)
        return report, ""

    misses = [h for h in cal.get("hits", []) if isinstance(h, dict) and not h.get("hit")]
    highlights = extract_highlights(report)
    if len(highlights) < 2:
        print(f"    ⏭️ 亮点深拆不足 2 个（当前 {len(highlights)} 个），跳过 03.07 热点校准", flush=True)
        return report, ""
    peaks = [
        p for p in cal.get("heatmap", [])
        if isinstance(p, dict)
        and float(p.get("value") or 0) > 0.35
        and float(p.get("start_time") or 0) > 30
    ]

    uncovered = []
    for peak in peaks:
        covered = False
        for hl in highlights:
            if not isinstance(hl, dict):
                continue
            if (
                abs(float(peak.get("start_time") or 0) - float(hl.get("start") or 0)) < 30
                or abs(float(peak.get("end_time") or 0) - float(hl.get("end") or 0)) < 30
            ):
                covered = True
                break
        if not covered:
            uncovered.append(peak)
    uncovered = sorted(uncovered, key=lambda x: float(x.get("value") or 0), reverse=True)[:5]

    if not misses and not uncovered:
        print("    ℹ️ 无明确误报/漏报，跳过 03.07 热点校准", flush=True)
        return report, ""

    correction_parts = [f"当前重播热点命中率仅 {hit_rate:.0%}，请只修正《亮点深拆》章节中的片段选择。"]

    if misses:
        correction_parts.append("\n这些片段更像误报，建议移除、降级或替换：")
        for item in misses[:5]:
            m1, s1 = divmod(int(float(item.get("start") or 0)), 60)
            m2, s2 = divmod(int(float(item.get("end") or 0)), 60)
            correction_parts.append(
                f"- [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={float(item.get('heatmap_value') or 0):.2f} | {str(item.get('title') or '')[:32]}"
            )

    if uncovered:
        correction_parts.append("\n这些 heatmap 高峰尚未被亮点深拆覆盖，建议优先考虑补入：")
        for item in uncovered:
            start = int(float(item.get("start_time") or 0))
            end = int(float(item.get("end_time") or start + 30))
            m1, s1 = divmod(start, 60)
            m2, s2 = divmod(end, 60)
            correction_parts.append(
                f"- [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={float(item.get('value') or 0):.2f}"
            )

    correction_text = "\n".join(correction_parts)

    highlight_section = ""
    hl_match = re.search(r"(## 亮点深拆.*?)(?=\n## |\n<!--|\Z)", report, re.DOTALL)
    if hl_match:
        highlight_section = hl_match.group(1).strip()

    stages = _resolve_models()
    s3_candidates = stages["highlight_cal"]
    s3_primary = s3_candidates[0]
    s3_model = str(s3_primary.get("model") or "")
    system_prompt = load_prompt("step-03-07-highlight-calibration", s3_model)
    user_msg = (
        f"## 当前亮点深拆章节\n\n{highlight_section}\n\n"
        f"---\n\n## 校准反馈\n\n{correction_text}"
    )

    out, elapsed, usage = llm_chat(
        s3_model,
        system_prompt,
        user_msg,
        max_tokens=2000,
        temperature=0.1,
        timeout=120,
        base_url=s3_primary.get("base_url"),
        api_key=s3_primary.get("api_key"),
        candidates=s3_candidates,
        request_observer=request_observer,
        request_meta=_request_meta("step_03_07_highlight_calibration", vid),
    )
    tokens = usage.get("total_tokens", "?")
    _record_stage_metric(metrics_sink, "step_03_07_highlight_calibration", sec=elapsed, tokens=tokens, usage=usage)

    supplement = (out or "").strip()
    if not supplement or len(supplement) < 20:
        print(f"    ⚠ 03.07 补充内容过短（{len(supplement)}字），跳过插入", flush=True)
        return report, ""

    insert_block = (
        "\n\n<!-- 来源：重播热点校准 -->\n"
        f"### 重播热点校准补充\n\n"
        f"（以下内容由管线基于 heatmap 数据自动补充，命中率 {hit_rate:.0%}，非主编原文）\n\n"
        f"{supplement}\n"
        "<!-- /来源：重播热点校准 -->"
    )
    stage_output = (
        "## Step 3.7 重播热点校准补充\n\n"
        f"- 命中率：{hit_rate:.0%}\n"
        "- 说明：以下内容基于 heatmap 数据自动补充，非主编原文\n\n"
        "### 补充正文\n\n"
        f"{supplement}\n"
    )

    next_section = re.search(r"\n(## (?!亮点深拆))", report[hl_match.end():]) if hl_match else None
    if next_section and hl_match:
        insert_pos = hl_match.end() + next_section.start()
        report = report[:insert_pos] + insert_block + "\n" + report[insert_pos:]
    else:
        tags_match = re.search(r"\n<!--(?:meta|scores|pipeline)", report)
        if tags_match:
            report = report[:tags_match.start()] + insert_block + "\n" + report[tags_match.start():]
        else:
            report += insert_block

    print(f"    🎯 03.07 校准补充已插入 | {len(supplement)}字 | {elapsed:.1f}s | tokens: {tokens}", flush=True)
    return report, stage_output





# ═══════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════

def _valid_source_subtitle_path(vid: str) -> Path | None:
    min_timestamp_hits = 0 if str(vid or "").startswith("txt_") else 3
    for suffix in (".en.txt", ".default-only.txt", ".txt"):
        path = CACHE_DIR / f"{vid}{suffix}"
        if path.exists() and is_valid_subtitle_file(path, min_chars=80, min_timestamp_hits=min_timestamp_hits):
            return path
    return None


def _has_source_subtitle(vid: str) -> bool:
    return _valid_source_subtitle_path(vid) is not None


def _cleanup_invalid_subtitle_cache(vid: str) -> None:
    for suffix in (".zh.txt", ".en.txt", ".default-only.txt", ".txt", ".translation_metrics.json", ".terms.json"):
        path = CACHE_DIR / f"{vid}{suffix}"
        if not path.exists():
            continue
        if suffix in {".translation_metrics.json", ".terms.json"}:
            try:
                path.unlink()
            except OSError:
                pass
            continue
        min_timestamp_hits = 0 if str(vid or "").startswith("txt_") else (1 if suffix == ".zh.txt" else 3)
        if not is_valid_subtitle_file(path, min_chars=40 if suffix == ".zh.txt" else 80, min_timestamp_hits=min_timestamp_hits):
            print(f"    🧹 清理无效字幕缓存: {path.name}", flush=True)
            try:
                path.unlink()
            except OSError:
                pass


def _looks_like_video_unavailable_error(error: Exception | str) -> bool:
    text = str(error or "").lower()
    markers = (
        "video unavailable",
        "this video is unavailable",
        "private video",
        "video has been removed",
        "this video has been removed",
        "copyright claim",
        "not available in your country",
        "sign in to confirm your age",
        "members-only content",
    )
    return any(marker in text for marker in markers)


def _video_unavailable_message(vid: str, error: Exception | str) -> str:
    return (
        f"视频不可用，无法入库分析：{vid}。"
        "请检查 YouTube 链接/VID 是否输错，尤其注意数字 1 与字母 l/j、数字 0 与字母 O 是否混淆；"
        f"原始错误：{str(error)[:240]}"
    )


def _ensure_source_subtitle_with_stt_fallback(vid: str) -> None:
    if vid.startswith("txt_"):
        return
    zh_path = CACHE_DIR / f"{vid}.zh.txt"
    if zh_path.exists() and is_valid_subtitle_file(zh_path, min_chars=40, min_timestamp_hits=1):
        _log(f"  ✅ 已存在可用中文字幕，直接进入分析: {zh_path.name}")
        return
    if _has_source_subtitle(vid):
        return

    _cleanup_invalid_subtitle_cache(vid)
    _log(f"  ⚠ 缺少有效源字幕，尝试重新入库并使用 STT 兜底: {vid}")
    try:
        from ingest import ingest_one

        result = ingest_one(vid)
    except Exception as e:
        if _looks_like_video_unavailable_error(e):
            raise RuntimeError(_video_unavailable_message(vid, e)) from e
        raise RuntimeError(f"缺少字幕且 STT 兜底入库失败: {e}") from e

    if not _has_source_subtitle(vid):
        status = result.get("status") if isinstance(result, dict) else "unknown"
        raise RuntimeError(f"缺少字幕且 STT 兜底未生成字幕文件，入库状态: {status}")

    _log(f"  ✅ STT 兜底字幕已就绪: {vid}")


def run_pipeline(
    vid: str,
    *,
    on_progress: Callable | None = None,
    distill_scoring_mode: str = "with_ops",
    cover_mode: str = DEFAULT_COVER_MODE,
    request_observer=None,
    request_meta: dict | None = None,
) -> dict:
    """对单个视频跑完整流水线（三角架构），返回结果 dict。"""

    distill_scoring_mode = str(distill_scoring_mode or "with_ops").strip().lower()
    cover_mode = normalize_cover_mode(cover_mode)
    if distill_scoring_mode not in {"with_ops", "no_ops", "compare"}:
        raise ValueError(f"不支持的 distill_scoring_mode: {distill_scoring_mode}")

    def _emit_progress(stage: str, percent: int, detail: str) -> None:
        if on_progress is None:
            return
        try:
            on_progress(stage=stage, percent=int(percent), detail=detail)
        except Exception as e:
            print(f"  ⚠ 进度回调异常({stage}): {e}", flush=True)

    title = load_title(vid)
    meta = load_metadata(vid)
    start = time.time()
    stage_metrics: dict[str, dict] = {}
    is_text_vid = vid.startswith("txt_")
    scene_path: Path | None = None
    effective_request_meta = _request_meta(
        "pipeline",
        vid,
        task_id=str((request_meta or {}).get("task_id") or ""),
        task_type=str((request_meta or {}).get("task_type") or meta.get("content_kind") or ("text" if is_text_vid else "video")),
        content_kind=str(meta.get("content_kind") or ("text" if is_text_vid else "video")),
    )
    if request_meta:
        effective_request_meta.update({k: v for k, v in dict(request_meta).items() if v not in (None, "")})

    _log(f"\n{'='*60}")
    _log(f"🎬 {title} ({vid})")
    _log(f"{'='*60}")
    _emit_progress("starting", 5, f"开始处理：{title}")

    # Step 00.01: 翻译
    _emit_progress("step-00-01", 12, "Step 00.01: 确保中文字幕")
    _log("  📝 Step 00.01: 确保中文字幕...")
    _ensure_source_subtitle_with_stt_fallback(vid)
    with llm_request_context(request_observer=request_observer, request_meta=effective_request_meta):
        step_started = time.time()
        sub_text, sub_kind, sub_path = step0_translate(vid)
        _record_stage_metric(stage_metrics, "step_00_01_translate", sec=time.time() - step_started)
    print(f"    ✓ {sub_kind} | {sub_path.name} | {len(sub_text)}字", flush=True)

    if is_text_vid:
        _emit_progress("step-00-05", 20, "Step 00.05: 纯文本分镜标注")
        _log("  🎞️ Step 00.05: 纯文本分镜标注...")
        with llm_request_context(request_observer=request_observer, request_meta=_request_meta("step_00_05_scene_tag", vid)):
            sub_text, scene_path = step0_5_scene_tag(vid, sub_text, meta, metrics_sink=stage_metrics, request_observer=request_observer)
        print(f"    ✓ 使用分镜稿 | {scene_path.name} | {len(sub_text)}字", flush=True)

    _emit_progress("step-00-08-09", 30, "Step 00.08+00.09 + Step 01 前半段：锚点 / 前提 / 编剧 / 数据 / 封面")
    _log("  📐 Step 00.08: 锚点参考线...")
    _log("  🧠 Step 00.09: 前提解剖...")
    if int(os.environ.get("VIDAUDIT_INTERNAL_LLM_PARALLEL", "1") or "1") > 1:
        _log("  🔺 Step 01: 编剧 / 数据 / 封面（与锚点/前提并行启动）...")
    else:
        _log("  🔺 Step 01: 编剧 / 数据 / 封面（稳定模式串行启动）...")

    stages = _resolve_models()
    story_candidates = stages["story"]
    data_candidates = stages["data"]
    story_primary = story_candidates[0]
    data_primary = data_candidates[0]
    story_model = str(story_primary.get("model") or "")
    data_model = str(data_primary.get("model") or "")
    is_text_vid = vid.startswith("txt_")
    story_prompt = load_prompt("step-01-01-story", story_model) or load_prompt("step-01-01-story")
    if is_text_vid:
        _text_data_prompt_path = BASE_DIR / "prompts" / "step-01-02-data" / "common_text.md"
        data_prompt = _text_data_prompt_path.read_text(encoding="utf-8") if _text_data_prompt_path.exists() else load_prompt("step-01-02-data")
    else:
        data_prompt = load_prompt("step-01-02-data", data_model) or load_prompt("step-01-02-data")
    story_user = _build_story_user_msg(vid, sub_text, meta)
    _cover_opening = (sub_text or "").strip()[:400] if sub_text else ""

    def _do_anchors():
        t0 = time.time()
        result = compute_anchor_scores(vid, meta)
        _record_stage_metric(stage_metrics, "step_00_08_anchor_baseline", sec=time.time() - t0)
        return result

    def _do_data(anchors_for_data):
        data_user = _build_data_user_msg(vid, meta, anchors_for_data, sub_text=sub_text)
        return llm_chat(
            data_model,
            data_prompt,
            data_user,
            max_tokens=3000,
            temperature=0.2,
            timeout=180,
            base_url=data_primary.get("base_url"),
            api_key=data_primary.get("api_key"),
            candidates=data_candidates,
            request_observer=request_observer,
            request_meta=_request_meta("step_01_02_data", vid),
        )

    def _do_premise():
        with llm_request_context(request_observer=request_observer, request_meta=_request_meta("step_00_09_premise", vid)):
            return step_00_09_premise(vid, sub_text, meta, stage_metrics, request_observer=request_observer)

    def _do_cover():
        with llm_request_context(
            request_observer=request_observer,
            request_meta=_request_meta("step_01_03_cover", vid, cover_mode=cover_mode),
        ):
            return step_cover(
                vid,
                meta,
                cover_candidates=stages["cover"],
                metrics_sink=stage_metrics,
                subtitle_first_30s=_cover_opening or None,
                cover_mode=cover_mode,
            )

    internal_parallel = int(os.environ.get("VIDAUDIT_INTERNAL_LLM_PARALLEL", "1") or "1") > 1
    if internal_parallel:
        with ThreadPoolExecutor(max_workers=5) as pool:
            fut_anchors = pool.submit(_do_anchors)
            fut_premise = pool.submit(bind_request_context(_do_premise))
            fut_story = pool.submit(
                bind_request_context(
                    llm_chat,
                    story_model,
                    story_prompt,
                    story_user,
                    max_tokens=4000,
                    temperature=0.2,
                    timeout=180,
                    base_url=story_primary.get("base_url"),
                    api_key=story_primary.get("api_key"),
                    candidates=story_candidates,
                    request_observer=request_observer,
                    request_meta=_request_meta("step_01_01_story", vid),
                )
            )
            fut_data = pool.submit(bind_request_context(lambda: _do_data(fut_anchors.result())))
            fut_cover = pool.submit(bind_request_context(_do_cover)) if not is_text_vid else None

            anchors = fut_anchors.result()
            premise_out = fut_premise.result()
            story_out, story_elapsed, story_usage = fut_story.result()
            data_out, data_elapsed, data_usage = fut_data.result()
            cover_out = ""
            if fut_cover:
                try:
                    cover_out = fut_cover.result()
                except Exception as exc:
                    print(f"    ⚠ 封面分析失败，已降级为无封面继续生成报告: {exc}", flush=True)
    else:
        anchors = _do_anchors()
        premise_out = _do_premise()
        story_out, story_elapsed, story_usage = llm_chat(
            story_model,
            story_prompt,
            story_user,
            max_tokens=4000,
            temperature=0.2,
            timeout=180,
            base_url=story_primary.get("base_url"),
            api_key=story_primary.get("api_key"),
            candidates=story_candidates,
            request_observer=request_observer,
            request_meta=_request_meta("step_01_01_story", vid),
        )
        data_out, data_elapsed, data_usage = _do_data(anchors)
        cover_out = ""
        if not is_text_vid:
            try:
                cover_out = _do_cover()
            except Exception as exc:
                print(f"    ⚠ 封面分析失败，已降级为无封面继续生成报告: {exc}", flush=True)

    story_tokens = story_usage.get('total_tokens', '?')
    _record_stage_metric(stage_metrics, "step_01_01_story", sec=story_elapsed, tokens=story_tokens, usage=story_usage)
    print(f"    📖 编剧 [{story_model}] ✓ {len(story_out)}字 | {story_elapsed:.1f}s | tokens: {story_tokens}", flush=True)

    data_tokens = data_usage.get('total_tokens', '?')
    _record_stage_metric(stage_metrics, "step_01_02_data", sec=data_elapsed, tokens=data_tokens, usage=data_usage)
    print(f"    📊 数据 [{data_model}] ✓ {len(data_out)}字 | {data_elapsed:.1f}s | tokens: {data_tokens}", flush=True)

    if cover_out:
        print(f"    🖼️ 封面 ✓ {len(cover_out)}字", flush=True)

    anchor_info = " | ".join(f"{k}={v['anchor']:.1f}" for k, v in anchors.items() if isinstance(v, dict) and "anchor" in v)
    print(f"    ✓ mode={anchors.get('mode','?')} conf={anchors.get('confidence',0):.2f} | {anchor_info}", flush=True)
    print(f"    ✓ 前提解剖完成 | {len(premise_out)}字", flush=True)

    _emit_progress("step-01", 42, "Step 01: 进入画面预评估 / 诊断 / 评分")
    _log("  🔺 Step 01: 内容诊断链路...")
    step_started = time.time()
    triangle = run_stage_01_content_pipeline(
        vid,
        sub_text,
        meta,
        anchors,
        stage_metrics=stage_metrics,
        premise_out=premise_out,
        cover_mode=cover_mode,
        phase1_outputs={"story": story_out, "data": data_out, "cover": cover_out},
        request_observer=request_observer,
    )
    _record_stage_metric(stage_metrics, "step_01_total", sec=time.time() - step_started)
    _emit_progress("step-01-06", 70, "Step 01 完成：进入主编顾问")

    stage_outputs: dict[str, str] = {
        "step_00_09_premise": premise_out,
        "step_01_01_story": triangle.get("story", ""),
        "step_01_02_data": triangle.get("data", ""),
        "step_01_03_cover": triangle.get("cover", ""),
        "step_01_04_visual_precheck": triangle.get("visual_pre", ""),
        "step_01_05_diagnosis": triangle.get("diagnosis", ""),
        "step_01_06_scoring": triangle.get("scoring", ""),
    }

    _emit_progress("step-03-01", 82, "Step 03.01: 主编顾问生成报告")
    _log("  📋 Step 03.01: 主编顾问生成报告...")
    distill_compare_reports: dict[str, str] = {}
    include_scoring = distill_scoring_mode != "no_ops"
    distill_scoring_context = _extract_scoring_v7_context(triangle.get("scoring", "")) if include_scoring else {}
    report = run_stage_03_01_distill(
        vid,
        triangle,
        anchors,
        meta,
        metrics_sink=stage_metrics,
        metrics_stage_name="step_03_01_distill",
        include_scoring=include_scoring,
        request_observer=request_observer,
    )
    report = _normalize_distill_report(report, scoring_context=distill_scoring_context, include_scoring=include_scoring, vid=vid, meta=meta)
    stage_outputs["step_03_01_distill"] = report
    if distill_scoring_mode == "compare":
        distill_compare_reports["with_ops"] = report
        _log("  🧪 主编顾问对照：额外生成不带评分上下文版本...")
        distill_compare_reports["no_ops"] = run_stage_03_01_distill(
            vid,
            triangle,
            anchors,
            meta,
            metrics_stage_name="distill_compare_no_scoring",
            include_scoring=False,
            request_observer=request_observer,
        )
        distill_compare_reports["no_ops"] = _normalize_distill_report(distill_compare_reports["no_ops"], scoring_context=None, include_scoring=False, vid=vid, meta=meta)

    _emit_progress("step-03-05", 90, "Step 03.05: 评级格式修正")
    _log("  🔧 Step 03.05: 评级格式修正...")
    audit_fix_started = time.time()
    fixed_report = auto_fix_score_grade(report)
    audit_changed = fixed_report != report
    report = fixed_report
    audit_verdict = {"verdict": "SKIP", "issues": []}
    audit_result = {
        "mode": "programmatic_fix",
        "label": "程序修正",
        "changed": audit_changed,
        "issues": [],
    }
    stage_outputs["step_03_05_grade_fix"] = (
        "## Step 03.05 评级格式修正\n\n"
        "本阶段由程序直接校正评级格式，不调用 LLM。\n\n"
        f"- 执行结果：{'已修正报告中的评级格式' if audit_changed else '无需改动'}\n"
        "- 作用范围：仅修正评分术语与等级映射，不改写正文内容\n"
    )
    print(f"    ✓ 评级格式{'已校正' if audit_changed else '无需改动'}", flush=True)
    _record_stage_metric(stage_metrics, "step_03_05_grade_fix", sec=time.time() - audit_fix_started)

    highlight_cal_output = ""
    if not is_text_vid:
        _emit_progress("step-03-07", 97, "Step 03.07: 重播热点校准")
        _log("  🎯 Step 03.07: 重播热点校准...")
        report, highlight_cal_output = run_stage_03_07_highlight_calibration(
            vid,
            report,
            meta,
            metrics_sink=stage_metrics,
            request_observer=request_observer,
        )
        if highlight_cal_output:
            stage_outputs["step_03_07_highlight_calibration"] = highlight_cal_output

    total = time.time() - start
    mode_suffix = ".no_ops" if distill_scoring_mode == "no_ops" else ""

    # 构建 pipeline-models 头部
    settings = load_model_settings()
    active_preset = ""
    for p in settings.get("presets", []):
        if p.get("stages") == settings.get("current"):
            active_preset = p.get("name", "")
            break

    translate_used_ref = _load_translation_model_ref(vid) or _usage_model_ref(stage_metrics.get("step_00_01_translate"), {})
    cover_model_ref, cover_used_model_ref = _resolve_cover_model_refs(stage_metrics, cover_mode)
    pm = {
        "translate": translate_used_ref or _usage_model_ref(stage_metrics.get("step_00_01_translate"), _primary_candidate("translate")),
        "scene_tag": _usage_model_ref(stage_metrics.get("step_00_05_scene_tag"), _primary_candidate("scene_tag")),
        "premise": _usage_model_ref(stage_metrics.get("step_00_09_premise"), _primary_candidate("premise")),
        "story": _usage_model_ref(stage_metrics.get("step_01_01_story"), _primary_candidate("story")),
        "data": _usage_model_ref(stage_metrics.get("step_01_02_data"), _primary_candidate("data")),
        "cover": cover_model_ref,
        "visual_pre": _usage_model_ref(stage_metrics.get("step_01_04_visual_precheck"), _primary_candidate("visual_pre")),
        "diagnosis": _usage_model_ref(stage_metrics.get("step_01_05_diagnosis"), _primary_candidate("diagnosis")),
        "scoring": _usage_model_ref(stage_metrics.get("step_01_06_scoring"), _primary_candidate("scoring")),
        "distill": _usage_model_ref(stage_metrics.get("step_03_01_distill"), _primary_candidate("distill")),
        "audit": "程序修正",
        "highlight_cal": _usage_model_ref(stage_metrics.get("step_03_07_highlight_calibration"), _primary_candidate("highlight_cal")),
    }
    pipeline_used_models = {
        "translate": translate_used_ref,
        "scene_tag": _usage_model_ref(stage_metrics.get("step_00_05_scene_tag"), {}),
        "premise": _usage_model_ref(stage_metrics.get("step_00_09_premise"), {}),
        "story": _usage_model_ref(stage_metrics.get("step_01_01_story"), {}),
        "data": _usage_model_ref(stage_metrics.get("step_01_02_data"), {}),
        "cover": cover_used_model_ref,
        "visual_pre": _usage_model_ref(stage_metrics.get("step_01_04_visual_precheck"), {}),
        "diagnosis": _usage_model_ref(stage_metrics.get("step_01_05_diagnosis"), {}),
        "scoring": _usage_model_ref(stage_metrics.get("step_01_06_scoring"), {}),
        "distill": _usage_model_ref(stage_metrics.get("step_03_01_distill"), {}),
        "audit": _usage_model_ref(stage_metrics.get("step_03_05_grade_fix"), {}),
        "highlight_cal": _usage_model_ref(stage_metrics.get("step_03_07_highlight_calibration"), {}),
    }
    if active_preset:
        pm["preset"] = active_preset
    pm["architecture"] = "triangle_v2"
    pm["distill_include_scoring"] = include_scoring
    pm["cover_mode"] = cover_mode
    pm_json = json.dumps(pm, ensure_ascii=False)
    audit_verdict_json = json.dumps(audit_verdict, ensure_ascii=False)
    models_header = f"<!--pipeline-models:{pm_json}-->\n"
    models_header += f"<!--audit-verdict:{audit_verdict_json}-->\n"
    models_header += f"<!--audit-status:{json.dumps(audit_result, ensure_ascii=False)}-->\n"
    models_header += f"<!--distill-config:{json.dumps({'include_scoring': include_scoring, 'mode': distill_scoring_mode}, ensure_ascii=False)}-->\n"
    models_header += (
        f"- 架构: triangle_v2（编剧+数据+封面→评分→主编顾问→评级格式修正→重播热点校准）\n"
        f"- story: {pm.get('story','?')}"
        f" | data: {pm.get('data','?')}"
        f" | scoring: {pm.get('scoring','?')}"
        f" | distill: {pm.get('distill','?')}"
        f" | audit: {pm.get('audit','?')}"
        f" | cover: {pm.get('cover','?')}"
        f" | 主编顾问带评分上下文: {'yes' if include_scoring else 'no'}\n\n"
    )

    # 落盘（报告 + 封面 + 偏离告警）
    report = _ensure_report_has_redline_section(report, triangle.get("scoring", ""))
    stage_outputs["step_03_01_distill"] = report
    full_report = report
    cover_result = triangle.get("cover", "")
    if cover_result:
        full_report += "\n\n" + cover_result

    alerts, full_report = check_score_deviation(full_report, anchors)
    alert_path = REPORT_DIR / f"{vid}.alert{mode_suffix}.json"
    if alerts:
        atomic_write_json(
            alert_path,
            {
                "vid": vid,
                "alerts": alerts,
                "timestamp": datetime.now().isoformat(),
            },
        )
        print(f"    ⚠ 评分偏离告警: {len(alerts)}项，已写入 {alert_path.name}", flush=True)
    elif alert_path.exists():
        try:
            alert_path.unlink()
            print(f"    🧹 已清理旧告警文件: {alert_path.name}", flush=True)
        except OSError as e:
            print(f"    ⚠ 旧告警文件清理失败: {e}", flush=True)

    _emit_progress("write_report", 98, "写入报告文件")
    report_filename = f"{vid}.report.md"
    if distill_scoring_mode == "no_ops":
        report_filename = f"{vid}.report.no_ops.md"
    report_path = REPORT_DIR / report_filename
    step_started = time.time()
    report_path.write_text(models_header + full_report, encoding="utf-8")
    if distill_scoring_mode == "compare":
        _write_distill_compare_output(vid, "with_ops", distill_compare_reports.get("with_ops", report), include_scoring=True)
        _write_distill_compare_output(vid, "no_ops", distill_compare_reports.get("no_ops", ""), include_scoring=False)
    _record_stage_metric(stage_metrics, "write_report", sec=time.time() - step_started)
    print(f"\n  ✅ 报告已写入: {report_path} ({total:.0f}s)", flush=True)
    if distill_scoring_mode == "compare":
        print(f"    🧪 主编顾问对照已写入: {_distill_compare_path(vid, 'with_ops').name} / {_distill_compare_path(vid, 'no_ops').name}", flush=True)

    # 回写 title_zh 到 .sub_cache/meta.json（仅默认 with_ops 模式）
    if distill_scoring_mode == "with_ops":
        try:
            rm, _ = extract_comment_json(report, "meta")
            if rm.get("title_zh"):
                src_meta = CACHE_DIR / f"{vid}.meta.json"
                if src_meta.exists():
                    mj = json.loads(src_meta.read_text("utf-8"))
                else:
                    mj = {}
                mj["title_zh"] = rm["title_zh"]
                atomic_write_json(src_meta, mj)
                print(f"  📝 title_zh 已回写: {rm['title_zh']}", flush=True)
        except (json.JSONDecodeError, OSError) as e:
            print(f"  ⚠ title_zh 回写失败: {e}", flush=True)

    pipeline_metrics_path = REPORT_DIR / f"{vid}.pipeline_metrics{mode_suffix}.json"
    pipeline_metrics = {
        "vid": vid,
        "generated_at": datetime.now().isoformat(),
        "total_sec": round(total, 3),
        "stages": stage_metrics,
    }
    try:
        atomic_write_json(pipeline_metrics_path, pipeline_metrics)
        print(f"  ⏱️ pipeline_metrics 已写入: {pipeline_metrics_path.name}", flush=True)
    except OSError as e:
        print(f"  ⚠ pipeline_metrics 写入失败: {e}", flush=True)

    if distill_scoring_mode == "with_ops":
        try:
            _write_stage_result_files(vid, stage_outputs)
        except OSError as e:
            print(f"  ⚠ stage_results 写入失败（不影响报告）: {e}", flush=True)

    # ── 写出结构化报告摘要（供前端优先读取，免正则解析） ──
    report_summary_path = REPORT_DIR / f"{vid}.report_summary{mode_suffix}.json"
    try:
        report_meta, _ = extract_comment_json(report, "meta")

        pipeline_models_match = re.search(r'<!--pipeline-models:(.*?)-->', models_header + full_report)
        pipeline_models_obj = {}
        if pipeline_models_match:
            pipeline_models_obj = json.loads(pipeline_models_match.group(1))

        report_scores, _ = extract_comment_json(report, "scores")

        oneliner = ""
        ol_m = re.search(r'^##\s*快速定位\s*$\n+(.+)', full_report, re.M)
        if not ol_m:
            ol_m = re.search(r'^##\s*一句话结论\s*$\n+(.+)', full_report, re.M)
        if ol_m:
            oneliner = ol_m.group(1).strip()

        cover_grade = ""
        # v10 表格格式: | 最终评级 | **SSS 级** |
        cg_m = re.search(r'最终评级\s*\|\s*\**\s*(SSS|S|[A-D][+\-]?)\s*级?\s*\**', full_report, re.I)
        if not cg_m:
            # 旧格式: **总评**：SSS级
            cg_m = re.search(r'\*\*总评\*\*\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?', full_report, re.I)
        if not cg_m:
            cg_m = re.search(r'\*\*总评\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?', full_report, re.I)
        if not cg_m:
            # 兜底: 封面分析章节内任何 X级 模式
            cover_section = re.search(r'## 封面分析(.*?)(?=\n## |\Z)', full_report, re.S)
            if cover_section:
                cg_m = re.search(r'(?:总评|评级)[：:]*\s*\**\s*(SSS|S|[A-D][+\-]?)\s*级', cover_section.group(1), re.I)
        if cg_m:
            cover_grade = cg_m.group(1).upper()

        summary_data = {
            "report_schema_version": REPORT_SCHEMA_VERSION,
            "vid": vid,
            "generated_at": datetime.now().isoformat(),
            "score": report_meta.get("score", "—"),
            "audience": report_meta.get("audience", ""),
            "title_zh": report_meta.get("title_zh", ""),
            "confidence": report_meta.get("confidence"),
            "improvement_count": report_meta.get("improvement_count", report_meta.get("issues", 0)),
            "oneliner": oneliner,
            "cover_grade": cover_grade,
            "cover_model": str(pipeline_models_obj.get("cover", "")),
            "audit_verdict": audit_verdict,
            "audit_mode": "programmatic_fix",
            "audit_label": "程序修正",
            "audit_changed": audit_changed,
            "highlight_cal_supplemented": bool(highlight_cal_output),
            "pipeline_models": pipeline_models_obj,
            "pipeline_used_models": pipeline_used_models,
            "scores": report_scores,
            "weighted": report_scores.get("weighted"),
            "d2": report_scores.get("d2"),
            "d3": report_scores.get("d3"),
            "d6": report_scores.get("d6"),
            "predictions": distill_scoring_context.get("predictions") or {},
            "architecture": "triangle_v2",
            "distill_include_scoring": include_scoring,
            "distill_scoring_mode": distill_scoring_mode,
            "cover_mode": cover_mode,
            "total_sec": round(total, 3),
            "content_kind": meta.get("content_kind") or ("text" if str(vid).startswith("txt_") else "video"),
            "task_kind": meta.get("task_kind") or "business",
            "visibility": meta.get("visibility") or "default",
            "created_by": meta.get("created_by") or "",
            "submitted_at": meta.get("submitted_at") or meta.get("uploaded_at") or "",
            "source_type": meta.get("source_type") or "",
            "text_length": meta.get("text_length"),
        }
        atomic_write_json(report_summary_path, summary_data)
        print(f"  📄 report_summary 已写入: {report_summary_path.name}", flush=True)
    except Exception as e:
        print(f"  ⚠ report_summary 写入失败（不影响报告）: {e}", flush=True)

    # ── 同步到 SQLite 索引层（仅默认 with_ops 模式） ──
    if distill_scoring_mode == "with_ops":
        try:
            from lib.db import sync_video
            trans_metrics_path = REPORT_DIR / f"{vid}.translation_metrics.json"
            trans_metrics = None
            if trans_metrics_path.exists():
                try:
                    trans_metrics = json.loads(trans_metrics_path.read_text(encoding="utf-8"))
                except Exception:
                    trans_metrics = None
            sync_video(
                vid=vid,
                meta=meta,
                report_text=models_header + full_report,
                pipeline_metrics=pipeline_metrics,
                translation_metrics=trans_metrics,
            )
            print(f"  📦 已同步到数据库", flush=True)
        except Exception as e:
            print(f"  ⚠ 数据库同步失败（不影响报告）: {e}", flush=True)

    _emit_progress("completed", 100, "任务完成")
    return {
        "vid": vid, "title": title, "report": report,
        "report_path": str(report_path),
        "distill_scoring_mode": distill_scoring_mode,
        "cover_mode": cover_mode,
        "distill_compare_paths": {
            "with_ops": str(_distill_compare_path(vid, "with_ops")) if distill_scoring_mode == "compare" else "",
            "no_ops": str(_distill_compare_path(vid, "no_ops")) if distill_scoring_mode == "compare" else "",
        },
        "sub_kind": sub_kind, "sub_path": str(sub_path),
        "scene_path": str(scene_path) if scene_path else "",
        "elapsed": total,
        "architecture": "triangle_v2",
        "anchors": anchors,
        "audit": audit_result,
    }


def main():
    parser = argparse.ArgumentParser(description="审计流水线：翻译→内容分析→主编顾问（triangle_v2）")
    parser.add_argument("inputs", nargs="*", help="YouTube 视频 ID 或 URL")
    parser.add_argument("--all", action="store_true", help="跑默认视频列表")
    parser.add_argument("--file", type=str, help="从文件读取 URL/vid 列表（每行一个）")
    parser.add_argument("--retry-failed", action="store_true", help="仅重跑 run_manifest.json 中标记失败的视频")
    parser.add_argument("--parallel", "-j", type=int, default=5, help="同时并行的视频数（默认5）")
    parser.add_argument(
        "--distill-scoring-mode", "--step3-ops-mode",
        dest="distill_scoring_mode",
        choices=["with_ops", "no_ops", "compare"],
        default="with_ops",
        help="主编顾问是否带评分上下文：with_ops=默认主流程，no_ops=仅产出不带评分上下文的报告，compare=额外产出两版主编顾问对照",
    )
    parser.add_argument(
        "--cover-mode",
        choices=["v10", "v10_5", "compare", "v11a", "v11b"],
        default=DEFAULT_COVER_MODE,
        help="封面分析模式：默认展示名 v10.5（CLI 参数值 v10_5）；需要回退时传 --cover-mode v10",
    )
    args = parser.parse_args()

    # 收集所有输入
    raw_inputs = list(args.inputs)
    if args.file:
        fp = Path(args.file)
        if not fp.exists():
            print(f"❌ 文件不存在: {args.file}"); sys.exit(1)
        for line in fp.read_text("utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                raw_inputs.append(line)
    if args.all:
        raw_inputs.extend(DEFAULT_VIDEOS)

    if args.retry_failed:
        retry_vids = _load_retry_failed_vids()
        if retry_vids:
            print(f"🔁 从 run_manifest.json 加载失败任务: {len(retry_vids)} 个", flush=True)
            raw_inputs.extend(retry_vids)
        else:
            print("⚠ run_manifest.json 中没有可重试失败任务", flush=True)

    if not raw_inputs:
        parser.print_help()
        print("\n示例:")
        print("  python3 pipeline.py ZyVjEdcFSO0")
        print("  python3 pipeline.py https://www.youtube.com/watch?v=xxx")
        print("  python3 pipeline.py --file urls.txt")
        print("  python3 pipeline.py --all")
        print("  python3 pipeline.py --retry-failed")
        sys.exit(1)

    # URL → vid（自动入库）
    from ingest import extract_vid, ingest_one
    vids = []
    for inp in raw_inputs:
        if str(inp).startswith("txt_"):
            vid = str(inp).strip()
            sub_cache = BASE_DIR / "docs" / ".sub_cache"
            has_sub = (sub_cache / f"{vid}.default-only.txt").exists()
            has_meta = (sub_cache / f"{vid}.meta.json").exists()
            if not has_sub or not has_meta:
                print(f"  ⚠ 文本缓存不完整，跳过: {vid}", flush=True)
                continue
            vids.append(vid)
            continue
        vid = extract_vid(inp)
        if not vid:
            print(f"  ⚠ 跳过无效输入: {inp}", flush=True)
            continue
        # 检查是否需要入库（没有字幕文件）
        sub_cache = BASE_DIR / "docs" / ".sub_cache"
        has_sub = (sub_cache / f"{vid}.default-only.txt").exists()
        has_meta = (sub_cache / f"{vid}.meta.json").exists()
        if not has_sub or not has_meta:
            print(f"\n📥 入库: {inp}", flush=True)
            try:
                r = ingest_one(inp)
                if r["status"] in ("ok", "cached"):
                    print(f"  ✅ 入库成功: {r['title'][:40]}", flush=True)
                else:
                    print(f"  ⚠ 入库无字幕: {vid}", flush=True)
                    continue
            except Exception as e:
                print(f"  ❌ 入库失败: {e}", flush=True)
                continue
        vids.append(vid)

    if not vids:
        print("❌ 没有有效的视频可处理"); sys.exit(1)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    _log(f"\n🚀 审计流水线启动 ({now})")
    _log(
        f"   视频: {len(vids)} 个 | 并行: {args.parallel} | 主编顾问评分上下文模式: {args.distill_scoring_mode}"
        f" | 封面模式: {args.cover_mode}"
        f" | scene_tag: {_primary_candidate('scene_tag').get('model','?')}"
        f" | premise: {_primary_candidate('premise').get('model','?')}"
        f" | story: {_primary_candidate('story').get('model','?')}"
        f" | data: {_primary_candidate('data').get('model','?')}"
        f" | visual_pre: {_primary_candidate('visual_pre').get('model','?')}"
        f" | diagnosis: {_primary_candidate('diagnosis').get('model','?')}"
        f" | scoring: {_primary_candidate('scoring').get('model','?')}"
        f" | distill: {_primary_candidate('distill').get('model','?')}"
        f" | highlight_cal: {_primary_candidate('highlight_cal').get('model','?')}"
    )

    results = []
    failed = []
    batch_kind = "retry_failed" if args.retry_failed else ("bulk" if (args.all or args.file) else "single")
    batch_started_at = datetime.now().isoformat()
    batch_progress_lock = Lock()
    batch_progress = {
        "total": len(vids),
        "completed": 0,
        "failed": 0,
        "current_index": 0,
        "current_vid": "",
        "current_title": "",
    }

    vid_titles: dict[str, str] = {}
    for vid in vids:
        title = vid
        try:
            meta_obj = load_metadata(vid) or {}
            title = str(meta_obj.get("title") or "").strip() or title
        except Exception:
            pass
        if title == vid:
            try:
                title = str(load_title(vid) or "").strip() or vid
            except Exception:
                title = vid
        vid_titles[vid] = title

    manifest_path = CACHE_DIR / "run_manifest.json"
    if manifest_path.exists() and not args.retry_failed and (args.all or args.file):
        # 仅批跑模式清空旧清单，单 vid 调用保持 append-only 语义
        atomic_write_json(manifest_path, {"generated_at": datetime.now().isoformat(), "runs": []})

    _update_run_manifest_state(
        batch_kind=batch_kind,
        total=len(vids),
        completed=0,
        failed=0,
        current_index=0,
        current_vid="",
        current_title="",
        parallel=args.parallel,
        running=True,
        started_at=batch_started_at,
    )

    def _sync_batch_state(*, current_index: int | None = None, current_vid: str | None = None, current_title: str | None = None, add_completed: int = 0, add_failed: int = 0, running: bool | None = None, ended_at: str | None = None) -> None:
        with batch_progress_lock:
            if current_index is not None:
                batch_progress["current_index"] = current_index
            if current_vid is not None:
                batch_progress["current_vid"] = current_vid
            if current_title is not None:
                batch_progress["current_title"] = current_title
            if add_completed:
                batch_progress["completed"] += add_completed
            if add_failed:
                batch_progress["failed"] += add_failed
            payload = {
                "batch_kind": batch_kind,
                "total": batch_progress["total"],
                "completed": batch_progress["completed"],
                "failed": batch_progress["failed"],
                "current_index": batch_progress["current_index"],
                "current_vid": batch_progress["current_vid"],
                "current_title": batch_progress["current_title"],
                "parallel": args.parallel,
                "started_at": batch_started_at,
            }
            if running is not None:
                payload["running"] = running
            if ended_at is not None:
                payload["ended_at"] = ended_at
        _update_run_manifest_state(**payload)

    def _run_one(vid: str, index: int, max_vid_retries: int = 2) -> dict | None:
        """跑单个视频，瞬时错误自动重试（指数退避），返回结果 dict 或 None。"""
        import random as _rnd
        title = vid_titles.get(vid) or vid
        _log(f"\n📍 当前进度：第 {index} / {len(vids)} 个视频")
        _log(f"   正在处理：{vid} / {title[:80]}")
        _log(f"   已完成成功 {len(results)}，失败 {len(failed)}")
        _sync_batch_state(current_index=index, current_vid=vid, current_title=title, running=True)
        for vid_attempt in range(1, max_vid_retries + 1):
            vid_start = time.time()
            try:
                r = run_pipeline(vid, distill_scoring_mode=args.distill_scoring_mode, cover_mode=args.cover_mode)
                _append_run_manifest({
                    "vid": vid,
                    "title": title,
                    "index": index,
                    "status": "success",
                    "elapsed_sec": round(time.time() - vid_start, 2),
                    "retryable": False,
                    "batch_kind": batch_kind,
                })
                _sync_batch_state(add_completed=1, running=True)
                return r
            except Exception as e:
                err = str(e)
                err_lower = err.lower()
                is_transient = any(
                    kw in err_lower
                    for kw in [
                        "429",
                        "timeout",
                        "timed out",
                        "connection",
                        "urlopen",
                        "temporary",
                        "重试循环总耗时超过",
                        "网络/超时",
                        "读取超时",
                    ]
                )
                _append_run_manifest({
                    "vid": vid,
                    "title": title,
                    "index": index,
                    "status": "failed",
                    "error": err,
                    "elapsed_sec": round(time.time() - vid_start, 2),
                    "retryable": is_transient,
                    "attempt": vid_attempt,
                    "batch_kind": batch_kind,
                })
                if is_transient and vid_attempt < max_vid_retries:
                    wait = min(30 * (2 ** (vid_attempt - 1)) + _rnd.uniform(0, 10), 180)
                    print(f"\n  ⚠ {vid} 瞬时错误(attempt {vid_attempt}/{max_vid_retries}): {err}", flush=True)
                    print(f"    退避 {wait:.0f}s 后重试整个视频...", flush=True)
                    time.sleep(wait)
                    continue
                _sync_batch_state(add_failed=1, running=True)
                print(f"\n  ❌ {vid} 失败: {err}", flush=True)
                return None

    if args.parallel > 1 and len(vids) > 1:
        # 并行模式：同时跑多个视频，视频间延迟 2s 错开 API 请求
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            futures = {}
            for i, vid in enumerate(vids, start=1):
                if i > 1:
                    time.sleep(2.0)
                futures[pool.submit(_run_one, vid, i)] = (vid, i)

            for fut in as_completed(futures):
                vid, _ = futures[fut]
                try:
                    r = fut.result()
                    if r:
                        results.append(r)
                    else:
                        failed.append({"vid": vid, "error": "see log above"})
                except Exception as e:
                    failed.append({"vid": vid, "error": str(e)})
    else:
        # 串行模式
        for i, vid in enumerate(vids, start=1):
            r = _run_one(vid, i)
            if r:
                results.append(r)
            else:
                failed.append({"vid": vid, "error": "see log above"})

    _sync_batch_state(
        current_index=len(vids),
        current_vid="",
        current_title="",
        running=False,
        ended_at=datetime.now().isoformat(),
    )

    # 汇总
    _log(f"\n{'='*60}")
    _log(f"📊 汇总: 成功 {len(results)} / 失败 {len(failed)} / 总计 {len(vids)}")
    for r in results:
        print(f"   ✅ {r['title'][:40]} → {r['report_path']} ({r['elapsed']:.0f}s)", flush=True)
    for f in failed:
        print(f"   ❌ {f['vid']} → {f['error']}", flush=True)

    # 同步前端资源（唯一入口：build_frontend_assets.py，内部已包含 patterns 构建）
    if results:
        try:
            subprocess.run(["python3", str(BASE_DIR / "scripts" / "build_frontend_assets.py")], check=True)
            _log("  ✅ 前端资源已同步")
        except Exception as e:
            print(f"  ⚠ 前端同步失败: {e}", flush=True)


if __name__ == "__main__":
    main()
