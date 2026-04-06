#!/usr/bin/env python3
"""封面分析模型对比：qwen3.6-plus vs MiMo-V2-Omni

Usage:
    python3 VidAudit/scripts/bench_cover_compare.py
    python3 VidAudit/scripts/bench_cover_compare.py --regen-html
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lib.llm_client import llm_chat_vision, bind_request_context  # noqa: E402
from lib.cover_analysis import (  # noqa: E402
    resolve_cover_prompt_for_video,
    _format_structural_metrics_for_cover,
    _build_cover_user_msg,
    build_cover_benchmark_block,
)
from lib.llm_client import load_title  # noqa: E402

CACHE = Path("VidAudit/docs/.sub_cache")
OUT_DIR = Path("VidAudit/docs/bench_compare")

MODELS = ["qwen3.6-plus", "MiMo-V2-Omni"]
ENDPOINT = "mcfan"
BASE_URL = "https://api.mcfan.tv/v1"
API_KEY = "sk-cursor"

TARGET_VIDS = [
    "-7AhPzV6yi8",
    "-brAoK_RYxI",
    "6BdGq9Q6fxU",
    "AO3jzWFH954",
    "eMekNbFFTdI",
    "mjZ2jNZiRXc",
    "sbDRfsEPlCo",
]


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

    payload = {"models": MODELS, "samples": []}
    for vid in TARGET_VIDS:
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
        for m in MODELS:
            mr = model_results.get(m)
            entry["results"][m] = {
                "output": mr["output"] if mr else "",
                "output_len": mr["output_len"] if mr else 0,
                "success": mr["success"] if mr else False,
                "error": mr["error"] if mr else "未跑",
                "elapsed_sec": mr["elapsed_sec"] if mr else 0,
                "tokens": mr["tokens"] if mr else 0,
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
.compare-grid {{ display:grid; grid-template-columns:1fr 1fr 1fr; gap:0; }}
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
<h1>封面分析模型对比：Gemini-3-Flash（基线） vs qwen3.6-plus vs MiMo-V2-Omni</h1>
<p class="subtitle">7 个样本 · v10.5 模式 · 相同 prompt · temperature=0.2</p>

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


def main():
    parser = argparse.ArgumentParser(description="封面分析模型对比")
    parser.add_argument("--regen-html", action="store_true")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    results_file = OUT_DIR / "_cover_results.json"

    if args.regen_html:
        if results_file.exists():
            results = json.loads(results_file.read_text(encoding="utf-8"))
            for r in results:
                md_f = OUT_DIR / f"{r['vid']}__cover__{r['model'].replace('/', '_')}.md"
                if md_f.exists() and not r.get("output"):
                    r["output"] = md_f.read_text(encoding="utf-8")
            build_html(results)
        else:
            print("无已有结果，请先跑 bench")
        return

    samples = []
    for vid in TARGET_VIDS:
        meta_f = CACHE / f"{vid}.meta.json"
        if not meta_f.exists():
            print(f"跳过 {vid}：无 meta")
            continue
        meta = json.loads(meta_f.read_text(encoding="utf-8"))
        samples.append((vid, meta))

    print(f"样本: {len(samples)} 个")
    print(f"模型: {', '.join(MODELS)}")
    total = len(samples) * len(MODELS)
    print(f"总调用: {total}")
    print()

    tasks = [(vid, model, meta) for vid, meta in samples for model in MODELS]
    results = []
    done = 0

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(run_single, vid, model, meta): (vid, model) for vid, model, meta in tasks}
        for future in as_completed(futures):
            vid, model = futures[future]
            done += 1
            try:
                r = future.result()
                results.append(r)
                status = "✅" if r["success"] else f"❌ {r['error'][:40]}"
                print(f"  [{done:>2d}/{total}] {model:20s} | {vid:20s} | {r['output_len']:>5}字 {r['elapsed_sec']:>6.1f}s | {status}", flush=True)
            except Exception as e:
                print(f"  [{done:>2d}/{total}] {model:20s} | {vid:20s} | EXCEPTION: {e}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for r in results:
        safe_model = r["model"].replace("/", "_")
        (OUT_DIR / f"{r['vid']}__cover__{safe_model}.md").write_text(
            r["output"] or f"# ERROR\n{r['error']}", encoding="utf-8"
        )

    results_file.write_text(
        json.dumps([{k: v for k, v in r.items() if k != "output"} for r in results],
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    build_html(results)

    print("\n" + "=" * 80)
    print("汇总")
    print("=" * 80)
    for m in MODELS:
        mr = [r for r in results if r["model"] == m]
        ok = sum(1 for r in mr if r["success"])
        avg_sec = sum(r["elapsed_sec"] for r in mr) / max(len(mr), 1)
        avg_len = sum(r["output_len"] for r in mr) / max(len(mr), 1)
        print(f"  {m:20s} | 通过 {ok}/{len(mr)} | 平均 {avg_sec:.1f}s | 平均 {avg_len:.0f}字")
    print()


if __name__ == "__main__":
    main()
