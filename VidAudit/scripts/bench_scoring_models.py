#!/usr/bin/env python3
"""评分阶段模型对比 benchmark。

用法:
    python3 VidAudit/scripts/bench_scoring_models.py [--samples N] [--concurrency C]

从 .sub_cache 中已有的 stage 产物直接构建评分输入，
分别用 3 个候选模型调用 llm_chat，收集结果并输出对比报告。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.llm_client import llm_chat, load_prompt, load_title, format_count, format_duration
from lib.anchor_scores import format_anchor_scores
from lib.scoring_dims import hook_window_sec
from pipeline import _validate_scoring_output, _build_scoring_user_msg

CACHE = ROOT / "docs" / ".sub_cache"
MCFAN_BASE = "https://api.mcfan.tv/v1"
MCFAN_KEY = "sk-cursor"

BENCH_MODELS = [
    "hunyuan-2.0-instruct-TX",
    "glm-5-TX",
    "kimi-k2.5-TX",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def find_usable_samples(max_count: int) -> list[dict]:
    """从 .sub_cache 找出可用于评分 benchmark 的样本。"""
    video_samples = []
    text_samples = []

    for story_f in sorted(CACHE.glob("*.step-01-01-story.md")):
        vid = story_f.stem.replace(".step-01-01-story", "")
        data_f = CACHE / f"{vid}.step-01-02-data.md"
        diag_f = CACHE / f"{vid}.step-01-05-diagnosis.md"
        meta_f = CACHE / f"{vid}.meta.json"

        if not data_f.exists() or not diag_f.exists():
            continue

        entry = {
            "vid": vid,
            "is_text": vid.startswith("txt_"),
            "story": _read(story_f),
            "data": _read(data_f),
            "diagnosis": _read(diag_f),
            "cover": _read(CACHE / f"{vid}.step-01-03-cover.md"),
            "premise": _read(CACHE / f"{vid}.step-00-09-premise.md"),
            "visual_pre": _read(CACHE / f"{vid}.step-01-04-visual-precheck.md"),
            "meta": json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else {},
        }

        if entry["is_text"]:
            text_samples.append(entry)
        else:
            video_samples.append(entry)

    random.seed(42)
    text_pick = text_samples[:max_count]
    video_budget = max_count - len(text_pick)
    if len(video_samples) > video_budget:
        video_pick = random.sample(video_samples, video_budget)
    else:
        video_pick = video_samples

    samples = video_pick + text_pick
    random.shuffle(samples)
    return samples


def build_scoring_input(sample: dict) -> tuple[str, str]:
    vid = sample["vid"]
    meta = sample["meta"]
    is_text = sample["is_text"]

    if is_text:
        prompt_path = ROOT / "prompts" / "step-01-06-scoring" / "common_text.md"
        system_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else load_prompt("step-01-06-scoring")
    else:
        system_prompt = load_prompt("step-01-06-scoring")

    anchors = {}
    anchor_f = CACHE / f"{vid}.anchor_baseline.json"
    if anchor_f.exists():
        try:
            anchors = json.loads(anchor_f.read_text(encoding="utf-8"))
        except Exception:
            pass

    user_msg = _build_scoring_user_msg(
        vid, meta,
        sample["story"], sample["data"], sample["cover"],
        anchors, sample["diagnosis"],
        premise_out=sample["premise"],
        visual_pre=sample["visual_pre"],
    )
    return system_prompt, user_msg


def run_single(sample: dict, model: str) -> dict:
    vid = sample["vid"]
    system_prompt, user_msg = build_scoring_input(sample)
    min_len = 0 if sample["is_text"] else 1500

    result = {
        "vid": vid,
        "model": model,
        "is_text": sample["is_text"],
        "success": False,
        "validation_error": "",
        "output_len": 0,
        "elapsed_sec": 0.0,
        "tokens": 0,
        "error": "",
    }

    t0 = time.time()
    try:
        content, elapsed, usage = llm_chat(
            model, system_prompt, user_msg,
            max_tokens=8000, temperature=0.35, timeout=300,
            base_url=MCFAN_BASE, api_key=MCFAN_KEY,
            min_result_len=min_len,
            result_validator=None,
            retries=1,
            allow_model_fallback=False,
        )
        result["elapsed_sec"] = round(elapsed, 2)
        result["tokens"] = usage.get("total_tokens", 0)
        result["output_len"] = len(content)

        val_err = _validate_scoring_output(content)
        if val_err:
            result["validation_error"] = val_err
        else:
            result["success"] = True
    except Exception as e:
        result["elapsed_sec"] = round(time.time() - t0, 2)
        result["error"] = str(e)[:200]

    return result


def print_report(results: list[dict]):
    by_model: dict[str, list[dict]] = {}
    for r in results:
        by_model.setdefault(r["model"], []).append(r)

    print("\n" + "=" * 90)
    print("评分模型 Benchmark 对比报告")
    print("=" * 90)

    header = f"{'模型':30s} | {'样本':>4s} | {'成功':>4s} | {'格式通过':>8s} | {'平均耗时':>8s} | {'平均token':>9s} | {'平均字数':>8s}"
    print(header)
    print("-" * len(header))

    for model in BENCH_MODELS:
        items = by_model.get(model, [])
        total = len(items)
        if total == 0:
            print(f"{model:30s} | {'—':>4s} | {'—':>4s} | {'—':>8s} | {'—':>8s} | {'—':>9s} | {'—':>8s}")
            continue
        ok = sum(1 for r in items if r["success"])
        no_err = sum(1 for r in items if not r["error"])
        avg_sec = sum(r["elapsed_sec"] for r in items if not r["error"]) / max(no_err, 1)
        avg_tok = sum(r["tokens"] for r in items if not r["error"]) / max(no_err, 1)
        avg_len = sum(r["output_len"] for r in items if not r["error"]) / max(no_err, 1)
        rate = f"{ok}/{total}"
        print(f"{model:30s} | {total:>4d} | {rate:>4s} | {ok/total*100:>7.1f}% | {avg_sec:>7.1f}s | {avg_tok:>9.0f} | {avg_len:>8.0f}")

    print()
    failed = [r for r in results if not r["success"]]
    if failed:
        print(f"\n失败明细 ({len(failed)} 条):")
        print(f"{'模型':25s} | {'VID':30s} | {'验证错误/异常':50s}")
        print("-" * 110)
        for r in failed:
            err = r["validation_error"] or r["error"]
            print(f"{r['model']:25s} | {r['vid']:30s} | {err[:50]}")
    else:
        print("全部通过!")

    print()


def main():
    parser = argparse.ArgumentParser(description="评分模型 Benchmark")
    parser.add_argument("--samples", type=int, default=30, help="样本数量")
    parser.add_argument("--concurrency", type=int, default=3, help="并发数")
    args = parser.parse_args()

    samples = find_usable_samples(args.samples)
    print(f"选取 {len(samples)} 个样本 (视频 {sum(1 for s in samples if not s['is_text'])}, 文本 {sum(1 for s in samples if s['is_text'])})")
    print(f"测试模型: {', '.join(BENCH_MODELS)}")
    print(f"总调用数: {len(samples) * len(BENCH_MODELS)}")
    print()

    tasks = []
    for sample in samples:
        for model in BENCH_MODELS:
            tasks.append((sample, model))

    results = []
    done = 0
    t_start = time.time()

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(run_single, s, m): (s["vid"], m) for s, m in tasks}
        for future in as_completed(futures):
            vid, model = futures[future]
            done += 1
            try:
                r = future.result()
                results.append(r)
                status = "OK" if r["success"] else f"FAIL: {r['validation_error'] or r['error']}"
                print(f"  [{done:>3d}/{len(tasks)}] {model:30s} | {vid:30s} | {status[:40]}", flush=True)
            except Exception as e:
                print(f"  [{done:>3d}/{len(tasks)}] {model:30s} | {vid:30s} | EXCEPTION: {e}", flush=True)

    total_sec = time.time() - t_start
    print(f"\n总耗时: {total_sec:.1f}s")

    print_report(results)

    out_path = ROOT / "docs" / "bench_scoring_results.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"详细结果已保存到: {out_path}")


if __name__ == "__main__":
    main()
