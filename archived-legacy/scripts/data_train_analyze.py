#!/usr/bin/env python3
"""
data_train_analyze.py — step1_data 数据分析师训练：
LLM 纯看 heatmap 数据做留存/冷区/热门片段分析，与客观计算结果对比评分。

用法：
  python3 scripts/data_train_analyze.py                          # 全量
  python3 scripts/data_train_analyze.py --model gpt-5.4          # 指定模型
  python3 scripts/data_train_analyze.py --workers 4              # 并发
  python3 scripts/data_train_analyze.py --sample 10              # 抽样
  python3 scripts/data_train_analyze.py --force                  # 忽略缓存

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `max_tokens=8000`、`timeout=300`，并发会按模型来源自动收口
"""
from __future__ import annotations

import argparse
import json
import re
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat, get_models, clamp_llm_workers
from lib.heatmap import (
    load_heatmap_points, build_heatmap_summary,
    detect_cold_zones, sec_to_mmss,
)
from lib.anchor_scores import compute_anchor_scores, format_anchor_scores

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
READY_PATH = TRAINING_DIR / "training_ready.json"
PROMPT_DIR = BASE_DIR / "prompts" / "step1_data"
RESULTS_DIR = TRAINING_DIR / "analysis_data"

sys.stdout.reconfigure(line_buffering=True)

DEFAULT_WORKERS = 3
MAX_WORKERS = 6
MIN_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3


def normalize_workers(requested: int, models: list[str] | None = None) -> int:
    base = max(1, min(int(requested or DEFAULT_WORKERS), MAX_WORKERS))
    return clamp_llm_workers(base, models or [])


def normalize_timeout(requested: int) -> int:
    return max(MIN_TIMEOUT, int(requested or MIN_TIMEOUT))


_VISUAL_PATTERNS = [
    r'learn\s*color', r'learn\s*fruit', r'learn\s*shape', r'learn\s*number',
    r'learning\s*color', r'learning\s*video\s*for\s*toddler',
    r'nursery\s*rhyme', r'cocomelon', r'baby\s*shark',
    r'coloring', r'drawing', r'mewarnai',
    r'aprenda\s*forma', r'aprenda\s*color',
    r'toddler', r'for\s*kids.*color',
    r'transformer\s*toy', r'toy\s*learning',
    r'popsicle', r'color\s*song', r'wheels\s*on\s*the\s*bus',
    r'magnetic\s*ga', r'fun\s*videos?\s*for\s*kid',
    r'boo\s*boo\s*moment', r'd\s*billion',
    r'jingle\s*play', r'monkey\s*baby',
    r'play\s*doh', r'modelling\s*cla',
    r'sesame\s*street', r'paw\s*patrol', r'peppa\s*pig',
]


def _should_exclude(v: dict) -> bool:
    """标准化过滤：短视频 / 字幕不足 / 纯视觉内容。"""
    dur = v.get('duration', 0)
    subs = v.get('subs_chars', 0)
    if dur < 300:
        return True
    if subs < 500:
        return True
    if not v.get('has_subs'):
        return True
    title = v.get('title', '').lower()
    for pat in _VISUAL_PATTERNS:
        if re.search(pat, title, re.IGNORECASE):
            return True
    return False


def _atomic_write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(mode="w", suffix=".json", dir=path.parent, delete=False)
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except Exception:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def load_prompt(version: str = "v1") -> str:
    if version.startswith("v3"):
        common_path = PROMPT_DIR / "common_v3.md"
    elif version.startswith("v2"):
        common_path = PROMPT_DIR / "common_v2.md"
    else:
        common_path = PROMPT_DIR / "common.md"
    if not common_path.exists():
        raise FileNotFoundError(f"找不到 {common_path}")
    return common_path.read_text("utf-8")


