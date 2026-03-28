#!/usr/bin/env python3
"""
replay_train_analyze.py — 重播热点预测训练：用 LLM 分析字幕预测精彩段落，与 heatmap 校准
从 training_ready.json 读取同时有 heatmap + 字幕的视频，
用 step1 prompt 让 LLM 输出精彩段落预测，
然后与 YouTube heatmap 做 F1 校准。

用法：
  python3 scripts/replay_train_analyze.py                          # 全量166个
  python3 scripts/replay_train_analyze.py --model coder-model      # 指定模型
  python3 scripts/replay_train_analyze.py --workers 4              # 并发
  python3 scripts/replay_train_analyze.py --sample 20              # 抽样
  python3 scripts/replay_train_analyze.py --round round1           # 只跑 round1
  python3 scripts/replay_train_analyze.py --prompt-version v1      # 标记 prompt 版本

调用约束（按上游三模型规范）：
  - Claude-S46-F / Claude-S45-F 统一非流式，并由 `lib.llm_client` 自动补 reasoning
  - Gemini-3-Flash-F 不额外传 reasoning，统一保持非流式
  - 默认 `max_tokens=8000`、`timeout=300`，低温校准与并发收口保持不变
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

from lib.llm_client import llm_chat, get_models

TRAINING_DIR = BASE_DIR / "docs" / ".replay_training"
READY_PATH = TRAINING_DIR / "training_ready.json"
PROMPT_DIR = BASE_DIR / "prompts" / "step1"
RESULTS_DIR = TRAINING_DIR / "analysis"

sys.stdout.reconfigure(line_buffering=True)

DEFAULT_WORKERS = 3
MAX_WORKERS = 6
MIN_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3


def normalize_workers(requested: int) -> int:
    return max(1, min(int(requested or DEFAULT_WORKERS), MAX_WORKERS))


def normalize_timeout(requested: int) -> int:
    return max(MIN_TIMEOUT, int(requested or MIN_TIMEOUT))


# ── 工具 ──────────────────────────────────────────


def _atomic_write_json(path: Path, data) -> None:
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


# ── Prompt ────────────────────────────────────────

def load_prompt(model: str, common_file: str = "common.md") -> str:
    common_path = PROMPT_DIR / common_file
    if not common_path.exists():
        common_path = PROMPT_DIR / "common.md"
    common = common_path.read_text("utf-8")

    m = model.lower().strip()
    model_file = PROMPT_DIR / f"{m}.md"
    if not model_file.exists():
        for f in PROMPT_DIR.glob("*.md"):
            if f.stem != "common" and not f.stem.startswith("common_") and m.startswith(f.stem.lower()):
                model_file = f
                break
    if not model_file.exists():
        model_file = PROMPT_DIR / "coder-model.md"

    model_text = model_file.read_text("utf-8")
    return model_text.replace("{{common}}", common)


# ── 时间戳提取 ────────────────────────────────────

TS_RE = r'[\[【\(]?(\d{1,3}):(\d{2})\s*[-–—~到]\s*(\d{1,3}):(\d{2})[\]】\)]?'


def extract_highlights(text: str) -> list[dict]:
    """从 LLM 输出中提取精彩段落的时间戳。"""
    idx = -1
    for kw in ['精彩段落', '别动这些', '热力高峰', '高光段落', '亮点段落']:
        pos = text.find(kw)
        if pos >= 0 and (idx < 0 or pos < idx):
            idx = pos

    if idx >= 0:
        after = text[idx:]
        end_patterns = [
            r'\n#{1,3}\s+(?:\d+[)）]?\s*)?(?:需要改|改法|改进|标题|整体|开头|节奏|数据|观众|内核|问题|选题)',
            r'\n━{3,}',
            r'\n(?:需要改的地方|改法建议|标题建议)',
        ]
        end_pos = len(after)
        for ep in end_patterns:
            m = re.search(ep, after)
            if m and m.start() < end_pos:
                end_pos = m.start()
        section = after[:end_pos]
    else:
        section = text

    highlights = []
    for line in section.split('\n'):
        line = line.strip()
        if not line:
            continue
        if re.match(r'^[-*]\s*\*{0,2}(?:问题|改法|在哪|建议|现状)', line):
            continue
        ranges = []
        for m in re.finditer(TS_RE, line):
            s = int(m.group(1)) * 60 + int(m.group(2))
            e = int(m.group(3)) * 60 + int(m.group(4))
            if e > s:
                ranges.append((float(s), float(e)))
        if not ranges:
            continue
        s, e = ranges[0]
        highlights.append({"start": s, "end": e, "text": line[:100]})

    return highlights


# ── 校准（v2：伪高峰过滤 + 加权覆盖 + 动态回溯） ────


def _get_backtrace_window(duration: float) -> float:
    if duration <= 0:
        return 45
    mins = duration / 60
    if mins < 5:
        return 20
    if mins < 15:
        return 35
    if mins <= 60:
        return 45
    return 60


def _classify_curve(heatmap: list[dict], duration: float) -> str:
    """简化版曲线分型，复用 lib/heatmap.py 的判定逻辑。"""
    if not heatmap or duration <= 0:
        return "unknown"
    values = [h["value"] for h in heatmap]
    first_val = values[0]
    avg_val = sum(values) / len(values)
    mid_s, mid_e = duration * 0.3, duration * 0.7
    mid_vals = [h["value"] for h in heatmap if h["end_time"] > mid_s and h["start_time"] < mid_e]
    first_half = [h["value"] for h in heatmap if h["start_time"] < duration * 0.5]
    second_half = [h["value"] for h in heatmap if h["start_time"] >= duration * 0.5]
    fh_avg = sum(first_half) / len(first_half) if first_half else 0
    sh_avg = sum(second_half) / len(second_half) if second_half else 0
    peak_count = sum(1 for v in values if v >= 0.15)

    seabed = avg_val < 0.03 and len(values) >= 5 and any(v >= 0.5 for v in values[-5:])
    cliff = first_val > 0.3 and fh_avg < first_val * 0.15 and sh_avg < 0.05
    mountain = sh_avg > fh_avg * 0.8 and peak_count >= 5

    if seabed:
        return "seabed"
    if cliff:
        return "cliff"
    if mountain:
        return "mountain"
    return "plain"


def _classify_peak(
    peak: dict, idx: int, heatmap: list[dict],
    duration: float, curve: str,
) -> str:
    """判断单个峰是内容驱动还是伪高峰。"""
    t = peak["start_time"]

    # skip_ending: 最后 15% 且前面 30% 区间均值极低
    if duration > 0 and t > duration * 0.85:
        pre_start = max(0, t - duration * 0.3)
        pre_vals = [h["value"] for h in heatmap
                    if h["start_time"] >= pre_start and h["end_time"] <= t]
        pre_avg = sum(pre_vals) / len(pre_vals) if pre_vals else 0
        if pre_avg < 0.04:
            return "skip_ending"

    # opening_decay: 前 10% + 悬崖型曲线 → 只是开头自然衰减
    if duration > 0 and t < duration * 0.10 and curve == "cliff":
        return "opening_decay"

    # skip_cliff: 悬崖型中，该峰前连续 3 个点 value < 0.05
    if curve in ("cliff", "seabed") and idx >= 3:
        prev_vals = [heatmap[idx - k]["value"] for k in range(1, 4) if idx - k >= 0]
        if prev_vals and all(v < 0.05 for v in prev_vals):
            return "skip_cliff"

    # boredom_skip: 前方有一段连续冷区（≥5个点 value<0.04），
    # 然后突然出现这个峰——说明观众跳过了无聊段直接拖到这里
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


def _merge_adjacent_peaks(peaks: list[dict], heatmap: list[dict]) -> list[dict]:
    """连续 3+ 个点都超阈值的合并为一个区间峰。"""
    if not peaks:
        return []

    hm_indices = {}
    for i, h in enumerate(heatmap):
        hm_indices[id(h)] = i

    merged = []
    group = [peaks[0]]
    for p in peaks[1:]:
        prev = group[-1]
        gap = p["start_time"] - prev["end_time"]
        if gap < 5:
            group.append(p)
        else:
            max_val = max(g["value"] for g in group)
            merged.append({
                "start_time": group[0]["start_time"],
                "end_time": group[-1]["end_time"],
                "value": max_val,
                "_merged_count": len(group),
            })
            group = [p]
    if group:
        max_val = max(g["value"] for g in group)
        merged.append({
            "start_time": group[0]["start_time"],
            "end_time": group[-1]["end_time"],
            "value": max_val,
            "_merged_count": len(group),
        })
    return merged


def _adaptive_threshold(heatmap: list[dict], view_count: int = 0) -> float:
    """根据视频自身的 heatmap 分布计算自适应阈值，解决归一化压缩问题。

    YouTube heatmap 是相对归一化的（max 永远=1.0），当少数亮点极突出时，
    其他"还不错"的段落全被压到极低值。固定阈值会漏掉这些被压缩的精彩段落。

    策略：取 P75（第75百分位）和固定下限中的较大值，确保至少选出 top 25% 的点。
    """
    if not heatmap:
        return 0.35
    values = sorted(h["value"] for h in heatmap)
    n = len(values)
    p75 = values[int(n * 0.75)]
    p50 = values[int(n * 0.50)]
    avg = sum(values) / n

    # 压缩检测：中位数极低说明被压缩严重
    if p50 < 0.05:
        # 严重压缩：用 P75 作为基准，但不低于 avg+1 个标准差
        import statistics
        std = statistics.stdev(values) if n > 1 else 0
        threshold = max(avg + std, p75 * 0.8, 0.05)
    elif p50 < 0.10:
        threshold = max(p75 * 0.85, 0.10)
    else:
        threshold = max(p75 * 0.9, 0.20)

    # 高播放量额外放宽（高基数效应）
    if view_count >= 10_000_000:
        threshold = min(threshold, 0.20)

    # 硬上限：不超过 0.50（否则太严格）；硬下限：不低于 0.03
    return max(0.03, min(threshold, 0.50))


def calibrate(
    highlights: list[dict], heatmap: list[dict],
    duration: float = 0, view_count: int = 0,
) -> dict:
    """v3 校准：自适应阈值 + 伪高峰过滤 + 加权覆盖率 + 动态回溯。"""
    base_threshold = _adaptive_threshold(heatmap, view_count)
    tolerance = 15
    bt_window = _get_backtrace_window(duration)
    curve = _classify_curve(heatmap, duration)

    raw_peaks = [h for h in heatmap if h["value"] > base_threshold and h["start_time"] > 30]

    peak_types: list[str] = []
    for i, p in enumerate(raw_peaks):
        hm_idx = next((j for j, h in enumerate(heatmap) if h is p), i)
        peak_types.append(_classify_peak(p, hm_idx, heatmap, duration, curve))

    content_peaks_raw = [p for p, t in zip(raw_peaks, peak_types) if t == "content"]
    skip_count = sum(1 for t in peak_types if t != "content")

    content_peaks = _merge_adjacent_peaks(content_peaks_raw, heatmap)

    # --- 命中率 ---
    hits = []
    for hl in highlights:
        exp_s = max(0, hl["start"] - tolerance)
        exp_e = hl["end"] + tolerance
        max_hm = 0.0
        for h in heatmap:
            if h["start_time"] < exp_e and h["end_time"] > exp_s:
                max_hm = max(max_hm, h["value"])
        forward_hit = max_hm > base_threshold

        backtrace_hm = 0.0
        bt_start = max(0, hl["start"] - bt_window - tolerance)
        bt_end = hl["start"]
        if bt_end > bt_start:
            for h in heatmap:
                if h["start_time"] < bt_end and h["end_time"] > bt_start:
                    backtrace_hm = max(backtrace_hm, h["value"])
        backtrace_hit = backtrace_hm > base_threshold

        hit = forward_hit or backtrace_hit
        hit_type = "forward" if forward_hit else ("backtrace" if backtrace_hit else "miss")
        hits.append({
            **hl, "heatmap_value": round(max_hm, 3),
            "backtrace_value": round(backtrace_hm, 3),
            "hit": hit, "hit_type": hit_type,
        })

    hit_rate = sum(1 for h in hits if h["hit"]) / len(hits) if hits else 0

    # --- 加权覆盖率（只用 content 类型的合并峰） ---
    total_weight = 0.0
    covered_weight = 0.0
    for p in content_peaks:
        w = p["value"]
        total_weight += w
        for hl in highlights:
            exp_s = max(0, hl["start"] - tolerance)
            exp_e = hl["end"] + tolerance
            if p["start_time"] < exp_e and p["end_time"] > exp_s:
                covered_weight += w
                break
            bt_s = max(0, hl["start"] - bt_window - tolerance)
            bt_e = hl["start"]
            if bt_e > bt_s and p["start_time"] < bt_e and p["end_time"] > bt_s:
                covered_weight += w
                break

    coverage = covered_weight / total_weight if total_weight > 0 else 0
    f1 = 2 * hit_rate * coverage / (hit_rate + coverage) if (hit_rate + coverage) > 0 else 0

    return {
        "num_highlights": len(highlights),
        "num_peaks_raw": len(raw_peaks),
        "num_peaks_content": len(content_peaks),
        "num_peaks_skipped": skip_count,
        "curve_type": curve,
        "threshold": base_threshold,
        "backtrace_window": bt_window,
        "hit_rate": round(hit_rate, 3),
        "coverage": round(coverage, 3),
        "f1": round(f1, 3),
        "hits": hits,
    }


# ── 格式化辅助 ─────────────────────────────────

def fmt_count(n):
    if not n or n == 0: return "未知"
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 1_000: return f"{n/1_000:.1f}K"
    return str(n)


def fmt_dur(sec):
    if not sec: return "未知"
    m, s = divmod(int(sec), 60)
    return f"{m}分{s:02d}秒"


def get_hook_deadline(dur):
    if dur <= 0: return 30
    mins = dur / 60
    if mins <= 2: return 3
    elif mins <= 5: return 15
    elif mins <= 10: return 30
    else: return 45


def get_rhythm_tolerance(dur):
    if not dur or dur <= 0: return "每30-60秒需要有变化"
    mins = dur / 60
    if mins <= 3: return "每15-20秒需要有变化"
    elif mins <= 7: return "每30-40秒需要有变化"
    elif mins <= 12: return "每40-60秒需要有变化"
    elif mins <= 20: return "每60-90秒需要有变化"
    else: return "每60-90秒需要有变化"


# ── 单视频分析 ──────────────────────────────────

def analyze_one(
    vid: str, round_name: str, model: str, system_prompt: str,
    timeout: int = 300,
) -> dict:
    """分析单个视频：LLM预测精彩段落 → 与heatmap校准。"""
    rdir = TRAINING_DIR / round_name
    meta_path = rdir / f"{vid}.meta.json"
    heatmap_path = rdir / f"{vid}.heatmap.json"
    subs_path = rdir / f"{vid}.subs.txt"

    result: dict = {"vid": vid, "round": round_name, "ts": datetime.now().isoformat()}

    # 按模型隔离结果目录
    model_tag = model.replace("/", "-").replace(" ", "_")
    out_dir = RESULTS_DIR / model_tag / round_name
    out_path = out_dir / f"{vid}.analysis.json"
    if out_path.exists():
        try:
            cached = json.loads(out_path.read_text("utf-8"))
            if cached.get("model") == model and cached.get("f1") is not None:
                result["status"] = "cached"
                result["f1"] = cached["f1"]
                return result
        except (json.JSONDecodeError, OSError):
            pass

    if not meta_path.exists() or not heatmap_path.exists() or not subs_path.exists():
        result["status"] = "missing_files"
        return result

    meta = json.loads(meta_path.read_text("utf-8"))
    hm_data = json.loads(heatmap_path.read_text("utf-8"))
    heatmap = hm_data.get("points", [])
    subs_text = subs_path.read_text("utf-8")

    if not heatmap or not subs_text.strip():
        result["status"] = "empty_data"
        return result

    dur = meta.get("duration", 0)
    title = meta.get("title", vid)
    hook = get_hook_deadline(dur)
    rhythm = get_rhythm_tolerance(dur)

    # 字幕密度分析：检测视觉驱动型视频
    import re as _re
    sub_lines = [l for l in subs_text.split("\n") if _re.match(r"\[\d+:\d+\]", l.strip())]
    sub_line_count = len(sub_lines)
    music_count = sum(1 for l in sub_lines if "[Music]" in l or "[Applause]" in l or "[Laughter]" in l)
    visual_hint = ""
    if sub_line_count < 30:
        visual_hint = (
            f"\n- ⚠ 字幕极少（仅{sub_line_count}行），这可能是视觉驱动型视频"
            f"（画面/动作/音乐为主），请用分镜思维脑补画面来推断精彩段落"
        )
    elif music_count > sub_line_count * 0.3:
        visual_hint = (
            f"\n- ⚠ 大量音效标注（{music_count}/{sub_line_count}行），"
            f"视频可能以音乐/画面为主，字幕无法完全反映精彩程度"
        )

    user_msg = (
        f"## 视频信息（元数据）\n"
        f"- 标题: {title}\n- ID: {vid}\n"
        f"- 频道: {meta.get('channel', '未知')}\n"
        f"- 视频时长: {fmt_dur(dur)}\n"
        f"- 播放量: {fmt_count(meta.get('view_count'))}\n"
        f"- 点赞: {fmt_count(meta.get('like_count'))}\n"
        f"- 开头钩子标准: 前{hook}秒内必须抓住人\n"
        f"- 节奏容忍度: {rhythm}"
        f"{visual_hint}\n"
        f"\n## 完整字幕\n{subs_text}"
    )

    start = time.time()
    try:
        content, elapsed, usage = llm_chat(
            model, system_prompt, user_msg,
            max_tokens=8000, temperature=DEFAULT_TEMPERATURE, timeout=normalize_timeout(timeout),
        )
        result["llm_elapsed"] = round(elapsed, 1)
        result["llm_tokens"] = usage.get("total_tokens", 0)
    except Exception as e:
        result["status"] = "llm_fail"
        result["error"] = str(e)[:200]
        return result

    highlights = extract_highlights(content)
    if not highlights:
        result["status"] = "no_highlights"
        result["llm_output_len"] = len(content)
        # 仍然保存 LLM 输出用于调试
        out_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(out_path, {
            "vid": vid, "model": model, "round": round_name,
            "highlights": [], "f1": 0, "hit_rate": 0, "coverage": 0,
            "llm_output": content[:3000],
            "ts": datetime.now().isoformat(),
        })
        result["f1"] = 0
        return result

    cal = calibrate(highlights, heatmap, dur, meta.get("view_count", 0))

    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(out_path, {
        "vid": vid, "model": model, "round": round_name,
        "title": title, "duration": dur,
        "view_count": meta.get("view_count", 0),
        "num_highlights": cal["num_highlights"],
        "num_peaks_raw": cal["num_peaks_raw"],
        "num_peaks_content": cal["num_peaks_content"],
        "num_peaks_skipped": cal["num_peaks_skipped"],
        "curve_type": cal["curve_type"],
        "threshold": cal["threshold"],
        "hit_rate": cal["hit_rate"],
        "coverage": cal["coverage"],
        "f1": cal["f1"],
        "hits": cal["hits"],
        "llm_output": content[:5000],
        "ts": datetime.now().isoformat(),
    })

    result["status"] = "ok"
    result["f1"] = cal["f1"]
    result["hit_rate"] = cal["hit_rate"]
    result["coverage"] = cal["coverage"]
    result["num_highlights"] = cal["num_highlights"]
    result["elapsed"] = round(time.time() - start, 1)
    return result


# ── 批量与汇总 ─────────────────────────────────

def run_batch(videos: list[dict], model: str, system_prompt: str,
              workers: int = DEFAULT_WORKERS, timeout: int = MIN_TIMEOUT) -> list[dict]:
    workers = normalize_workers(workers)
    timeout = normalize_timeout(timeout)
    total = len(videos)
    results: list[dict] = []
    done = 0
    t0 = time.time()

    print(f"\n{'═' * 60}")
    print(f"  重播热点训练: {total} 个视频, 模型={model}, {workers} 线程")
    print(f"{'═' * 60}\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(analyze_one, v["vid"], v["round"], model, system_prompt, timeout): v
            for v in videos
        }
        for future in as_completed(futures):
            v = futures[future]
            done += 1
            try:
                st = future.result()
            except Exception as e:
                st = {"vid": v["vid"], "round": v["round"], "status": "exception",
                       "error": str(e)[:200]}
            results.append(st)

            f1 = st.get("f1", "-")
            status = st.get("status", "?")
            print(f"  [{done}/{total}] {v['vid']}  status={status}  F1={f1}", flush=True)

    wall = round(time.time() - t0, 1)
    print(f"\n  完成: {total} 个, 耗时 {wall}s\n")
    return results


def build_train_summary(results: list[dict], model: str, prompt_ver: str) -> dict:
    ok = [r for r in results if r.get("f1") is not None]
    f1s = [r["f1"] for r in ok]
    hit_rates = [r.get("hit_rate", 0) for r in ok if r.get("hit_rate") is not None]
    coverages = [r.get("coverage", 0) for r in ok if r.get("coverage") is not None]

    avg_f1 = sum(f1s) / len(f1s) if f1s else 0
    avg_hit = sum(hit_rates) / len(hit_rates) if hit_rates else 0
    avg_cov = sum(coverages) / len(coverages) if coverages else 0

    high_f1 = [r for r in ok if r["f1"] >= 0.6]
    mid_f1 = [r for r in ok if 0.3 <= r["f1"] < 0.6]
    low_f1 = [r for r in ok if r["f1"] < 0.3]

    status_dist = {}
    for r in results:
        s = r.get("status", "unknown")
        status_dist[s] = status_dist.get(s, 0) + 1

    summary = {
        "model": model,
        "prompt_version": prompt_ver,
        "total": len(results),
        "analyzed": len(ok),
        "avg_f1": round(avg_f1, 3),
        "avg_hit_rate": round(avg_hit, 3),
        "avg_coverage": round(avg_cov, 3),
        "high_f1_count": len(high_f1),
        "mid_f1_count": len(mid_f1),
        "low_f1_count": len(low_f1),
        "status_distribution": status_dist,
        "f1_distribution": {
            ">=0.8": sum(1 for f in f1s if f >= 0.8),
            "0.6-0.8": sum(1 for f in f1s if 0.6 <= f < 0.8),
            "0.4-0.6": sum(1 for f in f1s if 0.4 <= f < 0.6),
            "0.2-0.4": sum(1 for f in f1s if 0.2 <= f < 0.4),
            "<0.2": sum(1 for f in f1s if f < 0.2),
        },
        "ts": datetime.now().isoformat(),
    }
    return summary


def print_train_summary(s: dict):
    print(f"\n{'═' * 60}")
    print(f"  重播热点训练汇总")
    print(f"{'═' * 60}")
    print(f"  模型: {s['model']}")
    print(f"  Prompt: {s['prompt_version']}")
    print(f"  分析完成: {s['analyzed']}/{s['total']}")
    print(f"  平均 F1:      {s['avg_f1']:.1%}")
    print(f"  平均命中率:   {s['avg_hit_rate']:.1%}")
    print(f"  平均覆盖率:   {s['avg_coverage']:.1%}")
    print(f"  F1分布: {s['f1_distribution']}")
    print(f"  高F1(>=0.6): {s['high_f1_count']}  中(0.3-0.6): {s['mid_f1_count']}  低(<0.3): {s['low_f1_count']}")
    print(f"{'═' * 60}\n")


# ── CLI ───────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="重播热点预测训练分析")
    parser.add_argument("--model", type=str, default="", help="LLM 模型 (默认用 model-settings 的 story 模型)")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发线程数（默认3，建议 2-3，最大 6）")
    parser.add_argument("--round", type=str, help="只跑指定 round")
    parser.add_argument("--sample", type=int, help="随机抽样 N 个")
    parser.add_argument("--prompt-version", type=str, default="v1-baseline", help="标记 prompt 版本")
    parser.add_argument("--timeout", type=int, default=MIN_TIMEOUT, help="LLM 超时秒数（默认300）")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新分析")
    parser.add_argument("--common-file", type=str, default="common.md", help="使用的 common prompt 文件名")
    args = parser.parse_args()

    requested_workers = args.workers
    args.workers = normalize_workers(args.workers)
    args.timeout = normalize_timeout(args.timeout)
    if requested_workers != args.workers:
        print(f"  并发已调整为 {args.workers}（请求={requested_workers}，脚本上限={MAX_WORKERS}）")

    model = args.model.strip() or "Gemini-3-Flash"

    ready = json.loads(READY_PATH.read_text("utf-8"))
    videos = [v for v in ready["videos"] if v["has_heatmap"] and v["has_subs"]]

    if args.round:
        videos = [v for v in videos if v["round"] == args.round]

    if args.sample and args.sample < len(videos):
        videos = random.sample(videos, args.sample)

    if args.force:
        model_tag = model.replace("/", "-").replace(" ", "_")
        for v in videos:
            p = RESULTS_DIR / model_tag / v["round"] / f"{v['vid']}.analysis.json"
            p.unlink(missing_ok=True)

    if not videos:
        print("  没有可分析的视频（需要同时有 heatmap + 字幕）")
        return

    print(f"  可分析视频: {len(videos)} (有heatmap+字幕)")
    print(f"  模型: {model}")
    print(f"  Prompt: {args.prompt_version}")

    system_prompt = load_prompt(model, args.common_file)
    results = run_batch(videos, model, system_prompt, args.workers, args.timeout)

    summary = build_train_summary(results, model, args.prompt_version)
    print_train_summary(summary)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    summary_path = RESULTS_DIR / f"train_summary_{args.prompt_version}_{ts_tag}.json"
    _atomic_write_json(summary_path, summary)

    detail_path = RESULTS_DIR / f"train_detail_{args.prompt_version}_{ts_tag}.json"
    _atomic_write_json(detail_path, results)

    print(f"  汇总: {summary_path}")
    print(f"  详情: {detail_path}")


if __name__ == "__main__":
    main()
