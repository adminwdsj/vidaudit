#!/usr/bin/env python3
"""
Step 3.5 多模型对比训练：用多个模型对同一批报告做自审，生成对比报告。

用法：
  python3 scripts/train_step3_5_models.py                    # 默认 8 个样本
  python3 scripts/train_step3_5_models.py --samples 5        # 自定义样本数
  python3 scripts/train_step3_5_models.py --vids vid1 vid2   # 指定 vid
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

from lib.llm_client import llm_chat, load_prompt, load_title, format_count, load_metadata, get_stage_config, clamp_llm_workers  # noqa: E402

CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
OUTPUT_DIR = BASE_DIR / "docs" / ".step35_training"

MODELS = [
    "Claude-S46-F",
    "nv-kimi-k2-instruct",
    "Gemini-3-Flash-F",
]

AUDIT_VERDICT_RE = re.compile(r"<!--audit-verdict:(\{.*?\})-->", re.DOTALL)


def _find_eligible_vids(limit: int = 8) -> list[str]:
    reports = sorted(CACHE_DIR.glob("*.report.md"))
    vids = []
    for r in reports:
        vid = r.stem.replace(".report", "")
        if vid.startswith("txt_"):
            continue
        content = r.read_text(encoding="utf-8")
        if "## 亮点深拆" in content and "<!--scores:" in content:
            vids.append(vid)
        if len(vids) >= limit:
            break
    return vids


def _load_report(vid: str) -> str:
    path = CACHE_DIR / f"{vid}.report.md"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _load_data_output(vid: str) -> str:
    for suffix in [".step1_data.md", ".data_analysis.md"]:
        p = CACHE_DIR / f"{vid}{suffix}"
        if p.exists():
            return p.read_text(encoding="utf-8")
    return ""


def _parse_verdict(text: str) -> dict:
    m = AUDIT_VERDICT_RE.search(text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    verdict_m = re.search(r"\*\*(PASS|WARN|FAIL)\*\*", text)
    return {
        "verdict": verdict_m.group(1) if verdict_m else "UNKNOWN",
        "issues": [],
    }


def run_audit_single(
    vid: str, model: str, report: str, data_out: str, prompt: str, meta: dict
) -> dict:
    title = load_title(vid) or vid
    _, base_url, api_key = get_stage_config("audit")

    user_msg = (
        f"## 待审校报告\n\n{report}\n\n"
        f"---\n\n"
        f"## 数据分析师原始报告（用于核实报告是否失实）\n\n{data_out}\n\n"
        f"## 视频: {title}\n"
        f"## 播放量: {format_count(meta.get('view_count'))}\n"
    )

    start = time.time()
    try:
        out, elapsed, usage = llm_chat(
            model, prompt, user_msg,
            max_tokens=2000, temperature=0.2, timeout=300,
            base_url=base_url, api_key=api_key,
        )
        verdict = _parse_verdict(out)
        tokens = usage.get("total_tokens", 0)
        print(
            f"    {model:25s} | {vid} | {verdict['verdict']:5s} | "
            f"{len(out):5d}字 | {elapsed:.1f}s | tokens={tokens}",
            flush=True,
        )
        return {
            "model": model,
            "vid": vid,
            "verdict": verdict["verdict"],
            "issues": verdict.get("issues", []),
            "issue_count": len(verdict.get("issues", [])),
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
            "verdict": "ERROR",
            "issues": [],
            "issue_count": 0,
            "output_len": 0,
            "elapsed": round(elapsed, 1),
            "tokens": 0,
            "error": str(e),
        }


def print_comparison(results: list[dict], vids: list[str]):
    print("\n" + "=" * 90)
    print("  Step 3.5 四模型对比汇总")
    print("=" * 90)

    header = f"{'模型':25s} | {'样本':4s} | {'PASS':4s} | {'WARN':4s} | {'FAIL':4s} | {'ERR':3s} | {'avg字数':7s} | {'avg秒':6s} | {'avg问题':6s}"
    print(header)
    print("-" * len(header))

    for model in MODELS:
        model_results = [r for r in results if r["model"] == model]
        total = len(model_results)
        pass_n = sum(1 for r in model_results if r["verdict"] == "PASS")
        warn_n = sum(1 for r in model_results if r["verdict"] == "WARN")
        fail_n = sum(1 for r in model_results if r["verdict"] == "FAIL")
        err_n = sum(1 for r in model_results if r["verdict"] == "ERROR")
        avg_len = sum(r["output_len"] for r in model_results) / max(total, 1)
        avg_sec = sum(r["elapsed"] for r in model_results) / max(total, 1)
        avg_issues = sum(r["issue_count"] for r in model_results) / max(total, 1)
        print(
            f"{model:25s} | {total:4d} | {pass_n:4d} | {warn_n:4d} | "
            f"{fail_n:4d} | {err_n:3d} | {avg_len:7.0f} | {avg_sec:6.1f} | {avg_issues:6.1f}"
        )

    print("\n--- 每个样本的 verdict 对比 ---\n")
    header2 = f"{'vid':20s} | " + " | ".join(f"{m:16s}" for m in MODELS)
    print(header2)
    print("-" * len(header2))
    for vid in vids:
        vid_results = {r["model"]: r for r in results if r["vid"] == vid}
        cols = []
        for m in MODELS:
            r = vid_results.get(m)
            if r:
                cols.append(f"{r['verdict']:5s}({r['issue_count']})")
            else:
                cols.append("-")
        print(f"{vid:20s} | " + " | ".join(f"{c:16s}" for c in cols))


def main():
    parser = argparse.ArgumentParser(description="Step 3.5 四模型对比训练")
    parser.add_argument("--samples", type=int, default=8, help="样本数量")
    parser.add_argument("--vids", nargs="*", help="指定 vid 列表")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.vids:
        vids = args.vids
    else:
        vids = _find_eligible_vids(args.samples)

    if not vids:
        print("ERROR: 没有找到合适的样本")
        sys.exit(1)

    pool_workers = clamp_llm_workers(len(MODELS), MODELS)

    print(f"Step 3.5 多模型对比训练")
    print(f"  样本: {len(vids)} 个")
    print(f"  模型: {', '.join(MODELS)}")
    print(f"  总调用: {len(vids) * len(MODELS)} 次")
    print(f"  并行策略: 每个样本最多 {pool_workers} 路并行（遵守上游限制）")
    print()

    prompt = load_prompt("step3_5") or ""
    if not prompt:
        print("WARNING: step3_5 prompt 未加载，使用默认")

    all_results = []

    for i, vid in enumerate(vids, 1):
        report = _load_report(vid)
        if not report:
            print(f"  [{i}/{len(vids)}] {vid} - 报告不存在，跳过")
            continue

        data_out = _load_data_output(vid)
        meta = load_metadata(vid) or {}
        print(f"  [{i}/{len(vids)}] {vid} — {len(MODELS)} 模型调度，最多 {pool_workers} 路并行", flush=True)

        with ThreadPoolExecutor(max_workers=pool_workers) as pool:
            futures = {
                pool.submit(run_audit_single, vid, model, report, data_out, prompt, meta): model
                for model in MODELS
            }
            for future in as_completed(futures):
                all_results.append(future.result())

        print(f"    [{i}/{len(vids)}] {vid} — {len(MODELS)} 模型全部完成", flush=True)
        if i < len(vids):
            time.sleep(3)

    print_comparison(all_results, vids)

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_path = OUTPUT_DIR / f"step35_comparison_{ts}.json"
    save_data = []
    for r in all_results:
        entry = {k: v for k, v in r.items() if k != "raw_output"}
        save_data.append(entry)
    out_path.write_text(json.dumps(save_data, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_path = OUTPUT_DIR / f"step35_raw_{ts}.json"
    raw_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n  对比数据: {out_path}")
    print(f"  原始输出: {raw_path}")


if __name__ == "__main__":
    main()