def render_prompt(template: str, hm_points, meta: dict, gt: dict) -> str:
    """用每个视频的实际数据渲染 prompt 模板变量。"""

    # ── curve_rules: 量化判定标准（静态，但写清阈值） ──
    curve_rules = (
        "按以下优先级依次判定（命中即停）：\n\n"
        "1. **海底型(seabed)**：全片平均互动值 < 0.03，但结尾 5 个点中有 ≥ 0.5 的\n"
        "   → 全程几乎没人看，少数人跳到结尾\n\n"
        "2. **悬崖型(cliff)**：前半段均值（排除开头 3 个点） < 0.05 **且** 后半段均值 < 0.05\n"
        "   → 开头就跑了，后面也没回来，全程低迷\n"
        "   → ⚠️ 悬崖型极罕见（<5%的视频），请先核实以下两个数字：\n"
        "     - 输入数据中的「前半段平均」是否 < 0.05？\n"
        "     - 输入数据中的「后半段平均」是否 < 0.05？\n"
        "   → 如果任一 ≥ 0.05，就**不是悬崖型**，请跳到下一条\n"
        "   → 常见误判：存活率低（10-20%）≠ 悬崖型，YouTube上大多数视频存活率都在这个范围\n\n"
        "3. **山脉型(mountain)**：需要**同时满足两个条件**：\n"
        "   - 条件A：高互动峰（value ≥ 0.15）数量 ≥ 8 个\n"
        "   - 条件B：后半段均值 > 前半段均值（排除开头） × 0.6\n"
        "   → 两个条件缺一不可。只有峰值多但后段崩了 = 不是山脉型\n\n"
        "4. **平原型(plain)**：以上都不满足\n"
        "   → 中规中矩，没有明显的峰谷特征\n"
        "   → 注意：平原型是最常见的类型（约60%的视频），如果你不确定，选平原型通常是对的"
    )

    # ── cold_hint: 基于该视频数据的冷区提示 ──
    avg_val = gt.get("avg_val", 0)
    cold_count = gt.get("cold_zone_count", 0)
    cold_sec = gt.get("cold_sec", 0)
    duration = gt.get("duration", 0)
    cold_ratio_pct = round(gt.get("cold_ratio", 0) * 100, 1)

    cold_hint = (
        f"该视频的全片平均互动值为 {avg_val:.3f}。\n"
        f"冷区判定阈值 = 0.04（固定值），仅当连续 ≥ 30 秒低于此阈值才计为冷区。\n"
        f"请注意：0.04-0.10 范围的段落是'偏低'但**不是冷区**。"
    )

    # ── anchor_hint: 锚点分上下文 ──
    d2 = gt.get("anchor_d2", 6)
    d4 = gt.get("anchor_d4", 6)
    d5 = gt.get("anchor_d5", 6)
    first_val = gt.get("first_val", 1.0)
    survival = gt.get("survival_rate", 0)
    rebound = gt.get("rebound_rate", 0)

    anchor_hint = (
        f"预计算锚点分（置信度中等，你可以调整 ±2 分）：\n"
        f"- 前15秒钩子(d2) = {d2}（基于 first_val={first_val:.2f}）\n"
        f"- 情绪拉扯×承诺兑现(d4) = {d4}（基于曲线类型={gt.get('curve_type','?')}，"
        f"存活率={survival:.0%}，回弹率={rebound:.0%}）\n"
        f"- 每分钟回报密度(d5) = {d5}（基于冷区占比={cold_ratio_pct}%，"
        f"高峰数={gt.get('peak_count',0)}）\n\n"
        f"校验参考：如果你的曲线诊断和冷区分析与上述数据一致，锚点分无需大幅调整。"
    )

    # ── cardinality_hint: 高基数/低基数判断引导 ──
    view_count = meta.get("view_count", 0) or 0
    if view_count >= 10_000_000:
        cardinality_hint = (
            f"该视频播放量 {view_count:,}（> 10M），属于**高基数视频**。\n"
            f"注意：\n"
            f"- YouTube 归一化导致 first_val ≈ 1.0，后面的'衰减'被放大了\n"
            f"- 中段绝对互动值 0.10-0.20 在高基数视频中是正常的\n"
            f"- 冷区判定标准不变（仍然是 < 0.04 连续 30s），但对结果要更宽容\n"
            f"- 重点看**后段是否有回弹**，而不是前半段衰减了多少"
        )
    elif view_count < 1_000_000:
        cardinality_hint = (
            f"该视频播放量 {view_count:,}（< 1M），属于**低基数视频**。\n"
            f"注意：\n"
            f"- 热力图样本量小，峰值可能有噪声\n"
            f"- 如果整体互动值偏低，可能是分发问题而非内容问题"
        )
    else:
        cardinality_hint = (
            f"该视频播放量 {view_count:,}（1M-10M），属于中等规模。\n"
            f"热力图数据可信度较高，按正常标准分析即可。"
        )

    rendered = template
    rendered = rendered.replace("{{curve_rules}}", curve_rules)
    rendered = rendered.replace("{{cold_hint}}", cold_hint)
    rendered = rendered.replace("{{anchor_hint}}", anchor_hint)
    rendered = rendered.replace("{{cardinality_hint}}", cardinality_hint)

    return rendered


