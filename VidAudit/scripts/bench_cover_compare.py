#!/usr/bin/env python3
"""封面分析模型对比：qwen3.6-plus vs MiMo-V2-Omni

Usage:
    python3 VidAudit/scripts/bench_cover_compare.py
    python3 VidAudit/scripts/bench_cover_compare.py --regen-html
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.llm_client import llm_chat_vision  # noqa: E402
from lib.cover_analysis import (  # noqa: E402
    resolve_cover_prompt_for_video,
    _format_structural_metrics_for_cover,
    _build_cover_user_msg,
    build_cover_benchmark_block,
)
from lib.llm_client import load_title  # noqa: E402

CACHE = ROOT / "docs" / ".sub_cache"
OUT_DIR = ROOT / "docs" / "bench_compare"

MODELS = ["MiMo-V2-Omni", "MiMo-V2-Pro"]
ENDPOINT = "mcfan"
BASE_URL = "https://api.mcfan.tv/v1"
API_KEY = os.environ.get("MCFAN_API_KEY", "sk-cursor")


def _find_vids(max_count: int) -> list[str]:
    vids = []
    for meta_f in sorted(CACHE.glob("*.meta.json")):
        vid = meta_f.stem.replace(".meta", "")
        if vid.startswith("txt_"):
            continue
        if (CACHE / f"{vid}.step-01-03-cover.md").exists():
            vids.append(vid)
        if len(vids) >= max_count:
            break
    return vids


def run_single(vid: str, model: str, meta: dict) -> dict:
    title = str(meta.get("title") or load_title(vid) or vid).strip()
    thumb_url = f"https://i.ytimg.com/vi/{vid}/sddefault.jpg"
    channel = meta.get("channel", meta.get("uploader", "未知"))
    duration = meta.get("duration", 0)

    system_prompt, cover_profile, cover_prompt_name = resolve_cover_prompt_for_video(
        title, meta, cover_mode="v10_5", stage="scoring"
    )
    struct_info = _format_structural_metrics_for_cover(vid, cover_profile)
    benchmark_block = build_cover_benchmark_block(
        title=title, meta=meta, profile=cover_profile, exclude_vid=vid, limit=2
    )
    user_msg = _build_cover_user_msg(
        title=title, channel=channel, duration=duration,
        cover_profile=cover_profile, cover_prompt_name=cover_prompt_name,
        struct_info=struct_info, subtitle_first_30s=None,
        benchmark_block=benchmark_block, cover_mode="v10_5", stage_label="评分阶段",
    )

    t0 = time.time()
    try:
        out, elapsed, usage = llm_chat_vision(
            model, system_prompt, user_msg, thumb_url,
            max_tokens=3000, temperature=0.2, timeout=180,
            base_url=BASE_URL, api_key=API_KEY,
            retries=3,
        )
        return {
            "vid": vid, "model": model, "success": True, "error": "",
            "output": out, "output_len": len(out),
            "elapsed_sec": round(time.time() - t0, 1),
            "tokens": usage.get("total_tokens", 0),
        }
    except Exception as e:
        return {
            "vid": vid, "model": model, "success": False, "error": str(e)[:200],
            "output": "", "output_len": 0,
            "elapsed_sec": round(time.time() - t0, 1), "tokens": 0,
        }


def build_html(results: list[dict]):
    by_vid: dict[str, dict[str, dict]] = {}
    for r in results:
        by_vid.setdefault(r["vid"], {})[r["model"]] = r

    display_models = list(MODELS)
    for r in results:
        if r["model"] not in display_models:
            display_models.append(r["model"])

    payload = {"models": display_models, "samples": []}
    all_vids = sorted(by_vid.keys())
    for vid in all_vids:
        model_results = by_vid.get(vid, {})
        if not model_results:
            continue
        meta_f = CACHE / f"{vid}.meta.json"
        meta = json.loads(meta_f.read_text(encoding="utf-8")) if meta_f.exists() else {}
        baseline_f = CACHE / f"{vid}.step-01-03-cover.md"
        baseline = baseline_f.read_text(encoding="utf-8") if baseline_f.exists() else ""
        entry = {
            "vid": vid,
            "title": meta.get("title", ""),
            "channel": meta.get("channel", ""),
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "youtube_url": f"https://www.youtube.com/watch?v={vid}",
            "baseline": baseline,
            "baseline_len": len(baseline),
            "results": {},
        }
        for m in display_models:
            mr = model_results.get(m)
            if mr:
                entry["results"][m] = {
                    "output": mr.get("output", ""),
                    "output_len": mr.get("output_len", len(mr.get("output", "") or "")),
                    "success": mr.get("success", False),
                    "error": mr.get("error", ""),
                    "elapsed_sec": mr.get("elapsed_sec", 0),
                    "tokens": mr.get("tokens", 0),
                }
            else:
                entry["results"][m] = {
                    "output": "", "output_len": 0, "success": False,
                    "error": "未跑", "elapsed_sec": 0, "tokens": 0,
                }
        payload["samples"].append(entry)

    payload_json = json.dumps(payload, ensure_ascii=False)
    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>封面分析模型对比</title>
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:-apple-system,"PingFang SC",sans-serif; background:#f5f5f0; color:#2a2a2a; padding:20px; line-height:1.5; }}
h1 {{ font-size:22px; margin-bottom:4px; }}
.subtitle {{ color:#888; font-size:13px; margin-bottom:16px; }}
.vid-card {{ margin-bottom:28px; background:#fff; border:1px solid #d8d8d0; }}
.vid-header {{ display:flex; gap:14px; padding:12px; border-bottom:1px solid #e8e8e0; background:#fafaf6; }}
.vid-header img {{ width:140px; height:79px; object-fit:cover; flex-shrink:0; background:#ddd; }}
.vid-info {{ flex:1; min-width:0; }}
.vid-info h2 {{ font-size:15px; margin-bottom:3px; line-height:1.4; }}
.vid-info h2 a {{ color:#2a2a2a; text-decoration:none; }}
.vid-info h2 a:hover {{ color:#1a73e8; }}
.vid-meta {{ font-size:11px; color:#888; }}
.compare-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:0; }}
.col {{ padding:14px; border-right:1px solid #e8e8e0; min-width:0; }}
.col:last-child {{ border-right:none; }}
.col-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }}
.col-head h4 {{ font-size:13px; font-weight:600; }}
.stats {{ font-size:11px; color:#888; }}
.badge {{ font-size:10px; padding:1px 6px; margin-left:4px; }}
.badge.ok {{ background:#e6f4ea; color:#1e7e34; }}
.badge.fail {{ background:#fce8e6; color:#c62828; }}
.md-body {{ font-size:13px; line-height:1.6; max-height:500px; overflow-y:auto; }}
.md-body h1,.md-body h2,.md-body h3 {{ margin:8px 0 4px; }}
.md-body table {{ border-collapse:collapse; width:100%; font-size:12px; }}
.md-body th,.md-body td {{ border:1px solid #ddd; padding:4px 6px; text-align:left; }}
.summary-table {{ width:100%; border-collapse:collapse; margin-bottom:16px; font-size:13px; }}
.summary-table th,.summary-table td {{ border:1px solid #ddd; padding:5px 8px; text-align:center; }}
.summary-table th {{ background:#f0ece4; }}
.expand-btn {{ font-size:11px; color:#1a73e8; cursor:pointer; margin:8px 0; }}
</style>
</head>
<body>
<h1>封面分析模型对比：Gemini-3-Flash（基线） vs {" vs ".join(display_models)}</h1>
<p class="subtitle">{len(payload["samples"])} 个样本 · v10.5 模式 · 相同 prompt · temperature=0.2</p>

<table class="summary-table">
<thead><tr><th>模型</th><th>通过率</th><th>平均耗时</th><th>平均 Token</th><th>平均字数</th></tr></thead>
<tbody id="summary"></tbody>
</table>

<div id="cards"></div>

<script>
const DATA = {payload_json};
function esc(s) {{ return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); }}

(function renderSummary() {{
  const tbody = document.getElementById("summary");
  const models = ["Gemini-3-Flash (基线)", ...DATA.models];
  tbody.innerHTML = models.map((m, mi) => {{
    let ok=0,total=0,sec=0,tok=0,len=0;
    DATA.samples.forEach(s => {{
      total++;
      if (mi === 0) {{ ok++; sec+=0; tok+=0; len+=s.baseline_len; }}
      else {{
        const r = s.results[DATA.models[mi-1]];
        if (r && r.success) ok++;
        sec += (r?r.elapsed_sec:0);
        tok += (r?r.tokens:0);
        len += (r?r.output_len:0);
      }}
    }});
    const n = Math.max(total,1);
    return `<tr><td><b>${{esc(m)}}</b></td><td>${{ok}}/${{total}}</td>`
      + `<td>${{mi===0?"-":(sec/n).toFixed(1)+"s"}}</td>`
      + `<td>${{mi===0?"-":(tok/n).toFixed(0)}}</td>`
      + `<td>${{(len/n).toFixed(0)}}</td></tr>`;
  }}).join("");
}})();

(function renderCards() {{
  const container = document.getElementById("cards");
  container.innerHTML = DATA.samples.map((s, si) => {{
    const bHtml = marked.parse(s.baseline || "*无基线*");
    const cols = DATA.models.map(m => {{
      const r = s.results[m] || {{}};
      const mHtml = r.output ? marked.parse(r.output) : `<p style="color:#999">${{esc(r.error||"无数据")}}</p>`;
      const cls = r.success ? "ok" : "fail";
      const txt = r.success ? "通过" : (r.error||"失败");
      return `<div class="col">
        <div class="col-head"><h4>${{esc(m)}} <span class="badge ${{cls}}">${{esc(txt)}}</span></h4>
          <span class="stats">${{r.output_len}}字 | ${{r.elapsed_sec}}s | ${{r.tokens}} tok</span></div>
        <div class="md-body">${{mHtml}}</div></div>`;
    }}).join("");
    return `<div class="vid-card">
      <div class="vid-header">
        <a href="${{s.youtube_url}}" target="_blank"><img src="${{s.thumbnail}}" loading="lazy"></a>
        <div class="vid-info">
          <h2><a href="${{s.youtube_url}}" target="_blank">${{esc(s.title||s.vid)}}</a></h2>
          <div class="vid-meta"><span>${{s.vid}}</span> ${{s.channel?"· "+esc(s.channel):""}}</div>
        </div>
      </div>
      <div class="compare-grid">
        <div class="col">
          <div class="col-head"><h4>Gemini-3-Flash（基线）</h4><span class="stats">${{s.baseline_len}}字</span></div>
          <div class="md-body">${{bHtml}}</div>
        </div>
        ${{cols}}
      </div>
    </div>`;
  }}).join("");
}})();
</script>
</body>
</html>'''
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html_path = OUT_DIR / "cover_compare.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"\n封面对比页已生成: {html_path}")
    print(f"打开方式: open {html_path}")


def _merge_existing_cover_results() -> list[dict]:
    """从磁盘已有 .md 文件 + _cover_results.json 合并所有结果"""
    results_file = OUT_DIR / "_cover_results.json"
    merged: dict[str, dict] = {}  # key = vid__model
    if results_file.exists():
        for r in json.loads(results_file.read_text(encoding="utf-8")):
            k = f"{r['vid']}__{r['model']}"
            merged[k] = r
    for md_f in sorted(OUT_DIR.glob("*__cover__*.md")):
        parts = md_f.stem.split("__cover__")
        if len(parts) != 2:
            continue
        vid, model_safe = parts
        model = model_safe.replace("_", "/", 1) if model_safe.startswith(("MiMo_", "Gemini_")) else model_safe
        k = f"{vid}__{model}"
        if k not in merged:
            merged[k] = {"vid": vid, "model": model, "success": True,
                         "output": md_f.read_text(encoding="utf-8"),
                         "elapsed_sec": 0, "error": None}
        elif not merged[k].get("output"):
            merged[k]["output"] = md_f.read_text(encoding="utf-8")
    return list(merged.values())


def main():
    parser = argparse.ArgumentParser(description="封面分析模型对比")
    parser.add_argument("--regen-html", action="store_true")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--samples", type=int, default=25)
    args = parser.parse_args()

    results_file = OUT_DIR / "_cover_results.json"

    if args.regen_html:
        results = _merge_existing_cover_results()
        if results:
            build_html(results)
        else:
            print("无已有结果，请先跑 bench")
        return

    target_vids = _find_vids(args.samples)
    samples = []
    for vid in target_vids:
        meta_f = CACHE / f"{vid}.meta.json"
        if not meta_f.exists():
            continue
        meta = json.loads(meta_f.read_text(encoding="utf-8"))
        samples.append((vid, meta))

    existing = _merge_existing_cover_results()
    done_keys = {f"{r['vid']}__{r['model']}" for r in existing if r.get("success")}

    tasks = []
    skipped = 0
    for vid, meta in samples:
        for model in MODELS:
            k = f"{vid}__{model}"
            if k in done_keys:
                skipped += 1
            else:
                tasks.append((vid, model, meta))

    print(f"样本: {len(samples)} 个")
    print(f"模型: {', '.join(MODELS)}")
    print(f"已有结果(跳过): {skipped}")
    print(f"待跑: {len(tasks)}")
    print()

    new_results = []
    done = 0
    total = len(tasks)

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(run_single, vid, model, meta): (vid, model) for vid, model, meta in tasks}
        for future in as_completed(futures):
            vid, model = futures[future]
            done += 1
            try:
                r = future.result()
                new_results.append(r)
                status = "\u2705" if r["success"] else f"\u274c {r['error'][:40]}"
                print(f"  [{done:>2d}/{total}] {model:20s} | {vid:20s} | {r['output_len']:>5}\u5b57 {r['elapsed_sec']:>6.1f}s | {status}", flush=True)
            except Exception as e:
                print(f"  [{done:>2d}/{total}] {model:20s} | {vid:20s} | EXCEPTION: {e}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for r in new_results:
        safe_model = r["model"].replace("/", "_")
        (OUT_DIR / f"{r['vid']}__cover__{safe_model}.md").write_text(
            r["output"] or f"# ERROR\n{r['error']}", encoding="utf-8"
        )

    all_results = existing + new_results
    results_file.write_text(
        json.dumps([{k: v for k, v in r.items() if k != "output"} for r in all_results],
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    build_html(all_results)

    print("\n" + "=" * 80)
    print("汇总")
    print("=" * 80)
    for m in MODELS:
        mr = [r for r in new_results if r["model"] == m]
        if not mr:
            continue
        ok = sum(1 for r in mr if r["success"])
        avg_sec = sum(r.get("elapsed_sec", 0) for r in mr) / max(len(mr), 1)
        avg_len = sum(r.get("output_len", len(r.get("output", "") or "")) for r in mr) / max(len(mr), 1)
        print(f"  {m:20s} | 本轮新跑 {ok}/{len(mr)} | 平均 {avg_sec:.1f}s | 平均 {avg_len:.0f}字")
    print()


if __name__ == "__main__":
    main()
