#!/usr/bin/env python3
"""封面多版本 A/B/C 回测脚本。"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import queue
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.cover_analysis import step_cover
from lib.llm_client import clamp_llm_workers, get_stage_candidates

SAMPLES_PATH = BASE_DIR / "data" / "cover_ab_samples.json"
RESULTS_DIR = BASE_DIR / "docs" / ".sub_cache"
GRADE_ORDER = ["B-/C", "B", "B+", "A-", "A", "A+", "S"]
GRADE_NUM = {grade: idx for idx, grade in enumerate(GRADE_ORDER)}
GRADE_NORMALIZE = {
    "D": "B-/C",
    "C": "B-/C",
    "B-/C": "B-/C",
    "B": "B",
    "B+": "B+",
    "A-": "A-",
    "A": "A",
    "A+": "A+",
    "S": "S",
    "SSS": "S",
}
DEFAULT_MODES = ["v10", "v10_5", "v11b"]
PILOT_MODES = ["v11a", "v11b"]


def load_samples(limit: int = 0, samples_path: Path = SAMPLES_PATH) -> list[dict]:
    data = json.loads(samples_path.read_text(encoding="utf-8"))
    samples = data.get("samples", []) if isinstance(data, dict) else []
    if limit > 0:
        return samples[:limit]
    return samples


def normalize_grade(grade: str | None) -> str | None:
    if not grade:
        return None
    return GRADE_NORMALIZE.get(str(grade).strip().upper(), str(grade).strip())


def extract_grade(text: str) -> str | None:
    patterns = [
        r"最终评级[^|]*\|\s*\*{0,2}(SSS|S|A\+|A-|A|B\+|B|B-/C|C|D)\s*级?\*{0,2}",
        r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(SSS|S|A\+|A-|A|B\+|B|B-/C|C|D)",
        r"评级[：:]\s*\*{0,2}(SSS|S|A\+|A-|A|B\+|B|B-/C|C|D)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text or "", re.IGNORECASE)
        if match:
            return normalize_grade(match.group(1))
    return None


def extract_prediction_bucket(text: str) -> str | None:
    match = re.search(
        r"频道内点击表现\s*\|\s*(Top 10%|Top 30%|中位|Bottom 30%)",
        text or "",
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    return None


def grade_distance(ai_grade: str | None, human_grade: str | None) -> int | None:
    a = GRADE_NUM.get(normalize_grade(ai_grade) or "", -1)
    h = GRADE_NUM.get(normalize_grade(human_grade) or "", -1)
    if a < 0 or h < 0:
        return None
    return abs(a - h)


def truth_to_bucket(sample: dict) -> str | None:
    truth_group = str(sample.get("truth_group") or sample.get("_truth_group") or "").strip().lower()
    if truth_group == "top":
        return "Top 30%"
    if truth_group == "bottom":
        return "Bottom 30%"
    return None


def _step_cover_worker(vid: str, meta: dict, cover_candidates: list[dict], mode: str, out_queue) -> None:
    try:
        text = step_cover(vid, meta, cover_candidates=cover_candidates, cover_mode=mode)
        out_queue.put({"status": "ok", "text": text or ""})
    except Exception as exc:
        out_queue.put({"status": "error", "error": f"{type(exc).__name__}: {exc}"})


def _run_step_cover_with_timeout(
    vid: str,
    meta: dict,
    cover_candidates: list[dict],
    mode: str,
    mode_timeout_sec: float,
) -> dict:
    started = time.time()
    if mode_timeout_sec <= 0:
        try:
            text = step_cover(vid, meta, cover_candidates=cover_candidates, cover_mode=mode)
            elapsed = time.time() - started
            return {"status": "ok", "text": text or "", "elapsed": elapsed}
        except Exception as exc:
            elapsed = time.time() - started
            return {
                "status": "error",
                "text": "",
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed": elapsed,
            }

    ctx = mp.get_context("spawn")
    out_queue = ctx.Queue()
    process = ctx.Process(
        target=_step_cover_worker,
        args=(vid, meta, cover_candidates, mode, out_queue),
    )
    process.start()
    try:
        process.join(timeout=mode_timeout_sec)
        elapsed = time.time() - started
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
            return {
                "status": "timeout",
                "text": "",
                "error": f"单模式超时（>{int(mode_timeout_sec)}s）",
                "elapsed": elapsed,
            }
        try:
            payload = out_queue.get(timeout=1)
        except queue.Empty:
            return {
                "status": "error",
                "text": "",
                "error": f"子进程未返回结果（exit_code={process.exitcode}）",
                "elapsed": elapsed,
            }
        payload["elapsed"] = elapsed
        payload.setdefault("text", "")
        return payload
    finally:
        out_queue.close()
        out_queue.join_thread()


def _grade_summary(text: str, elapsed: float, *, status: str = "ok", error: str = "") -> dict:
    return {
        "grade": extract_grade(text),
        "predicted_bucket": extract_prediction_bucket(text),
        "elapsed": round(elapsed, 1),
        "length": len(text or ""),
        "preview": (text or "")[:1200],
        "full_text": text or "",
        "status": status,
        "error": error,
    }


def _mode_slug(modes: list[str]) -> str:
    return "_vs_".join(modes)


def _result_paths(modes: list[str]) -> tuple[Path, Path]:
    slug = _mode_slug(modes)
    return (
        RESULTS_DIR / f"cover_ab_{slug}.json",
        RESULTS_DIR / f"cover_ab_{slug}.html",
    )


def _sample_cache_path(sample: dict, modes: list[str]) -> Path:
    return RESULTS_DIR / f"cover_ab_{_mode_slug(modes)}_{sample.get('vid','unknown')}.json"


def run_one(
    sample: dict,
    cover_candidates: list[dict],
    modes: list[str],
    force: bool = False,
    mode_timeout_sec: float = 0,
) -> dict:
    cache_path = _sample_cache_path(sample, modes)
    if cache_path.exists() and not force:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        has_failed_mode = any(
            str(cached.get(mode, {}).get("status") or "ok") != "ok"
            for mode in modes
        )
        if not has_failed_mode:
            return cached

    vid = str(sample.get("vid") or "").strip()
    meta = {
        "title": sample.get("title", ""),
        "channel": sample.get("channel", ""),
        "duration": sample.get("duration", 0),
        "_truth_group": sample.get("_truth_group", sample.get("truth_group", "")),
    }

    result = {
        "vid": vid,
        "title": sample.get("title", ""),
        "channel": sample.get("channel", ""),
        "human_grade": normalize_grade(sample.get("human_grade")),
        "truth_group": sample.get("_truth_group", sample.get("truth_group", "")),
        "daily_views": sample.get("_daily_views", sample.get("daily_views", 0)),
    }

    elapsed_total = 0.0
    for mode in modes:
        mode_result = _run_step_cover_with_timeout(
            vid,
            meta,
            cover_candidates,
            mode,
            mode_timeout_sec=mode_timeout_sec,
        )
        elapsed_total += float(mode_result.get("elapsed") or 0.0)
        result[mode] = _grade_summary(
            mode_result.get("text", ""),
            float(mode_result.get("elapsed") or 0.0),
            status=str(mode_result.get("status") or "ok"),
            error=str(mode_result.get("error") or ""),
        )

    result["elapsed_total"] = round(elapsed_total, 1)
    result["winners"] = compute_winners(result, modes)

    cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def compute_winners(result: dict, modes: list[str]) -> dict:
    human_grade = result.get("human_grade")
    gaps: dict[str, int] = {}
    for mode in modes:
        gap = grade_distance(result.get(mode, {}).get("grade"), human_grade)
        if gap is not None:
            gaps[mode] = gap

    if not gaps:
        return {"best_modes": [], "best_gap": None, "label": "no_grade"}

    best_gap = min(gaps.values())
    best_modes = [mode for mode, gap in gaps.items() if gap == best_gap]
    label = "tie" if len(best_modes) != 1 else f"{best_modes[0]}_best"
    return {
        "best_modes": best_modes,
        "best_gap": best_gap,
        "gaps": gaps,
        "label": label,
    }


def compute_stats(results: list[dict], key: str) -> dict:
    exact = 0
    within1 = 0
    valid = 0
    high_total = 0
    high_hit = 0
    low_total = 0
    low_hit = 0
    prediction_total = 0
    prediction_hit = 0
    dist: Counter[str] = Counter()
    pred_dist: Counter[str] = Counter()

    for item in results:
        human_grade = normalize_grade(item.get("human_grade"))
        ai_grade = normalize_grade(item.get(key, {}).get("grade"))
        h = GRADE_NUM.get(human_grade or "", -1)
        a = GRADE_NUM.get(ai_grade or "", -1)
        if a >= 0 and h >= 0:
            valid += 1
            dist[ai_grade or "—"] += 1
            diff = abs(a - h)
            if diff == 0:
                exact += 1
            if diff <= 1:
                within1 += 1
            if h >= GRADE_NUM["A"]:
                high_total += 1
                if a >= GRADE_NUM["A"]:
                    high_hit += 1
            if h <= GRADE_NUM["B"]:
                low_total += 1
                if a <= GRADE_NUM["B"]:
                    low_hit += 1

        truth_bucket = truth_to_bucket(item)
        pred_bucket = item.get(key, {}).get("predicted_bucket")
        if truth_bucket and pred_bucket:
            prediction_total += 1
            pred_dist[pred_bucket] += 1
            if truth_bucket == pred_bucket:
                prediction_hit += 1

    return {
        "valid": valid,
        "exact": exact,
        "exact_rate": round(exact / valid, 3) if valid else 0,
        "within1": within1,
        "within1_rate": round(within1 / valid, 3) if valid else 0,
        "high_total": high_total,
        "high_hit": high_hit,
        "high_hit_rate": round(high_hit / high_total, 3) if high_total else 0,
        "low_total": low_total,
        "low_hit": low_hit,
        "low_hit_rate": round(low_hit / low_total, 3) if low_total else 0,
        "prediction_total": prediction_total,
        "prediction_hit": prediction_hit,
        "prediction_hit_rate": round(prediction_hit / prediction_total, 3) if prediction_total else 0,
        "distribution": dict(dist),
        "prediction_distribution": dict(pred_dist),
    }


def compute_comparison(results: list[dict], modes: list[str]) -> dict:
    winners: Counter[str] = Counter()
    ties = 0
    no_grade = 0
    for item in results:
        label = item.get("winners", {}).get("label")
        if label == "no_grade":
            no_grade += 1
            continue
        best_modes = item.get("winners", {}).get("best_modes", [])
        if len(best_modes) == 1:
            winners[best_modes[0]] += 1
        else:
            ties += 1
    return {
        "wins": dict(winners),
        "ties": ties,
        "no_grade": no_grade,
        "modes": modes,
    }


def _mode_result_brief(mode_result: dict) -> str:
    grade = str(mode_result.get("grade") or "").strip()
    if grade:
        return grade
    status = str(mode_result.get("status") or "ok")
    if status == "timeout":
        return "超时"
    if status == "error":
        return "失败"
    return "—"


def _mode_result_subtext(mode_result: dict) -> str:
    predicted_bucket = str(mode_result.get("predicted_bucket") or "").strip()
    if predicted_bucket:
        return predicted_bucket
    status = str(mode_result.get("status") or "ok")
    if status == "timeout":
        return str(mode_result.get("error") or "单模式超时")
    if status == "error":
        return str(mode_result.get("error") or "执行失败")
    return "—"


def generate_html_report(results: list[dict], summary: dict, modes: list[str], title: str) -> str:
    def pct(value: float) -> str:
        return f"{value * 100:.1f}%"

    generated_at = summary["generated_at"]
    comparison = summary["comparison"]
    stat_cards = []
    stat_rows = []
    for mode in modes:
        stats = summary[mode]
        stat_cards.extend([
            f"<div class='card'><div class='label'>{mode} 精确一致率</div><div class='value'>{pct(stats['exact_rate'])}</div></div>",
            f"<div class='card'><div class='label'>{mode} ±1 档命中率</div><div class='value'>{pct(stats['within1_rate'])}</div></div>",
        ])
        stat_rows.append(
            "<tr>"
            f"<td>{mode}</td>"
            f"<td>{pct(stats['exact_rate'])}</td>"
            f"<td>{pct(stats['within1_rate'])}</td>"
            f"<td>{pct(stats['high_hit_rate'])}</td>"
            f"<td>{pct(stats['low_hit_rate'])}</td>"
            f"<td>{pct(stats['prediction_hit_rate'])}</td>"
            "</tr>"
        )

    for mode in modes:
        stat_cards.append(
            f"<div class='card'><div class='label'>{mode} 单独胜出</div><div class='value'>{comparison['wins'].get(mode, 0)}</div></div>"
        )
    stat_cards.append(f"<div class='card'><div class='label'>平局</div><div class='value'>{comparison['ties']}</div></div>")

    header_cols = "".join(f"<th>{mode}</th>" for mode in modes)
    rows = []
    for item in results:
        best_modes = item.get("winners", {}).get("best_modes", [])
        winner = " / ".join(best_modes) if best_modes else item.get("winners", {}).get("label", "—")
        mode_cells = "".join(
            f"<td>{_mode_result_brief(item.get(mode, {}))}<br><span class='sub'>{_mode_result_subtext(item.get(mode, {}))}</span></td>"
            for mode in modes
        )
        rows.append(
            "<tr>"
            f"<td><code>{item['vid']}</code></td>"
            f"<td>{item['title'][:70]}</td>"
            f"<td>{item.get('human_grade') or '—'}<br><span class='sub'>{item.get('truth_group') or '—'}</span></td>"
            f"{mode_cells}"
            f"<td>{winner}</td>"
            f"<td>{item.get('elapsed_total', 0):.1f}s</td>"
            "</tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <title>{title}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 1440px; margin: 0 auto; padding: 24px; background: #fafafa; color: #0f172a; }}
    h1 {{ margin-bottom: 8px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 20px 0; }}
    .card {{ background: white; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px 16px; }}
    .label {{ font-size: 12px; color: #64748b; }}
    .value {{ font-size: 28px; font-weight: 700; margin-top: 6px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; border: 1px solid #e2e8f0; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 14px; vertical-align: top; }}
    th {{ background: #f8fafc; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .sub {{ color: #64748b; font-size: 12px; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  <p>生成时间：{generated_at} | 样本数：{summary['sample_count']} | 模式：{', '.join(modes)}</p>

  <h2>总体结论</h2>
  <div class="grid">
    {''.join(stat_cards)}
  </div>

  <h2>关键指标</h2>
  <table>
    <tr><th>版本</th><th>精确一致率</th><th>±1 档命中率</th><th>高潜识别率</th><th>低档识别率</th><th>预测命中率</th></tr>
    {''.join(stat_rows)}
  </table>

  <h2>逐样本结果</h2>
  <table>
    <tr>
      <th>视频</th>
      <th>标题</th>
      <th>人工 / truth</th>
      {header_cols}
      <th>最佳版本</th>
      <th>耗时</th>
    </tr>
    {''.join(rows)}
  </table>
</body>
</html>
"""


