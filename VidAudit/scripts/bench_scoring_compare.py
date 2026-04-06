#!/usr/bin/env python3
"""u8bc4u5206u6a21u578bu5185u5bb9u5bf9u6bd4 benchmarku3002

u6311u9009 N u4e2au6837u672cuff0cu6bcfu4e2au6837u672cu5206u522bu7528u6307u5b9au6a21u578bu8dd1u8bc4u5206uff0cu4fddu5b58u5b8cu6574u8f93u51fau5230 docs/bench_compare/u3002

u7528u6cd5:
    python3 VidAudit/scripts/bench_scoring_compare.py --samples 5 --models "glm-5-TX,MiMo-V2-Omni"
"""
from __future__ import annotations

import argparse
import json
import os
import re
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
OUT_DIR = ROOT / "docs" / "bench_compare"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def find_samples(max_count: int) -> list[dict]:
    video_samples = []
    for story_f in sorted(CACHE.glob("*.step-01-01-story.md")):
        vid = story_f.stem.replace(".step-01-01-story", "")
        if vid.startswith("txt_"):
            continue
        data_f = CACHE / f"{vid}.step-01-02-data.md"
        diag_f = CACHE / f"{vid}.step-01-05-diagnosis.md"
        meta_f = CACHE / f"{vid}.meta.json"
        if not data_f.exists() or not diag_f.exists() or not meta_f.exists():
            continue
        video_samples.append({
            "vid": vid,
            "story": _read(story_f),
            "data": _read(data_f),
            "diagnosis": _read(diag_f),
            "cover": _read(CACHE / f"{vid}.step-01-03-cover.md"),
            "premise": _read(CACHE / f"{vid}.step-00-09-premise.md"),
            "visual_pre": _read(CACHE / f"{vid}.step-01-04-visual-precheck.md"),
            "meta": json.loads(meta_f.read_text(encoding="utf-8")),
        })
    random.seed(42)
    if len(video_samples) > max_count:
        return random.sample(video_samples, max_count)
    return video_samples


def build_scoring_input(sample: dict) -> tuple[str, str]:
    vid = sample["vid"]
    system_prompt = load_prompt("step-01-06-scoring")
    anchors = {}
    anchor_f = CACHE / f"{vid}.anchor_baseline.json"
    if anchor_f.exists():
        try:
            anchors = json.loads(anchor_f.read_text(encoding="utf-8"))
        except Exception:
            pass
    user_msg = _build_scoring_user_msg(
        vid, sample["meta"],
        sample["story"], sample["data"], sample["cover"],
        anchors, sample["diagnosis"],
        premise_out=sample["premise"],
        visual_pre=sample["visual_pre"],
    )
    return system_prompt, user_msg


def run_single(sample: dict, model: str) -> dict:
    vid = sample["vid"]
    system_prompt, user_msg = build_scoring_input(sample)
    meta = sample.get("meta") or {}

    result = {
        "vid": vid,
        "model": model,
        "title": meta.get("title", ""),
        "channel": meta.get("channel", ""),
        "duration": meta.get("duration", 0),
        "view_count": meta.get("view_count", 0),
        "success": False,
        "validation_error": "",
        "output_len": 0,
        "elapsed_sec": 0.0,
        "tokens": 0,
        "error": "",
        "output": "",
    }

    last_content = ""
    last_usage = {}
    last_elapsed = 0.0

    t0 = time.time()
    for attempt in range(3):
        try:
            content, elapsed, usage = llm_chat(
                model, system_prompt, user_msg,
                max_tokens=12000, temperature=0.35, timeout=600,
                base_url=MCFAN_BASE, api_key=MCFAN_KEY,
                min_result_len=0,
                result_validator=None,
                retries=1,
                allow_model_fallback=False,
            )
            last_content = content
            last_usage = usage or {}
            last_elapsed = elapsed
            break
        except Exception as e:
            err_msg = str(e)[:300]
            result["error"] = err_msg
            if attempt < 2:
                time.sleep(3 + attempt * 5)
                continue

    result["elapsed_sec"] = round(last_elapsed or (time.time() - t0), 2)
    result["tokens"] = last_usage.get("total_tokens", 0) if last_usage else 0
    result["output_len"] = len(last_content)
    result["output"] = last_content

    if last_content:
        val_err = _validate_scoring_output(last_content)
        if val_err:
            result["validation_error"] = val_err
        else:
            result["success"] = True
            result["error"] = ""

    return result


