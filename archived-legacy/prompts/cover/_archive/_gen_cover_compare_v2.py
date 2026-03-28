#!/usr/bin/env python3
"""Generate HTML comparison page: v2 → v3 → v4 → v5 cover rating history."""
import re, json, pathlib, html as h

BASE = pathlib.Path(__file__).resolve().parent.parent
CACHE = BASE / "docs" / ".sub_cache"
OUT = BASE / "cover_compare.html"

VERSIONS = ["v2", "v3", "v4", "v5"]
VER_LABEL = {"v2": "v2 原始", "v3": "v3 构图+红线", "v4": "v4 品类校准", "v5": "v5 瀑布+PIL"}
VER_COLOR = {"v2": "#9E9E9E", "v3": "#FF9800", "v4": "#2196F3", "v5": "#4CAF50"}

HISTORY = {
    "7ahP8Mt8sFA": {"views":"1.56亿",  "v2":"S","v3":"S","v4":"A+"},
    "uAekYuDHkms": {"views":"7086.9万","v2":"S","v3":"S","v4":"A"},
    "eMekNbFFTdI": {"views":"6898.1万","v2":"S","v3":"S","v4":"A+"},
    "2C6omXxIcyE": {"views":"6285.0万","v2":"A+","v3":"A+","v4":"A"},
    "kJa2kwoZ2a4": {"views":"3696.8万","v2":"B+","v3":"A-","v4":"B+"},
    "Dh5VQs0G37o": {"views":"3632.7万","v2":"B","v3":"A","v4":"A-"},
    "81HYjxroLSM": {"views":"1858.2万","v2":"B+","v3":"A","v4":"A-"},
    "-7AhPzV6yi8": {"views":"1743.1万","v2":"B+","v3":"A-","v4":"B+"},
    "KlLMiN9nuyA": {"views":"1083.2万","v2":"S","v3":"S","v4":"A+"},
    "kiLGChI90zI": {"views":"720.8万", "v2":"S","v3":"S","v4":"A"},
    "J9MfwPrTi7w": {"views":"684.3万", "v2":"A+","v3":"A+","v4":"A"},
    "ZyVjEdcFSO0": {"views":"684.1万", "v2":"A","v3":"A","v4":"A-"},
    "sEXJWhEIPk4": {"views":"673.1万", "v2":"S","v3":"S","v4":"A+"},
    "FLnjbzr-QZI": {"views":"312.7万", "v2":"S","v3":"S","v4":"A+"},
    "dEQRn7XrT-0": {"views":"249.9万", "v2":"S","v3":"S","v4":"A"},
    "Rwg2_4aO5nI": {"views":"147.9万", "v2":"B","v3":"A+","v4":"A-"},
    "zbwXnLdA_zo": {"views":"107.0万", "v2":"B","v3":"A-","v4":"A-"},
    "pGndNqqQbaI": {"views":"61.4万",  "v2":"A+","v3":"A+","v4":"A"},
    "RhDAngcFjbw": {"views":"59.5万",  "v2":"S","v3":"S","v4":"S"},
    "as_aJ40JyWQ": {"views":"52.8万",  "v2":"B","v3":"B+","v4":"B+"},
}
VIDS = list(HISTORY.keys())
GO = {"S":0,"A+":1,"A":2,"A-":3,"B+":4,"B":5,"B-":6,"C+":7,"C":8,"C-":9,"D":10}

def gc(g):
    return {"S":"#FFD700","A+":"#FF8C00","A":"#FF6347","A-":"#4CAF50","B+":"#2196F3","B":"#607D8B","B-":"#9E9E9E"}.get(g,"#BDBDBD")

def extract_v5(vid):
    p = CACHE / f"{vid}.report.md"
    if not p.exists(): return "?"
    text = p.read_text()
    ms = list(re.finditer(r'## 封面分析', text))
    if not ms: return "?"
    cover = text[ms[-1].end():]
    ns = re.search(r'\n## [^#]', cover)
    if ns: cover = cover[:ns.start()]
    gm = re.search(r'\*\*总评\*\*[：:][ \t]*\*{0,2}[ \t]*([SABCD][+-]?)[ \t]*(?:级)?', cover)
    return gm.group(1) if gm else "?"

def arrow(a, b):
    ai, bi = GO.get(a,99), GO.get(b,99)
    if bi < ai: return "⬆️"
    if bi > ai: return "⬇️"
    return "➡️"

rows = []
for vid in VIDS:
    d = HISTORY[vid]
    d["v5"] = extract_v5(vid)
    rows.append({"vid": vid, **d})

