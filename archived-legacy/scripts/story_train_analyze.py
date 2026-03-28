#!/usr/bin/env python3
"""
story_train_analyze.py — 编剧训练脚本（从“剧本分析”转为“爽感预测”）

编剧只看字幕/剧本文本（不看 heatmap），预测：
1. 哪些时刻会让小朋友兴奋（peak / 爽点）
2. 哪些时刻会让小朋友划走（cold / 冷场）
3. 回报节奏是否过松（最长无回报间隔）
4. 全片爽点密度是否接近真实观众行为

然后用 heatmap 做后验验证：
  1. 爽点预测 F1            → 预测爽点 vs heatmap 内容高峰
  2. 冷场预测 F1            → 预测冷场 vs heatmap 冷区
  3. 回报节奏偏差           → 预测最长无回报间隔 vs 实际最长连续冷段
  4. 爽感密度匹配比         → 预测爽点数/分钟 vs 实际峰值数/分钟

用法：
  python3 scripts/story_train_analyze.py
  python3 scripts/story_train_analyze.py --model gemini-3-flash
  python3 scripts/story_train_analyze.py --sample 20
  python3 scripts/story_train_analyze.py --round round1
  python3 scripts/story_train_analyze.py --prompt-version v2-peak
  python3 scripts/story_train_analyze.py --force

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `max_tokens=8000`、`timeout=300`，并发预算继续由脚本统一收口
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.heatmap import detect_cold_zones, sec_to_mmss
from lib.llm_client import get_models, llm_chat, clamp_llm_workers
from lib.story_compare_manifest import write_story_compare_manifest
from lib.story_classifier import classify_video, ContentType

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
READY_PATH = TRAINING_DIR / "training_ready.json"
PROMPT_DIR = BASE_DIR / "prompts" / "step1_story"
RESULTS_DIR = TRAINING_DIR / "analysis_story"
SCHEMA_VERSION = "story_train_v2_peak"
ENABLE_TYPE_ROUTING = False
CACHE_SCOPE = "default"
PIPELINE_MODE = "single"
DEFAULT_WORKERS = 3
MAX_WORKERS = 6
MIN_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3
DEFAULT_MAX_INFLIGHT_LLM = 3
MAX_INFLIGHT_LLM_CAP = 6
MAX_INFLIGHT_LLM = DEFAULT_MAX_INFLIGHT_LLM
_LLM_BUDGET = BoundedSemaphore(MAX_INFLIGHT_LLM)

sys.stdout.reconfigure(line_buffering=True)

TS_RANGE_RE = r"[\[【\(]?(\d{1,3}):(\d{2})\s*[-–—~到]\s*(\d{1,3}):(\d{2})[\]】\)]?"

SECTION_GROUPS = [
    ["目标观众判断"],
    ["一句话这集到底在卖什么", "一句话卖点"],
    ["逐段爽感地图", "爽感地图"],
    ["记忆锚点"],
    ["冷场预警"],
    ["回报节奏诊断"],
    ["承诺兑现一句话", "承诺兑现"],
]

SOURCE_WEIGHT = {
    "anchor": 3,
    "cold_warning": 3,
    "map": 1,
    "rhythm": 2,
}

SOFT_STAGE_TYPE_MAP = {
    "peak_flip": "搞笑翻车",
    "peak_taboo": "猎奇禁忌",
    "peak_spectacle": "大场面视觉冲击",
    "peak_payoff": "悬念揭晓",
}

MAIN_STRENGTH_RANK = {
    "强": 3,
    "中": 2,
    "弱": 1,
}


# ═══════════════════════════════════════════════════
# 基础工具
# ═══════════════════════════════════════════════════

def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(
        mode="w", suffix=".tmp", dir=path.parent,
        delete=False, encoding="utf-8",
    )
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except BaseException:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise


def fmt_count(n):
    if not n or n == 0:
        return "未知"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_dur(sec):
    if not sec:
        return "未知"
    m, s = divmod(int(sec), 60)
    return f"{m}分{s:02d}秒"


def fmt_gap(sec: float | None) -> str:
    if sec is None:
        return "未知"
    sec = max(0, int(round(sec)))
    if sec < 60:
        return f"{sec}秒"
    return f"{sec // 60}分{sec % 60:02d}秒"


def get_hook_deadline(dur):
    if dur <= 0:
        return 30
    mins = dur / 60
    if mins <= 2:
        return 3
    if mins <= 5:
        return 15
    if mins <= 10:
        return 30
    return 45


def get_rhythm_tolerance(dur):
    if not dur or dur <= 0:
        return "每30-60秒需要有变化"
    mins = dur / 60
    if mins <= 3:
        return "每15-20秒需要有变化"
    if mins <= 7:
        return "每30-40秒需要有变化"
    if mins <= 12:
        return "每40-60秒需要有变化"
    return "每60-90秒需要有变化"


def get_density_guidance(dur: float) -> str:
    """根据视频时长生成爽点密度数学指引，注入 user message。"""
    if not dur or dur <= 0:
        return ""
    mins = dur / 60

    peak_lo = max(4, int(mins * 0.5))
    peak_hi = max(peak_lo + 2, int(mins * 1.0))
    max_gap = min(120, int(dur * 0.08))
    avg_interval = int(dur / peak_lo) if peak_lo > 0 else 60

    if mins <= 5:
        tier = "短视频（≤5分钟）：全程高密度，几乎不能有空白"
    elif mins <= 10:
        tier = "中视频（5-10分钟）：允许短暂铺垫但不能断"
    elif mins <= 15:
        tier = "中长视频（10-15分钟）：可以有节奏呼吸，但间隔不能超过1分半"
    else:
        tier = "长视频（15分钟+）：YouTube 奖励留存时长，全程需要有回报维持观看"

    return (
        f"\n## 爽点密度指引（基于本视频时长自动计算）\n"
        f"- 时长档位: {tier}\n"
        f"- 预期嗨段+锚点总数: {peak_lo}-{peak_hi} 个（去重后）\n"
        f"- 建议最大无回报间隔: 不超过 {max_gap} 秒\n"
        f"- 平均每 {avg_interval} 秒应有一个嗨段或锚点\n"
        f"- ⚠ 如果你找到的嗨段明显少于 {peak_lo} 个，可能是标准定太高——"
        f"请重新检查有没有'没那么炸但确实在维持观众兴趣'的段，"
        f"播放量高的视频里这些段也不弱，只是被最爽的那个衬得不够亮\n"
        f"- ⚠ 如果你找到的嗨段明显多于 {peak_hi} 个，可能是标准定太松——"
        f"检查是否把铺垫过程也标成了嗨\n"
    )


def load_prompt(common_file: str = "common.md") -> str:
    common_path = PROMPT_DIR / common_file
    if not common_path.exists():
        common_path = PROMPT_DIR / "common.md"
    if not common_path.exists():
        raise FileNotFoundError(f"找不到编剧 prompt: {common_path}")
    return common_path.read_text("utf-8")


_TYPE_PROMPT_MAP = {
    "A": "type_A_conflict.md",
    "B": "type_B_upgrade.md",
    "C": "type_C_meme.md",
    "D": "type_D_narrative.md",
}


def load_type_block(ct: ContentType) -> str:
    fname = _TYPE_PROMPT_MAP.get(ct.type_code, "")
    if not fname:
        return ""
    p = PROMPT_DIR / fname
    if not p.exists():
        return ""
    block = p.read_text("utf-8").strip()
    if ct.confidence == "low":
        block += "\n\n（⚠ 分型置信度较低，如果你觉得以上规则不适用，请按通用规则判断）"
    return block


def normalize_workers(requested: int, models: list[str] | None = None) -> int:
    base = max(1, min(int(requested or DEFAULT_WORKERS), MAX_WORKERS))
    return clamp_llm_workers(base, models or [])


def normalize_timeout(requested: int) -> int:
    return max(MIN_TIMEOUT, int(requested or MIN_TIMEOUT))


def normalize_inflight_budget(requested: int, models: list[str] | None = None) -> int:
    base = max(1, min(int(requested or DEFAULT_MAX_INFLIGHT_LLM), MAX_INFLIGHT_LLM_CAP))
    return clamp_llm_workers(base, models or [])


def configure_llm_budget(max_inflight: int) -> None:
    global MAX_INFLIGHT_LLM, _LLM_BUDGET
    MAX_INFLIGHT_LLM = normalize_inflight_budget(max_inflight)
    _LLM_BUDGET = BoundedSemaphore(MAX_INFLIGHT_LLM)


def call_llm_with_budget(
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 8000,
    temperature: float = 0.5,
    timeout: int = 300,
):
    with _LLM_BUDGET:
        return llm_chat(
            model,
            system_prompt,
            user_prompt,
            max_tokens=max(max_tokens, 8000),
            temperature=temperature,
            timeout=normalize_timeout(timeout),
            allow_model_fallback=False,
        )


def build_story_context(meta: dict, vid: str, subs_text: str) -> dict:
    dur = meta.get("duration", 0)
    title = meta.get("title", vid)
    view_count = meta.get("view_count", 0) or 0
    hook = get_hook_deadline(dur)
    rhythm_hint = get_rhythm_tolerance(dur)

    sub_lines = [line for line in subs_text.split("\n") if re.match(r"\[\d+:\d+\]", line.strip())]
    sub_line_count = len(sub_lines)
    music_count = sum(1 for line in sub_lines if "[Music]" in line or "[Applause]" in line or "[Laughter]" in line)
    visual_hint = ""
    if sub_line_count < 30:
        visual_hint = (
            f"\n- ⚠ 字幕极少（仅{sub_line_count}行），这可能是视觉驱动型视频"
            f"（画面/动作/音乐为主），请用分镜思维脑补画面来推断爽点和冷场"
        )
    elif music_count > sub_line_count * 0.3:
        visual_hint = (
            f"\n- ⚠ 大量音效标注（{music_count}/{sub_line_count}行），"
            f"视频可能以音乐/画面为主，字幕无法完全反映真实刺激点"
        )

    ct = classify_video(title, meta.get("channel", ""), subs_text[:500], dur)

    type_hint = ""
    if ENABLE_TYPE_ROUTING:
        type_block = load_type_block(ct)
        if type_block:
            type_hint = (
                f"\n## 内容类型判断（自动识别）\n"
                f"本视频被判定为：**{ct.type_name}**（{ct.type_code} 类"
                f"{f' / {ct.sub_tag}' if ct.sub_tag else ''}"
                f"，置信度：{ct.confidence}）\n\n"
                f"{type_block}\n"
            )

    base_meta = (
        f"## 视频信息（元数据）\n"
        f"- 标题: {title}\n"
        f"- ID: {vid}\n"
        f"- 频道: {meta.get('channel', '未知')}\n"
        f"- 视频时长: {fmt_dur(dur)}\n"
        f"- 播放量: {fmt_count(view_count)}\n"
        f"- 点赞: {fmt_count(meta.get('like_count'))}\n"
        f"- 开头钩子标准: 前{hook}秒内必须抓住人\n"
        f"- 节奏容忍度: {rhythm_hint}"
        f"{visual_hint}\n"
        f"{type_hint}"
    )

    output_reminder = (
        f"\n## 输出提醒\n"
        f"请严格使用这些小标题和字段名输出，方便训练脚本解析：\n"
        f"1. 目标观众判断\n"
        f"2. 一句话这集到底在卖什么\n"
        f"3. 逐段爽感地图\n"
        f"4. 记忆锚点\n"
        f"5. 冷场预警\n"
        f"6. 回报节奏诊断\n"
        f"7. 承诺兑现一句话\n"
        f"字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度 / 严重程度 / 最长无明显回报间隔 / 节奏判断\n"
    )

    return {
        "duration": dur,
        "title": title,
        "view_count": view_count,
        "content_type": ct,
        "base_meta": base_meta,
        "output_reminder": output_reminder,
        "subs_text": subs_text,
    }


def build_single_user_message(ctx: dict) -> str:
    return (
        f"{ctx['base_meta']}"
        f"{ctx['output_reminder']}"
        f"\n## 完整字幕\n{ctx['subs_text']}"
    )


def build_stage_user_message(ctx: dict, stage_name: str, stage_output_reminder: str) -> str:
    return (
        f"{ctx['base_meta']}"
        f"\n## 当前分工\n{stage_name}\n"
        f"{stage_output_reminder}\n"
        f"\n## 完整字幕\n{ctx['subs_text']}"
    )


def run_specialist_stage(
    stage_key: str,
    model: str,
    system_prompt: str,
    user_msg: str,
    timeout: int,
) -> dict:
    start = time.time()
    try:
        content, elapsed, usage = call_llm_with_budget(
            model,
            system_prompt,
            user_msg,
            max_tokens=8000,
            temperature=DEFAULT_TEMPERATURE,
            timeout=timeout,
        )
        return {
            "stage": stage_key,
            "status": "ok",
            "content": content,
            "llm_elapsed": round(elapsed, 1),
            "llm_tokens": usage.get("total_tokens", 0),
            "used_model": str(usage.get("_used_model") or model),
            "used_endpoint": str(usage.get("_used_endpoint") or ""),
            "used_candidate_index": int(usage.get("_candidate_index") or 0),
            "fallback_used": str(usage.get("_used_model") or model) != model or int(usage.get("_candidate_index") or 0) > 0,
            "elapsed": round(time.time() - start, 1),
        }
    except Exception as e:
        return {
            "stage": stage_key,
            "status": "llm_fail",
            "error": str(e)[:200],
            "content": "",
            "llm_elapsed": None,
            "llm_tokens": 0,
            "used_model": model,
            "used_endpoint": "",
            "used_candidate_index": 0,
            "fallback_used": False,
            "elapsed": round(time.time() - start, 1),
        }


def _pick_first_section(stage_outputs: dict[str, dict], stage_keys: list[str], keywords: list[str]) -> str:
    for stage_key in stage_keys:
        text = (stage_outputs.get(stage_key) or {}).get("content", "").strip()
        sec = _extract_section(text, keywords)
        if sec:
            return sec.strip()
    return ""



def _strip_section_heading(section: str, keywords: list[str]) -> str:
    if not section:
        return ""
    lines = section.strip().splitlines()
    if not lines:
        return ""
    first = re.sub(r"^[#\-*\d.\s]+", "", lines[0]).strip()
    if any(first.startswith(keyword) for keyword in keywords):
        lines = lines[1:]
    return "\n".join(line.rstrip() for line in lines).strip()



def _merge_section_bodies(
    stage_outputs: dict[str, dict],
    stage_keys: list[str],
    keywords: list[str],
    merged_title: str,
) -> str:
    bodies: list[str] = []
    for stage_key in stage_keys:
        text = (stage_outputs.get(stage_key) or {}).get("content", "").strip()
        sec = _extract_section(text, keywords)
        body = _strip_section_heading(sec, keywords)
        if body:
            bodies.append(body)
    if not bodies:
        return ""
    return "\n\n".join([f"## {merged_title}", *bodies])



def _merge_split_min_outputs(stage_outputs: dict[str, dict]) -> str:
    sections = []
    for title in ["目标观众判断", "一句话这集到底在卖什么"]:
        sec = _pick_first_section(stage_outputs, ["peak", "rhythm"], [title])
        if sec:
            sections.append(sec)

    merged_map = _merge_section_bodies(
        stage_outputs,
        ["peak", "cold"],
        ["逐段爽感地图", "爽感地图"],
        "逐段爽感地图",
    )
    if merged_map:
        sections.append(merged_map)

    anchor_sec = _merge_section_bodies(stage_outputs, ["peak"], ["记忆锚点"], "记忆锚点")
    if anchor_sec:
        sections.append(anchor_sec)

    cold_sec = _pick_first_section(stage_outputs, ["cold"], ["冷场预警"])
    if cold_sec:
        sections.append(cold_sec)

    rhythm_sec = _pick_first_section(stage_outputs, ["rhythm"], ["回报节奏诊断"])
    if rhythm_sec:
        sections.append(rhythm_sec)

    promise_sec = _pick_first_section(stage_outputs, ["rhythm"], ["承诺兑现一句话", "承诺兑现"])
    if promise_sec:
        sections.append(promise_sec)

    return "\n\n".join(sec.strip() for sec in sections if sec and sec.strip())



def _merge_split_type_a_outputs(stage_outputs: dict[str, dict]) -> str:
    sections = []
    meta_stage_keys = ["peak_payoff", "peak_flip", "peak_weird", "rhythm"]

    for title in ["目标观众判断", "一句话这集到底在卖什么"]:
        sec = _pick_first_section(stage_outputs, meta_stage_keys, [title])
        if sec:
            sections.append(sec)

    merged_map = _merge_section_bodies(
        stage_outputs,
        ["peak_flip", "peak_weird", "peak_payoff", "cold"],
        ["逐段爽感地图", "爽感地图"],
        "逐段爽感地图",
    )
    if merged_map:
        sections.append(merged_map)

    anchor_sec = _merge_section_bodies(
        stage_outputs,
        ["peak_flip", "peak_weird", "peak_payoff"],
        ["记忆锚点"],
        "记忆锚点",
    )
    if anchor_sec:
        sections.append(anchor_sec)

    cold_sec = _pick_first_section(stage_outputs, ["cold"], ["冷场预警"])
    if cold_sec:
        sections.append(cold_sec)

    rhythm_sec = _pick_first_section(stage_outputs, ["rhythm"], ["回报节奏诊断"])
    if rhythm_sec:
        sections.append(rhythm_sec)

    promise_sec = _pick_first_section(stage_outputs, ["rhythm"], ["承诺兑现一句话", "承诺兑现"])
    if promise_sec:
        sections.append(promise_sec)

    return "\n\n".join(sec.strip() for sec in sections if sec and sec.strip())



def _merge_split_type_b_outputs(stage_outputs: dict[str, dict]) -> str:
    sections = []
    meta_stage_keys = ["peak_payoff", "peak_flip", "peak_taboo", "peak_spectacle", "rhythm"]

    for title in ["目标观众判断", "一句话这集到底在卖什么"]:
        sec = _pick_first_section(stage_outputs, meta_stage_keys, [title])
        if sec:
            sections.append(sec)

    merged_map = _merge_section_bodies(
        stage_outputs,
        ["peak_flip", "peak_taboo", "peak_spectacle", "peak_payoff", "cold"],
        ["逐段爽感地图", "爽感地图"],
        "逐段爽感地图",
    )
    if merged_map:
        sections.append(merged_map)

    anchor_sec = _merge_section_bodies(
        stage_outputs,
        ["peak_flip", "peak_taboo", "peak_spectacle", "peak_payoff"],
        ["记忆锚点"],
        "记忆锚点",
    )
    if anchor_sec:
        sections.append(anchor_sec)

    cold_sec = _pick_first_section(stage_outputs, ["cold"], ["冷场预警"])
    if cold_sec:
        sections.append(cold_sec)

    rhythm_sec = _pick_first_section(stage_outputs, ["rhythm"], ["回报节奏诊断"])
    if rhythm_sec:
        sections.append(rhythm_sec)

    promise_sec = _pick_first_section(stage_outputs, ["rhythm"], ["承诺兑现一句话", "承诺兑现"])
    if promise_sec:
        sections.append(promise_sec)

    return "\n\n".join(sec.strip() for sec in sections if sec and sec.strip())



def _merge_split_type_b_soft_outputs(stage_outputs: dict[str, dict]) -> str:
    return _merge_split_type_b_outputs(stage_outputs)


def merge_split_outputs(stage_outputs: dict[str, dict], pipeline_mode: str) -> str:
    if pipeline_mode == "split-type-a":
        return _merge_split_type_a_outputs(stage_outputs)
    if pipeline_mode in {"split-type-b", "split-type-b-strong"}:
        return _merge_split_type_b_outputs(stage_outputs)
    if pipeline_mode in {"split-type-b-soft", "split-type-b-soft-v2"}:
        return _merge_split_type_b_soft_outputs(stage_outputs)
    return _merge_split_min_outputs(stage_outputs)


# ═══════════════════════════════════════════════════
# 文本解析辅助
# ═══════════════════════════════════════════════════

def _parse_ts_range(m: re.Match) -> tuple[float, float]:
    s = int(m.group(1)) * 60 + int(m.group(2))
    e = int(m.group(3)) * 60 + int(m.group(4))
    return float(s), float(e)


def _first_keyword_pos(text: str, keywords: list[str]) -> int:
    best = -1
    for kw in keywords:
        pos = text.find(kw)
        if pos >= 0 and (best < 0 or pos < best):
            best = pos
    return best


def _extract_section(text: str, keywords: list[str]) -> str:
    start = _first_keyword_pos(text, keywords)
    if start < 0:
        return ""

    end = len(text)
    for group in SECTION_GROUPS:
        pos = _first_keyword_pos(text, group)
        if pos > start and pos < end:
            end = pos
    return text[start:end].strip()


def _parse_timed_blocks(section: str) -> list[dict]:
    if not section:
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.search(TS_RANGE_RE, line):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append(current)

    parsed = []
    for lines in blocks:
        block_text = "\n".join(lines)
        m = re.search(TS_RANGE_RE, block_text)
        if not m:
            continue
        start, end = _parse_ts_range(m)
        if end <= start:
            continue
        parsed.append({
            "start": start,
            "end": end,
            "text": block_text,
        })
    return parsed


def _parse_pipe_row_cells(block_text: str) -> list[str]:
    for raw_line in block_text.splitlines():
        line = raw_line.strip()
        if "|" not in line and "｜" not in line:
            continue
        normalized = line.replace("｜", "|").strip()
        if normalized.count("|") < 2:
            continue
        cells = [cell.strip() for cell in normalized.strip("|").split("|")]
        if cells:
            cells[0] = re.sub(r"^\d+\.\s*", "", cells[0]).strip()
        if len(cells) >= 2:
            return cells
    return []


def _clean_pipe_cell(cell: str, field_name: str = "") -> str:
    text = cell.strip()
    if field_name:
        text = re.sub(rf"^{re.escape(field_name)}\s*[：:]\s*", "", text)
    return _trim_field_value(text)


def _extract_map_row_fields(block_text: str) -> dict:
    cells = _parse_pipe_row_cells(block_text)
    if len(cells) < 4:
        return {}
    return {
        "level": _clean_pipe_cell(cells[2]),
        "trigger": _clean_pipe_cell(cells[3]),
        "main_strength": _clean_pipe_cell(cells[4]) if len(cells) >= 5 else "",
    }


def _extract_anchor_row_fields(block_text: str) -> dict:
    cells = _parse_pipe_row_cells(block_text)
    if len(cells) < 2:
        return {}
    confidence = ""
    for cell in reversed(cells):
        value = _clean_pipe_cell(cell, "置信度")
        if value in {"高", "中", "低"}:
            confidence = value
            break
    return {
        "anchor_type": _clean_pipe_cell(cells[1], "锚点类型"),
        "main_strength": _clean_pipe_cell(cells[2], "主因强度") if len(cells) >= 3 else "",
        "confidence": confidence,
    }


def _trim_field_value(value: str) -> str:
    text = value.strip().replace("**", "")
    for marker in [" / ", " | ", " ｜ ", "|", "｜", " → ", "——", "—", "；", ";"]:
        if marker in text:
            text = text.split(marker, 1)[0].strip()
    for marker in [
        "为什么会被记住",
        "3秒可传播判断",
        "3 秒可传播判断",
        "可传播",
        "置信度",
        "主因强度",
        "小朋友脑内OS",
        "脑内OS",
        "1句判断",
    ]:
        pos = text.find(marker)
        if pos > 0:
            text = text[:pos].strip()
    return text.strip(" \t-—–|/；;，,。")



def _extract_field(block_text: str, field_name: str) -> str:
    for raw_line in block_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^[-*]\s*", "", line)
        line = line.replace("**", "")
        m = re.search(rf"{re.escape(field_name)}\s*[：:]\s*(.+)", line)
        if m:
            return _trim_field_value(m.group(1))
    return ""


def _parse_duration_text(text: str) -> float | None:
    if not text:
        return None
    m = re.search(r"(\d+)\s*分\s*(\d{1,2})\s*秒", text)
    if m:
        return float(int(m.group(1)) * 60 + int(m.group(2)))
    m = re.search(r"(\d{1,3}):(\d{2})", text)
    if m:
        return float(int(m.group(1)) * 60 + int(m.group(2)))
    m = re.search(r"(\d+)\s*秒", text)
    if m:
        return float(int(m.group(1)))
    return None


def _normalize_main_strength(raw: str) -> str:
    t = raw.strip()
    if not t:
        return "中"
    if "强" in t:
        return "强"
    if "弱" in t or "低" in t:
        return "弱"
    return "中"



def _normalize_trigger_type(raw: str) -> str:
    t = raw.strip()
    if not t:
        return "未知"
    mapping = {
        "搞笑翻车": "搞笑翻车",
        "翻车": "搞笑翻车",
        "意外事故": "意外事故",
        "猎奇禁忌": "猎奇禁忌",
        "猎奇": "猎奇禁忌",
        "禁忌": "猎奇禁忌",
        "羞耻尴尬": "羞耻尴尬",
        "大场面视觉冲击": "大场面视觉冲击",
        "大场面": "大场面视觉冲击",
        "视觉冲击": "大场面视觉冲击",
        "金句梗": "金句梗",
        "金句": "金句梗",
        "梗": "金句梗",
        "结果兑现": "结果兑现",
        "兑现": "结果兑现",
        "悬念揭晓": "悬念揭晓",
        "揭晓": "悬念揭晓",
        "答案": "悬念揭晓",
        "互动邀请": "互动邀请",
        "互动": "互动邀请",
        "失控反差": "失控反差",
        "过渡铺垫": "过渡铺垫",
        "解释施工": "解释施工",
    }
    for k, v in mapping.items():
        if k in t:
            return v
    return t.split("/")[0].split("、")[0].strip()


def _overlap_ratio(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    shorter = max(1.0, min(a_end - a_start, b_end - b_start))
    return inter / shorter


def _prediction_span(item: dict) -> float:
    return max(0.0, float(item.get("end") or 0) - float(item.get("start") or 0))



def _is_payoff_like(item: dict) -> bool:
    stage = str(item.get("stage") or "")
    trigger = str(item.get("type") or "")
    return stage == "peak_payoff" or trigger in {"结果兑现", "悬念揭晓", "金句梗", "互动邀请"}



def _prediction_priority_score(item: dict) -> tuple:
    main_rank = MAIN_STRENGTH_RANK.get(str(item.get("main_strength") or "中"), 2)
    conf_rank = {"高": 3, "中": 2, "低": 1}.get(str(item.get("confidence") or "中"), 2)
    source_rank = SOURCE_WEIGHT.get(str(item.get("source") or "map"), 0)
    stage_rank = 1 if str(item.get("stage") or "").startswith("peak_") else 0
    span = _prediction_span(item)
    payoff_rank = 0
    if _is_payoff_like(item):
        payoff_rank = 2 if span <= 12 else 1
    precision_rank = 1 if span <= 12 else 0
    return (main_rank, payoff_rank, conf_rank, source_rank, stage_rank, precision_rank, -span)



def _dedupe_predictions(items: list[dict]) -> list[dict]:
    if not items:
        return []
    items = sorted(items, key=lambda x: (x["start"], x["end"] - x["start"]))
    kept: list[dict] = []

    for item in items:
        replaced = False
        for idx, old in enumerate(kept):
            ratio = _overlap_ratio(item["start"], item["end"], old["start"], old["end"])
            if ratio < 0.5:
                continue
            if _prediction_priority_score(item) > _prediction_priority_score(old):
                kept[idx] = item
            elif _prediction_priority_score(item) == _prediction_priority_score(old) and _prediction_span(item) < _prediction_span(old):
                kept[idx] = item
            replaced = True
            break
        if not replaced:
            kept.append(item)

    return sorted(kept, key=lambda x: x["start"])



def _pick_cluster_primary(items: list[dict]) -> dict:
    return sorted(items, key=_prediction_priority_score, reverse=True)[0]



def _merge_soft_peak_predictions(items: list[dict]) -> list[dict]:
    if not items:
        return []

    ordered = sorted(items, key=lambda x: (x["start"], x["end"]))
    clusters: list[list[dict]] = []
    for item in ordered:
        placed = False
        for cluster in clusters:
            if any(_overlap_ratio(item["start"], item["end"], old["start"], old["end"]) >= 0.35 for old in cluster):
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    merged: list[dict] = []
    for cluster in clusters:
        primary = _pick_cluster_primary(cluster)
        stage_types: list[str] = []
        stage_votes: list[str] = []
        stage_strengths: list[str] = []
        for item in cluster:
            stage_type = SOFT_STAGE_TYPE_MAP.get(str(item.get("stage") or ""), str(item.get("type") or "未知"))
            if stage_type and stage_type not in stage_types:
                stage_types.append(stage_type)
            stage_name = str(item.get("stage") or "")
            if stage_name:
                stage_votes.append(stage_name)
                stage_strengths.append(f"{stage_name}:{item.get('main_strength') or '中'}")

        merged_item = {
            **primary,
            "start": float(primary.get("start") or 0),
            "end": float(primary.get("end") or 0),
            "type": primary.get("type") or (stage_types[0] if stage_types else "未知"),
            "main_strength": str(primary.get("main_strength") or "中"),
            "all_stage_types": stage_types,
            "stage_votes": stage_votes,
            "stage_strengths": stage_strengths,
            "cluster_size": len(cluster),
            "cluster_start": min(float(it["start"]) for it in cluster),
            "cluster_end": max(float(it["end"]) for it in cluster),
            "source": "anchor" if any(str(it.get("source")) == "anchor" for it in cluster) else str(primary.get("source") or "map"),
        }
        if MAIN_STRENGTH_RANK.get(merged_item["main_strength"], 2) <= 1 and len(stage_votes) <= 1:
            continue
        if merged_item["source"] == "map" and MAIN_STRENGTH_RANK.get(merged_item["main_strength"], 2) <= 1:
            continue
        merged.append(merged_item)

    return _dedupe_predictions(merged)


def _derive_longest_gap_from_ranges(ranges: list[dict], duration: float) -> float:
    if duration <= 0:
        return 0.0
    if not ranges:
        return float(duration)

    ordered = sorted(ranges, key=lambda x: x["start"])
    longest = max(0.0, ordered[0]["start"])
    prev_end = ordered[0]["end"]
    for cur in ordered[1:]:
        longest = max(longest, max(0.0, cur["start"] - prev_end))
        prev_end = max(prev_end, cur["end"])
    longest = max(longest, max(0.0, duration - prev_end))
    return longest


# ═══════════════════════════════════════════════════
# LLM 输出解析器
# ═══════════════════════════════════════════════════

def extract_peak_predictions(text: str) -> list[dict]:
    """提取爽点预测：优先记忆锚点，其次逐段爽感地图中的“嗨”段。"""
    predictions: list[dict] = []

    anchor_section = _extract_section(text, ["记忆锚点"])
    for block in _parse_timed_blocks(anchor_section):
        anchor_row = _extract_anchor_row_fields(block["text"])
        anchor_type = _normalize_trigger_type(
            _extract_field(block["text"], "锚点类型") or anchor_row.get("anchor_type", "")
        )
        conf = _extract_field(block["text"], "置信度") or anchor_row.get("confidence", "") or "中"
        main_strength = _normalize_main_strength(
            _extract_field(block["text"], "主因强度") or anchor_row.get("main_strength", "")
        )
        predictions.append({
            "start": block["start"],
            "end": block["end"],
            "type": anchor_type,
            "confidence": conf,
            "main_strength": main_strength,
            "source": "anchor",
            "text": block["text"][:160],
        })

    map_section = _extract_section(text, ["逐段爽感地图", "爽感地图"])
    for block in _parse_timed_blocks(map_section):
        map_row = _extract_map_row_fields(block["text"])
        level = _extract_field(block["text"], "爽感等级") or map_row.get("level", "")
        if "嗨" not in level:
            continue
        trigger = _normalize_trigger_type(
            _extract_field(block["text"], "触发器") or map_row.get("trigger", "")
        )
        main_strength = _normalize_main_strength(
            _extract_field(block["text"], "主因强度") or map_row.get("main_strength", "")
        )
        predictions.append({
            "start": block["start"],
            "end": block["end"],
            "type": trigger,
            "confidence": "中",
            "main_strength": main_strength,
            "source": "map",
            "text": block["text"][:160],
        })

    return _dedupe_predictions(predictions)


def extract_peak_predictions_by_stage(stage_outputs: dict[str, dict], pipeline_mode: str) -> list[dict]:
    if pipeline_mode in {"split-type-b", "split-type-b-strong", "split-type-b-soft", "split-type-b-soft-v2"}:
        stage_predictions: list[dict] = []
        for stage_key in ["peak_flip", "peak_taboo", "peak_spectacle", "peak_payoff"]:
            content = str(((stage_outputs.get(stage_key) or {}).get("content")) or "")
            if not content:
                continue
            for pred in extract_peak_predictions(content):
                stage_predictions.append({**pred, "stage": stage_key})

        return _merge_soft_peak_predictions(stage_predictions)

    merged_text = merge_split_outputs(stage_outputs, pipeline_mode)
    return extract_peak_predictions(merged_text)


def extract_cold_predictions(text: str) -> list[dict]:
    """提取冷场预测：优先冷场预警，其次逐段爽感地图中的“冷”段。"""
    predictions: list[dict] = []

    cold_section = _extract_section(text, ["冷场预警"])
    for block in _parse_timed_blocks(cold_section):
        severity = _extract_field(block["text"], "严重程度") or "未知"
        predictions.append({
            "start": block["start"],
            "end": block["end"],
            "severity": severity,
            "source": "cold_warning",
            "text": block["text"][:200],
        })

    map_section = _extract_section(text, ["逐段爽感地图", "爽感地图"])
    for block in _parse_timed_blocks(map_section):
        map_row = _extract_map_row_fields(block["text"])
        level = _extract_field(block["text"], "爽感等级") or map_row.get("level", "")
        if "冷" not in level:
            continue
        trigger = _extract_field(block["text"], "触发器") or map_row.get("trigger", "") or "未知"
        predictions.append({
            "start": block["start"],
            "end": block["end"],
            "severity": trigger,
            "source": "map",
            "text": block["text"][:200],
        })

    return _dedupe_predictions(predictions)


def extract_reward_rhythm(text: str, duration: float, peak_predictions: list[dict]) -> dict:
    section = _extract_section(text, ["回报节奏诊断"])
    longest_gap_sec = None
    rhythm_label = ""
    reward_ranges: list[dict] = []

    if section:
        for line in section.splitlines():
            line = line.strip()
            if not line:
                continue
            if "最长无明显回报间隔" in line:
                longest_gap_sec = _parse_duration_text(line)
            if "节奏判断" in line:
                m = re.search(r"节奏判断\s*[：:]\s*(紧|中等|松)", line)
                if m:
                    rhythm_label = m.group(1)
            if "爽点大概集中在" in line:
                for m in re.finditer(TS_RANGE_RE, line):
                    start, end = _parse_ts_range(m)
                    if end > start:
                        reward_ranges.append({
                            "start": start,
                            "end": end,
                            "source": "rhythm",
                        })

    derived_source = "explicit"
    if longest_gap_sec is None:
        combined_ranges = reward_ranges or peak_predictions
        longest_gap_sec = _derive_longest_gap_from_ranges(combined_ranges, duration)
        derived_source = "derived"

    return {
        "longest_gap_sec": round(longest_gap_sec, 1),
        "rhythm_label": rhythm_label or "未知",
        "reward_ranges": reward_ranges,
        "gap_source": derived_source,
    }


# ═══════════════════════════════════════════════════
# Heatmap Ground Truth：峰值/冷区/节奏
# ═══════════════════════════════════════════════════

def _get_backtrace_window(duration: float) -> float:
    if duration <= 0:
        return 45
    mins = duration / 60
    if mins < 5:
        return 10
    if mins < 15:
        return 15
    if mins <= 30:
        return 20
    return 25


def _get_tolerance(duration: float) -> float:
    if duration <= 0:
        return 15
    mins = duration / 60
    if mins < 5:
        return 10
    if mins < 15:
        return 15
    if mins <= 30:
        return 20
    return 25


def _classify_curve(heatmap: list[dict], duration: float) -> str:
    if not heatmap or duration <= 0:
        return "unknown"
    values = [h["value"] for h in heatmap]
    first_val = values[0]
    avg_val = sum(values) / len(values)

    skip_n = min(3, len(values) // 5)
    fh_vals_clean = [h["value"] for h in heatmap[skip_n:] if h["start_time"] < duration * 0.5]
    second_half = [h["value"] for h in heatmap if h["start_time"] >= duration * 0.5]
    fh_avg = sum(fh_vals_clean) / len(fh_vals_clean) if fh_vals_clean else 0
    sh_avg = sum(second_half) / len(second_half) if second_half else 0
    peak_count = sum(1 for v in values if v >= 0.15)

    seabed = avg_val < 0.03 and len(values) >= 5 and any(v >= 0.5 for v in values[-5:])
    cliff = first_val > 0.3 and fh_avg < 0.05 and sh_avg < 0.05
    mountain = peak_count >= 8 and sh_avg > fh_avg * 0.6

    if seabed:
        return "seabed"
    if cliff:
        return "cliff"
    if mountain:
        return "mountain"
    return "plain"


def _adaptive_threshold(heatmap: list[dict], view_count: int = 0) -> float:
    if not heatmap:
        return 0.35
    values = sorted(h["value"] for h in heatmap)
    n = len(values)
    p75 = values[int(n * 0.75)]
    p50 = values[int(n * 0.50)]
    avg = sum(values) / n

    if p50 < 0.05:
        std = statistics.stdev(values) if n > 1 else 0
        threshold = max(avg + std, p75 * 0.8, 0.05)
        if view_count >= 1_000_000:
            threshold = max(avg + std * 0.5, p75 * 0.6, 0.03)
    elif p50 < 0.10:
        threshold = max(p75 * 0.85, 0.10)
    else:
        threshold = max(p75 * 0.9, 0.20)

    if view_count >= 10_000_000:
        threshold = min(threshold, 0.18)

    return max(0.03, min(threshold, 0.50))


def _classify_peak(
    peak: dict, idx: int, heatmap: list[dict], duration: float, curve: str,
) -> str:
    t = peak["start_time"]

    if duration > 0 and t > duration * 0.85:
        pre_start = max(0, t - duration * 0.3)
        pre_vals = [
            h["value"] for h in heatmap
            if h["start_time"] >= pre_start and h["end_time"] <= t
        ]
        pre_avg = sum(pre_vals) / len(pre_vals) if pre_vals else 0
        if pre_avg < 0.04:
            return "skip_ending"

    if duration > 0 and t < duration * 0.10 and curve == "cliff":
        return "opening_decay"

    if curve in ("cliff", "seabed") and idx >= 3:
        prev_vals = [heatmap[idx - k]["value"] for k in range(1, 4) if idx - k >= 0]
        if prev_vals and all(v < 0.05 for v in prev_vals):
            return "skip_cliff"

    if idx >= 5:
        cold_run = 0
        for k in range(1, min(idx + 1, 8)):
            if heatmap[idx - k]["value"] < 0.04:
                cold_run += 1
            else:
                break
        if cold_run >= 5:
            return "boredom_skip"

    return "content"


def _merge_adjacent_peaks(peaks: list[dict]) -> list[dict]:
    if not peaks:
        return []
    merged = []
    group = [peaks[0]]
    for p in peaks[1:]:
        if p["start_time"] - group[-1]["end_time"] < 5:
            group.append(p)
        else:
            merged.append({
                "start_time": group[0]["start_time"],
                "end_time": group[-1]["end_time"],
                "value": max(g["value"] for g in group),
            })
            group = [p]
    if group:
        merged.append({
            "start_time": group[0]["start_time"],
            "end_time": group[-1]["end_time"],
            "value": max(g["value"] for g in group),
        })
    return merged


def build_peak_ground_truth(heatmap: list[dict], duration: float, view_count: int) -> dict:
    base_threshold = _adaptive_threshold(heatmap, view_count)
    curve = _classify_curve(heatmap, duration)
    skip_sec = min(30, duration * 0.03) if duration > 0 else 30
    raw_peaks = [h for h in heatmap if h["value"] > base_threshold and h["start_time"] > skip_sec]

    peak_types = []
    for i, p in enumerate(raw_peaks):
        hm_idx = next((j for j, h in enumerate(heatmap) if h is p), i)
        peak_types.append(_classify_peak(p, hm_idx, heatmap, duration, curve))

    content_peaks_raw = [p for p, t in zip(raw_peaks, peak_types) if t == "content"]
    content_peaks = _merge_adjacent_peaks(content_peaks_raw)

    if len(content_peaks) <= 2 and duration > 300 and len(heatmap) >= 10:
        values = sorted(h["value"] for h in heatmap)
        n = len(values)
        p50 = values[n // 2]
        std = statistics.stdev(values) if n > 1 else 0
        fallback_threshold = max(p50 + std * 0.5, 0.03)
        if fallback_threshold < base_threshold:
            base_threshold = fallback_threshold
            raw_peaks = [h for h in heatmap if h["value"] > base_threshold and h["start_time"] > skip_sec]
            peak_types = []
            for i, p in enumerate(raw_peaks):
                hm_idx = next((j for j, h in enumerate(heatmap) if h is p), i)
                peak_types.append(_classify_peak(p, hm_idx, heatmap, duration, curve))
            content_peaks_raw = [p for p, t in zip(raw_peaks, peak_types) if t == "content"]
            content_peaks = _merge_adjacent_peaks(content_peaks_raw)

    dur_min = max(duration / 60.0, 1.0) if duration > 0 else 10.0
    max_peaks = max(8, int(dur_min * 0.8))
    if len(content_peaks) > max_peaks:
        content_peaks = sorted(content_peaks, key=lambda p: p["value"], reverse=True)[:max_peaks]
        content_peaks = sorted(content_peaks, key=lambda p: p["start_time"])

    return {
        "threshold": base_threshold,
        "curve_type": curve,
        "raw_peaks": raw_peaks,
        "content_peaks": content_peaks,
        "num_peaks_skipped": sum(1 for t in peak_types if t != "content"),
    }


def _build_cold_ground_truth(heatmap_points: list[tuple]) -> list:
    return detect_cold_zones(
        heatmap_points,
        low_threshold=0.04,
        window_sec=30.0,
        merge_gap_sec=15.0,
    )


def _longest_cold_gap_sec(heatmap_points: list[tuple]) -> float:
    cold_zones = _build_cold_ground_truth(heatmap_points)
    if not cold_zones:
        return 0.0
    return max((z.end_sec - z.start_sec) for z in cold_zones)


# ═══════════════════════════════════════════════════
# 校准器
# ═══════════════════════════════════════════════════

def calibrate_peaks(
    predictions: list[dict], heatmap: list[dict], duration: float, gt_peak: dict,
) -> dict:
    """爽点预测 F1：自适应阈值 + 伪高峰过滤 + 动态回溯。"""
    tolerance = _get_tolerance(duration)
    bt_window = _get_backtrace_window(duration)
    base_threshold = gt_peak["threshold"]
    content_peaks = gt_peak["content_peaks"]

    hits = []
    for pred in predictions:
        exp_s = max(0, pred["start"] - tolerance)
        exp_e = pred["end"] + tolerance
        max_hm = 0.0
        for h in heatmap:
            if h["start_time"] < exp_e and h["end_time"] > exp_s:
                max_hm = max(max_hm, h["value"])
        forward_hit = max_hm > base_threshold

        backtrace_hm = 0.0
        bt_start = max(0, pred["start"] - bt_window - tolerance)
        bt_end = pred["start"]
        if bt_end > bt_start:
            for h in heatmap:
                if h["start_time"] < bt_end and h["end_time"] > bt_start:
                    backtrace_hm = max(backtrace_hm, h["value"])
        backtrace_hit = backtrace_hm > base_threshold

        hit = forward_hit or backtrace_hit
        hits.append({
            **pred,
            "heatmap_value": round(max_hm, 3),
            "backtrace_value": round(backtrace_hm, 3),
            "hit": hit,
            "hit_type": "forward" if forward_hit else ("backtrace" if backtrace_hit else "miss"),
        })

    hit_rate = sum(1 for h in hits if h["hit"]) / len(hits) if hits else 0.0

    total_weight = 0.0
    covered_weight = 0.0
    for peak in content_peaks:
        weight = peak["value"]
        total_weight += weight
        for pred in predictions:
            exp_s = max(0, pred["start"] - tolerance)
            exp_e = pred["end"] + tolerance
            if peak["start_time"] < exp_e and peak["end_time"] > exp_s:
                covered_weight += weight
                break
            bt_s = max(0, pred["start"] - bt_window - tolerance)
            bt_e = pred["start"]
            if bt_e > bt_s and peak["start_time"] < bt_e and peak["end_time"] > bt_s:
                covered_weight += weight
                break

    coverage = covered_weight / total_weight if total_weight > 0 else 0.0
    f1 = 2 * hit_rate * coverage / (hit_rate + coverage) if (hit_rate + coverage) > 0 else 0.0

    return {
        "num_predictions": len(predictions),
        "num_peaks_content": len(content_peaks),
        "num_peaks_skipped": gt_peak["num_peaks_skipped"],
        "curve_type": gt_peak["curve_type"],
        "threshold": base_threshold,
        "hit_rate": round(hit_rate, 3),
        "coverage": round(coverage, 3),
        "f1": round(f1, 3),
        "hits": hits,
    }


def calibrate_cold_predictions(
    predictions: list[dict], heatmap_points: list[tuple], duration: float,
) -> dict:
    gt_cold = _build_cold_ground_truth(heatmap_points)
    tolerance = _get_tolerance(duration)

    gt_covered = 0
    gt_total = len(gt_cold)
    for zone in gt_cold:
        for pred in predictions:
            ps = max(0, pred["start"] - tolerance)
            pe = pred["end"] + tolerance
            if ps < zone.end_sec and pe > zone.start_sec:
                gt_covered += 1
                break

    pred_hit = 0
    for pred in predictions:
        ps = max(0, pred["start"] - tolerance)
        pe = pred["end"] + tolerance
        for zone in gt_cold:
            if ps < zone.end_sec and pe > zone.start_sec:
                pred_hit += 1
                break

    recall = gt_covered / gt_total if gt_total > 0 else 1.0
    precision = pred_hit / len(predictions) if predictions else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    return {
        "gt_cold_count": gt_total,
        "pred_cold_count": len(predictions),
        "gt_covered": gt_covered,
        "pred_hit": pred_hit,
        "recall": round(recall, 3),
        "precision": round(precision, 3),
        "f1": round(f1, 3),
        "gt_cold_zones": [
            {
                "start": sec_to_mmss(zone.start_sec),
                "end": sec_to_mmss(zone.end_sec),
                "duration_sec": round(zone.end_sec - zone.start_sec, 1),
            }
            for zone in gt_cold
        ],
    }


def calibrate_reward_rhythm(predicted_gap_sec: float, heatmap_points: list[tuple]) -> dict:
    gt_gap_sec = _longest_cold_gap_sec(heatmap_points)
    deviation = abs(predicted_gap_sec - gt_gap_sec)
    baseline = max(30.0, predicted_gap_sec, gt_gap_sec)
    similarity = 1.0 - min(1.0, deviation / baseline)
    return {
        "predicted_gap_sec": round(predicted_gap_sec, 1),
        "gt_gap_sec": round(gt_gap_sec, 1),
        "deviation_sec": round(deviation, 1),
        "similarity": round(similarity, 3),
    }


def calibrate_peak_density(predictions: list[dict], gt_peak: dict, duration: float) -> dict:
    duration_min = max(duration / 60.0, 0.1)
    pred_density = len(predictions) / duration_min
    gt_density = len(gt_peak["content_peaks"]) / duration_min

    if pred_density == 0 and gt_density == 0:
        similarity = 1.0
        raw_ratio = 1.0
    elif pred_density == 0 or gt_density == 0:
        similarity = 0.0
        raw_ratio = 0.0 if gt_density > 0 else 999.0
    else:
        similarity = min(pred_density, gt_density) / max(pred_density, gt_density)
        raw_ratio = pred_density / gt_density

    return {
        "pred_count": len(predictions),
        "gt_count": len(gt_peak["content_peaks"]),
        "pred_density_per_min": round(pred_density, 3),
        "gt_density_per_min": round(gt_density, 3),
        "density_ratio_raw": round(raw_ratio, 3),
        "density_ratio": round(similarity, 3),
    }


# ═══════════════════════════════════════════════════
# 单视频分析
# ═══════════════════════════════════════════════════

def analyze_one(
    vid: str, round_name: str, model: str, system_prompt: str, timeout: int = 300,
) -> dict:
    rdir = TRAINING_DIR / round_name
    meta_path = rdir / f"{vid}.meta.json"
    heatmap_path = rdir / f"{vid}.heatmap.json"
    subs_path = rdir / f"{vid}.subs.txt"

    result: dict = {"vid": vid, "round": round_name, "ts": datetime.now().isoformat(), "pipeline_mode": PIPELINE_MODE}

    model_tag = model.replace("/", "-").replace(" ", "_")
    out_dir = RESULTS_DIR / CACHE_SCOPE / model_tag / round_name
    out_path = out_dir / f"{vid}.story_analysis.json"
    if out_path.exists():
        try:
            cached = json.loads(out_path.read_text("utf-8"))
            cache_ok = (
                cached.get("schema_version") == SCHEMA_VERSION
                and cached.get("model") == model
                and "requested_model" in cached
                and "used_model" in cached
                and "fallback_used" in cached
            )
            if cache_ok:
                result["status"] = "cached"
                result["peak_f1"] = cached.get("peak_f1")
                result["cold_f1"] = cached.get("cold_f1")
                result["rhythm_deviation"] = cached.get("rhythm_deviation")
                result["density_ratio"] = cached.get("density_ratio")
                result["used_model"] = cached.get("used_model", model)
                result["used_endpoint"] = cached.get("used_endpoint", "")
                result["used_candidate_index"] = cached.get("used_candidate_index", 0)
                result["fallback_used"] = cached.get("fallback_used", False)
                result["pipeline_mode"] = cached.get("pipeline_mode", PIPELINE_MODE)
                result["stage_count"] = cached.get("stage_count", 1)
                result["total_stage_tokens"] = cached.get("total_stage_tokens", cached.get("llm_tokens", 0))
                result["merge_mode"] = cached.get("merge_mode", "single-pass")
                result["elapsed"] = cached.get("llm_elapsed")
                return result
        except (json.JSONDecodeError, OSError):
            pass

    for path in (meta_path, heatmap_path, subs_path):
        if not path.exists():
            result["status"] = "missing_files"
            return result

    meta = json.loads(meta_path.read_text("utf-8"))
    hm_data = json.loads(heatmap_path.read_text("utf-8"))
    heatmap = hm_data.get("points", [])
    subs_text = subs_path.read_text("utf-8")

    if not heatmap or not subs_text.strip():
        result["status"] = "empty_data"
        return result

    ctx = build_story_context(meta, vid, subs_text)
    dur = ctx["duration"]
    title = ctx["title"]
    view_count = ctx["view_count"]
    ct = ctx["content_type"]
    start = time.time()
    stage_outputs: dict[str, dict] | None = None
    merge_mode = "single-pass"

    if PIPELINE_MODE in {"split-min", "split-type-a", "split-type-b", "split-type-b-strong", "split-type-b-soft", "split-type-b-soft-v2"}:
        cold_prompt = load_prompt("common_v2_4_cold.md")
        rhythm_prompt = load_prompt("common_v2_4_rhythm.md")
        density_hint = get_density_guidance(dur)

        if PIPELINE_MODE == "split-min":
            peak_prompt = load_prompt("common_v2_4_peak.md")
            stage_specs = {
                "peak": {
                    "system_prompt": peak_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责找爽点和记忆锚点。请尽量抓兑现那一下，别把铺垫过程误判成高潮。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "cold": {
                    "system_prompt": cold_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责找真正危险的冷场和划走区。不要泛化，不要把普通段都算冷场。",
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 逐段爽感地图 3. 冷场预警\n字段名请尽量用：爽感等级 / 触发器 / 严重程度",
                    ),
                },
                "rhythm": {
                    "system_prompt": rhythm_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责判断回报节奏、最长无回报间隔，以及承诺有没有兑现。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 回报节奏诊断 4. 承诺兑现一句话\n字段名请尽量用：最长无明显回报间隔 / 节奏判断",
                    ),
                },
            }
        elif PIPELINE_MODE == "split-type-a":
            peak_flip_prompt = load_prompt("common_v2_4_peak_flip.md")
            peak_weird_prompt = load_prompt("common_v2_4_peak_weird.md")
            peak_payoff_prompt = load_prompt("common_v2_4_peak_payoff.md")
            stage_specs = {
                "peak_flip": {
                    "system_prompt": peak_flip_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓翻车、失控、反差这一路的高峰。重点找突然出事、局面失控、预期被打翻的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "peak_weird": {
                    "system_prompt": peak_weird_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓怪东西、轻禁忌、大场面冲击这一路的高峰。重点找第一眼就让孩子觉得离谱、刺激、想继续看的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "peak_payoff": {
                    "system_prompt": peak_payoff_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓答案揭晓、结果兑现、金句梗、可传播瞬间这一路的高峰。重点找问题被回答、结果落地、能被模仿复述的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "cold": {
                    "system_prompt": cold_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责找真正危险的冷场和划走区。不要泛化，不要把普通段都算冷场。",
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 逐段爽感地图 3. 冷场预警\n字段名请尽量用：爽感等级 / 触发器 / 严重程度",
                    ),
                },
                "rhythm": {
                    "system_prompt": rhythm_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责判断回报节奏、最长无回报间隔，以及承诺有没有兑现。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 回报节奏诊断 4. 承诺兑现一句话\n字段名请尽量用：最长无明显回报间隔 / 节奏判断",
                    ),
                },
            }
        else:
            strong_mode = PIPELINE_MODE == "split-type-b-strong"
            soft_mode = PIPELINE_MODE in {"split-type-b-soft", "split-type-b-soft-v2"}
            peak_flip_prompt = load_prompt("common_v2_4_peak_flip_strong.md" if strong_mode else ("common_v2_4_peak_flip_soft.md" if soft_mode else "common_v2_4_peak_flip.md"))
            peak_taboo_prompt = load_prompt("common_v2_4_peak_taboo_strong.md" if strong_mode else ("common_v2_4_peak_taboo_soft.md" if soft_mode else "common_v2_4_peak_taboo.md"))
            peak_spectacle_prompt = load_prompt("common_v2_4_peak_spectacle_strong.md" if strong_mode else ("common_v2_4_peak_spectacle_soft.md" if soft_mode else "common_v2_4_peak_spectacle.md"))
            peak_payoff_prompt = load_prompt("common_v2_4_peak_payoff_strong.md" if strong_mode else ("common_v2_4_peak_payoff_soft.md" if soft_mode else "common_v2_4_peak_payoff.md"))
            stage_specs = {
                "peak_flip": {
                    "system_prompt": peak_flip_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓翻车、失控、反差这一路的高峰。重点找突然出事、局面失控、预期被打翻的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "peak_taboo": {
                    "system_prompt": peak_taboo_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓猎奇、怪东西、轻禁忌、羞耻尴尬这一路的高峰。重点找孩子会偷看、会觉得怪、会觉得离谱的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "peak_spectacle": {
                    "system_prompt": peak_spectacle_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓爆炸、巨物、灾难、变身、超能力这一路的大场面高峰。重点找画面真的升级、真的震一下的那一刻。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "peak_payoff": {
                    "system_prompt": peak_payoff_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责抓答案揭晓、结果兑现、金句梗、可传播瞬间这一路的高峰。重点找问题被回答、结果落地、能被模仿复述的那一下。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 逐段爽感地图 4. 记忆锚点\n字段名请尽量用：爽感等级 / 触发器 / 锚点类型 / 置信度",
                    ),
                },
                "cold": {
                    "system_prompt": cold_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责找真正危险的冷场和划走区。不要泛化，不要把普通段都算冷场。",
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 逐段爽感地图 3. 冷场预警\n字段名请尽量用：爽感等级 / 触发器 / 严重程度",
                    ),
                },
                "rhythm": {
                    "system_prompt": rhythm_prompt,
                    "user_msg": build_stage_user_message(
                        ctx,
                        "你只负责判断回报节奏、最长无回报间隔，以及承诺有没有兑现。" + density_hint,
                        "\n## 输出提醒\n请只输出：1. 目标观众判断 2. 一句话这集到底在卖什么 3. 回报节奏诊断 4. 承诺兑现一句话\n字段名请尽量用：最长无明显回报间隔 / 节奏判断",
                    ),
                },
            }

        stage_workers = min(len(stage_specs), MAX_WORKERS)
        with ThreadPoolExecutor(max_workers=stage_workers) as stage_pool:
            future_map = {
                stage_pool.submit(
                    run_specialist_stage,
                    stage_key,
                    model,
                    spec["system_prompt"],
                    spec["user_msg"],
                    timeout,
                ): stage_key
                for stage_key, spec in stage_specs.items()
            }
            stage_outputs = {}
            for future in as_completed(future_map):
                stage_key = future_map[future]
                stage_outputs[stage_key] = future.result()

        failed_stage = next((s for s in stage_outputs.values() if s.get("status") != "ok"), None)
        if failed_stage:
            result["status"] = "llm_fail"
            result["error"] = f"split stage failed: {failed_stage.get('stage')} / {failed_stage.get('error','unknown')}"[:200]
            result["stage_outputs"] = stage_outputs
            return result

        content = merge_split_outputs(stage_outputs, PIPELINE_MODE)
        result["llm_elapsed"] = round(sum(float((s or {}).get("llm_elapsed") or 0) for s in stage_outputs.values()), 1)
        result["llm_tokens"] = int(sum(int((s or {}).get("llm_tokens") or 0) for s in stage_outputs.values()))
        result["requested_model"] = model
        result["used_model"] = model
        result["used_endpoint"] = ""
        result["used_candidate_index"] = 0
        result["fallback_used"] = any(bool((s or {}).get("fallback_used")) for s in stage_outputs.values())
        result["stage_outputs"] = stage_outputs
        result["stage_count"] = len(stage_outputs)
        result["total_stage_tokens"] = result["llm_tokens"]
        result["merge_mode"] = "python-rule-merge"
        used_models = [str((s or {}).get("used_model") or model) for s in stage_outputs.values()]
        result["used_model"] = "|".join(sorted(set(used_models)))
        merge_mode = "python-rule-merge"
    else:
        user_msg = build_single_user_message(ctx)
        try:
            content, elapsed, usage = call_llm_with_budget(
                model,
                system_prompt,
                user_msg,
                max_tokens=8000,
                temperature=DEFAULT_TEMPERATURE,
                timeout=timeout,
            )
            result["llm_elapsed"] = round(elapsed, 1)
            result["llm_tokens"] = usage.get("total_tokens", 0)
            result["requested_model"] = model
            result["used_model"] = str(usage.get("_used_model") or model)
            result["used_endpoint"] = str(usage.get("_used_endpoint") or "")
            result["used_candidate_index"] = int(usage.get("_candidate_index") or 0)
            result["fallback_used"] = result["used_model"] != model or result["used_candidate_index"] > 0
            result["stage_count"] = 1
            result["total_stage_tokens"] = result["llm_tokens"]
            result["merge_mode"] = "single-pass"
        except Exception as e:
            result["status"] = "llm_fail"
            result["error"] = str(e)[:200]
            return result

    peak_predictions = extract_peak_predictions_by_stage(stage_outputs, PIPELINE_MODE) if stage_outputs else extract_peak_predictions(content)
    cold_predictions = extract_cold_predictions(content)
    rhythm_info = extract_reward_rhythm(content, dur, peak_predictions)

    heatmap_points = [(h["start_time"], h["end_time"], h["value"]) for h in heatmap]
    gt_peak = build_peak_ground_truth(heatmap, dur, view_count)

    peak_cal = calibrate_peaks(peak_predictions, heatmap, dur, gt_peak)
    cold_cal = calibrate_cold_predictions(cold_predictions, heatmap_points, dur)
    rhythm_cal = calibrate_reward_rhythm(rhythm_info["longest_gap_sec"], heatmap_points)
    density_cal = calibrate_peak_density(peak_predictions, gt_peak, dur)

    status = "ok"
    if not peak_predictions and not cold_predictions:
        status = "format_weak"

    detail = {
        "schema_version": SCHEMA_VERSION,
        "vid": vid,
        "model": model,
        "requested_model": model,
        "used_model": result.get("used_model", model),
        "used_endpoint": result.get("used_endpoint", ""),
        "used_candidate_index": result.get("used_candidate_index", 0),
        "fallback_used": result.get("fallback_used", False),
        "round": round_name,
        "title": title,
        "duration": dur,
        "view_count": view_count,
        "content_type": ct.type_code,
        "content_type_name": ct.type_name,
        "content_sub_tag": ct.sub_tag,
        "content_type_confidence": ct.confidence,
        "cache_scope": CACHE_SCOPE,
        "pipeline_mode": PIPELINE_MODE,
        "stage_count": result.get("stage_count", 1),
        "total_stage_tokens": result.get("total_stage_tokens", result.get("llm_tokens", 0)),
        "merge_mode": result.get("merge_mode", merge_mode),
        "status": status,
        "peak_f1": peak_cal["f1"],
        "peak_hit_rate": peak_cal["hit_rate"],
        "peak_coverage": peak_cal["coverage"],
        "peak_detail": peak_cal,
        "cold_f1": cold_cal["f1"],
        "cold_recall": cold_cal["recall"],
        "cold_precision": cold_cal["precision"],
        "cold_detail": cold_cal,
        "rhythm_deviation": rhythm_cal["deviation_sec"],
        "rhythm_similarity": rhythm_cal["similarity"],
        "rhythm_detail": {
            **rhythm_info,
            **rhythm_cal,
        },
        "density_ratio": density_cal["density_ratio"],
        "density_detail": density_cal,
        "parse_stats": {
            "peak_predictions": len(peak_predictions),
            "cold_predictions": len(cold_predictions),
            "predicted_gap_sec": rhythm_info["longest_gap_sec"],
            "gap_source": rhythm_info["gap_source"],
        },
        "peak_predictions": peak_predictions,
        "cold_predictions": cold_predictions,
        "llm_elapsed": result.get("llm_elapsed"),
        "llm_tokens": result.get("llm_tokens"),
        "stage_outputs": result.get("stage_outputs"),
        "llm_output": content[:6000],
        "ts": datetime.now().isoformat(),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(out_path, detail)

    result["status"] = status
    result["peak_f1"] = peak_cal["f1"]
    result["cold_f1"] = cold_cal["f1"]
    result["rhythm_deviation"] = rhythm_cal["deviation_sec"]
    result["density_ratio"] = density_cal["density_ratio"]
    result["pipeline_mode"] = PIPELINE_MODE
    result["elapsed"] = round(time.time() - start, 1)
    return result


# ═══════════════════════════════════════════════════
# 批量运行与汇总
# ═══════════════════════════════════════════════════

def run_batch(
    videos: list[dict], model: str, system_prompt: str,
    workers: int = DEFAULT_WORKERS, timeout: int = MIN_TIMEOUT,
) -> list[dict]:
    workers = normalize_workers(workers)
    timeout = normalize_timeout(timeout)
    total = len(videos)
    results: list[dict] = []
    done = 0

    print(f"\n{'═' * 60}")
    print(f"  编剧爽感训练: {total} 个视频, 模型={model}, {workers} 线程")
    print(f"{'═' * 60}\n")

    pool = ThreadPoolExecutor(max_workers=workers)
    analyze_fn = analyze_one
    futures = {
        pool.submit(analyze_fn, v["vid"], v["round"], model, system_prompt, timeout): v
        for v in videos
    }

    per_item_deadline = timeout + 60
    deadline = time.time() + total * per_item_deadline / max(workers, 1) + 120

    for future in as_completed(futures, timeout=max(deadline - time.time(), 60)):
        v = futures[future]
        done += 1
        try:
            st = future.result(timeout=10)
        except Exception as e:
            st = {
                "vid": v["vid"],
                "round": v["round"],
                "status": "exception",
                "error": str(e)[:200],
            }
        results.append(st)

        print(
            f"  [{done}/{total}] {v['vid']}  status={st.get('status', '?')}  "
            f"Peak_F1={st.get('peak_f1', '-')}  Cold_F1={st.get('cold_f1', '-')}  "
            f"GapΔ={st.get('rhythm_deviation', '-')}s  Density={st.get('density_ratio', '-')}",
            flush=True,
        )

    for future, v in futures.items():
        if future not in {f for f in futures if future.done()}:
            future.cancel()
    pool.shutdown(wait=False)

    if done < total:
        print(f"  ⚠ {total - done} 个任务超时未完成", flush=True)

    print(f"\n  分析完成: {done}/{total}\n")
    return results


def _count_statuses(results: list[dict]) -> dict[str, int]:
    dist: dict[str, int] = {}
    for r in results:
        status = r.get("status", "unknown")
        dist[status] = dist.get(status, 0) + 1
    return dist


def build_summary(results: list[dict], model: str, prompt_ver: str, benchmark_meta: dict | None = None) -> dict:
    ok = [r for r in results if r.get("peak_f1") is not None]
    pipeline_mode = str(results[0].get("pipeline_mode") or PIPELINE_MODE) if results else PIPELINE_MODE

    def _avg(key: str) -> float:
        vals = [r[key] for r in ok if r.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else 0.0

    peak_f1s = [r["peak_f1"] for r in ok]

    return {
        "schema_version": SCHEMA_VERSION,
        "model": model,
        "prompt_version": prompt_ver,
        "pipeline_mode": pipeline_mode,
        "total": len(results),
        "analyzed": len(ok),
        "avg_peak_f1": _avg("peak_f1"),
        "avg_cold_f1": _avg("cold_f1"),
        "avg_rhythm_deviation": _avg("rhythm_deviation"),
        "avg_density_ratio": _avg("density_ratio"),
        "peak_f1_distribution": {
            ">=0.8": sum(1 for f in peak_f1s if f >= 0.8),
            "0.6-0.8": sum(1 for f in peak_f1s if 0.6 <= f < 0.8),
            "0.4-0.6": sum(1 for f in peak_f1s if 0.4 <= f < 0.6),
            "0.2-0.4": sum(1 for f in peak_f1s if 0.2 <= f < 0.4),
            "<0.2": sum(1 for f in peak_f1s if f < 0.2),
        },
        "status_distribution": _count_statuses(results),
        "benchmark_name": (benchmark_meta or {}).get("name", ""),
        "benchmark_hash": (benchmark_meta or {}).get("sample_hash", ""),
        "benchmark_size": (benchmark_meta or {}).get("sample_size", 0),
        "avg_stage_count": round(sum(float(r.get("stage_count") or 1) for r in ok) / len(ok), 2) if ok else 0,
        "total_stage_tokens": round(sum(float(r.get("total_stage_tokens") or r.get("llm_tokens") or 0) for r in results), 3),
        "merge_modes": sorted({str(r.get("merge_mode") or "single-pass") for r in results}),
        "ts": datetime.now().isoformat(),
    }


def print_summary(summary: dict):
    print(f"\n{'═' * 60}")
    print("  编剧爽感训练汇总")
    print(f"{'═' * 60}")
    print(f"  模型: {summary['model']}")
    print(f"  Prompt: {summary['prompt_version']}")
    if summary.get('benchmark_name'):
        print(f"  Benchmark: {summary['benchmark_name']} ({summary.get('benchmark_hash','')})")
    print(f"  分析完成: {summary['analyzed']}/{summary['total']}")
    print("  ── 爽点预测 ──")
    print(f"    平均 F1:         {summary['avg_peak_f1']:.1%}")
    print(f"    F1 分布:         {summary['peak_f1_distribution']}")
    print("  ── 冷场预测 ──")
    print(f"    平均 F1:         {summary['avg_cold_f1']:.1%}")
    print("  ── 回报节奏 ──")
    print(f"    平均偏差:        {fmt_gap(summary['avg_rhythm_deviation'])}")
    print("  ── 爽感密度 ──")
    print(f"    平均匹配比:      {summary['avg_density_ratio']:.1%}")
    print(f"  状态分布: {summary['status_distribution']}")
    print(f"{'═' * 60}\n")


# ═══════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="编剧训练（从剧本分析转为爽感预测）")
    parser.add_argument("--model", type=str, default="", help="LLM 模型 (默认取 model-settings 的第一个)")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发线程数（默认3，建议 2-3；会按模型来源自动收口）")
    parser.add_argument("--round", type=str, help="只跑指定 round")
    parser.add_argument("--sample", type=int, help="随机抽样 N 个")
    parser.add_argument("--prompt-version", type=str, default="v2-peak", help="标记 prompt 版本")
    parser.add_argument("--timeout", type=int, default=MIN_TIMEOUT, help="LLM 超时秒数（默认300）")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新分析")
    parser.add_argument("--common-file", type=str, default="common.md", help="使用的 common prompt 文件名")
    parser.add_argument("--benchmark-file", type=str, default="", help="固定 benchmark 样本文件（json）")
    parser.add_argument("--enable-type-routing", action="store_true", help="启用分型注入（默认关闭，便于公平重跑对比）")
    parser.add_argument("--pipeline-mode", type=str, default="single", choices=["single", "split-min", "split-type-a", "split-type-b", "split-type-b-strong", "split-type-b-soft", "split-type-b-soft-v2"], help="分析流水线模式")
    parser.add_argument("--max-inflight-llm", type=int, default=DEFAULT_MAX_INFLIGHT_LLM, help="LLM 总并发预算（跨所有阶段共享，默认3；会按模型来源自动收口）")
    args = parser.parse_args()

    model = args.model.strip() or "Gemini-3-Flash"
    requested_workers = args.workers
    requested_inflight = args.max_inflight_llm
    args.workers = normalize_workers(args.workers, [model])
    args.timeout = normalize_timeout(args.timeout)
    args.max_inflight_llm = normalize_inflight_budget(args.max_inflight_llm, [model])
    if requested_workers != args.workers:
        print(f"  并发已调整为 {args.workers}（请求={requested_workers}，已按模型来源与脚本上限收口）")
    if requested_inflight != args.max_inflight_llm:
        print(f"  LLM并发预算已调整为 {args.max_inflight_llm}（请求={requested_inflight}，已按模型来源与脚本上限收口）")

    global ENABLE_TYPE_ROUTING, CACHE_SCOPE, PIPELINE_MODE
    ENABLE_TYPE_ROUTING = bool(args.enable_type_routing)
    PIPELINE_MODE = args.pipeline_mode
    configure_llm_budget(args.max_inflight_llm)

    ready = json.loads(READY_PATH.read_text("utf-8"))
    MIN_DURATION = 300
    videos = [
        v for v in ready["videos"]
        if v["has_heatmap"] and v["has_subs"] and v.get("duration", 0) >= MIN_DURATION
    ]

    pre_filter = len(videos)
    videos = [
        v for v in videos
        if classify_video(v.get("title", ""), v.get("channel", "")).type_code != "X"
    ]
    if len(videos) < pre_filter:
        print(f"  排除非目标类型: {pre_filter - len(videos)} 个（儿歌/ASMR/纯画面）")

    if args.round:
        videos = [v for v in videos if v["round"] == args.round]

    benchmark_meta = None
    if args.benchmark_file:
        benchmark_path = Path(args.benchmark_file)
        if not benchmark_path.is_absolute():
            benchmark_path = BASE_DIR / args.benchmark_file
        benchmark_meta = json.loads(benchmark_path.read_text("utf-8"))
        bench_items = {(item["vid"], item["round"]) for item in benchmark_meta.get("sample_items", [])}
        videos = [v for v in videos if (v["vid"], v["round"]) in bench_items]
    elif args.sample and args.sample < len(videos):
        videos = random.sample(videos, args.sample)

    common_stem = Path(args.common_file).stem
    bench_tag = benchmark_meta.get('sample_hash', 'random') if benchmark_meta else 'random'
    CACHE_SCOPE = f"{args.prompt_version}__{args.pipeline_mode}__{common_stem}__{'typed' if ENABLE_TYPE_ROUTING else 'plain'}__{bench_tag}"

    if args.force:
        model_tag = model.replace("/", "-").replace(" ", "_")
        for v in videos:
            cache_path = RESULTS_DIR / CACHE_SCOPE / model_tag / v["round"] / f"{v['vid']}.story_analysis.json"
            cache_path.unlink(missing_ok=True)

    if not videos:
        print("  没有可分析的视频（需要同时有 heatmap + 字幕）")
        return

    print(f"  可分析视频: {len(videos)} (有 heatmap + 字幕)")
    print(f"  模型: {model}")
    print(f"  Prompt: {args.prompt_version}")
    print(f"  Pipeline: {args.pipeline_mode}")
    print(f"  LLM并发预算: {args.max_inflight_llm}")
    if benchmark_meta:
        print(f"  Benchmark: {benchmark_meta.get('name','')} ({benchmark_meta.get('sample_hash','')})")

    system_prompt = load_prompt(args.common_file)
    t0 = time.time()
    results = run_batch(videos, model, system_prompt, args.workers, args.timeout)
    wall = round(time.time() - t0, 1)

    summary = build_summary(results, model, args.prompt_version, benchmark_meta)
    print_summary(summary)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    summary_path = RESULTS_DIR / f"story_summary_{args.prompt_version}_{ts_tag}.json"
    detail_path = RESULTS_DIR / f"story_detail_{args.prompt_version}_{ts_tag}.json"

    _atomic_write_json(summary_path, summary)
    _atomic_write_json(detail_path, results)
    manifest_path, manifest = write_story_compare_manifest()

    print(f"  汇总: {summary_path}")
    print(f"  详情: {detail_path}")
    print(f"  Manifest: {manifest_path} (runs={manifest.get('run_count', 0)})")
    print(f"  总耗时: {wall}s")


if __name__ == "__main__":
    main()