# ── 客观 Ground Truth 计算 ──────────────────────

def compute_ground_truth(heatmap_points, meta: dict) -> dict:
    """用 Python 客观计算 ground truth，供对比。"""
    if not heatmap_points:
        return {"valid": False}

    values = [v for _, _, v in heatmap_points]
    first_val = values[0]
    avg_val = sum(values) / len(values)
    total_duration = max((end for _, end, _ in heatmap_points), default=0.0)
    view_count = meta.get("view_count", 0)

    # 曲线分类（排除首3个点对前半均值的干扰，因为首点永远=1.0）
    skip_n = min(3, len(heatmap_points) // 5)
    fh_vals_clean = [v for s, _, v in heatmap_points[skip_n:] if s < total_duration * 0.5]
    first_half_vals = [v for s, _, v in heatmap_points if s < total_duration * 0.5]
    second_half_vals = [v for s, _, v in heatmap_points if s >= total_duration * 0.5]
    fh_avg = sum(first_half_vals) / len(first_half_vals) if first_half_vals else 0
    fh_avg_clean = sum(fh_vals_clean) / len(fh_vals_clean) if fh_vals_clean else 0
    sh_avg = sum(second_half_vals) / len(second_half_vals) if second_half_vals else 0
    peak_count = sum(1 for v in values if v >= 0.15)

    seabed = avg_val < 0.03 and len(values) >= 5 and any(v >= 0.5 for v in values[-5:])
    cliff = first_val > 0.3 and fh_avg_clean < 0.05 and sh_avg < 0.05
    mountain = peak_count >= 8 and sh_avg > fh_avg_clean * 0.6

    if seabed:
        curve = "seabed"
    elif cliff:
        curve = "cliff"
    elif mountain:
        curve = "mountain"
    else:
        curve = "plain"

    # 冷区（与 prompt 和用户消息一致：merge_gap_sec=15.0）
    cold_zones = detect_cold_zones(heatmap_points, low_threshold=0.04, window_sec=30.0, merge_gap_sec=15.0)
    cold_sec = sum(z.end_sec - z.start_sec for z in cold_zones)
    cold_ratio = cold_sec / total_duration if total_duration > 0 else 0

    # 存活率
    survival = fh_avg / first_val if first_val > 0 else 0

    # 后段回弹
    mid_vals = [v for s, _, v in heatmap_points if total_duration * 0.3 <= s < total_duration * 0.7]
    last_q_vals = [v for s, _, v in heatmap_points if s >= total_duration * 0.75]
    mid_avg = sum(mid_vals) / len(mid_vals) if mid_vals else 0
    last_q_avg = sum(last_q_vals) / len(last_q_vals) if last_q_vals else 0
    rebound = last_q_avg / mid_avg if mid_avg > 0 else 0

    # 热门片段 top8
    hot_segments = sorted(heatmap_points, key=lambda x: x[2], reverse=True)[:8]

    # 伪高峰检测（简化版）
    peak_types = []
    for s, e, v in hot_segments:
        if v < 0.15:
            peak_types.append("low")
            continue
        t = s
        if total_duration > 0 and t > total_duration * 0.85:
            pre_vals = [h[2] for h in heatmap_points if h[0] >= max(0, t - total_duration * 0.3) and h[1] <= t]
            if pre_vals and sum(pre_vals) / len(pre_vals) < 0.04:
                peak_types.append("skip_ending")
                continue
        idx = next((i for i, h in enumerate(heatmap_points) if h[0] == s), -1)
        if idx >= 5:
            cold_run = sum(1 for k in range(1, min(idx + 1, 8)) if heatmap_points[idx - k][2] < 0.04)
            if cold_run >= 5:
                peak_types.append("boredom_skip")
                continue
        peak_types.append("content")

    # 锚点分（直接基于 heatmap 数据计算，不走文件加载）
    if first_val >= 0.80:
        d2 = 9.0
    elif first_val >= 0.50:
        d2 = 7.0
    elif first_val >= 0.30:
        d2 = 5.5
    else:
        d2 = 4.0

    if seabed:
        d4 = 4.0
    elif cliff:
        d4 = 5.0
    elif mountain:
        d4 = 8.0
    else:
        d4 = 6.0

    if cold_ratio < 0.05:
        d5 = 9.0
    elif cold_ratio < 0.15:
        d5 = 7.0
    elif cold_ratio < 0.30:
        d5 = 5.5
    else:
        d5 = 4.0

    if view_count >= 50_000_000:
        d5 = min(d5 + 1.0, 9.0)
    elif view_count >= 10_000_000:
        d5 = min(d5 + 0.5, 9.0)

    return {
        "valid": True,
        "curve_type": curve,
        "cold_zone_count": len(cold_zones),
        "cold_sec": round(cold_sec),
        "cold_ratio": round(cold_ratio, 3),
        "survival_rate": round(survival, 3),
        "rebound_rate": round(rebound, 3),
        "peak_count": peak_count,
        "hot_segments": [
            {"time": f"{sec_to_mmss(s)}-{sec_to_mmss(e)}", "value": round(v, 3), "type": t}
            for (s, e, v), t in zip(hot_segments, peak_types)
        ],
        "anchor_d2": d2,
        "anchor_d4": d4,
        "anchor_d5": d5,
        "duration": total_duration,
        "view_count": view_count,
        "first_val": round(first_val, 3),
        "avg_val": round(avg_val, 4),
    }


# ── LLM 输出解析 ──────────────────────────────

CURVE_MAP = {
    "山脉": "mountain", "mountain": "mountain",
    "悬崖": "cliff", "cliff": "cliff",
    "海底": "seabed", "seabed": "seabed",
    "平原": "plain", "plain": "plain",
}


def parse_llm_curve(text: str) -> str:
    """从 LLM 输出中提取曲线类型。优先匹配结构化输出，避免推理过程中的误匹配。"""
    # 优先级1: 匹配"曲线类型：【XXX型】"格式
    m = re.search(r'曲线类型[：:]\s*【([^】]+?)型?】', text)
    if m:
        inner = m.group(1).strip()
        for pattern, label in CURVE_MAP.items():
            if pattern in inner:
                return label

    # 优先级2: 匹配"曲线类型：XXX型"（无方括号）
    m = re.search(r'曲线类型[：:]\s*\**\s*([^\n（(]{1,10}?)型', text)
    if m:
        inner = m.group(1).strip().strip("*")
        for pattern, label in CURVE_MAP.items():
            if pattern in inner:
                return label

    # 优先级3: 匹配英文 "curve_type": "xxx" 或 type: xxx
    m = re.search(r'(?:curve.?type|类型)[：:=]\s*\**\s*(mountain|cliff|seabed|plain)', text, re.IGNORECASE)
    if m:
        return CURVE_MAP.get(m.group(1).lower(), "unknown")

    # 最后兜底: 全文搜索（保留旧逻辑）
    for pattern, label in CURVE_MAP.items():
        if pattern in text.lower():
            return label
    return "unknown"


def parse_llm_cold_count(text: str) -> int:
    """从 LLM 输出中提取冷区数量。"""
    # 精确匹配"X 个冷区"或"冷区 X 个"
    m = re.search(r'(\d+)\s*[个处段]\s*冷区', text)
    if m and int(m.group(1)) < 50:
        return int(m.group(1))
    m = re.search(r'冷区[数量共有：:]*\s*(\d+)\s*[个处段]', text)
    if m and int(m.group(1)) < 50:
        return int(m.group(1))
    # 退而求其次：数"冷区分析"小节里的时间范围数量
    cold_section_start = text.find("冷区分析")
    if cold_section_start >= 0:
        next_section = re.search(r'\n\*{0,2}\d+[)）]', text[cold_section_start + 10:])
        end = cold_section_start + 10 + (next_section.start() if next_section else 1000)
        section = text[cold_section_start:end]
        time_ranges = re.findall(r'\d{1,2}:\d{2}\s*[-–—~]\s*\d{1,2}:\d{2}', section)
        if time_ranges:
            return len(time_ranges)
    return -1


def parse_llm_scores(text: str) -> dict:
    """从 LLM 输出中提取锚点校验建议分。"""
    clean = text.replace("**", "")
    scores = {}
    for label, key in [("前15秒钩子", "d2"), ("情绪拉扯", "d4"), ("回报密度", "d5")]:
        patterns = [
            rf'{label}[^：:\n]*?建议[分值]*\s*[：:=]?\s*(\d+\.?\d*)\s*/?\s*10',
            rf'{label}[^：:\n]*?[：:→]\s*(\d+\.?\d*)\s*/?\s*10',
            rf'{label}.*?建议[分值]*\s*[：:=]?\s*(\d+\.?\d*)',
            rf'{label}.*?→\s*(\d+\.?\d*)',
            rf'{label}.*?调整[为到至]\s*(\d+\.?\d*)',
            rf'{label}.*?(\d+\.?\d*)\s*/\s*10',
            rf'{label}.*?(\d+\.?\d*)\s*分',
        ]
        for pat in patterns:
            m = re.search(pat, clean)
            if m:
                val = float(m.group(1))
                if 1 <= val <= 10:
                    scores[key] = val
                    break
    return scores


# ── 单视频分析 ──────────────────────────────────

def analyze_one(
    vid: str, round_name: str, model: str, system_prompt: str,
    timeout: int = 300, prompt_template: str = "",
) -> dict:
    rdir = TRAINING_DIR / round_name
    meta_path = rdir / f"{vid}.meta.json"
    heatmap_path = rdir / f"{vid}.heatmap.json"

    result: dict = {"vid": vid, "round": round_name, "ts": datetime.now().isoformat()}

    model_tag = model.replace("/", "-").replace(" ", "_")
    out_dir = RESULTS_DIR / model_tag / round_name
    out_path = out_dir / f"{vid}.data_analysis.json"
    if out_path.exists():
        try:
            cached = json.loads(out_path.read_text("utf-8"))
            if cached.get("model") == model and cached.get("curve_match") is not None:
                result["status"] = "cached"
                result["curve_match"] = cached["curve_match"]
                result["cold_match"] = cached.get("cold_match")
                result["score_diff"] = cached.get("score_diff")
                return result
        except (json.JSONDecodeError, OSError):
            pass

    if not meta_path.exists() or not heatmap_path.exists():
        result["status"] = "missing_files"
        return result

    meta = json.loads(meta_path.read_text("utf-8"))

    # 用系统已有的 heatmap 摘要生成函数
    # 但需要先把 heatmap 文件复制到 cache 位置或直接构建
    hm_data = json.loads(heatmap_path.read_text("utf-8"))
    hm_points_raw = hm_data.get("points", [])
    hm_points = [(h["start_time"], h["end_time"], h["value"]) for h in hm_points_raw]

    if not hm_points:
        result["status"] = "no_heatmap"
        return result

    # 计算 ground truth
    gt = compute_ground_truth(hm_points, meta)
    if not gt["valid"]:
        result["status"] = "invalid_gt"
        return result

    # v2 模板渲染：每个视频独立的 system prompt
    if prompt_template:
        system_prompt = render_prompt(prompt_template, hm_points, meta, gt)

    # 构建 heatmap 摘要文本
    dur = meta.get("duration", 0)
    title = meta.get("title", vid)
    view_count = meta.get("view_count", 0)

    # 构建 heatmap summary 字符串
    values = [v for _, _, v in hm_points]
    first_val = values[0]
    avg_val = sum(values) / len(values)
    total_dur = max(e for _, e, _ in hm_points)

    mid_start, mid_end = total_dur * 0.3, total_dur * 0.7
    mid_values = [v for s, e, v in hm_points if e > mid_start and s < mid_end]
    mid_avg = sum(mid_values) / len(mid_values) if mid_values else 0

    peak_points = [(s, e, v) for s, e, v in hm_points if v >= 0.15]
    cold_zones = detect_cold_zones(hm_points, low_threshold=0.04, window_sec=30.0, merge_gap_sec=15.0)
    cold_sec = sum(z.end_sec - z.start_sec for z in cold_zones)

    fh_vals = [v for s, _, v in hm_points if s < total_dur * 0.5]
    sh_vals = [v for s, _, v in hm_points if s >= total_dur * 0.5]
    fh_avg = sum(fh_vals) / len(fh_vals) if fh_vals else 0
    sh_avg = sum(sh_vals) / len(sh_vals) if sh_vals else 0
    survival = fh_avg / first_val * 100 if first_val > 0 else 0

    last_q = [v for s, _, v in hm_points if s >= total_dur * 0.75]
    last_q_avg = sum(last_q) / len(last_q) if last_q else 0
    rebound = last_q_avg / mid_avg * 100 if mid_avg > 0 else 0

    # 每2分钟桶
    bucket_sec = 120.0
    buckets = []
    t = 0.0
    while t < total_dur:
        be = min(t + bucket_sec, total_dur)
        bvals = [v for s, e, v in hm_points if e > t and s < be]
        bavg = sum(bvals) / len(bvals) if bvals else 0
        buckets.append((f"{sec_to_mmss(t)}-{sec_to_mmss(be)}", bavg))
        t = be

    hot_segs = sorted(peak_points, key=lambda x: x[2], reverse=True)[:8]

    bar_max = max((b[1] for b in buckets), default=0.01)
    hm_text_lines = [
        f"- 分段数: {len(hm_points)}",
        f"- 开头互动值(首段): {first_val:.2f}",
        f"- 全片平均互动值: {avg_val:.3f}",
        f"- 中段平均互动值(30%-70%): {mid_avg:.3f}",
        f"- 前半段平均: {fh_avg:.3f} | 后半段平均: {sh_avg:.3f}",
        f"- 高互动峰数量(value>=0.15): {len(peak_points)}",
        f"- 冷区数量: {len(cold_zones)}",
        f"- 冷区总时长: {int(cold_sec)}秒",
        f"- 前半段存活率: {survival:.0f}%",
        f"- 后段回弹率: {rebound:.0f}%",
        "",
        "### 观众互动曲线（每2分钟均值）",
    ]
    for label, bavg in buckets:
        bar_len = int(bavg / max(bar_max, 0.001) * 15)
        bar = "█" * bar_len
        hm_text_lines.append(f"  {label} | {bavg:.3f} {bar}")

    if hot_segs:
        hm_text_lines.append("")
        hm_text_lines.append("### 热门片段（top 8）")
        for s, e, v in hot_segs:
            hm_text_lines.append(f"  - [{sec_to_mmss(s)}-{sec_to_mmss(e)}] value={v:.2f}")

    hm_text = "\n".join(hm_text_lines)

    # 锚点分
    anchors = compute_anchor_scores("dummy", meta)
    # 因为 compute_anchor_scores 需要从文件加载 heatmap，这里手动覆盖
    anchors_text = format_anchor_scores(anchors)

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n- ID: {vid}\n"
        f"- 时长: {int(dur//60)}分{int(dur%60)}秒\n"
        f"- 播放量: {(view_count or 0):,}\n"
        f"- 点赞: {(meta.get('like_count') or 0):,}\n"
        f"\n## 热力图数据\n{hm_text}\n"
        f"\n{anchors_text}\n"
    )
    if not prompt_template:
        user_msg += (
            f"\n【输出格式要求】\n"
            f"在锚点校验部分，用以下格式输出你的建议分（必须包含）：\n"
            f"- 前15秒钩子：建议分 X.X/10（理由）\n"
            f"- 情绪拉扯×承诺兑现：建议分 X.X/10（理由）\n"
            f"- 每分钟回报密度：建议分 X.X/10（理由）\n"
        )

    try:
        content, elapsed, usage = llm_chat(
            model, system_prompt, user_msg,
            max_tokens=8000, temperature=DEFAULT_TEMPERATURE, timeout=normalize_timeout(timeout),
        )
        result["llm_elapsed"] = round(elapsed, 1)
    except Exception as e:
        result["status"] = "llm_fail"
        result["error"] = str(e)[:200]
        return result

    # 解析 LLM 输出
    llm_curve = parse_llm_curve(content)
    llm_cold_count = parse_llm_cold_count(content)
    llm_scores = parse_llm_scores(content)

    # 对比评分（曲线分类允许"近似匹配"得 0.5 分）
    CURVE_SIMILAR = {
        ("mountain", "plain"), ("plain", "mountain"),
        ("cliff", "plain"), ("plain", "cliff"),
    }
    if llm_curve == gt["curve_type"]:
        curve_match = 1
    elif (llm_curve, gt["curve_type"]) in CURVE_SIMILAR:
        curve_match = 0.5
    else:
        curve_match = 0
    cold_match = 1 if llm_cold_count == gt["cold_zone_count"] else (
        0.5 if abs(llm_cold_count - gt["cold_zone_count"]) <= 2 else 0
    ) if llm_cold_count >= 0 else -1

    score_diffs = {}
    for key in ["d2", "d4", "d5"]:
        gt_val = gt.get(f"anchor_{key}", 0)
        llm_val = llm_scores.get(key)
        if llm_val is not None:
            score_diffs[key] = round(abs(llm_val - gt_val), 1)

    avg_score_diff = (
        sum(score_diffs.values()) / len(score_diffs)
        if score_diffs else -1
    )

    result["status"] = "ok"
    result["curve_match"] = curve_match
    result["cold_match"] = cold_match
    result["score_diff"] = round(avg_score_diff, 2)
    result["gt_curve"] = gt["curve_type"]
    result["llm_curve"] = llm_curve

    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(out_path, {
        "vid": vid, "model": model, "round": round_name,
        "title": title, "duration": dur, "view_count": view_count,
        "gt": gt,
        "llm_curve": llm_curve,
        "llm_cold_count": llm_cold_count,
        "llm_scores": llm_scores,
        "curve_match": curve_match,
        "cold_match": cold_match,
        "score_diffs": score_diffs,
        "avg_score_diff": avg_score_diff,
        "llm_output": content[:5000],
        "ts": datetime.now().isoformat(),
    })

    return result


