#!/usr/bin/env python3
"""
ops_train_analyze.py — Step 1C 运营综合训练脚本

评估维度：
  1. anchor_deviation: 锚点维度(d2/d4/d5)评分与锚点的平均绝对偏差
  2. grade_consistency: 加权总分→评级字母是否一致
  3. highlight_hit_rate: 亮点时间 vs heatmap 高峰重叠率
  4. problem_cold_hit_rate: 问题时间 vs heatmap 冷区重叠率
  5. count_compliance: 亮点/问题数量是否符合评级对应的动态规则
  6. structure_score: 5个板块结构完整性

用法：
  python3 scripts/ops_train_analyze.py                    # 全量 baseline
  python3 scripts/ops_train_analyze.py --model gpt-5.4    # 指定模型
  python3 scripts/ops_train_analyze.py --sample 10        # 抽样
  python3 scripts/ops_train_analyze.py --prompt-version v1 # prompt 版本
  python3 scripts/ops_train_analyze.py --force             # 忽略缓存
  python3 scripts/ops_train_analyze.py --offline           # 离线复算（不调 LLM）

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `max_tokens=8000`、`timeout=300`，低温输出与并发收口保持不变
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat, get_models, load_title, format_count, format_duration, clamp_llm_workers
from lib.heatmap import load_heatmap_points, detect_cold_zones, sec_to_mmss
from lib.anchor_scores import compute_anchor_scores, format_anchor_scores

CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
PROMPT_DIR = BASE_DIR / "prompts" / "step1_ops"
RESULTS_DIR = TRAINING_DIR / "analysis_ops"
REPORT_HTML = TRAINING_DIR / "ops_model_compare_report.html"
VISUAL_PRE_PROMPT = PROMPT_DIR / "visual_pre.md"
REPORT_BACKUP_CACHE: dict[tuple[str, str], dict] | None = None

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


GRADE_MAP = [
    (9.0, "SSS"), (7.5, "S"), (6.0, "A"),
    (4.5, "B"), (3.0, "C"),
]
BASE_WEIGHTS = {"d4": 0.50, "d5": 0.50}
GATE_DIMS = ["d2", "d3"]
ALL_DIMS = ["d2", "d3", "d4", "d5", "d6", "d7"]
GRADE_TOKEN_RE = r'(SSS|S|A|B|C|D)'
D7_PATH_LABELS = ["好奇驱动", "共情驱动", "惊叹驱动", "社交驱动"]

# v6 维度定义
V6_GATE_DIMS = ["G1", "G2"]
V6_ALL_DIMS = ["G1", "G2", "B1", "R1", "M1", "M2"]

DIMENSION_LABELS = [
    ("d2", "钩子", ["开头钩子", "钩子", "前15秒", "开头"]),
    ("d3", "秒懂", ["秒懂度", "秒懂"]),
    ("d7", "穿透", ["情绪穿透力", "情绪穿透", "穿透力", "穿透"]),
    ("d4", "情绪", ["情绪拉扯×承诺兑现", "情绪拉扯", "承诺兑现"]),
    ("d5", "回报", ["每分钟回报密度", "回报密度", "回报", "密度"]),
    ("d6", "分享", ["分享驱动力", "分享"]),
]

V6_DIMENSION_LABELS = [
    ("G1", "吸附", ["前奏吸附力", "吸附力", "钩子", "开头钩子", "前15秒", "开头"]),
    ("G2", "认知", ["认知门槛", "秒懂度", "秒懂"]),
    ("B1", "回报", ["内容回报力", "回报力", "回报密度", "回报"]),
    ("R1", "节奏", ["节奏控制力", "节奏控制", "节奏"]),
    ("M1", "沉浸", ["沉浸拉力", "沉浸"]),
    ("M2", "弹药", ["社交弹药", "弹药", "社交"]),
]

DIMENSION_KEYS = {dim for dim, _, _ in DIMENSION_LABELS}
V6_DIMENSION_KEYS = {dim for dim, _, _ in V6_DIMENSION_LABELS}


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


GRADE_ORDER = ["D", "C", "B", "A", "S", "SSS"]


def _grade_up_one(grade: str) -> str:
    """评级升 1 档。"""
    try:
        idx = GRADE_ORDER.index(grade)
        return GRADE_ORDER[min(idx + 1, len(GRADE_ORDER) - 1)]
    except ValueError:
        return grade


def _apply_gate_cap(scores: dict[str, float], grade: str) -> tuple[str, str]:
    """应用门槛限制：d2(钩子)/d3(秒懂) < 3 → 上限B，< 5 → 上限A。"""
    cap = None
    reasons = []
    for dim, name in [("d2", "钩子"), ("d3", "秒懂")]:
        val = scores.get(dim, 6.0)
        if val < 3:
            if cap is None or GRADE_ORDER.index("B") < GRADE_ORDER.index(cap):
                cap = "B"
            reasons.append(f"{name}={val:.0f}<3")
        elif val < 5:
            if cap is None or GRADE_ORDER.index("A") < GRADE_ORDER.index(cap):
                cap = "A"
            reasons.append(f"{name}={val:.0f}<5")
    if cap is None:
        return grade, ""
    cap_idx = GRADE_ORDER.index(cap)
    grade_idx = GRADE_ORDER.index(grade) if grade in GRADE_ORDER else 0
    if grade_idx > cap_idx:
        return cap, "门槛限制:" + "+".join(reasons)
    return grade, ""


def multiplier_grade(scores: dict[str, float]) -> dict:
    """v5: 基础分 × 穿透力系数 评分模型。"""
    base = 0.0
    for dim, weight in BASE_WEIGHTS.items():
        base += scores.get(dim, 5.0) * weight
    base = round(base, 2)

    d7 = scores.get("d7", 5.0)
    penetration = round(1.0 + max(0, d7 - 5) * 0.02, 3)
    final_score = round(min(base * penetration, 10.0), 2)

    grade = "D"
    for threshold, g in GRADE_MAP:
        if final_score >= threshold:
            grade = g
            break

    final_grade, gate_reason = _apply_gate_cap(scores, grade)

    return {
        "base_score": base,
        "d7": d7,
        "penetration": penetration,
        "final_score": final_score,
        "grade_before_gate": grade,
        "grade": final_grade,
        "gate_reason": gate_reason,
    }


def v6_grade(scores: dict[str, float]) -> dict:
    """v7: 基础分 x 节奏因子 x 爆发系数 评分模型。"""
    b1 = scores.get("B1", 5.0)
    r1 = scores.get("R1", 7.0)
    m1 = scores.get("M1", 5.0)
    m2 = scores.get("M2", 5.0)

    base = round(b1, 2)
    rhythm = round(0.82 + r1 * 0.025, 3)
    burst = round(1.0 + max(0, m1 - 5) * 0.025 + max(0, m2 - 5) * 0.025, 3)
    final_score = round(min(base * rhythm * burst, 10.0), 2)

    grade = "D"
    for threshold, g in GRADE_MAP:
        if final_score >= threshold:
            grade = g
            break

    gate_scores = {"d2": scores.get("G1", 6.0), "d3": scores.get("G2", 6.0)}
    final_grade, gate_reason = _apply_gate_cap(gate_scores, grade)

    return {
        "base_score": base,
        "rhythm_score": r1,
        "rhythm_factor": rhythm,
        "m1": m1,
        "m2": m2,
        "burst_factor": burst,
        "final_score": final_score,
        "grade_before_gate": grade,
        "grade": final_grade,
        "gate_reason": gate_reason,
    }


# ── 可用视频发现 ──────────────────────────────────

def discover_trainable_videos() -> list[dict]:
    """发现 .sub_cache 中同时有 story/data/heatmap/meta 的视频。"""
    files = set(f.name for f in CACHE_DIR.iterdir())
    vids = set()
    for f in files:
        if f.endswith(".step1_story.md"):
            vids.add(f.replace(".step1_story.md", ""))

    trainable = []
    for vid in sorted(vids):
        has_data = f"{vid}.step1_data.md" in files
        has_heatmap = f"{vid}.heatmap.json" in files
        has_meta = f"{vid}.meta.json" in files
        if has_data and has_meta:
            has_cover = f"{vid}.step1_cover.md" in files
            meta = json.loads((CACHE_DIR / f"{vid}.meta.json").read_text("utf-8"))
            trainable.append({
                "vid": vid,
                "has_cover": has_cover,
                "title": meta.get("title", vid),
                "duration": meta.get("duration", 0),
                "view_count": meta.get("view_count", 0),
            })
    return trainable


# ── Prompt 加载 ──────────────────────────────────

def load_ops_prompt(version: str = "v1") -> str:
    if version == "v1" or version == "common":
        p = PROMPT_DIR / "common.md"
    else:
        p = PROMPT_DIR / f"common_{version}.md"
    if not p.exists():
        raise FileNotFoundError(f"找不到 ops prompt: {p}")
    return p.read_text("utf-8")


# ── User Message 构建（复用 pipeline 逻辑） ──────────

def build_ops_user_msg(vid: str, meta: dict, story_out: str, data_out: str, cover_out: str, anchors: dict, visual_pre: str = "") -> str:
    title = meta.get("title", vid)
    views = format_count(meta.get("view_count"))
    dur = meta.get("duration", 0)
    anchor_text = format_anchor_scores(anchors)

    parts = [
        f"## 视频信息\n- 标题: {title}\n- 时长: {format_duration(dur)}\n- 播放量: {views}\n",
        f"\n{anchor_text}\n",
        f"\n## 编剧分析（故事结构+情绪曲线+叙事关键点+重播热点预测+问题段落）\n\n{story_out}\n",
        f"\n## 数据分析（留存诊断+冷区+热门片段+锚点校验）\n\n{data_out}\n",
    ]
    if cover_out:
        parts.append(f"\n## 封面分析\n\n{cover_out}\n")
    if visual_pre:
        parts.append(f"\n## 内容特征预评估（画面依赖度预判，供 B1 校准参考）\n\n{visual_pre}\n")
    return "".join(parts)


def build_visual_pre_user_msg(vid: str, meta: dict, story_out: str, data_out: str) -> str:
    """画面预评估 user message。不含市场数据。"""
    title = meta.get("title", vid)
    channel = meta.get("channel", "")
    dur = meta.get("duration", 0)
    return (
        f"## 视频基本信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"\n## 编剧分析\n\n{story_out}\n"
        f"\n## 数据分析\n\n{data_out}\n"
    )


def run_visual_pre(vid: str, model: str, meta: dict, story_out: str, data_out: str, *, timeout: int = MIN_TIMEOUT) -> str:
    """运行画面依赖度预评估，返回预评估文本。失败返回空字符串。"""
    if not VISUAL_PRE_PROMPT.exists():
        return ""
    try:
        vp_prompt = VISUAL_PRE_PROMPT.read_text("utf-8")
        vp_user = build_visual_pre_user_msg(vid, meta, story_out, data_out)
        content, elapsed, usage = llm_chat(
            model, vp_prompt, vp_user,
            max_tokens=8000, temperature=DEFAULT_TEMPERATURE, timeout=normalize_timeout(timeout),
        )
        print(f"    👁️ 画面预评估 ✓ {len(content)}字 | {elapsed:.1f}s", flush=True)
        return content
    except Exception as e:
        print(f"    ⚠️ 画面预评估跳过: {e}", flush=True)
        return ""


# ── LLM 输出解析 ──────────────────────────────────

def _extract_first_score(text: str) -> float | None:
    m = re.search(r'(?<![A-Za-z])(10(?:\.0+)?|[1-9](?:\.\d+)?)\b', text or "")
    if not m:
        return None
    val = float(m.group(1))
    return val if 1 <= val <= 10 else None


def _match_dim(dim_text: str, *, v6: bool = False) -> str | None:
    normalized = (dim_text or "").strip()
    if v6:
        v6_marker = re.search(r'\((G[12]|B1|R1|M[12])\)', normalized, re.I)
        if v6_marker:
            return v6_marker.group(1).upper()
        for dim_key, _, keywords in V6_DIMENSION_LABELS:
            if any(kw in normalized for kw in keywords):
                return dim_key
        return None
    dim_marker = re.search(r'\((d[2-7])\)', normalized, re.I)
    if dim_marker:
        dim_key = dim_marker.group(1).lower()
        if dim_key in DIMENSION_KEYS:
            return dim_key
    for dim_key, _, keywords in DIMENSION_LABELS:
        if any(kw in normalized for kw in keywords):
            return dim_key
    return None


def parse_ops_scores(text: str, *, v6: bool = False) -> dict[str, float]:
    """从 ops 输出中解析评分。v6=True 时匹配 G1/G2/B1/R1/M1/M2。"""
    scores: dict[str, float] = {}
    lines = text.split("\n")
    for line in lines:
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 4:
            continue
        dim_text = cells[1] if len(cells) > 1 else ""
        matched_dim = _match_dim(dim_text, v6=v6)
        if not matched_dim:
            continue

        for ci in range(2, len(cells)):
            val = _extract_first_score(cells[ci])
            if val is not None:
                scores[matched_dim] = val
                break
    return scores


def parse_v6_burst_block(text: str) -> dict:
    """解析 v6 爆发系数独立模块（沉浸拉力/社交弹药/节奏控制力）。"""
    out = {"m1_score": None, "m1_reason": "", "m2_score": None, "m2_reason": "", "r1_score": None, "r1_reason": ""}
    for line in text.splitlines():
        stripped = re.sub(r'^[\s>*\-\u2022]+', '', line).strip()
        stripped = re.sub(r'\*\*', '', stripped)
        if not stripped:
            continue
        for key, labels in [("m1", ["沉浸拉力", "M1"]), ("m2", ["社交弹药", "M2"]), ("r1", ["节奏控制力", "R1"])]:
            if any(lbl in stripped for lbl in labels):
                if out[f"{key}_score"] is not None:
                    break
                if '|' in stripped:
                    break
                m = re.search(r'[：:]\s*(10(?:\.0+)?|[1-9](?:\.\d+)?)\b', stripped)
                if not m:
                    m = re.search(r'(?<![A-Za-z\d])(10(?:\.0+)?|[1-9]\.\d+)\b', stripped)
                if m:
                    out[f"{key}_score"] = float(m.group(1))
                parts = re.split(r'[：:—]', stripped, maxsplit=2)
                if len(parts) >= 2:
                    reason = parts[-1].strip()
                    reason = re.sub(r'^\s*\d+(\.\d+)?\s*', '', reason).strip()
                    out[f"{key}_reason"] = reason[:200]
                break
    return out


def parse_d7_block(text: str) -> dict:
    """解析 d7 独立模块或正文中的穿透路径信息。"""
    out = {
        "d7_score": None,
        "d7_path": "",
        "d7_reason": "",
    }

    patterns = [
        r'\*\*D7\s*情绪穿透力[：:]?\*\*\s*(.*?)(?=\n---|\n##|\Z)',
        r'D7\s*情绪穿透力[：:]?\s*(.*?)(?=\n---|\n##|\Z)',
        r'd7=\s*(\d+(?:\.\d+)?)\s*的穿透路径拆解[\*：:]*\s*(.*?)(?=\n---|\n##|\Z)',
        r'穿透路径说明[：:]?\s*(.*?)(?=\n---|\n##|\Z)',
    ]
    block = ""
    for pattern in patterns:
        m = re.search(pattern, text, re.S | re.I)
        if m:
            if m.lastindex and m.lastindex >= 2 and m.group(1) and re.fullmatch(r'\d+(?:\.\d+)?', m.group(1).strip()):
                out["d7_score"] = float(m.group(1).strip())
                block = m.group(2).strip()
            else:
                block = m.group(1).strip()
            break

    if out["d7_score"] is None:
        m = re.search(r'(?:情绪穿透力\(d7\)|\bd7\b)[^\n]*?(10(?:\.0+)?|[1-9](?:\.\d+)?)', text, re.I)
        if m:
            out["d7_score"] = float(m.group(1))

    search_text = block or text
    path_hits = []
    for label in D7_PATH_LABELS:
        if label in search_text:
            path_hits.append(label.replace("驱动", ""))
    if path_hits:
        out["d7_path"] = "+".join(dict.fromkeys(path_hits))

    reason = ""
    lines = block.splitlines() if block else text.splitlines()
    for raw in lines:
        stripped = re.sub(r'^[\s>*\-•]+', '', raw).strip()
        if not stripped:
            continue
        if stripped.startswith('执行判断'):
            reason = stripped.split('：', 1)[-1].split(':', 1)[-1].strip()
            break
    if not reason:
        for raw in lines:
            stripped = re.sub(r'^[\s>*\-•]+', '', raw).strip()
            if not stripped:
                continue
            if stripped.startswith('主路径'):
                reason = stripped
                break
    if not reason:
        for raw in lines:
            stripped = re.sub(r'^[\s>*\-•]+', '', raw).strip()
            if not stripped:
                continue
            if any(label in stripped for label in D7_PATH_LABELS) and ('冲动' in stripped or '停不下来' in stripped or '分享' in stripped or '冲击' in stripped):
                reason = stripped
                break
    if not reason and block:
        block_lines = [re.sub(r'^[\s>*\-•]+', '', ln).strip() for ln in block.splitlines()]
        block_lines = [ln for ln in block_lines if ln and not ln.startswith('主路径') and not ln.startswith('d7分数')]
        if block_lines:
            reason = block_lines[0]

    reason = re.sub(r'\*\*', '', reason).strip(' ：:')
    out["d7_reason"] = reason[:240]
    return out


def parse_ops_grade(text: str) -> tuple[float | None, str | None]:
    """解析最终分和最终评级，兼容 SSS/S/A/B/C/D。"""
    weighted = None
    for pattern in [
        r'最终分[：:]?\s*(\d+\.?\d*)',
        r'加权总分[：:]?\s*(\d+\.?\d*)',
        r'核心总分[：:]?\s*(\d+\.?\d*)',
        r'基础分[：:]?\s*(\d+\.?\d*)',
    ]:
        m = re.search(pattern, text)
        if m:
            weighted = float(m.group(1))
            break

    grade = None
    for pattern in [
        rf'最终评级[：:]\s*{GRADE_TOKEN_RE}',
        rf'评级[：:]\s*{GRADE_TOKEN_RE}',
        rf'→\s*评级[：:]\s*{GRADE_TOKEN_RE}',
        rf'\b{GRADE_TOKEN_RE}\b',
    ]:
        m = re.search(pattern, text)
        if m:
            grade = next((g for g in m.groups() if g), None)
            if grade:
                break
    return weighted, grade


TS_RE = re.compile(r'\[(\d{1,3}):(\d{2})\s*[-–—~到]\s*(\d{1,3}):(\d{2})\]')


def parse_time_ranges(text: str, section_marker: str, stop_markers: list[str]) -> list[tuple[float, float]]:
    """从指定 section 中提取时间范围。"""
    start_idx = text.find(section_marker)
    if start_idx < 0:
        return []
    section = text[start_idx:]
    for sm in stop_markers:
        end_idx = section.find(sm, len(section_marker))
        if end_idx > 0:
            section = section[:end_idx]
            break

    ranges = []
    for m in TS_RE.finditer(section):
        s = int(m.group(1)) * 60 + int(m.group(2))
        e = int(m.group(3)) * 60 + int(m.group(4))
        ranges.append((float(s), float(e)))
    return ranges


def parse_highlights(text: str) -> list[tuple[float, float]]:
    return parse_time_ranges(text, "亮点原理拆解", ["问题认知归因", "### 3）", "3）问题"])


def parse_problems(text: str) -> list[tuple[float, float]]:
    return parse_time_ranges(text, "问题认知归因", ["可复用的认知", "### 4）", "4）可复用"])


def count_highlights(text: str) -> int:
    section = text[text.find("亮点原理拆解"):] if "亮点原理拆解" in text else ""
    for stop in ["问题认知归因", "### 3）", "3）问题"]:
        idx = section.find(stop, 10)
        if idx > 0:
            section = section[:idx]
    return len(re.findall(r'### 🏆', section))


def count_problems(text: str) -> int:
    section = text[text.find("问题认知归因"):] if "问题认知归因" in text else ""
    for stop in ["可复用的认知", "### 4）", "4）可复用"]:
        idx = section.find(stop, 10)
        if idx > 0:
            section = section[:idx]
    return len(re.findall(r'### ⚠', section))


def check_structure(text: str) -> dict[str, bool]:
    """检查 5 大板块是否齐全。"""
    return {
        "scores_table": "| 维度 |" in text or "|维度|" in text,
        "highlights": "🏆" in text,
        "problems": "⚠" in text or "问题认知归因" in text,
        "principles": "📌" in text,
        "titles_tags": any(kw in text for kw in ["标题备选", "标题优化", "选题标签"]),
    }


# ── 评估指标计算 ──────────────────────────────────

def compute_anchor_deviation(ops_scores: dict, anchors: dict) -> dict:
    """ops 评分 vs 锚点分偏差（仅 d2/d4/d5 有锚点）。"""
    deviations = {}
    for dim, anchor_key in [("d2", "d2_hook"), ("d4", "d4_emotion"), ("d5", "d5_reward")]:
        anchor_val = anchors.get(anchor_key, {}).get("anchor")
        ops_val = ops_scores.get(dim)
        if anchor_val is not None and ops_val is not None:
            deviations[dim] = {
                "ops": ops_val,
                "anchor": anchor_val,
                "diff": round(ops_val - anchor_val, 1),
                "abs_diff": round(abs(ops_val - anchor_val), 1),
            }
    avg_abs = round(
        sum(d["abs_diff"] for d in deviations.values()) / len(deviations), 2
    ) if deviations else -1
    return {"dimensions": deviations, "avg_abs_diff": avg_abs}


def compute_highlight_hit_rate(highlights: list[tuple[float, float]], heatmap_points) -> dict:
    """亮点 vs heatmap 高峰命中率。"""
    if not highlights or not heatmap_points:
        return {"hit_rate": -1, "total": len(highlights), "hits": 0}

    peaks = [(s, e, v) for s, e, v in heatmap_points if v >= 0.15]
    if not peaks:
        return {"hit_rate": -1, "total": len(highlights), "hits": 0}

    hits = 0
    for hs, he in highlights:
        for ps, pe, pv in peaks:
            if hs <= pe + 15 and he >= ps - 15:
                hits += 1
                break
    return {
        "hit_rate": round(hits / len(highlights), 3) if highlights else 0,
        "total": len(highlights),
        "hits": hits,
        "peak_count": len(peaks),
    }


def compute_problem_cold_hit_rate(problems: list[tuple[float, float]], heatmap_points) -> dict:
    """问题 vs heatmap 冷区命中率。"""
    if not problems or not heatmap_points:
        return {"hit_rate": -1, "total": len(problems), "hits": 0}

    cold_zones = detect_cold_zones(heatmap_points, low_threshold=0.04, window_sec=30.0, merge_gap_sec=15.0)
    if not cold_zones:
        return {"hit_rate": -1, "total": len(problems), "hits": 0}

    hits = 0
    for ps, pe in problems:
        for cz in cold_zones:
            if ps <= cz.end_sec + 30 and pe >= cz.start_sec - 30:
                hits += 1
                break
    return {
        "hit_rate": round(hits / len(problems), 3) if problems else 0,
        "total": len(problems),
        "hits": hits,
        "cold_zone_count": len(cold_zones),
    }


def compute_count_compliance(n_highlights: int, n_problems: int, grade: str) -> dict:
    """亮点/问题数量是否符合当前评级体系的动态规则。"""
    rules = {
        "SSS": {"hl_min": 5, "hl_max": 6, "prob_min": 0, "prob_max": 1},
        "S":   {"hl_min": 4, "hl_max": 5, "prob_min": 1, "prob_max": 2},
        "A":   {"hl_min": 3, "hl_max": 5, "prob_min": 1, "prob_max": 2},
        "B":   {"hl_min": 2, "hl_max": 4, "prob_min": 2, "prob_max": 3},
        "C":   {"hl_min": 0, "hl_max": 0, "prob_min": 0, "prob_max": 0},
        "D":   {"hl_min": 0, "hl_max": 0, "prob_min": 0, "prob_max": 0},
    }
    rule = rules.get(grade, rules["B"])
    hl_ok = rule["hl_min"] <= n_highlights <= rule["hl_max"]
    prob_ok = rule["prob_min"] <= n_problems <= rule["prob_max"]
    return {
        "grade": grade,
        "n_highlights": n_highlights,
        "n_problems": n_problems,
        "hl_ok": hl_ok,
        "prob_ok": prob_ok,
        "both_ok": hl_ok and prob_ok,
        "rule": rule,
    }


def load_report_backup() -> dict[tuple[str, str], dict]:
    """从旧 HTML 报表中提取按 (vid, model) 索引的结果，用于离线恢复。"""
    global REPORT_BACKUP_CACHE
    if REPORT_BACKUP_CACHE is not None:
        return REPORT_BACKUP_CACHE

    REPORT_BACKUP_CACHE = {}
    if not REPORT_HTML.exists():
        return REPORT_BACKUP_CACHE

    try:
        html = REPORT_HTML.read_text("utf-8")
    except OSError:
        return REPORT_BACKUP_CACHE

    m = re.search(r'const DATA = (\[.*?\]);\nconst MODELS =', html, re.S)
    if not m:
        return REPORT_BACKUP_CACHE

    try:
        rows = json.loads(m.group(1))
    except json.JSONDecodeError:
        return REPORT_BACKUP_CACHE

    for row in rows:
        vid = row.get("vid")
        title = row.get("title", vid)
        duration = row.get("duration", 0)
        view_count = row.get("view_count", 0)
        for model, result in (row.get("model_results") or {}).items():
            if not vid or not isinstance(result, dict):
                continue
            scores = dict(result.get("scores") or {})
            schema = result.get("schema") or ("v6" if any(k in scores for k in ("G1", "B1", "R1", "M1", "M2")) else "v5")
            if schema == "v6":
                normalized = {
                    "vid": vid,
                    "model": model,
                    "schema": schema,
                    "title": title,
                    "duration": duration,
                    "view_count": view_count,
                    "ops_scores": scores,
                    "ops_weighted": result.get("final_score", 0),
                    "ops_grade": result.get("grade", "D"),
                    "ops_grade_raw": result.get("grade", "D"),
                    "base_score": result.get("base_score", 0),
                    "rhythm_score": result.get("rhythm_score", 7),
                    "rhythm_factor": result.get("rhythm_factor", 1.0),
                    "m1": result.get("m1", 5),
                    "m1_reason": result.get("m1_reason", ""),
                    "m2": result.get("m2", 5),
                    "m2_reason": result.get("m2_reason", ""),
                    "burst_factor": result.get("burst_factor", 1.0),
                    "final_score": result.get("final_score", 0),
                    "gate_reason": result.get("gate_reason", ""),
                    "highlight_ranges": [],
                    "problem_ranges": [],
                    "n_highlights": 0,
                    "n_problems": 0,
                    "structure": {
                        "scores_table": True,
                        "highlights": False,
                        "problems": False,
                        "principles": False,
                        "titles_tags": False,
                    },
                    "structure_score": 0.2,
                }
            else:
                normalized = {
                    "vid": vid,
                    "model": model,
                    "schema": schema,
                    "title": title,
                    "duration": duration,
                    "view_count": view_count,
                    "ops_scores": scores,
                    "ops_weighted": result.get("final_score", 0),
                    "ops_grade": result.get("grade", "D"),
                    "ops_grade_raw": result.get("grade", "D"),
                    "base_score": result.get("base_score", 0),
                    "d7": result.get("d7", 5),
                    "d7_path": result.get("d7_path", ""),
                    "d7_reason": result.get("d7_reason", ""),
                    "penetration": result.get("penetration", 1.0),
                    "final_score": result.get("final_score", 0),
                    "gate_reason": result.get("gate_reason", ""),
                    "highlight_ranges": [],
                    "problem_ranges": [],
                    "n_highlights": 0,
                    "n_problems": 0,
                    "structure": {
                        "scores_table": True,
                        "highlights": False,
                        "problems": False,
                        "principles": False,
                        "titles_tags": False,
                    },
                    "structure_score": 0.2,
                }
            REPORT_BACKUP_CACHE[(vid, model)] = normalized
    return REPORT_BACKUP_CACHE


def load_offline_analysis_source(out_path: Path, vid: str, model: str) -> dict:
    """离线复算时加载已有分析结果，优先当前模型目录，再回退到旧 HTML 报表快照。"""
    if out_path.exists():
        try:
            return json.loads(out_path.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return dict(load_report_backup().get((vid, model), {}))


# ── 单视频分析 ──────────────────────────────────

def analyze_one(
    vid: str,
    model: str,
    system_prompt: str,
    *,
    force: bool = False,
    offline: bool = False,
    timeout: int = 300,
) -> dict:
    result: dict = {"vid": vid, "ts": datetime.now().isoformat()}

    model_tag = model.replace("/", "-").replace(" ", "_")
    out_dir = RESULTS_DIR / model_tag
    out_path = out_dir / f"{vid}.ops_analysis.json"

    if not force and out_path.exists():
        try:
            cached = json.loads(out_path.read_text("utf-8"))
            if cached.get("model") == model and cached.get("anchor_deviation") is not None:
                result["status"] = "cached"
                result["anchor_deviation"] = cached["anchor_deviation"]["avg_abs_diff"]
                result["grade_ok"] = cached.get("grade_consistency", {}).get("match", False)
                result["structure"] = cached.get("structure_score", 0)
                result["hl_hit"] = cached.get("highlight_hit", {}).get("hit_rate", -1)
                result["prob_hit"] = cached.get("problem_cold_hit", {}).get("hit_rate", -1)
                return result
        except (json.JSONDecodeError, OSError):
            pass

    meta_path = CACHE_DIR / f"{vid}.meta.json"
    story_path = CACHE_DIR / f"{vid}.step1_story.md"
    data_path = CACHE_DIR / f"{vid}.step1_data.md"
    cover_path = CACHE_DIR / f"{vid}.step1_cover.md"

    if not meta_path.exists() or not story_path.exists() or not data_path.exists():
        result["status"] = "missing_files"
        return result

    meta = json.loads(meta_path.read_text("utf-8"))
    story_out = story_path.read_text("utf-8")
    data_out = data_path.read_text("utf-8")
    cover_out = cover_path.read_text("utf-8") if cover_path.exists() else ""

    anchors = compute_anchor_scores(vid, meta)
    heatmap_points = load_heatmap_points(vid)

    visual_pre_out = ""
    if not offline:
        visual_pre_out = run_visual_pre(vid, model, meta, story_out, data_out, timeout=timeout)

    user_msg = build_ops_user_msg(vid, meta, story_out, data_out, cover_out, anchors, visual_pre=visual_pre_out)

    existing = {}

    # 离线模式：优先读当前模型已有结果 / 旧报表快照；都没有时才退回 .sub_cache 的通用 ops 缓存
    if offline:
        existing = load_offline_analysis_source(out_path, vid, model)
        if existing:
            content = existing.get("llm_output", "")
        else:
            ops_path = CACHE_DIR / f"{vid}.step1_ops.md"
            if not ops_path.exists():
                result["status"] = "no_ops_cache"
                return result
            content = ops_path.read_text("utf-8")
        elapsed = 0.0
    else:
        try:
            content, elapsed, usage = llm_chat(
                model, system_prompt, user_msg,
                max_tokens=8000, temperature=DEFAULT_TEMPERATURE, timeout=normalize_timeout(timeout),
            )
            result["llm_elapsed"] = round(elapsed, 1)
            result["tokens"] = usage.get("total_tokens", "?")
        except Exception as e:
            result["status"] = "llm_fail"
            result["error"] = str(e)[:200]
            return result

    # 判断是否 v6 模式
    is_v6 = bool(existing.get("schema") == "v6" or "v3" in system_prompt[:500] or "内容回报力" in content[:2000] or "节奏控制力" in content[:2000])

    # 解析
    burst_block = {}
    d7_block = {}
    if content:
        if is_v6:
            ops_scores = parse_ops_scores(content, v6=True)
            burst_block = parse_v6_burst_block(content)
            if burst_block.get("m1_score") is not None:
                ops_scores["M1"] = float(burst_block["m1_score"])
            if burst_block.get("m2_score") is not None:
                ops_scores["M2"] = float(burst_block["m2_score"])
            if burst_block.get("r1_score") is not None:
                ops_scores["R1"] = float(burst_block["r1_score"])
        else:
            ops_scores = parse_ops_scores(content)
            d7_block = parse_d7_block(content)
            if d7_block.get("d7_score") is not None:
                ops_scores["d7"] = float(d7_block["d7_score"])

        ops_weighted, ops_grade = parse_ops_grade(content)
        highlights = parse_highlights(content)
        problems = parse_problems(content)
        n_highlights = count_highlights(content)
        n_problems = count_problems(content)
        structure = check_structure(content)
        structure_score = sum(structure.values()) / len(structure)
    else:
        ops_scores = dict(existing.get("ops_scores") or {})
        ops_weighted = existing.get("ops_weighted")
        ops_grade = existing.get("ops_grade_raw") or existing.get("ops_grade")
        highlights = [tuple(x) for x in existing.get("highlight_ranges", [])]
        problems = [tuple(x) for x in existing.get("problem_ranges", [])]
        n_highlights = int(existing.get("n_highlights", len(highlights)) or 0)
        n_problems = int(existing.get("n_problems", len(problems)) or 0)
        structure = dict(existing.get("structure") or {
            "scores_table": True,
            "highlights": True,
            "problems": True,
            "principles": True,
            "titles_tags": True,
        })
        structure_score = float(existing.get("structure_score", sum(structure.values()) / len(structure)))
        if is_v6:
            burst_block = {
                "m1_reason": existing.get("m1_reason", ""),
                "m2_reason": existing.get("m2_reason", ""),
            }
        else:
            d7_block = {
                "d7_path": existing.get("d7_path", ""),
                "d7_reason": existing.get("d7_reason", ""),
            }

    # 评分模型计算
    anchor_dev = compute_anchor_deviation(ops_scores, anchors)
    if is_v6:
        mg = v6_grade(ops_scores)
    else:
        mg = multiplier_grade(ops_scores)

    if not ops_grade:
        ops_grade = mg["grade"]

    if is_v6:
        burst_block = burst_block if is_v6 else {}
        grade_consistency = {
            "ops_grade": ops_grade,
            "expected_grade": mg["grade"],
            "base_score": mg["base_score"],
            "rhythm_score": mg.get("rhythm_score", 7),
            "rhythm_factor": mg.get("rhythm_factor", 1.0),
            "m1": mg.get("m1", 5),
            "m1_reason": burst_block.get("m1_reason", ""),
            "m2": mg.get("m2", 5),
            "m2_reason": burst_block.get("m2_reason", ""),
            "burst_factor": mg.get("burst_factor", 1.0),
            "final_score": mg["final_score"],
            "gate_reason": mg["gate_reason"],
            "match": ops_grade == mg["grade"],
        }
    else:
        d7_block = d7_block if not is_v6 else {}
        grade_consistency = {
            "ops_grade": ops_grade,
            "expected_grade": mg["grade"],
            "base_score": mg["base_score"],
            "d7": mg.get("d7", 5),
            "d7_path": d7_block.get("d7_path", ""),
            "d7_reason": d7_block.get("d7_reason", ""),
            "penetration": mg.get("penetration", 1.0),
            "final_score": mg["final_score"],
            "gate_reason": mg["gate_reason"],
            "match": ops_grade == mg["grade"],
        }

    final_grade = mg["grade"]

    hl_hit = compute_highlight_hit_rate(highlights, heatmap_points)
    prob_hit = compute_problem_cold_hit_rate(problems, heatmap_points)

    effective_grade = ops_grade or "B"
    count_comp = compute_count_compliance(n_highlights, n_problems, effective_grade)

    result["status"] = "ok"
    result["anchor_deviation"] = anchor_dev["avg_abs_diff"]
    result["grade_ok"] = grade_consistency.get("match", False)
    result["structure"] = round(structure_score, 2)
    result["hl_hit"] = hl_hit.get("hit_rate", -1)
    result["prob_hit"] = prob_hit.get("hit_rate", -1)
    result["n_highlights"] = n_highlights
    result["n_problems"] = n_problems

    out_dir.mkdir(parents=True, exist_ok=True)
    common_fields = {
        "anchor_deviation": anchor_dev,
        "grade_consistency": grade_consistency,
        "highlight_hit": hl_hit,
        "problem_cold_hit": prob_hit,
        "count_compliance": count_comp,
        "structure": structure,
        "structure_score": round(structure_score, 2),
        "n_highlights": n_highlights,
    }
    if is_v6:
        detail = {
            "vid": vid,
            "model": model,
            "schema": "v6",
            "title": meta.get("title", vid),
            "duration": meta.get("duration", 0),
            "view_count": meta.get("view_count", 0),
            "ops_scores": ops_scores,
            "ops_weighted": mg["final_score"],
            "ops_grade": final_grade,
            "ops_grade_raw": ops_grade,
            "base_score": mg["base_score"],
            "rhythm_score": mg.get("rhythm_score", 7),
            "rhythm_factor": mg.get("rhythm_factor", 1.0),
            "m1": mg.get("m1", 5),
            "m1_reason": burst_block.get("m1_reason", ""),
            "m2": mg.get("m2", 5),
            "m2_reason": burst_block.get("m2_reason", ""),
            "burst_factor": mg.get("burst_factor", 1.0),
            "final_score": mg["final_score"],
            "gate_reason": mg["gate_reason"],
            **common_fields,
    }
    else:
        detail = {
            "vid": vid,
            "model": model,
            "schema": "v5",
            "title": meta.get("title", vid),
            "duration": meta.get("duration", 0),
            "view_count": meta.get("view_count", 0),
            "ops_scores": ops_scores,
            "ops_weighted": mg["final_score"],
            "ops_grade": final_grade,
            "ops_grade_raw": ops_grade,
            "base_score": mg["base_score"],
            "d7": mg.get("d7", 5),
            "d7_path": (d7_block if not is_v6 else {}).get("d7_path", ""),
            "d7_reason": (d7_block if not is_v6 else {}).get("d7_reason", ""),
            "penetration": mg.get("penetration", 1.0),
            "final_score": mg["final_score"],
            "gate_reason": mg["gate_reason"],
            **common_fields,
    }
    detail["n_highlights"] = n_highlights
    detail["n_problems"] = n_problems
    detail["highlight_ranges"] = [(s, e) for s, e in highlights]
    detail["problem_ranges"] = [(s, e) for s, e in problems]
    detail["llm_output"] = content[:6000]
    detail["ts"] = datetime.now().isoformat()
    _atomic_write_json(out_path, detail)
    return result


# ── 批量运行 ─────────────────────────────────────

def run_batch(videos: list[dict], model: str, system_prompt: str, workers: int, timeout: int, *, force: bool = False, offline: bool = False):
    results = []
    total = len(videos)
    workers = normalize_workers(workers)
    timeout = normalize_timeout(timeout)
    # 单个 task 的最大等待时间 = LLM timeout + 60s 缓冲
    task_deadline = timeout + 60

    def _task(v):
        return analyze_one(v["vid"], model, system_prompt, force=force, offline=offline, timeout=timeout)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_task, v): v for v in videos}
        for i, fut in enumerate(as_completed(futs, timeout=task_deadline * total), 1):
            try:
                r = fut.result(timeout=task_deadline)
            except Exception as e:
                vid = futs[fut]["vid"]
                r = {"vid": vid, "status": "timeout", "error": str(e)[:200]}
                print(f"  [{i}/{total}] {vid[:16]}  ❌ TIMEOUT/ERROR: {e}", flush=True)
            results.append(r)
            status = r.get("status", "?")
            ad = r.get("anchor_deviation", "?")
            go = "✓" if r.get("grade_ok") else "✗"
            st = r.get("structure", "?")
            hh = r.get("hl_hit", "?")
            ph = r.get("prob_hit", "?")
            print(f"  [{i}/{total}] {r['vid'][:16]}  st={status}  anchor_dev={ad}  grade={go}  struct={st}  hl_hit={hh}  prob_cold={ph}", flush=True)
    return results


def build_summary(results: list[dict], model: str, prompt_version: str, benchmark_meta: dict | None = None) -> dict:
    ok = [r for r in results if r.get("status") in ("ok", "cached")]
    anchor_devs = [r["anchor_deviation"] for r in ok if r.get("anchor_deviation", -1) >= 0]
    grade_oks = [r["grade_ok"] for r in ok if r.get("grade_ok") is not None]
    structures = [r["structure"] for r in ok if r.get("structure", -1) >= 0]
    hl_hits = [r["hl_hit"] for r in ok if r.get("hl_hit", -1) >= 0]
    prob_hits = [r["prob_hit"] for r in ok if r.get("prob_hit", -1) >= 0]

    return {
        "model": model,
        "prompt_version": prompt_version,
        "total": len(results),
        "analyzed": len(ok),
        "avg_anchor_deviation": round(sum(anchor_devs) / len(anchor_devs), 2) if anchor_devs else -1,
        "grade_accuracy": round(sum(grade_oks) / len(grade_oks), 3) if grade_oks else 0,
        "avg_structure_score": round(sum(structures) / len(structures), 3) if structures else 0,
        "avg_highlight_hit_rate": round(sum(hl_hits) / len(hl_hits), 3) if hl_hits else -1,
        "avg_problem_cold_hit_rate": round(sum(prob_hits) / len(prob_hits), 3) if prob_hits else -1,
        "n_with_anchor": len(anchor_devs),
        "n_with_highlights": len(hl_hits),
        "n_with_problems": len(prob_hits),
        "benchmark_name": (benchmark_meta or {}).get("name", ""),
        "benchmark_hash": (benchmark_meta or {}).get("sample_hash", ""),
        "benchmark_size": (benchmark_meta or {}).get("sample_size", 0),
        "ts": datetime.now().isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description="Step 1C 运营综合训练")
    parser.add_argument("--model", type=str, default="")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发数（默认3，建议 2-3；会按模型来源自动收口）")
    parser.add_argument("--sample", type=int, default=0)
    parser.add_argument("--benchmark-file", type=str, default="", help="固定 benchmark 样本文件（json）")
    parser.add_argument("--timeout", type=int, default=MIN_TIMEOUT, help="单次调用超时秒数（默认300）")
    parser.add_argument("--prompt-version", type=str, default="v1")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--offline", action="store_true",
                        help="离线模式：不调 LLM，仅复算已缓存的 ops 输出")
    args = parser.parse_args()

    model = args.model.strip() or "Gemini-3-Flash"
    requested_workers = args.workers
    args.workers = normalize_workers(args.workers, [model])
    args.timeout = normalize_timeout(args.timeout)
    if requested_workers != args.workers:
        print(f"  并发已调整为 {args.workers}（请求={requested_workers}，已按模型来源与脚本上限收口）")

    videos = discover_trainable_videos()
    print(f"  发现可训练视频: {len(videos)} 个")

    benchmark_meta = None
    if args.benchmark_file:
        benchmark_path = Path(args.benchmark_file)
        if not benchmark_path.is_absolute():
            benchmark_path = BASE_DIR / args.benchmark_file
        benchmark_meta = json.loads(benchmark_path.read_text("utf-8"))
        bench_vids = {item["vid"] for item in benchmark_meta.get("sample_items", [])}
        videos = [v for v in videos if v["vid"] in bench_vids]
        print(f"  Benchmark 过滤后: {len(videos)} 个")
    elif args.sample and args.sample < len(videos):
        videos = random.sample(videos, args.sample)

    if args.force:
        model_tag = model.replace("/", "-").replace(" ", "_")
        for v in videos:
            p = RESULTS_DIR / model_tag / f"{v['vid']}.ops_analysis.json"
            p.unlink(missing_ok=True)

    if not videos:
        print("  没有可训练的视频")
        return

    print(f"\n{'═' * 60}")
    print(f"  Step 1C 运营综合训练: {len(videos)} 个视频")
    print(f"  模型: {model}")
    print(f"  Prompt: {args.prompt_version}")
    print(f"  模式: {'离线复算' if args.offline else '在线 LLM'}")
    print(f"{'═' * 60}\n")

    system_prompt = load_ops_prompt(args.prompt_version)
    results = run_batch(
        videos, model, system_prompt, args.workers, args.timeout,
        force=args.force, offline=args.offline,
    )

    summary = build_summary(results, model, args.prompt_version, benchmark_meta)

    print(f"\n{'═' * 60}")
    print(f"  Step 1C 运营综合训练汇总")
    print(f"{'═' * 60}")
    print(f"  模型:                {model}")
    print(f"  分析完成:            {summary['analyzed']}/{summary['total']}")
    print(f"  ── 核心指标 ──")
    print(f"  锚点平均偏差:        {summary['avg_anchor_deviation']}（越小越好，目标<1.0）")
    print(f"  评级一致性:          {summary['grade_accuracy']:.1%}")
    print(f"  结构完整性:          {summary['avg_structure_score']:.1%}")
    print(f"  亮点-热点命中率:     {summary['avg_highlight_hit_rate']:.1%}（{summary['n_with_highlights']}个有效样本）")
    print(f"  问题-冷区命中率:     {summary['avg_problem_cold_hit_rate']:.1%}（{summary['n_with_problems']}个有效样本）")
    print(f"{'═' * 60}\n")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    _atomic_write_json(RESULTS_DIR / f"ops_summary_{args.prompt_version}_{ts_tag}.json", summary)
    _atomic_write_json(RESULTS_DIR / f"ops_detail_{args.prompt_version}_{ts_tag}.json", results)
    print(f"  汇总: {RESULTS_DIR / f'ops_summary_{args.prompt_version}_{ts_tag}.json'}")


if __name__ == "__main__":
    main()