def extract_scores(text: str) -> dict:
    """Extract 7-dim scores from scoring output."""
    scores = {}
    dims = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]
    for dim in dims:
        m = re.search(rf"{dim}[\s:：]*=?\s*([\d.]+)", text)
        if m:
            scores[dim] = float(m.group(1))
    return scores


def save_outputs(results: list[dict]):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for r in results:
        safe_model = r["model"].replace("/", "_")
        fname = f"{r['vid']}__{safe_model}.md"
        (OUT_DIR / fname).write_text(r["output"] or f"# ERROR\n{r['error']}", encoding="utf-8")

    summary_path = OUT_DIR / "_summary.json"
    summary = []
    for r in results:
        s = {k: v for k, v in r.items() if k != "output"}
        s["scores"] = extract_scores(r["output"]) if r["output"] else {}
        summary.append(s)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nu4ea7u7269u5df2u4fddu5b58u5230 {OUT_DIR}/")


def regen_from_disk():
    """Rebuild HTML from existing _summary.json and .md files."""
    summary_path = OUT_DIR / "_summary.json"
    if not summary_path.exists():
        print(f"ERROR: {summary_path} u4e0du5b58u5728uff0cu8bf7u5148u8dd1u4e00u6b21u5b8cu6574 benchmark")
        return
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    models = list(dict.fromkeys(r["model"] for r in summary))

    results = []
    for entry in summary:
        safe_model = entry["model"].replace("/", "_")
        md_file = OUT_DIR / f"{entry['vid']}__{safe_model}.md"
        output = md_file.read_text(encoding="utf-8") if md_file.exists() else ""

        vid = entry["vid"]
        meta_f = CACHE / f"{vid}.meta.json"
        meta = {}
        if meta_f.exists():
            try:
                meta = json.loads(meta_f.read_text(encoding="utf-8"))
            except Exception:
                pass

        results.append({
            "vid": vid,
            "model": entry["model"],
            "title": meta.get("title", entry.get("title", "")),
            "channel": meta.get("channel", entry.get("channel", "")),
            "duration": meta.get("duration", entry.get("duration", 0)),
            "view_count": meta.get("view_count", entry.get("view_count", 0)),
            "success": entry.get("success", False),
            "validation_error": entry.get("validation_error", ""),
            "output_len": entry.get("output_len", 0),
            "elapsed_sec": entry.get("elapsed_sec", 0),
            "tokens": entry.get("tokens", 0),
            "error": entry.get("error", ""),
            "output": output,
        })

    build_html(results, models)
    print_comparison(results, models)


def _format_dur(sec: int) -> str:
    if not sec:
        return ""
    m, s = divmod(int(sec), 60)
    return f"{m}:{s:02d}"


