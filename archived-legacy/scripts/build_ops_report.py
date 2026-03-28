#!/usr/bin/env python3
"""从 analysis_ops 的最新 JSON 结果重建 ops_model_compare_report.html"""
import json
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
BENCH = BASE / "docs" / ".replay_training" / "bench50_model_compare.json"
ANALYSIS = BASE / "docs" / ".replay_training" / "analysis_ops"
OUT = BASE / "docs" / ".replay_training" / "ops_model_compare_report.html"

MODELS = [
    "nv-qwen-122b", "nv-qwen-397b",
    "nv-kimi-k2-instruct", "Claude-S-45", "Gemini-3-Flash",
]
KEY_VIDS = ["oBXSvS2QKxU", "MecPLEqAhvw", "QKfzNmlku1I", "C7IEUE4LsX0", "eqZ_E9nKdoM"]
RANK_PRIORITY = {
    "top": 70,
    "high": 60,
    "maizen_hot": 50,
    "preston": 40,
    "manual": 30,
    "low": 20,
    "bottom": 10,
}


def _to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def load_cover_metrics():
    cover_dir = BASE / "docs" / ".cover_training"
    metrics = {}
    if not cover_dir.exists():
        return metrics

    dataset_paths = sorted(
        cover_dir.rglob("dataset.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for dataset_path in dataset_paths:
        try:
            dataset = json.loads(dataset_path.read_text("utf-8"))
        except json.JSONDecodeError:
            continue
        videos = dataset.get("videos") if isinstance(dataset, dict) else None
        if not isinstance(videos, list):
            continue
        for item in videos:
            vid = item.get("vid")
            daily_views = round(_to_float(item.get("daily_views"), 0.0), 2)
            if not vid or daily_views <= 0 or vid in metrics:
                continue
            metrics[vid] = {
                "daily_views": daily_views,
                "view_count": _to_int(item.get("view_count"), 0),
                "rank_group": item.get("rank_group", ""),
                "age_days": _to_int(item.get("age_days"), 0),
            }
    return metrics


def compute_daily_views(meta, cover_metric=None):
    if cover_metric and _to_float(cover_metric.get("daily_views"), 0) > 0:
        return round(_to_float(cover_metric.get("daily_views"), 0), 2)

    view_count = _to_float(meta.get("view_count"), 0)
    upload_date = str(meta.get("upload_date") or "")
    if view_count <= 0 or not upload_date:
        return 0

    try:
        published_at = datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0

    age_days = max(1, (datetime.now(timezone.utc) - published_at).days)
    return round(view_count / age_days, 2)


def compute_retention_metrics(heatmap_path, duration):
    if duration <= 0 or not heatmap_path.exists():
        return 0, 0

    try:
        heatmap = json.loads(heatmap_path.read_text("utf-8"))
    except json.JSONDecodeError:
        return 0, 0

    points = heatmap.get("points") or []
    total_span = 0.0
    weighted_sum = 0.0
    for point in points:
        start = _to_float(point.get("start_time"), 0.0)
        end = _to_float(point.get("end_time"), 0.0)
        value = _to_float(point.get("value"), 0.0)
        span = max(0.0, end - start)
        if span <= 0:
            continue
        total_span += span
        weighted_sum += value * span

    if total_span <= 0:
        return 0, 0

    avg_ratio = min(max(weighted_sum / total_span, 0.0), 1.0)
    retention_pct = round(avg_ratio * 100, 1)
    retention_sec = int(round(duration * avg_ratio))
    return retention_pct, retention_sec


def collect_data():
    bench = json.loads(BENCH.read_text("utf-8"))
    bench_vids = [item["vid"] for item in bench["sample_items"]]
    bench_info = {item["vid"]: item for item in bench["sample_items"]}
    cache = BASE / "docs" / ".sub_cache"
    cover_metrics = load_cover_metrics()
    rows = []
    for vid in bench_vids:
        info = bench_info[vid]
        meta_path = cache / f"{vid}.meta.json"
        meta = json.loads(meta_path.read_text("utf-8")) if meta_path.exists() else {}
        cover_metric = cover_metrics.get(vid, {})
        duration = _to_int(meta.get("duration") or info.get("duration"), 0)
        view_count = _to_int(meta.get("view_count") or cover_metric.get("view_count"), 0)
        daily_views = compute_daily_views(meta, cover_metric)
        retention_pct, retention_sec = compute_retention_metrics(cache / f"{vid}.heatmap.json", duration)
        daily_eff_min = round(daily_views * retention_sec / 60, 2) if daily_views and retention_sec else 0

        row = {
            "vid": vid,
            "title": meta.get("title") or info.get("title", vid),
            "duration": duration,
            "round": info.get("round", ""),
            "rank_group": info.get("rank_group") or cover_metric.get("rank_group", ""),
            "view_count": view_count,
            "daily_views": daily_views,
            "retention_pct": retention_pct,
            "retention_sec": retention_sec,
            "daily_eff_min": daily_eff_min,
            "thumbnail": "",
            "model_results": {},
        }
        for model in MODELS:
            fp = ANALYSIS / model / f"{vid}.ops_analysis.json"
            if not fp.exists():
                continue
            d = json.loads(fp.read_text("utf-8"))
            schema = d.get("schema", "v5")
            mr = {
                "grade": d.get("ops_grade", "?"),
                "base_score": d.get("base_score", 0),
                "final_score": d.get("final_score", 0),
                "gate_reason": d.get("gate_reason", ""),
                "scores": d.get("ops_scores", {}),
                "schema": schema,
            }
            if schema == "v6":
                mr.update({
                    "m1": d.get("m1", 5),
                    "m1_reason": d.get("m1_reason", ""),
                    "m2": d.get("m2", 5),
                    "m2_reason": d.get("m2_reason", ""),
                    "rhythm_score": d.get("rhythm_score", 7),
                    "rhythm_factor": d.get("rhythm_factor", 1.0),
                    "burst_factor": d.get("burst_factor", 1.0),
                })
            else:
                mr.update({
                    "d7": d.get("d7", 5.0),
                    "d7_path": d.get("d7_path", ""),
                    "d7_reason": d.get("d7_reason", ""),
                    "penetration": d.get("penetration", 1.0),
                })
            row["model_results"][model] = mr
        finals = [r["final_score"] for r in row["model_results"].values()]
        row["_avg_final"] = round(sum(finals) / len(finals), 2) if finals else 0
        gi = {"D": 0, "C": 1, "B": 2, "A": 3, "S": 4, "SSS": 5}
        gs = [gi.get(r["grade"], 0) for r in row["model_results"].values()]
        row["_spread"] = max(gs) - min(gs) if gs else 0
        row["_rank_score"] = RANK_PRIORITY.get(row["rank_group"], 0)
        rows.append(row)
    return rows


def build_html(rows):
    data_json = json.dumps(rows, ensure_ascii=False)
    models_json = json.dumps(MODELS)
    key_json = json.dumps(KEY_VIDS)

    completed = sum(1 for m in MODELS for r in rows if r["model_results"].get(m))
    total_cells = len(MODELS) * len(rows)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Step 1C v6 — 内容回报力 x 节奏 x 爆发系数</title>
<style>
:root {{
  --bg: #0c0d11;
  --sf: #14161e;
  --sf2: #1c1f2b;
  --bd: #262a3a;
  --tx: #dfe2f0;
  --tx2: #7c8098;
  --ac: #5b8def;
  --ok: #34d399;
  --wn: #fbbf24;
  --dn: #f87171;
  --pp: #a78bfa;
  --radius: 10px;
}}
*{{ box-sizing:border-box; margin:0; padding:0; }}
body{{ font-family:'SF Pro Display','Geist Sans','Helvetica Neue',sans-serif; background:var(--bg); color:var(--tx); padding:24px; line-height:1.5; }}
h1{{ font-size:1.35rem; font-weight:700; letter-spacing:-0.02em; }}
.sub{{ color:var(--tx2); font-size:.78rem; margin:4px 0 20px; line-height:1.6; }}
.panel{{ background:var(--sf); border:1px solid var(--bd); border-radius:var(--radius); padding:16px; margin-bottom:14px; }}
.section-title{{ font-size:.88rem; font-weight:600; color:var(--ac); margin-bottom:10px; }}

.kpi-row{{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:10px; margin-bottom:12px; }}
.kpi{{ background:var(--sf2); border:1px solid var(--bd); border-radius:8px; padding:12px 14px; }}
.kpi .label{{ color:var(--tx2); font-size:.68rem; text-transform:uppercase; letter-spacing:.04em; }}
.kpi .value{{ font-size:1.4rem; font-weight:700; margin:2px 0; font-family:'Geist Mono','SF Mono',monospace; }}
.kpi .desc{{ color:var(--tx2); font-size:.66rem; line-height:1.4; }}

.model-grid{{ display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:8px; }}
.mcard{{ background:var(--sf2); border:1px solid var(--bd); border-radius:8px; padding:10px 12px; }}
.mcard .name{{ font-weight:600; font-size:.78rem; margin-bottom:6px; }}
.mcard .row{{ display:flex; justify-content:space-between; font-size:.72rem; color:var(--tx2); padding:1px 0; }}
.mcard .val{{ color:var(--tx); font-weight:500; font-family:'Geist Mono','SF Mono',monospace; }}

table{{ width:100%; border-collapse:collapse; font-size:.72rem; }}
th{{ background:var(--sf2); color:var(--tx2); padding:6px 4px; text-align:center; position:sticky; top:0; z-index:10; white-space:nowrap; font-weight:500; font-size:.68rem; text-transform:uppercase; letter-spacing:.03em; }}
td{{ padding:5px 4px; border-bottom:1px solid var(--bd); vertical-align:middle; }}
tr:hover{{ background:rgba(91,141,239,.04); }}

.vi{{ display:flex; align-items:center; gap:8px; min-width:220px; }}
.vtitle{{ font-weight:500; font-size:.72rem; max-width:170px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.vtitle a{{ color:var(--tx); text-decoration:none; }}
.vmeta{{ color:var(--tx2); font-size:.64rem; font-family:'Geist Mono','SF Mono',monospace; }}
.badge-new{{ display:inline-block; background:var(--pp); color:#fff; font-size:.5rem; padding:1px 3px; border-radius:3px; margin-left:3px; font-weight:600; }}

.grade{{ display:inline-block; padding:1px 6px; border-radius:4px; font-size:.72rem; font-weight:600; font-family:'Geist Mono','SF Mono',monospace; }}
.g-SSS{{ background:rgba(255,215,0,.15); color:#ffd700; }}
.g-S{{ background:rgba(52,211,153,.12); color:var(--ok); }}
.g-A{{ background:rgba(91,141,239,.10); color:var(--ac); }}
.g-B{{ background:rgba(251,191,36,.08); color:#d4a017; }}
.g-C{{ background:rgba(248,113,113,.10); color:#fca5a5; }}
.g-D{{ background:rgba(248,113,113,.18); color:var(--dn); }}
.subline{{ display:block; font-size:.58rem; color:var(--tx2); margin-top:1px; font-family:'Geist Mono','SF Mono',monospace; }}
.gate{{ display:block; font-size:.52rem; color:var(--wn); }}
.best{{ box-shadow:inset 0 0 0 1.5px var(--ok); border-radius:4px; }}
.worst{{ box-shadow:inset 0 0 0 1.5px var(--dn); border-radius:4px; }}
.ret-hi{{ color:var(--ok); font-weight:600; }}
.ret-md{{ color:var(--ac); }}
.ret-lo{{ color:var(--tx2); }}

.overlay{{ display:none; position:fixed; inset:0; background:rgba(0,0,0,.6); z-index:99; backdrop-filter:blur(4px); }}
.overlay.active{{ display:block; }}
.popup{{ display:none; position:fixed; top:50%; left:50%; transform:translate(-50%,-50%); background:var(--sf); border:1px solid var(--bd); border-radius:14px; padding:20px; z-index:100; max-width:960px; width:95%; max-height:86vh; overflow:auto; }}
.popup.active{{ display:block; }}
.popup .close{{ position:absolute; top:12px; right:16px; cursor:pointer; color:var(--tx2); font-size:1.2rem; }}
.popup h3{{ margin-bottom:12px; font-size:.95rem; }}
.path{{ font-size:.62rem; color:var(--ac); }}
.reason{{ font-size:.62rem; color:var(--tx2); margin-top:2px; line-height:1.35; }}
.good{{ color:var(--ok); font-weight:600; }}
.warn{{ color:var(--wn); font-weight:600; }}
.bad{{ color:var(--dn); font-weight:600; }}
.key-table td,.key-table th{{ text-align:center; font-size:.72rem; }}
.key-table td:first-child,.key-table th:first-child{{ text-align:left; }}

.controls{{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-bottom:14px; padding:10px 14px; background:var(--sf); border:1px solid var(--bd); border-radius:var(--radius); }}
.controls label{{ color:var(--tx2); font-size:.72rem; }}
.controls select,.controls input{{ background:var(--sf2); color:var(--tx); border:1px solid var(--bd); border-radius:6px; padding:4px 8px; font-size:.74rem; }}
@media(max-width:768px){{
  .vi{{ min-width:160px; }}
  body{{ padding:12px; }}
}}
</style>
</head>
<body>
<h1>Step 1C v6 — 内容回报力 x 节奏 x 爆发系数</h1>
<p class="sub">5 模型 x 50 视频 &middot; 基础分(B1) x 节奏因子(R1) x 爆发系数(M1+M2) &middot; v6 全量结果</p>

<div class="panel">
  <div class="section-title">健康度快照</div>
  <div class="kpi-row" id="healthKPI"></div>
</div>

<div class="panel">
  <div class="section-title">模型概览</div>
  <div class="model-grid" id="statsGrid"></div>
</div>

<div class="panel">
  <div class="section-title">关键样本监控</div>
  <table class="key-table" id="keyTable"></table>
</div>

<div class="controls">
  <label>排序</label>
  <select id="sortSelect">
    <option value="final">平均最终分</option>
    <option value="rank">分组排名</option>
    <option value="spread">模型分歧</option>
    <option value="ret">留存率</option>
    <option value="daily">日均有效时长</option>
  </select>
  <label>分组</label>
  <select id="rankFilter">
    <option value="">全部</option>
    <option value="top">Top (高日均)</option>
    <option value="high">High</option>
    <option value="maizen_hot">Maizen Hot</option>
    <option value="preston">Preston</option>
    <option value="manual">Manual</option>
    <option value="low">Low</option>
    <option value="bottom">Bottom (低日均)</option>
  </select>
  <label>搜索</label>
  <input id="searchInput" placeholder="ID 或标题">
</div>

<div class="panel" style="overflow:auto">
  <table id="mainTable">
    <thead>
      <tr>
        <th>#</th>
        <th style="text-align:left">视频</th>
        <th>播放</th>
        <th>日均</th>
        <th>留存</th>
        <th>日均有效</th>
""" + "".join(f'        <th>{m[:10]}{"..." if len(m)>10 else ""}</th>\n' for m in MODELS) + """      </tr>
    </thead>
    <tbody></tbody>
  </table>
</div>

<div class="overlay" id="overlay"></div>
<div class="popup" id="popup">
  <span class="close" id="popupClose">&times;</span>
  <h3 id="popupTitle"></h3>
  <div id="popupBody"></div>
</div>

<script>
const DATA = """ + data_json + """;
const MODELS = """ + models_json + """;
const KEY_VIDS = """ + key_json + """;
const GI = {"D":0,"C":1,"B":2,"A":3,"S":4,"SSS":5};

function esc(s){if(!s)return"";const d=document.createElement('div');d.textContent=s;return d.innerHTML;}
function fv(n){if(!n)return'-';if(n>=1e8)return(n/1e8).toFixed(1)+'亿';if(n>=1e4)return(n/1e4).toFixed(1)+'万';return n.toLocaleString();}
function frs(s){if(!s)return'-';return s>=60?(s/60).toFixed(1)+'min':Math.round(s)+'s';}
function fEffMin(m){if(!m)return'-';if(m>=1e6)return(m/1e6).toFixed(1)+'M min';if(m>=1e4)return(m/1e4).toFixed(1)+'万 min';if(m>=1e3)return(m/1e3).toFixed(1)+'k min';return Math.round(m)+' min';}
function rc(p){return(p||0)>=20?'ret-hi':(p||0)>=12?'ret-md':'ret-lo';}

function buildHealth(){
  const el=document.getElementById('healthKPI'); if(!el)return;
  let cells=0,parsed=0,boosted=0,keyGood=0;
  for(const v of DATA) for(const m of MODELS){
    const r=v.model_results[m]; if(!r)continue; cells++;
    if((r.m1_reason||'').trim()||(r.m2_reason||'').trim()) parsed++;
    if((r.m1||0)>5||(r.m2||0)>5) boosted++;
    if(KEY_VIDS.includes(v.vid)&&['A','S','SSS'].includes(r.grade)) keyGood++;
  }
  const kTotal=KEY_VIDS.length*MODELS.length;
  const pPct=cells?Math.round(parsed/cells*100):0;
  const bPct=cells?Math.round(boosted/cells*100):0;
  const kPct=kTotal?Math.round(keyGood/kTotal*100):0;
  let hasRet=0,hasDaily=0;
  const rankBuckets={};
  for(const v of DATA){
    if((v.retention_pct||0)>0) hasRet++;
    if((v.daily_views||0)>0) hasDaily++;
    const rg=v.rank_group||'?';
    if(!rankBuckets[rg]) rankBuckets[rg]={sum:0,n:0};
    rankBuckets[rg].sum+=v._avg_final||0; rankBuckets[rg].n++;
  }
  const retCov=Math.round(hasRet/DATA.length*100);
  const topAvg=rankBuckets.top?(rankBuckets.top.sum/rankBuckets.top.n).toFixed(2):'-';
  const botBucket=rankBuckets.bottom||rankBuckets.low;
  const botAvg=botBucket?(botBucket.sum/botBucket.n).toFixed(2):'-';
  const gap=topAvg!=='-'&&botAvg!=='-'?(topAvg-botAvg).toFixed(2):'-';
  el.innerHTML=`
    <div class="kpi"><div class="label">爆发理由落盘率</div><div class="value ${pPct>=90?'good':pPct>=50?'warn':'bad'}">${pPct}%</div><div class="desc">${parsed}/${cells} 个单元格写出了 M1 / M2 理由</div></div>
    <div class="kpi"><div class="label">爆发项激活率</div><div class="value ${bPct>=80?'good':bPct>=40?'warn':'bad'}">${bPct}%</div><div class="desc">${boosted}/${cells} 个单元格至少有一项 &gt; 5 分</div></div>
    <div class="kpi"><div class="label">关键样本 A/S</div><div class="value ${kPct>=80?'good':kPct>=50?'warn':'bad'}">${kPct}%</div><div class="desc">${keyGood}/${kTotal} 关键视频 A 及以上覆盖</div></div>
    <div class="kpi"><div class="label">数据完整度</div><div class="value ${retCov>=90?'good':retCov>=70?'warn':'bad'}">${retCov}%</div><div class="desc">留存 ${hasRet}/${DATA.length} · 日均 ${hasDaily}/${DATA.length}</div></div>
    <div class="kpi"><div class="label">Top vs Bottom 均分</div><div class="value">${topAvg} / ${botAvg}</div><div class="desc">差值 ${gap} · 差值越大说明评分越能区分好坏内容</div></div>
    <div class="kpi"><div class="label">模型完成</div><div class="value">${cells}/${DATA.length*MODELS.length}</div><div class="desc">${MODELS.length} 模型 x ${DATA.length} 视频</div></div>
  `;
}

function buildStats(){
  const grid=document.getElementById('statsGrid'); grid.innerHTML='';
  for(const model of MODELS){
    let count=0,base=0,m1=0,m2=0,rhythm=0,burst=0,final=0,gate=0,reasoned=0,boosted=0;
    const grades={};
    for(const v of DATA){
      const r=v.model_results[model]; if(!r)continue; count++;
      base+=r.base_score||0;
      m1+=r.m1||0;
      m2+=r.m2||0;
      rhythm+=r.rhythm_score||0;
      burst+=r.burst_factor||0;
      final+=r.final_score||0;
      if(r.gate_reason)gate++;
      if((r.m1_reason||'').trim()||(r.m2_reason||'').trim())reasoned++;
      if((r.m1||0)>5||(r.m2||0)>5)boosted++;
      grades[r.grade]=(grades[r.grade]||0)+1;
    }
    const card=document.createElement('div'); card.className='mcard';
    card.innerHTML=`
      <div class="name">${esc(model)}</div>
      <div class="row"><span>完成</span><span class="val">${count}/${DATA.length}</span></div>
      <div class="row"><span>平均基础分</span><span class="val">${count?(base/count).toFixed(2):'-'}</span></div>
      <div class="row"><span>平均 M1</span><span class="val">${count?(m1/count).toFixed(2):'-'}</span></div>
      <div class="row"><span>平均 M2</span><span class="val">${count?(m2/count).toFixed(2):'-'}</span></div>
      <div class="row"><span>平均 R1</span><span class="val">${count?(rhythm/count).toFixed(2):'-'}</span></div>
      <div class="row"><span>爆发理由</span><span class="val">${count?Math.round(reasoned/count*100):0}%</span></div>
      <div class="row"><span>爆发激活</span><span class="val">${count?Math.round(boosted/count*100):0}%</span></div>
      <div class="row"><span>平均爆发系数</span><span class="val">x${count?(burst/count).toFixed(3):'-'}</span></div>
      <div class="row"><span>最终分</span><span class="val">${count?(final/count).toFixed(2):'-'}</span></div>
      <div class="row"><span>门槛锁</span><span class="val">${count?Math.round(gate/count*100):0}%</span></div>
      <div class="row"><span>分布</span><span class="val">${Object.entries(grades).sort((a,b)=>(GI[a[0]]||0)-(GI[b[0]]||0)).map(([k,v])=>k+':'+v).join(' ')}</span></div>
    `;
    grid.appendChild(card);
  }
}

function buildKeyTable(){
  const el=document.getElementById('keyTable'); if(!el)return;
  let h='<thead><tr><th>视频</th>';
  for(const m of MODELS) h+=`<th>${esc(m.slice(0,10))}</th>`;
  h+='</tr></thead><tbody>';
  for(const vid of KEY_VIDS){
    const v=DATA.find(x=>x.vid===vid);
    h+=`<tr><td style="text-align:left;font-family:monospace;font-size:.68rem">${vid}</td>`;
    if(!v){h+=`<td colspan="${MODELS.length}" class="bad">缺数据</td></tr>`;continue;}
    for(const m of MODELS){
      const r=v.model_results[m];
      if(!r){h+='<td>-</td>';continue;}
      const cls=['A','S','SSS'].includes(r.grade)?'good':(r.grade==='B'?'warn':'bad');
      h+=`<td class="${cls}"><span class="grade g-${r.grade}">${r.grade}</span><br><span style="font-size:.6rem;color:var(--tx2)">M1=${(r.m1||0).toFixed(1)} M2=${(r.m2||0).toFixed(1)}</span></td>`;
    }
    h+='</tr>';
  }
  h+='</tbody>';
  el.innerHTML=h;
}

function getSortValue(v,key){
  if(key==='rank')return v._rank_score||0;
  if(key==='ret')return v.retention_pct||0;
  if(key==='daily')return v.daily_eff_min||0;
  if(key==='spread')return v._spread||0;
  return v._avg_final||0;
}

function rankBadge(rankGroup){
  if(!rankGroup)return '';
  const colors={top:'var(--ok)',high:'var(--ac)',maizen_hot:'var(--wn)',preston:'var(--pp)',manual:'var(--tx2)',low:'#d97706',bottom:'var(--dn)'};
  const labelMap={top:'TOP',high:'HIGH',maizen_hot:'HOT',preston:'PRESTON',manual:'MANUAL',low:'LOW',bottom:'BTM'};
  const bg=colors[rankGroup]||'var(--tx2)';
  return `<span class="badge-new" style="background:${bg};color:#111">${esc(labelMap[rankGroup]||rankGroup.toUpperCase())}</span>`;
}

function renderTable(){
  const q=(document.getElementById('searchInput').value||'').toLowerCase();
  const sortKey=document.getElementById('sortSelect').value;
  const rankF=document.getElementById('rankFilter').value;
  const tbody=document.querySelector('#mainTable tbody'); tbody.innerHTML='';
  const arr=DATA.filter(v=>{
    if(q&&!v.vid.toLowerCase().includes(q)&&!(v.title||'').toLowerCase().includes(q))return false;
    if(rankF&&v.rank_group!==rankF)return false;
    return true;
  })
    .sort((a,b)=>{
      const diff=getSortValue(b,sortKey)-getSortValue(a,sortKey);
      if(diff!==0)return diff;
      return (b._avg_final||0)-(a._avg_final||0);
    });
  for(let i=0;i<arr.length;i++){
    const v=arr[i];
    let best=-1,worst=999,bestM='',worstM='';
    for(const m of MODELS){const r=v.model_results[m];if(!r)continue;const gi=GI[r.grade]??-1;if(gi>best){best=gi;bestM=m;}if(gi<worst){worst=gi;worstM=m;}}
    const tr=document.createElement('tr');
    const isNew=(v.round||'').includes('add');
    const isKey=KEY_VIDS.includes(v.vid);
    tr.style.background=isKey?'rgba(91,141,239,.04)':'';
    tr.innerHTML=`
      <td>${i+1}</td>
      <td><div class="vi"><div><div class="vtitle"><a href="https://www.youtube.com/watch?v=${esc(v.vid)}" target="_blank">${esc(v.title||v.vid)}</a>${rankBadge(v.rank_group)}${isNew?'<span class="badge-new">NEW</span>':''}${isKey?'<span class="badge-new" style="background:var(--ac)">KEY</span>':''}</div><div class="vmeta">${esc(v.vid)}</div></div></div></td>
      <td>${fv(v.view_count)}</td>
      <td>${fv(v.daily_views)}</td>
      <td class="${rc(v.retention_pct)}">${(v.retention_pct||0).toFixed(1)}%</td>
      <td>${fEffMin(v.daily_eff_min)}</td>
    `;
    for(const m of MODELS){
      const r=v.model_results[m];
      const td=document.createElement('td');
      if(!r){td.textContent='-';tr.appendChild(td);continue;}
      td.className=(m===bestM&&best!==worst?'best ':'')+(m===worstM&&best!==worst?'worst ':'');
      td.style.cursor='pointer';
      td.onclick=()=>openPopup(v,m);
      td.innerHTML=`<span class="grade g-${r.grade}">${r.grade}</span><span class="subline">${(r.base_score||0).toFixed(1)}x${(r.rhythm_factor||1).toFixed(2)}x${(r.burst_factor||1).toFixed(2)}=${(r.final_score||0).toFixed(1)}</span>${r.gate_reason?'<span class="gate">gate</span>':''}`;
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
}

function openPopup(v,focusModel){
  document.getElementById('popupTitle').textContent=(v.title||v.vid)+' — '+focusModel;
  const dims=[['G1','前奏吸附力','门槛'],['G2','认知门槛','门槛'],['B1','内容回报力','基础'],['R1','节奏控制力','调节'],['M1','沉浸拉力','爆发'],['M2','社交弹药','爆发']];
  let h='<table><thead><tr><th>维度</th><th>类型</th>';
  for(const m of MODELS) h+=`<th>${esc(m.slice(0,8))}</th>`;
  h+='</tr></thead><tbody>';
  for(const[key,label,type] of dims){
    const vals=[];
    for(const m of MODELS){const r=v.model_results[m];if(r&&r.scores&&r.scores[key]!=null)vals.push(r.scores[key]);}
    const mx=vals.length?Math.max(...vals):null,mn=vals.length?Math.min(...vals):null;
    h+=`<tr><td style="text-align:left">${label}</td><td>${type}</td>`;
    for(const m of MODELS){
      const r=v.model_results[m];const val=r&&r.scores?r.scores[key]:null;
      let st='';
      if(val!=null&&mx!=null&&mx!==mn){if(val===mx)st='style="color:var(--ok);font-weight:600"';else if(val===mn)st='style="color:var(--dn);font-weight:600"';}
      h+=`<td ${st}>${val==null?'-':Number(val).toFixed(1)}</td>`;
    }
    h+='</tr>';
  }
  h+=`<tr style="border-top:2px solid var(--bd)"><td style="text-align:left">基础分</td><td></td>`;
  for(const m of MODELS){const r=v.model_results[m];h+=`<td>${r?(r.base_score||0).toFixed(2):'-'}</td>`;}
  h+=`</tr><tr><td style="text-align:left">节奏因子</td><td></td>`;
  for(const m of MODELS){const r=v.model_results[m];h+=`<td>${r?'x'+(r.rhythm_factor||1).toFixed(3):'-'}</td>`;}
  h+=`</tr><tr><td style="text-align:left">爆发系数</td><td></td>`;
  for(const m of MODELS){const r=v.model_results[m];h+=`<td>${r?'x'+(r.burst_factor||1).toFixed(3):'-'}</td>`;}
  h+=`</tr><tr><td style="text-align:left">最终评级</td><td></td>`;
  for(const m of MODELS){const r=v.model_results[m];h+=`<td>${r?'<span class="grade g-'+r.grade+'">'+r.grade+'</span>'+(r.gate_reason?'<span class="gate">'+esc(r.gate_reason)+'</span>':''):'-'}</td>`;}
  h+='</tr></tbody></table>';
  h+='<div class="section-title" style="margin-top:14px">爆发系数拆解</div>';
  for(const m of MODELS){
    const r=v.model_results[m]; if(!r)continue;
    h+=`<div style="padding:8px 0;border-top:1px solid var(--bd)"><div style="font-weight:600;font-size:.78rem">${esc(m)}: M1=${(r.m1||0).toFixed(1)} M2=${(r.m2||0).toFixed(1)} R1=${(r.rhythm_score||0).toFixed(1)}</div><div class="path">沉浸: ${esc(r.m1_reason||'-')}</div><div class="reason">社交: ${esc(r.m2_reason||'-')}</div></div>`;
  }
  document.getElementById('popupBody').innerHTML=h;
  document.getElementById('overlay').classList.add('active');
  document.getElementById('popup').classList.add('active');
}
function closePop(){document.getElementById('overlay').classList.remove('active');document.getElementById('popup').classList.remove('active');}
document.getElementById('overlay').onclick=closePop;
document.getElementById('popupClose').onclick=closePop;
document.getElementById('sortSelect').onchange=renderTable;
document.getElementById('rankFilter').onchange=renderTable;
document.getElementById('searchInput').oninput=renderTable;
document.addEventListener('keydown',e=>{if(e.key==='Escape')closePop();});

buildHealth();
buildStats();
buildKeyTable();
renderTable();
</script>
</body>
</html>"""


def main():
    rows = collect_data()
    html = build_html(rows)
    OUT.write_text(html, "utf-8")
    print(f"OK: {OUT} ({len(html)} bytes, {len(rows)} videos)")


if __name__ == "__main__":
    main()
