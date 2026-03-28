#!/usr/bin/env python3
"""
Step 3.7 多模型对比训练：用多个模型对有 heatmap 的样本做热点校准，生成对比报告。

用法：
  python3 scripts/train_step3_7_models.py                    # 自动筛选合适样本
  python3 scripts/train_step3_7_models.py --vids vid1 vid2   # 指定 vid
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.llm_client import llm_chat, load_prompt, get_stage_config, clamp_llm_workers  # noqa: E402
from scripts.heatmap_calibrate import calibrate_video, extract_highlights  # noqa: E402

CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
OUTPUT_DIR = BASE_DIR / "docs" / ".step37_training"

MODELS = [
    "Claude-S46-F",
    "nv-kimi-k2-instruct",
]


def _find_eligible_vids(limit: int = 5) -> list[str]:
    """找出有 heatmap 且命中率 < 70% 的样本。"""
    reports = sorted(CACHE_DIR.glob("*.report.md"))
    vids = []
    for r in reports:
        vid = r.stem.replace(".report", "")
        if vid.startswith("txt_"):
            continue
        content = r.read_text(encoding="utf-8")
        if "## 亮点深拆" not in content:
            continue
        highlights = extract_highlights(content)
        if len(highlights) < 2:
            continue
        meta_path = CACHE_DIR / f"{vid}.meta.json"
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        try:
            cal = calibrate_video(vid, report_text=content, meta_dict=meta)
        except Exception:
            continue
        if not cal:
            continue
        hit_rate = float(cal.get("hit_rate") or 0)
        if hit_rate < 0.7:
            vids.append((vid, hit_rate, cal))
            if len(vids) >= limit:
                break
    return vids


def _build_correction_text(cal: dict, report: str) -> tuple[str, str]:
    """从校准数据构建误报/漏报文本，返回 (correction_text, highlight_section)。"""
    hit_rate = float(cal.get("hit_rate") or 0)
    misses = [h for h in cal.get("hits", []) if isinstance(h, dict) and not h.get("hit")]
    highlights = extract_highlights(report)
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

    parts = [f"当前重播热点命中率仅 {hit_rate:.0%}，请只修正《亮点深拆》章节中的片段选择。"]
    if misses:
        parts.append("\n这些片段更像误报，建议移除、降级或替换：")
        for item in misses[:5]:
            m1, s1 = divmod(int(float(item.get("start") or 0)), 60)
            m2, s2 = divmod(int(float(item.get("end") or 0)), 60)
            parts.append(
                f"- [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={float(item.get('heatmap_value') or 0):.2f} | {str(item.get('title') or '')[:32]}"
            )
    if uncovered:
        parts.append("\n这些 heatmap 高峰尚未被亮点深拆覆盖，建议优先考虑补入：")
        for item in uncovered:
            start = int(float(item.get("start_time") or 0))
            end = int(float(item.get("end_time") or start + 30))
            m1, s1 = divmod(start, 60)
            m2, s2 = divmod(end, 60)
            parts.append(f"- [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] heatmap={float(item.get('value') or 0):.2f}")

    correction_text = "\n".join(parts)

    hl_match = re.search(r"(## 亮点深拆.*?)(?=\n## |\n<!--|\Z)", report, re.DOTALL)
    highlight_section = hl_match.group(1).strip() if hl_match else ""

    return correction_text, highlight_section


def run_calibration_single(
    vid: str, model: str, prompt: str, correction_text: str, highlight_section: str
) -> dict:
    _, base_url, api_key = get_stage_config("step3")

    user_msg = (
        f"## 当前亮点深拆章节\n\n{highlight_section}\n\n"
        f"---\n\n## 校准反馈\n\n{correction_text}"
    )

    start = time.time()
    try:
        out, elapsed, usage = llm_chat(
            model, prompt, user_msg,
            max_tokens=2000, temperature=0.1, timeout=300,
            base_url=base_url, api_key=api_key,
        )
        tokens = usage.get("total_tokens", 0)
        print(
            f"    {model:25s} | {vid} | {len(out):5d}字 | {elapsed:.1f}s | tokens={tokens}",
            flush=True,
        )
        return {
            "model": model,
            "vid": vid,
            "output_len": len(out),
            "elapsed": round(elapsed, 1),
            "tokens": tokens,
            "raw_output": out,
        }
    except Exception as e:
        elapsed = time.time() - start
        print(f"    {model:25s} | {vid} | ERROR | {e}", flush=True)
        return {
            "model": model,
            "vid": vid,
            "output_len": 0,
            "elapsed": round(elapsed, 1),
            "tokens": 0,
            "error": str(e),
        }


def print_comparison(results: list[dict], vids_info: list[tuple]):
    print("\n" + "=" * 80)
    print("  Step 3.7 四模型对比汇总")
    print("=" * 80)

    header = f"{'模型':25s} | {'样本':4s} | {'成功':4s} | {'avg字数':7s} | {'avg秒':6s}"
    print(header)
    print("-" * len(header))

    for model in MODELS:
        model_results = [r for r in results if r["model"] == model]
        total = len(model_results)
        ok_n = sum(1 for r in model_results if r["output_len"] > 20)
        avg_len = sum(r["output_len"] for r in model_results) / max(total, 1)
        avg_sec = sum(r["elapsed"] for r in model_results) / max(total, 1)
        print(f"{model:25s} | {total:4d} | {ok_n:4d} | {avg_len:7.0f} | {avg_sec:6.1f}")


def main():
    parser = argparse.ArgumentParser(description="Step 3.7 四模型对比训练")
    parser.add_argument("--vids", nargs="*", help="指定 vid 列表")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    prompt = load_prompt("step3_7") or ""
    if not prompt:
        print("WARNING: step3_7 prompt 未加载")

    if args.vids:
        vids_info = []
        for vid in args.vids:
            report = (CACHE_DIR / f"{vid}.report.md").read_text(encoding="utf-8") if (CACHE_DIR / f"{vid}.report.md").exists() else ""
            meta = {}
            meta_path = CACHE_DIR / f"{vid}.meta.json"
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            cal = calibrate_video(vid, report_text=report, meta_dict=meta) if report else None
            if cal:
                vids_info.append((vid, float(cal.get("hit_rate") or 0), cal))
    else:
        print("  正在筛选有 heatmap 且命中率 < 70% 的样本...", flush=True)
        vids_info = _find_eligible_vids(5)

    if not vids_info:
        print("没有找到合适的样本（需要有 heatmap 且命中率 < 70%）")
        print("Step 3.7 多模型对比跳过。")
        sys.exit(0)

    pool_workers = clamp_llm_workers(len(MODELS), MODELS)

    print(f"\nStep 3.7 多模型对比训练")
    print(f"  样本: {len(vids_info)} 个")
    for vid, hr, _ in vids_info:
        print(f"    {vid} (命中率 {hr:.0%})")
    print(f"  模型: {', '.join(MODELS)}")
    print(f"  并行策略: 每个样本最多 {pool_workers} 路并行（遵守上游限制）")
    print()

    all_results = []

    for i, (vid, hr, cal) in enumerate(vids_info, 1):
        report = (CACHE_DIR / f"{vid}.report.md").read_text(encoding="utf-8")
        correction_text, highlight_section = _build_correction_text(cal, report)

        if not correction_text or not highlight_section:
            print(f"  [{i}/{len(vids_info)}] {vid} - 校准数据不完整，跳过")
            continue

        print(f"  [{i}/{len(vids_info)}] {vid} (命中率 {hr:.0%}) — {len(MODELS)} 模型调度，最多 {pool_workers} 路并行", flush=True)
        with ThreadPoolExecutor(max_workers=pool_workers) as pool:
            futures = {
                pool.submit(run_calibration_single, vid, model, prompt, correction_text, highlight_section): model
                for model in MODELS
            }
            for future in as_completed(futures):
                all_results.append(future.result())
        print(f"    [{i}/{len(vids_info)}] {vid} — 完成", flush=True)
        if i < len(vids_info):
            time.sleep(3)

    print_comparison(all_results, vids_info)

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_path = OUTPUT_DIR / f"step37_comparison_{ts}.json"
    save_data = [{k: v for k, v in r.items() if k != "raw_output"} for r in all_results]
    out_path.write_text(json.dumps(save_data, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_path = OUTPUT_DIR / f"step37_raw_{ts}.json"
    raw_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n  对比数据: {out_path}")
    print(f"  原始输出: {raw_path}")


if __name__ == "__main__":
    main()
