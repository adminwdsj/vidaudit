#!/usr/bin/env python3
"""
6模型并行Step3评分对比：
1. 先对两个视频各跑一次step1+step2（用当前配置）获取中间材料
2. 再用6个不同模型并行跑step3，对比评分结果
"""
import sys, json, re, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.llm_client import (
    llm_chat, load_prompt, load_title, load_metadata,
    resolve_endpoint, load_model_settings,
)
from lib.pipeline_guard import CACHE_DIR
from pipeline import step0_translate, step1_analyze, step2_roi

VIDS = ["eMekNbFFTdI", "dEQRn7XrT-0"]

# 6个模型: (model_name, endpoint_name)
MODELS = [
    ("gpt-5.2",                "mcfan"),
    ("gpt-5.3-codex",         "mcfan"),
    ("coder-model",            "mcfan"),
    ("MiniMax-M2.5-highspeed", "mcfan"),
    ("kimi",                   "czyd"),
    ("gemini-3.0-pro",         "czyd"),
]

DEFAULT_WORKERS = 3
MAX_WORKERS = 6


def normalize_workers(value: int) -> int:
    return max(1, min(value, MAX_WORKERS))


def run_step3_with_model(vid, title, mat_a, mat_b, model, endpoint, prompt):
    """用指定模型跑 Step3，返回评分结果。"""
    base_url, api_key = resolve_endpoint(endpoint)
    user_msg = (
        f"## 视频: {title}\n\n"
        f"## 材料A（发散分析——取画像、标题、数据消化）\n\n{mat_a}\n\n"
        f"---\n\n"
        f"## 材料B（ROI决策——取改法、排期、ROI优先级）\n\n{mat_b}\n"
    )
    t0 = time.time()
    try:
        out, elapsed, usage = llm_chat(
            model, prompt, user_msg,
            max_tokens=8000, temperature=0.2,
            base_url=base_url, api_key=api_key,
            timeout=300,
        )
        tokens = usage.get("total_tokens", "?")
    except Exception as e:
        return {
            "vid": vid, "model": model, "endpoint": endpoint,
            "score": "ERROR", "oneliner": str(e)[:200],
            "elapsed": time.time() - t0, "tokens": 0,
        }

    score = "?"
    oneliner = ""
    meta_match = re.search(r'<!--meta:(.*?)-->', out or "")
    if meta_match:
        try:
            meta = json.loads(meta_match.group(1))
            score = meta.get("score", "?")
        except: pass

    ol_match = re.search(r'## 一句话结论\s*\n+[-\s]*(.*?)(?:\n\n|\n##)', out or "", re.S)
    if ol_match:
        oneliner = ol_match.group(1).strip()[:150]

    return {
        "vid": vid, "model": model, "endpoint": endpoint,
        "score": score, "oneliner": oneliner,
        "elapsed": elapsed, "tokens": tokens,
    }


def main():
    load_model_settings(force=True)
    distiller_prompt = load_prompt("step3")

    # ── 第一阶段：获取每个视频的 step1 + step2 中间材料 ──
    materials = {}
    for vid in VIDS:
        title = load_title(vid)
        meta = load_metadata(vid)
        print(f"\n{'='*60}")
        print(f"📦 获取中间材料: {title} ({vid})")
        print(f"{'='*60}")

        # 需要先拿到字幕
        print("  📝 Step 0: 确保中文字幕...", flush=True)
        sub_text, sub_kind, sub_path = step0_translate(vid)
        print(f"    ✓ {sub_kind} | {sub_path.name} | {len(sub_text)}字", flush=True)

        print("  🔍 Step 1: 双模型发散分析...", flush=True)
        step1 = step1_analyze(vid, sub_text, meta)

        print("  💡 Step 2: 双模型 ROI 决策...", flush=True)
        step2 = step2_roi(vid, step1, meta)

        mat_a = step1.get("step1_a", "")
        mat_b = step2.get("step2_b", "")
        if not mat_b:
            mat_b = step1.get("step1_b", "")
            print("    ⚠ Step2-B 缺失，回退到 Step1-B", flush=True)

        materials[vid] = {"title": title, "mat_a": mat_a, "mat_b": mat_b}
        print(f"  ✅ 材料就绪: mat_a={len(mat_a)}字, mat_b={len(mat_b)}字")

    # ── 第二阶段：6模型并行跑 Step3 ──
    total_tasks = len(VIDS) * len(MODELS)
    workers = normalize_workers(min(DEFAULT_WORKERS, total_tasks))
    print(f"\n\n{'='*60}")
    print(f"🏁 6模型并行Step3（{len(VIDS)}视频 × {len(MODELS)}模型 = {total_tasks}任务）")
    print(f"工作线程: {workers}")
    print(f"{'='*60}\n")

    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        for vid in VIDS:
            m = materials[vid]
            for model, endpoint in MODELS:
                f = pool.submit(
                    run_step3_with_model,
                    vid, m["title"], m["mat_a"], m["mat_b"],
                    model, endpoint, distiller_prompt
                )
                futures[f] = (vid, model)

        for f in as_completed(futures):
            vid, model = futures[f]
            r = f.result()
            results.append(r)
            print(f"  ✓ {vid} × {model:30s} → score={r['score']:4s} | {r['elapsed']:.0f}s | tokens={r['tokens']}")

    # ── 第三阶段：汇总对比 ──
    print(f"\n\n{'='*60}")
    print("📊 评分对比结果")
    print(f"{'='*60}")

    for vid in VIDS:
        title = materials[vid]["title"]
        print(f"\n  📹 {title} ({vid})")
        print(f"  {'─'*56}")
        vid_results = sorted([r for r in results if r["vid"] == vid],
                             key=lambda x: x["model"])
        for r in vid_results:
            print(f"    {r['model']:30s} @{r['endpoint']:6s} → {r['score']:4s} | {r['elapsed']:5.0f}s | {r['tokens']:>6} tokens")
            if r["oneliner"]:
                print(f"      └─ {r['oneliner'][:120]}")
        print()

    # 保存详细结果
    out_path = ROOT / "docs" / ".sub_cache" / "model_comparison.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n💾 详细结果: {out_path}")


if __name__ == "__main__":
    main()