# ── 批量运行 ─────────────────────────────────────

def run_batch(videos, model, system_prompt, workers, timeout, prompt_template=""):
    results = []
    workers = normalize_workers(workers)
    timeout = normalize_timeout(timeout)
    total = len(videos)

    def _task(v):
        return analyze_one(v["vid"], v["round"], model, system_prompt, timeout, prompt_template)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_task, v): v for v in videos}
        for i, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            results.append(r)
            status = r.get("status", "?")
            cm = r.get("curve_match", "?")
            sd = r.get("score_diff", "?")
            print(f"  [{i}/{total}] {r['vid']}  status={status}  curve={cm}  score_diff={sd}", flush=True)

    return results


def build_summary(results, model, prompt_version):
    ok = [r for r in results if r.get("status") in ("ok", "cached")]
    curve_matches = [r["curve_match"] for r in ok if r.get("curve_match") is not None]
    cold_matches = [r["cold_match"] for r in ok if r.get("cold_match") is not None and r["cold_match"] >= 0]
    score_diffs = [r["score_diff"] for r in ok if r.get("score_diff") is not None and r["score_diff"] >= 0]

    return {
        "model": model,
        "prompt_version": prompt_version,
        "total": len(results),
        "analyzed": len(ok),
        "curve_accuracy": round(sum(curve_matches) / len(curve_matches), 3) if curve_matches else 0,
        "cold_accuracy": round(sum(cold_matches) / len(cold_matches), 3) if cold_matches else 0,
        "avg_score_diff": round(sum(score_diffs) / len(score_diffs), 2) if score_diffs else -1,
        "ts": datetime.now().isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description="step1_data 数据分析师训练")
    parser.add_argument("--model", type=str, default="")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发数（默认3，建议 2-3；会按模型来源自动收口）")
    parser.add_argument("--sample", type=int, default=0)
    parser.add_argument("--round", type=str, default="")
    parser.add_argument("--timeout", type=int, default=MIN_TIMEOUT, help="单次调用超时秒数（默认300）")
    parser.add_argument("--prompt-version", type=str, default="v1-baseline")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-filter", action="store_true",
                        help="不过滤（短视频/字幕不足/纯视觉）")
    args = parser.parse_args()

    model = args.model.strip() or "Gemini-3-Flash"
    requested_workers = args.workers
    args.workers = normalize_workers(args.workers, [model])
    args.timeout = normalize_timeout(args.timeout)
    if requested_workers != args.workers:
        print(f"  并发已调整为 {args.workers}（请求={requested_workers}，已按模型来源与脚本上限收口）")

    ready = json.loads(READY_PATH.read_text("utf-8"))
    videos = [v for v in ready["videos"] if v["has_heatmap"]]

    if not args.no_filter:
        before = len(videos)
        videos = [v for v in videos if not _should_exclude(v)]
        excluded = before - len(videos)
        if excluded:
            print(f"  过滤(短视频/字幕不足/纯视觉): {excluded} 个，剩余 {len(videos)} 个")

    if args.round:
        videos = [v for v in videos if v["round"] == args.round]

    if args.sample and args.sample < len(videos):
        videos = random.sample(videos, args.sample)

    if args.force:
        model_tag = model.replace("/", "-").replace(" ", "_")
        for v in videos:
            p = RESULTS_DIR / model_tag / v["round"] / f"{v['vid']}.data_analysis.json"
            p.unlink(missing_ok=True)

    if not videos:
        print("  没有可分析的视频")
        return

    print(f"\n{'═' * 60}")
    print(f"  step1_data 训练: {len(videos)} 个视频, 模型={model}, {args.workers} 线程")
    print(f"  Prompt: {args.prompt_version}")
    print(f"{'═' * 60}\n")

    system_prompt = load_prompt(args.prompt_version)
    prompt_template = system_prompt if args.prompt_version.startswith(("v2", "v3")) else ""
    results = run_batch(videos, model, system_prompt, args.workers, args.timeout, prompt_template)

    summary = build_summary(results, model, args.prompt_version)

    print(f"\n{'═' * 60}")
    print(f"  step1_data 训练汇总")
    print(f"{'═' * 60}")
    print(f"  模型: {model}")
    print(f"  分析完成: {summary['analyzed']}/{summary['total']}")
    print(f"  曲线分类准确率: {summary['curve_accuracy']:.1%}")
    print(f"  冷区匹配率:     {summary['cold_accuracy']:.1%}")
    print(f"  锚点分平均偏差: {summary['avg_score_diff']}")
    print(f"{'═' * 60}\n")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    _atomic_write_json(RESULTS_DIR / f"data_summary_{args.prompt_version}_{ts_tag}.json", summary)
    _atomic_write_json(RESULTS_DIR / f"data_detail_{args.prompt_version}_{ts_tag}.json", results)

    print(f"  汇总: {RESULTS_DIR / f'data_summary_{args.prompt_version}_{ts_tag}.json'}")


if __name__ == "__main__":
    main()