def _format_views(n: int) -> str:
    if not n:
        return ""
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def build_html(results: list[dict], models: list[str]):
    """Generate a standalone HTML comparison page with thumbnails + markdown."""
    by_vid: dict[str, dict[str, dict]] = {}
    for r in results:
        by_vid.setdefault(r["vid"], {})[r["model"]] = r

    payload = {"models": models, "samples": []}
    for vid in sorted(by_vid.keys()):
        model_results = by_vid[vid]
        any_r = next(iter(model_results.values()))
        sample_entry = {
            "vid": vid,
            "title": any_r.get("title", ""),
            "channel": any_r.get("channel", ""),
            "duration": _format_dur(any_r.get("duration", 0)),
            "views": _format_views(any_r.get("view_count", 0)),
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "youtube_url": f"https://www.youtube.com/watch?v={vid}",
            "results": {},
        }
        for model in models:
            r = model_results.get(model)
            if not r:
                sample_entry["results"][model] = {"missing": True}
                continue
            scores = extract_scores(r["output"]) if r["output"] else {}
            sample_entry["results"][model] = {
                "success": r["success"],
                "status_text": "通过" if r["success"] else (r["validation_error"] or r["error"][:80] or "失败"),
                "output_len": r["output_len"],
                "elapsed_sec": r["elapsed_sec"],
                "tokens": r["tokens"],
                "scores": scores,
                "output_md": r["output"] or f"**错误**: {r['error']}" if not r["output"] else r["output"],
            }
        payload["samples"].append(sample_entry)

    summary_rows = []
    for model in models:
        items = [r for r in results if r["model"] == model]
        ok = sum(1 for r in items if r["success"])
        total = len(items)
        no_err = [r for r in items if not r["error"]]
        avg_sec = sum(r["elapsed_sec"] for r in no_err) / max(len(no_err), 1)
        avg_tok = sum(r["tokens"] for r in no_err) / max(len(no_err), 1)
        avg_len = sum(r["output_len"] for r in no_err) / max(len(no_err), 1)
        summary_rows.append({
            "model": model,
            "pass": f"{ok}/{total}",
            "avg_sec": f"{avg_sec:.1f}s",
            "avg_tok": f"{avg_tok:.0f}",
            "avg_len": f"{avg_len:.0f}",
        })
    payload["summary"] = summary_rows

    payload_json = json.dumps(payload, ensure_ascii=False)
    grid_cols = len(models)

    html = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>评分模型内容对比</title>
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  background: #f5f5f0; color: #2a2a2a; padding: 28px; line-height: 1.5; }
h1 { font-size: 24px; margin-bottom: 6px; }
.subtitle { color: #888; font-size: 13px; margin-bottom: 24px; }
.summary { margin-bottom: 32px; }
.summary table { border-collapse: collapse; width: 100%; max-width: 760px; font-size: 14px; background: #fff; }
.summary th, .summary td { border: 1px solid #d8d8d0; padding: 8px 14px; text-align: left; }
.summary th { background: #e8e8e0; font-weight: 600; }
.vid-row { margin-bottom: 40px; background: #fff; border: 1px solid #d8d8d0; }
.vid-header { display: flex; gap: 16px; padding: 14px; border-bottom: 1px solid #e8e8e0; background: #fafaf6; }
.vid-header img { width: 160px; height: 90px; object-fit: cover; flex-shrink: 0; background: #ddd; }
.vid-info { flex: 1; min-width: 0; }
.vid-info h2 { font-size: 16px; margin-bottom: 4px; line-height: 1.4; }
.vid-info h2 a { color: #2a2a2a; text-decoration: none; }
.vid-info h2 a:hover { color: #1a73e8; }
.vid-meta { font-size: 12px; color: #888; display: flex; gap: 12px; flex-wrap: wrap; }
.vid-meta .vid-id { font-family: ui-monospace, monospace; background: #eee; padding: 1px 6px; }
.grid { display: grid; grid-template-columns: repeat(GRID_COLS, 1fr); gap: 0; }
.panel { padding: 16px; border-right: 1px solid #e8e8e0; min-width: 0; }
.panel:last-child { border-right: none; }
.panel-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.panel-head h3 { font-size: 14px; font-weight: 600; }
.panel-meta { display: flex; gap: 8px; flex-wrap: wrap; font-size: 12px; color: #666; margin-bottom: 8px; }
.badge { padding: 2px 8px; font-size: 11px; font-weight: 600; }
.badge.ok { background: #d4edda; color: #155724; }
.badge.fail { background: #f8d7da; color: #721c24; }
.scores { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.dim { font-size: 11px; background: #f0ece4; padding: 2px 7px; }
.dim b { margin-left: 3px; color: #1a73e8; font-weight: 700; }
.toggle { font-size: 12px; color: #1a73e8; cursor: pointer; user-select: none; padding: 4px 0; }
.output-md { font-size: 13px; line-height: 1.65; max-height: 720px; overflow-y: auto;
  background: #fafaf6; padding: 14px 16px; border: 1px solid #e0e0d8; margin-top: 6px;
  display: none; }
.output-md.show { display: block; }
.output-md h1, .output-md h2, .output-md h3, .output-md h4 {
  margin: 12px 0 6px; line-height: 1.3; }
.output-md h1 { font-size: 16px; padding-bottom: 4px; border-bottom: 1px solid #ddd; }
.output-md h2 { font-size: 15px; color: #1a4d8a; }
.output-md h3 { font-size: 14px; color: #444; }
.output-md p { margin: 6px 0; }
.output-md ul, .output-md ol { margin: 6px 0 6px 22px; }
.output-md li { margin: 3px 0; }
.output-md strong { color: #1a4d8a; }
.output-md code { background: #eee; padding: 1px 5px; font-size: 12px; }
.output-md table { border-collapse: collapse; margin: 8px 0; font-size: 12px; }
.output-md table th, .output-md table td { border: 1px solid #ccc; padding: 4px 8px; }
.output-md hr { border: none; border-top: 1px solid #ddd; margin: 12px 0; }
.output-md blockquote { border-left: 3px solid #ccc; padding-left: 10px; color: #666; margin: 8px 0; }
.expand-all { display: inline-block; padding: 6px 14px; background: #1a73e8; color: #fff;
  border: none; cursor: pointer; font-size: 13px; margin-bottom: 14px; }
.expand-all:hover { background: #1557b0; }
</style>
</head>
<body>
<h1>评分模型内容对比</h1>
<p class="subtitle">每个样本都用相同的 prompt 在不同模型上跑了一次，全量原文可展开对比</p>
<button class="expand-all" onclick="toggleAll()">全部展开 / 折叠</button>
<div class="summary">
  <table id="summary-table">
    <thead>
      <tr><th>模型</th><th>通过率</th><th>平均耗时</th><th>平均 Token</th><th>平均字数</th></tr>
    </thead>
    <tbody></tbody>
  </table>
</div>
<div id="rows"></div>

<script>
const DATA = __PAYLOAD__;

function escapeHtml(s) {
  return (s||"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

function renderSummary() {
  const tbody = document.querySelector("#summary-table tbody");
  tbody.innerHTML = DATA.summary.map(r =>
    `<tr><td><b>${escapeHtml(r.model)}</b></td><td>${r.pass}</td><td>${r.avg_sec}</td><td>${r.avg_tok}</td><td>${r.avg_len}</td></tr>`
  ).join("");
}

function renderRows() {
  const container = document.getElementById("rows");
  container.innerHTML = DATA.samples.map((s, idx) => {
    const panels = DATA.models.map(model => {
      const r = s.results[model];
      if (!r || r.missing) {
        return `<div class="panel"><div class="panel-head"><h3>${escapeHtml(model)}</h3></div><p style="color:#999">无结果</p></div>`;
      }
      const cls = r.success ? "ok" : "fail";
      const scores = Object.entries(r.scores || {}).map(([k,v]) =>
        `<span class="dim">${k}<b>${v}</b></span>`).join("") || '<span class="dim" style="color:#999">未提取到分数</span>';
      const mdHtml = marked.parse(r.output_md || "");
      const safeId = `out-${idx}-${escapeHtml(model).replace(/[^\\w]/g,"")}`;
      return `
<div class="panel">
  <div class="panel-head"><h3>${escapeHtml(model)}</h3></div>
  <div class="panel-meta">
    <span class="badge ${cls}">${escapeHtml(r.status_text)}</span>
    <span>${r.output_len} 字</span>
    <span>${r.elapsed_sec}s</span>
    <span>${r.tokens} tok</span>
  </div>
  <div class="scores">${scores}</div>
  <div class="toggle" onclick="toggleOne('${safeId}', this)">展开全文 ▼</div>
  <div class="output-md" id="${safeId}">${mdHtml}</div>
</div>`;
    }).join("");

    return `
<section class="vid-row">
  <div class="vid-header">
    <a href="${s.youtube_url}" target="_blank"><img src="${s.thumbnail}" alt="" loading="lazy"></a>
    <div class="vid-info">
      <h2><a href="${s.youtube_url}" target="_blank">${escapeHtml(s.title || s.vid)}</a></h2>
      <div class="vid-meta">
        <span class="vid-id">${s.vid}</span>
        ${s.channel ? `<span>📺 ${escapeHtml(s.channel)}</span>` : ""}
        ${s.duration ? `<span>⏱ ${s.duration}</span>` : ""}
        ${s.views ? `<span>👁 ${s.views}</span>` : ""}
      </div>
    </div>
  </div>
  <div class="grid">${panels}</div>
</section>`;
  }).join("");
}

function toggleOne(id, btn) {
  const el = document.getElementById(id);
  if (!el) return;
  el.classList.toggle("show");
  btn.textContent = el.classList.contains("show") ? "收起 ▲" : "展开全文 ▼";
}

function toggleAll() {
  const all = document.querySelectorAll(".output-md");
  const anyHidden = Array.from(all).some(e => !e.classList.contains("show"));
  all.forEach(e => e.classList.toggle("show", anyHidden));
  document.querySelectorAll(".toggle").forEach(b => {
    b.textContent = anyHidden ? "收起 ▲" : "展开全文 ▼";
  });
}

renderSummary();
renderRows();
</script>
</body>
</html>
'''
    html = html.replace("GRID_COLS", str(grid_cols)).replace("__PAYLOAD__", payload_json)

    html_path = OUT_DIR / "index.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"对比页已生成: {html_path}")
    print(f"打开方式: open {html_path}")


def print_comparison(results: list[dict], models: list[str]):
    by_vid: dict[str, dict[str, dict]] = {}
    for r in results:
        by_vid.setdefault(r["vid"], {})[r["model"]] = r

    print("\n" + "=" * 100)
    print("u8bc4u5206u6a21u578bu5185u5bb9u5bf9u6bd4u62a5u544a")
    print("=" * 100)

    for vid, model_results in sorted(by_vid.items()):
        print(f"\n--- {vid} ---")
        for model in models:
            r = model_results.get(model)
            if not r:
                print(f"  {model:30s} | u65e0u7ed3u679c")
                continue
            status = "u2705" if r["success"] else f"u274c {r['validation_error'] or r['error']}"
            scores = extract_scores(r["output"]) if r["output"] else {}
            scores_str = " ".join(f"{k}={v}" for k, v in scores.items()) if scores else "u65e0"
            print(f"  {model:30s} | {status:20s} | {r['output_len']:>5}u5b57 | {r['elapsed_sec']:>6.1f}s | {r['tokens']:>6} tok | {scores_str}")

    print("\n" + "-" * 100)
    print("u6c47u603b:")
    for model in models:
        items = [r for r in results if r["model"] == model]
        ok = sum(1 for r in items if r["success"])
        total = len(items)
        no_err = [r for r in items if not r["error"]]
        avg_sec = sum(r["elapsed_sec"] for r in no_err) / max(len(no_err), 1)
        avg_tok = sum(r["tokens"] for r in no_err) / max(len(no_err), 1)
        avg_len = sum(r["output_len"] for r in no_err) / max(len(no_err), 1)
        print(f"  {model:30s} | u901au8fc7 {ok}/{total} | u5e73u5747 {avg_sec:.1f}s | u5e73u5747 {avg_tok:.0f} tok | u5e73u5747 {avg_len:.0f}u5b57")
    print()


def main():
    parser = argparse.ArgumentParser(description="u8bc4u5206u6a21u578bu5185u5bb9u5bf9u6bd4")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--models", type=str, default="glm-5-TX,MiMo-V2-Omni")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--regen-html", action="store_true", help="不重新调用模型，仅基于 OUT_DIR 已有文件重新生成 HTML")
    args = parser.parse_args()

    if args.regen_html:
        regen_from_disk()
        return

    models = [m.strip() for m in args.models.split(",")]
    samples = find_samples(args.samples)
    print(f"u6837u672c: {len(samples)} u4e2a")
    print(f"u6a21u578b: {', '.join(models)}")
    print(f"u603bu8c03u7528: {len(samples) * len(models)}")
    print()

    tasks = [(s, m) for s in samples for m in models]
    results = []
    done = 0

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(run_single, s, m): (s["vid"], m) for s, m in tasks}
        for future in as_completed(futures):
            vid, model = futures[future]
            done += 1
            try:
                r = future.result()
                results.append(r)
                status = "u2705" if r["success"] else f"u274c {r['validation_error'] or r['error'][:40]}"
                print(f"  [{done:>2d}/{len(tasks)}] {model:30s} | {vid:20s} | {status}", flush=True)
            except Exception as e:
                print(f"  [{done:>2d}/{len(tasks)}] {model:30s} | {vid:20s} | EXCEPTION: {e}", flush=True)

    save_outputs(results)
    build_html(results, models)
    print_comparison(results, models)


if __name__ == "__main__":
    main()