def parse_modes(raw: str, pilot: bool) -> list[str]:
    if pilot:
        return PILOT_MODES[:]
    if not raw.strip():
        return DEFAULT_MODES[:]
    return [part.strip() for part in raw.split(",") if part.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="封面多版本 A/B/C 回测")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 个样本；默认跑样本文件全部")
    parser.add_argument("--samples-file", type=str, default="", help="自定义样本文件路径，默认使用 cover_ab_samples.json")
    parser.add_argument("--workers", type=int, default=2, help="并发数，默认 2")
    parser.add_argument("--force", action="store_true", help="忽略缓存重跑")
    parser.add_argument("--stagger", type=float, default=2.0, help="并发启动间隔秒数")
    parser.add_argument("--modes", type=str, default=",".join(DEFAULT_MODES), help="要跑的版本列表，逗号分隔")
    parser.add_argument("--pilot", action="store_true", help="直接跑 v11a/v11b pilot")
    parser.add_argument("--mode-timeout-sec", type=float, default=420.0, help="单个模式的硬超时秒数，默认 420；设为 0 表示不启用")
    parser.add_argument("--title", type=str, default="", help="报告标题，默认自动生成")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    samples_path = Path(args.samples_file).expanduser() if args.samples_file else SAMPLES_PATH
    samples = load_samples(limit=args.limit, samples_path=samples_path)
    modes = parse_modes(args.modes, pilot=args.pilot)
    cover_candidates = get_stage_candidates("cover")
    models = [str(candidate.get("model") or "") for candidate in cover_candidates]
    workers = clamp_llm_workers(args.workers, models)
    title = args.title.strip() or f"Cover {' vs '.join(modes)} 回测"
    results_json_path, report_html_path = _result_paths(modes)

    print(f"样本文件: {samples_path}")
    print(f"样本数: {len(samples)}")
    print(f"运行模式: {modes}")
    print(f"封面模型候选链: {models}")
    print(f"并发: {workers}")
    print(f"单模式超时: {args.mode_timeout_sec}s")
    print()

    results: list[dict] = []

    def worker(sample: dict, idx: int) -> dict:
        if idx > 0 and workers > 1:
            time.sleep((idx % workers) * args.stagger)
        return run_one(
            sample,
            cover_candidates,
            modes=modes,
            force=args.force,
            mode_timeout_sec=args.mode_timeout_sec,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(worker, sample, idx): sample for idx, sample in enumerate(samples)}
        for done_count, future in enumerate(as_completed(futures), start=1):
            result = future.result()
            results.append(result)
            grades = " | ".join(
                f"{mode}={_mode_result_brief(result.get(mode, {}))}"
                for mode in modes
            )
            print(
                f"[{done_count}/{len(samples)}] {result['vid']} | 人工={result.get('human_grade') or '—'} | {grades} | 最佳={','.join(result.get('winners', {}).get('best_modes', [])) or result.get('winners', {}).get('label')}",
                flush=True,
            )

    results.sort(key=lambda item: GRADE_NUM.get(item.get("human_grade") or "", 99))
    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "sample_count": len(results),
        "modes": modes,
        "comparison": compute_comparison(results, modes),
        "results": results,
    }
    for mode in modes:
        summary[mode] = compute_stats(results, mode)

    results_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    report_html_path.write_text(generate_html_report(results, summary, modes, title), encoding="utf-8")

    print()
    print("=== 汇总 ===")
    for mode in modes:
        stats = summary[mode]
        print(
            f"{mode}: 精确 {stats['exact']}/{stats['valid']} | ±1档 {stats['within1']}/{stats['valid']} | 预测命中 {stats['prediction_hit']}/{stats['prediction_total']}"
        )
    print(f"单独胜出: {summary['comparison']['wins']} | tie={summary['comparison']['ties']}")
    print(f"JSON: {results_json_path}")
    print(f"HTML: {report_html_path}")


if __name__ == "__main__":
    main()