# Stats v2→v5
up = sum(1 for r in rows if GO.get(r["v5"],99) < GO.get(r["v2"],99))
dn = sum(1 for r in rows if GO.get(r["v5"],99) > GO.get(r["v2"],99))
sm = sum(1 for r in rows if GO.get(r["v5"],99) == GO.get(r["v2"],99))



# ── HTML generation ──
P = []
P.append("""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>封面评级历史对比 v2-v5</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#0f0f0f;color:#e0e0e0;padding:20px}
h1{text-align:center;margin:20px 0 10px;font-size:26px;color:#fff}
.sub{text-align:center;color:#888;margin-bottom:20px;font-size:13px}
.stats{display:flex;justify-content:center;gap:20px;margin-bottom:24px;flex-wrap:wrap}
.stat{background:#1a1a2e;border-radius:10px;padding:14px 24px;text-align:center;min-width:100px}
.stat .n{font-size:28px;font-weight:700} .stat .l{font-size:11px;color:#888;margin-top:2px}
.stat.up .n{color:#4CAF50} .stat.dn .n{color:#f44336} .stat.sm .n{color:#FFC107} .stat.tt .n{color:#2196F3}
table{width:100%;border-collapse:collapse;margin-top:10px}
th{background:#1a1a2e;padding:10px 8px;font-size:12px;color:#aaa;text-align:center;position:sticky;top:0;z-index:1}
td{padding:8px;text-align:center;border-bottom:1px solid #222;font-size:13px}
tr:hover{background:#1a1a2e}
.thumb{width:120px;height:67px;border-radius:4px;object-fit:cover;background:#222}
.g{display:inline-block;min-width:36px;padding:4px 8px;border-radius:6px;font-weight:700;font-size:14px;color:#fff}
.vid-link{font-size:11px;color:#4fc3f7;text-decoration:none}
.views{font-size:11px;color:#888}
.ar{font-size:16px}
.legend{display:flex;justify-content:center;gap:16px;margin:16px 0;flex-wrap:wrap;font-size:12px;color:#aaa}
.legend span{display:inline-flex;align-items:center;gap:4px}
.legend .dot{width:12px;height:12px;border-radius:3px;display:inline-block}
</style></head><body>
""")

P.append(f'<h1>封面评级历史对比 v2 - v5</h1>')
P.append(f'<p class="sub">模型: gpt-5.2 | v2=原始 / v3=构图+红线 / v4=品类校准 / v5=瀑布+PIL</p>')
P.append(f'<div class="stats">')
P.append(f'<div class="stat tt"><div class="n">{len(rows)}</div><div class="l">总计</div></div>')
P.append(f'<div class="stat up"><div class="n">{up}</div><div class="l">v2-v5 升</div></div>')
P.append(f'<div class="stat dn"><div class="n">{dn}</div><div class="l">v2-v5 降</div></div>')
P.append(f'<div class="stat sm"><div class="n">{sm}</div><div class="l">v2-v5 平</div></div>')
P.append(f'</div>')

P.append('<div class="legend">')
for v in VERSIONS:
    P.append(f'<span><span class="dot" style="background:{VER_COLOR[v]}"></span>{VER_LABEL[v]}</span>')
P.append('</div>')

P.append('<table><thead><tr>')
P.append('<th>封面</th><th>播放量</th>')
for v in VERSIONS:
    P.append(f'<th style="color:{VER_COLOR[v]}">{VER_LABEL[v]}</th>')
P.append('<th>v2-v5</th>')
P.append('</tr></thead><tbody>')

for r in rows:
    vid = r["vid"]
    thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    yt = f"https://www.youtube.com/watch?v={vid}"
    a = arrow(r["v2"], r["v5"])
    P.append(f'<tr>')
    P.append(f'<td><img class="thumb" src="{thumb}" loading="lazy"><br>')
    P.append(f'<a class="vid-link" href="{yt}" target="_blank">{vid}</a></td>')
    P.append(f'<td class="views">{r["views"]}</td>')
    for v in VERSIONS:
        g = r.get(v, "?")
        P.append(f'<td><span class="g" style="background:{gc(g)}">{g}</span></td>')
    P.append(f'<td class="ar">{a}</td>')
    P.append(f'</tr>')

P.append('</tbody></table></body></html>')

OUT.write_text("".join(P), encoding="utf-8")
print(f"Done! Written to {OUT}")
print(f"Stats v2-v5: up={up} down={dn} same={sm}")