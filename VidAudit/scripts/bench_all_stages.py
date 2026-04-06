#!/usr/bin/env python3
"""全环节 MiMo 对比 benchmark。

读取 .sub_cache 中已有的基线产物，用 MiMo-V2-Omni 对可比较的 LLM 环节重跑，
最后生成 HTML 对比页。

用法:
    python3 VidAudit/scripts/bench_all_stages.py --samples 5 --model MiMo-V2-Omni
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
from pipeline import (
    _validate_scoring_output,
    _build_scoring_user_msg,
    _build_story_user_msg,
    _build_data_user_msg,
    _build_visual_pre_user_msg,
    _build_diagnosis_user_msg,
    _build_premise_user_msg,
    _extract_scoring_v7_context,
    _extract_benchmark_dims,
    _validate_distill_output,
    VISUAL_PRE_PROMPT,
)
from lib.benchmark_store import match_benchmarks, format_benchmark_block
from lib.heatmap import build_heatmap_summary

CACHE = ROOT / "docs" / ".sub_cache"
MCFAN_BASE = "https://api.mcfan.tv/v1"
MCFAN_KEY = "sk-cursor"
OUT_DIR = ROOT / "docs" / "bench_compare"

STAGES = [
    "step-00-09-premise",
    "step-01-01-story",
    "step-01-02-data",
    "step-01-04-visual-precheck",
    "step-01-05-diagnosis",
    "step-01-06-scoring",
    "step-03-01-distill",
]

STAGE_LABELS = {
    "step-00-09-premise": "前提解剖",
    "step-01-01-story": "编剧分析",
    "step-01-02-data": "结构分析",
    "step-01-04-visual-precheck": "视觉预检",
    "step-01-05-diagnosis": "内容诊断",
    "step-01-06-scoring": "评分",
    "step-03-01-distill": "主编顾问",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def find_samples(max_count: int, only_vids: list[str] | None = None) -> list[dict]:
    samples = []
    for story_f in sorted(CACHE.glob("*.step-01-01-story.md")):
        vid = story_f.stem.replace(".step-01-01-story", "")
        if vid.startswith("txt_"):
            continue
        if only_vids and vid not in only_vids:
            continue
        meta_f = CACHE / f"{vid}.meta.json"
        if not meta_f.exists():
            continue
        needed = ["step-01-02-data", "step-01-05-diagnosis", "step-01-06-scoring", "step-03-01-distill"]
        if not all((CACHE / f"{vid}.{s}.md").exists() for s in needed):
            continue
        meta = json.loads(meta_f.read_text(encoding="utf-8"))
        sub_f = CACHE / f"{vid}.zh.txt"
        sub_text = _read(sub_f)
        anchor_f = CACHE / f"{vid}.anchor_baseline.json"
        anchors = {}
        if anchor_f.exists():
            try:
                anchors = json.loads(anchor_f.read_text(encoding="utf-8"))
            except Exception:
                pass

        baselines = {}
        for stage in STAGES:
            bf = CACHE / f"{vid}.{stage}.md"
            baselines[stage] = _read(bf)

        samples.append({
            "vid": vid,
            "meta": meta,
            "sub_text": sub_text,
            "anchors": anchors,
            "baselines": baselines,
            "story": _read(story_f),
            "data": _read(CACHE / f"{vid}.step-01-02-data.md"),
            "cover": _read(CACHE / f"{vid}.step-01-03-cover.md"),
            "diagnosis": _read(CACHE / f"{vid}.step-01-05-diagnosis.md"),
            "premise": _read(CACHE / f"{vid}.step-00-09-premise.md"),
            "visual_pre": _read(CACHE / f"{vid}.step-01-04-visual-precheck.md"),
            "scoring": _read(CACHE / f"{vid}.step-01-06-scoring.md"),
        })
    random.seed(42)
    if len(samples) > max_count:
        return random.sample(samples, max_count)
    return samples


def _build_prompt_and_user(sample: dict, stage: str) -> tuple[str, str]:
    """Build (system_prompt, user_msg) for a given stage."""
    vid = sample["vid"]
    meta = sample["meta"]
    sub_text = sample["sub_text"]
    anchors = sample["anchors"]

    if stage == "step-00-09-premise":
        prompt_path = ROOT / "prompts" / "step-00-09-premise" / "common.md"
        system_prompt = prompt_path.read_text(encoding="utf-8").strip() if prompt_path.exists() else load_prompt(stage)
        user_msg = _build_premise_user_msg(vid, sub_text, meta)

    elif stage == "step-01-01-story":
        system_prompt = load_prompt(stage)
        user_msg = _build_story_user_msg(vid, sub_text, meta)

    elif stage == "step-01-02-data":
        system_prompt = load_prompt(stage)
        user_msg = _build_data_user_msg(vid, meta, anchors, sub_text=sub_text)

    elif stage == "step-01-04-visual-precheck":
        system_prompt = VISUAL_PRE_PROMPT.read_text(encoding="utf-8").strip() if VISUAL_PRE_PROMPT.exists() else ""
        user_msg = _build_visual_pre_user_msg(vid, meta, sample["story"], sample["data"])

    elif stage == "step-01-05-diagnosis":
        system_prompt = load_prompt(stage)
        user_msg = _build_diagnosis_user_msg(
            vid, meta,
            sample["story"], sample["data"], sample["cover"],
            premise_out=sample["premise"],
            visual_pre=sample["visual_pre"],
        )

    elif stage == "step-01-06-scoring":
        system_prompt = load_prompt(stage)
        user_msg = _build_scoring_user_msg(
            vid, meta,
            sample["story"], sample["data"], sample["cover"],
            anchors, sample["diagnosis"],
            premise_out=sample["premise"],
            visual_pre=sample["visual_pre"],
        )

    elif stage == "step-03-01-distill":
        system_prompt = load_prompt(stage)
        scoring_out = sample["scoring"]
        scoring_context = _extract_scoring_v7_context(scoring_out) if scoring_out else {}
        title = load_title(vid)
        heatmap_summary = build_heatmap_summary(vid, meta.get("view_count", 0) or 0)
        anchor_text = format_anchor_scores(anchors)

        user_parts = [
            f"## 视频: {title}\n",
            f"\n{anchor_text}\n",
            f"\n## 热力图数据（YouTube观众互动）\n\n{heatmap_summary}\n",
            f"\n---\n\n## 材料A: 编剧分析\n\n{sample['story']}\n",
            f"\n## 材料B: 数据分析\n\n{sample['data']}\n",
        ]
        if sample["premise"]:
            user_parts.append(f"\n## 材料F: 前提诊断结论\n\n{sample['premise']}\n")
        if scoring_context:
            score_lines = [
                "## 评分最终结论（直接沿用，不要重判）",
                f"- 最终评级: {scoring_context.get('grade') or '—'}",
                f"- 最终分: {scoring_context.get('final_score') if scoring_context.get('final_score') is not None else '—'}",
            ]
            score_map = scoring_context.get("scores") or {}
            dims = [f"{k}={score_map[k]}" for k in ["G1","G2","B1","L1","R1","M1","M2"] if k in score_map]
            if dims:
                score_lines.append("- 维度分: " + " | ".join(dims))
            user_parts.append("\n" + "\n".join(score_lines) + "\n")
        if sample["visual_pre"]:
            user_parts.append(f"\n## 画面条件备注\n\n{sample['visual_pre']}\n")
        if sample["diagnosis"]:
            user_parts.append(f"\n## 材料C: 诊断阶段\n\n{sample['diagnosis']}\n")
        user_parts.append(f"\n## 材料D: 评分阶段\n\n{scoring_out}\n")
        if sample["cover"]:
            user_parts.append(f"\n## 材料E: 封面分析\n\n{sample['cover']}\n")

        _bench_dims = _extract_benchmark_dims(sample["premise"], meta, vid)
        bench_items = match_benchmarks(
            content_type=_bench_dims.get("content_type", ""),
            audience=_bench_dims.get("audience", ""),
            premise_type=_bench_dims.get("premise_type", ""),
            exclude_vid=vid,
        )
        bench_block = format_benchmark_block(bench_items)
        if bench_block:
            user_parts.append(f"\n{bench_block}\n")
        user_msg = "\n".join(user_parts)
    else:
        raise ValueError(f"Unknown stage: {stage}")

    return system_prompt, user_msg


def _get_min_len(stage: str) -> int:
    return {
        "step-00-09-premise": 300,
        "step-01-01-story": 500,
        "step-01-02-data": 500,
        "step-01-04-visual-precheck": 200,
        "step-01-05-diagnosis": 500,
        "step-01-06-scoring": 1500,
        "step-03-01-distill": 1600,
    }.get(stage, 0)


def _get_validator(stage: str):
    if stage == "step-01-06-scoring":
        return _validate_scoring_output
    if stage == "step-03-01-distill":
        return _validate_distill_output
    return None


def run_single(sample: dict, stage: str, model: str) -> dict:
    system_prompt, user_msg = _build_prompt_and_user(sample, stage)
    result = {
        "vid": sample["vid"],
        "stage": stage,
        "model": model,
        "success": False,
        "error": "",
        "output": "",
        "output_len": 0,
        "elapsed_sec": 0.0,
        "tokens": 0,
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
            result["error"] = str(e)[:300]
            if attempt < 2:
                time.sleep(3 + attempt * 5)

    result["elapsed_sec"] = round(last_elapsed or (time.time() - t0), 2)
    result["tokens"] = (last_usage or {}).get("total_tokens", 0)
    result["output_len"] = len(last_content)
    result["output"] = last_content

    if last_content:
        validator = _get_validator(stage)
        if validator:
            err = validator(last_content)
            if err:
                result["error"] = err
            else:
                result["success"] = True
        else:
            min_len = _get_min_len(stage)
            if len(last_content) >= min_len:
                result["success"] = True
            else:
                result["error"] = f"返回过短({len(last_content)}<{min_len})"
        if result["success"]:
            result["error"] = ""

    return result


def _merge_existing_results(model: str) -> list[dict]:
    """从 OUT_DIR 已有的 .md 文件和 _all_stages_results.json 合并结果。

    优先使用 JSON 里的指标（耗时/tokens），MD 文件只用来补内容。这样多次补跑的结果可以正确合并。
    """
    safe_model = model.replace("/", "_")
    json_f = OUT_DIR / "_all_stages_results.json"
    prev_json: dict[tuple[str, str], dict] = {}
    if json_f.exists():
        try:
            for r in json.loads(json_f.read_text(encoding="utf-8")):
                prev_json[(r["vid"], r["stage"])] = r
        except Exception:
            pass

    merged: dict[tuple[str, str], dict] = {}
    for f in sorted(OUT_DIR.glob(f"*__step-*__{safe_model}.md")):
        parts = f.stem.split("__")
        if len(parts) < 3:
            continue
        vid = parts[0]
        stage = parts[1]
        content = f.read_text(encoding="utf-8")
        is_err = content.startswith("# ERROR")

        prev = prev_json.get((vid, stage), {})
        merged[(vid, stage)] = {
            "vid": vid,
            "stage": stage,
            "model": model,
            "success": prev.get("success", (not is_err and len(content) > 100)),
            "error": prev.get("error", "" if not is_err else content.split("\n", 2)[1][:100]),
            "output_len": prev.get("output_len", len(content)),
            "elapsed_sec": prev.get("elapsed_sec", 0),
            "tokens": prev.get("tokens", 0),
            "output": content if not is_err else "",
        }
    return list(merged.values())


def _fmt_dur(sec: int) -> str:
    if not sec:
        return ""
    m, s = divmod(int(sec), 60)
    return f"{m}:{s:02d}"


def _fmt_views(n: int) -> str:
    if not n:
        return ""
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def build_html(samples: list[dict], mimo_results: list[dict], model_name: str):
    """Build HTML comparing baseline vs MiMo for all stages."""
    mimo_map: dict[str, dict[str, dict]] = {}
    for r in mimo_results:
        mimo_map.setdefault(r["vid"], {})[r["stage"]] = r

    payload = {
        "model": model_name,
        "stages": [(s, STAGE_LABELS.get(s, s)) for s in STAGES],
        "samples": [],
    }

    for sample in samples:
        vid = sample["vid"]
        meta = sample["meta"]
        entry = {
            "vid": vid,
            "title": meta.get("title", ""),
            "channel": meta.get("channel", ""),
            "duration": _fmt_dur(meta.get("duration", 0)),
            "views": _fmt_views(meta.get("view_count", 0)),
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "youtube_url": f"https://www.youtube.com/watch?v={vid}",
            "stages": {},
        }
        for stage in STAGES:
            baseline_md = sample["baselines"].get(stage, "")
            mr = (mimo_map.get(vid) or {}).get(stage)
            entry["stages"][stage] = {
                "baseline": baseline_md,
                "baseline_len": len(baseline_md),
                "mimo": mr["output"] if mr else "",
                "mimo_len": mr["output_len"] if mr else 0,
                "mimo_ok": mr["success"] if mr else False,
                "mimo_err": mr["error"] if mr else "未跑",
                "mimo_sec": mr["elapsed_sec"] if mr else 0,
                "mimo_tok": mr["tokens"] if mr else 0,
            }
        payload["samples"].append(entry)

    payload["samples"] = [s for s in payload["samples"]
                          if any(s["stages"][k]["mimo"] for k in STAGES if k in s["stages"])]

    payload_json = json.dumps(payload, ensure_ascii=False)

    html = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>全环节模型对比：基线 vs MiMo</title>
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  background: #f5f5f0; color: #2a2a2a; padding: 20px; line-height: 1.5; }
h1 { font-size: 22px; margin-bottom: 4px; }
.subtitle { color: #888; font-size: 13px; margin-bottom: 20px; }
.controls { margin-bottom: 16px; display: flex; gap: 8px; flex-wrap: wrap; }
.controls button { padding: 5px 14px; border: 1px solid #bbb; background: #fff; cursor: pointer;
  font-size: 12px; }
.controls button:hover { background: #e8e8e0; }
.controls button.active { background: #1a73e8; color: #fff; border-color: #1a73e8; }
.vid-card { margin-bottom: 32px; background: #fff; border: 1px solid #d8d8d0; }
.vid-header { display: flex; gap: 14px; padding: 12px; border-bottom: 1px solid #e8e8e0; background: #fafaf6; }
.vid-header img { width: 140px; height: 79px; object-fit: cover; flex-shrink: 0; background: #ddd; }
.vid-info { flex: 1; min-width: 0; }
.vid-info h2 { font-size: 15px; margin-bottom: 3px; line-height: 1.4; }
.vid-info h2 a { color: #2a2a2a; text-decoration: none; }
.vid-info h2 a:hover { color: #1a73e8; }
.vid-meta { font-size: 11px; color: #888; display: flex; gap: 10px; }
.vid-meta .vid-id { font-family: ui-monospace, monospace; background: #eee; padding: 1px 5px; }
.stage-tabs { display: flex; gap: 0; border-bottom: 1px solid #e0e0d8; background: #f0ece4; }
.stage-tab { padding: 7px 16px; cursor: pointer; font-size: 12px; border-bottom: 2px solid transparent;
  user-select: none; white-space: nowrap; }
.stage-tab:hover { background: #e8e4dc; }
.stage-tab.active { border-bottom-color: #1a73e8; color: #1a73e8; font-weight: 600; background: #fff; }
.stage-content { display: none; }
.stage-content.show { display: block; }
.compare-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0; }
.col { padding: 14px; border-right: 1px solid #e8e8e0; min-width: 0; }
.col:last-child { border-right: none; }
.col-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.col-head h4 { font-size: 13px; font-weight: 600; }
.col-head .stats { font-size: 11px; color: #888; }
.badge { padding: 1px 7px; font-size: 11px; font-weight: 600; }
.badge.ok { background: #d4edda; color: #155724; }
.badge.fail { background: #f8d7da; color: #721c24; }
.md-body { font-size: 13px; line-height: 1.65; max-height: 700px; overflow-y: auto;
  background: #fafaf6; padding: 12px 14px; border: 1px solid #e0e0d8; }
.md-body h1, .md-body h2, .md-body h3, .md-body h4 { margin: 10px 0 5px; line-height: 1.3; }
.md-body h1 { font-size: 15px; border-bottom: 1px solid #ddd; padding-bottom: 3px; }
.md-body h2 { font-size: 14px; color: #1a4d8a; }
.md-body h3 { font-size: 13px; color: #444; }
.md-body p { margin: 5px 0; }
.md-body ul, .md-body ol { margin: 5px 0 5px 20px; }
.md-body li { margin: 2px 0; }
.md-body strong { color: #1a4d8a; }
.md-body code { background: #eee; padding: 1px 4px; font-size: 12px; }
.md-body table { border-collapse: collapse; margin: 6px 0; font-size: 12px; }
.md-body table th, .md-body table td { border: 1px solid #ccc; padding: 3px 7px; }
.md-body hr { border: none; border-top: 1px solid #ddd; margin: 10px 0; }
.md-body blockquote { border-left: 3px solid #ccc; padding-left: 10px; color: #666; margin: 6px 0; }
.summary-table { margin-bottom: 20px; }
.summary-table table { border-collapse: collapse; width: 100%; font-size: 13px; background: #fff; }
.summary-table th, .summary-table td { border: 1px solid #d8d8d0; padding: 6px 10px; text-align: left; }
.summary-table th { background: #e8e8e0; font-weight: 600; }
</style>
</head>
<body>
<h1>全环节模型对比：当前管线 vs __MODEL__</h1>
<p class="subtitle">每个环节左栏是当前管线已有产物（基线），右栏是 __MODEL__ 重跑结果</p>

<div class="controls">
  <button onclick="expandAll()" id="btn-expand">全部展开</button>
  <button onclick="collapseAll()">全部折叠</button>
</div>

<div class="summary-table">
  <table id="summary"><thead>
    <tr><th>环节</th><th>__MODEL__ 通过</th><th>平均耗时</th><th>平均Token</th><th>基线平均字数</th><th>__MODEL__平均字数</th></tr>
  </thead><tbody></tbody></table>
</div>

<div id="cards"></div>

<script>
const DATA = __PAYLOAD__;

function esc(s) { return (s||"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); }

function renderSummary() {
  const tbody = document.querySelector("#summary tbody");
  const stages = DATA.stages;
  tbody.innerHTML = stages.map(([key, label]) => {
    let ok=0, total=0, secSum=0, tokSum=0, bLenSum=0, mLenSum=0, cnt=0;
    DATA.samples.forEach(s => {
      const st = s.stages[key];
      if (!st) return;
      total++;
      if (st.mimo_ok) ok++;
      secSum += st.mimo_sec;
      tokSum += st.mimo_tok;
      bLenSum += st.baseline_len;
      mLenSum += st.mimo_len;
      cnt++;
    });
    const n = Math.max(cnt,1);
    return `<tr><td><b>${esc(label)}</b></td><td>${ok}/${total}</td>`
      + `<td>${(secSum/n).toFixed(1)}s</td><td>${(tokSum/n).toFixed(0)}</td>`
      + `<td>${(bLenSum/n).toFixed(0)}</td><td>${(mLenSum/n).toFixed(0)}</td></tr>`;
  }).join("");
}

function renderCards() {
  const container = document.getElementById("cards");
  container.innerHTML = DATA.samples.map((sample, si) => {
    const tabs = DATA.stages.map(([key, label], ti) =>
      `<div class="stage-tab${ti===0?' active':''}" data-stage="${key}" onclick="switchTab(${si},'${key}',this)">${esc(label)}</div>`
    ).join("");

    const contents = DATA.stages.map(([key, label], ti) => {
      const st = sample.stages[key] || {};
      const bHtml = marked.parse(st.baseline || "*无基线数据*");
      const mHtml = st.mimo ? marked.parse(st.mimo) : `<p style="color:#999">${esc(st.mimo_err || "无数据")}</p>`;
      const statusCls = st.mimo_ok ? "ok" : "fail";
      const statusTxt = st.mimo_ok ? "通过" : (st.mimo_err || "失败");
      return `
<div class="stage-content${ti===0?' show':''}" data-card="${si}" data-stage="${key}">
  <div class="compare-grid">
    <div class="col">
      <div class="col-head"><h4>基线（当前管线）</h4><span class="stats">${st.baseline_len} 字</span></div>
      <div class="md-body">${bHtml}</div>
    </div>
    <div class="col">
      <div class="col-head">
        <h4>${esc(DATA.model)} <span class="badge ${statusCls}">${esc(statusTxt)}</span></h4>
        <span class="stats">${st.mimo_len} 字 | ${st.mimo_sec}s | ${st.mimo_tok} tok</span>
      </div>
      <div class="md-body">${mHtml}</div>
    </div>
  </div>
</div>`;
    }).join("");

    return `
<div class="vid-card">
  <div class="vid-header">
    <a href="${sample.youtube_url}" target="_blank"><img src="${sample.thumbnail}" loading="lazy"></a>
    <div class="vid-info">
      <h2><a href="${sample.youtube_url}" target="_blank">${esc(sample.title||sample.vid)}</a></h2>
      <div class="vid-meta">
        <span class="vid-id">${sample.vid}</span>
        ${sample.channel?`<span>📺 ${esc(sample.channel)}</span>`:""}
        ${sample.duration?`<span>⏱ ${sample.duration}</span>`:""}
        ${sample.views?`<span>👁 ${sample.views}</span>`:""}
      </div>
    </div>
  </div>
  <div class="stage-tabs">${tabs}</div>
  ${contents}
</div>`;
  }).join("");
}

function switchTab(cardIdx, stageKey, el) {
  const card = document.querySelectorAll(".vid-card")[cardIdx];
  card.querySelectorAll(".stage-tab").forEach(t => t.classList.remove("active"));
  el.classList.add("active");
  card.querySelectorAll(".stage-content").forEach(c => {
    c.classList.toggle("show", c.dataset.stage === stageKey);
  });
}

function expandAll() {
  document.querySelectorAll(".stage-content").forEach(c => c.classList.add("show"));
}
function collapseAll() {
  document.querySelectorAll(".stage-content").forEach(c => c.classList.remove("show"));
  document.querySelectorAll(".vid-card").forEach(card => {
    const tabs = card.querySelectorAll(".stage-tab");
    const contents = card.querySelectorAll(".stage-content");
    tabs.forEach((t,i) => { t.classList.toggle("active", i===0); });
    contents.forEach((c,i) => { c.classList.toggle("show", i===0); });
  });
}

renderSummary();
renderCards();
</script>
</body>
</html>
'''
    html = html.replace("__MODEL__", model_name).replace("__PAYLOAD__", payload_json)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html_path = OUT_DIR / "all_stages.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"\n对比页已生成: {html_path}")
    print(f"打开方式: open {html_path}")


def main():
    parser = argparse.ArgumentParser(description="全环节 MiMo 对比")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--model", type=str, default="MiMo-V2-Omni")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--stages", type=str, default="", help="逗号分隔指定环节，空=全部")
    parser.add_argument("--vids", type=str, default="", help="逗号分隔指定 vid，空=自动取前 N 个")
    parser.add_argument("--regen-html", action="store_true")
    args = parser.parse_args()

    model = args.model
    target_stages = [s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else STAGES
    only_vids = [v.strip() for v in args.vids.split(",") if v.strip()] or None

    samples = find_samples(args.samples if not only_vids else 999, only_vids=only_vids)
    print(f"样本: {len(samples)} 个")
    print(f"模型: {model}")
    print(f"环节: {', '.join(STAGE_LABELS.get(s, s) for s in target_stages)}")
    total_calls = len(samples) * len(target_stages)
    print(f"总调用: {total_calls}")
    print()

    if args.regen_html:
        results = _merge_existing_results(model)
        print(f"从磁盘合并了 {len(results)} 条结果")
        build_html(samples, results, model)
        return

    tasks = [(s, stage) for s in samples for stage in target_stages]
    results: list[dict] = []
    done = 0

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(run_single, s, stage, model): (s["vid"], stage) for s, stage in tasks}
        for future in as_completed(futures):
            vid, stage = futures[future]
            done += 1
            try:
                r = future.result()
                results.append(r)
                label = STAGE_LABELS.get(stage, stage)
                status = "✅" if r["success"] else f"❌ {r['error'][:40]}"
                print(f"  [{done:>2d}/{total_calls}] {label:8s} | {vid:20s} | {r['output_len']:>5}字 {r['elapsed_sec']:>6.1f}s | {status}", flush=True)
            except Exception as e:
                print(f"  [{done:>2d}/{total_calls}] {STAGE_LABELS.get(stage,stage):8s} | {vid:20s} | EXCEPTION: {e}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for r in results:
        safe = r["stage"].replace("/", "_")
        (OUT_DIR / f"{r['vid']}__{safe}__{model.replace('/', '_')}.md").write_text(
            r["output"] or f"# ERROR\n{r['error']}", encoding="utf-8"
        )

    all_results = _merge_existing_results(model)
    (OUT_DIR / "_all_stages_results.json").write_text(
        json.dumps([{k: v for k, v in r.items() if k != "output"} for r in all_results],
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    build_html(samples, all_results, model)

    print("\n" + "=" * 100)
    print("汇总")
    print("=" * 100)
    for stage in target_stages:
        items = [r for r in results if r["stage"] == stage]
        ok = sum(1 for r in items if r["success"])
        total = len(items)
        no_err = [r for r in items if r["output"]]
        avg_sec = sum(r["elapsed_sec"] for r in no_err) / max(len(no_err), 1)
        avg_len = sum(r["output_len"] for r in no_err) / max(len(no_err), 1)
        label = STAGE_LABELS.get(stage, stage)
        print(f"  {label:10s} | 通过 {ok}/{total} | 平均 {avg_sec:.1f}s | 平均 {avg_len:.0f}字")
    print()


if __name__ == "__main__":
    main()
