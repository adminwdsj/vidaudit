#!/usr/bin/env python3
"""生成 audit-web/content-guide.html — MD 查看器外壳"""
from pathlib import Path

HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>🎬 内容创作团队指南书</title>
<link rel="stylesheet" href="shared.css">
<script src="https://cdn.jsdelivr.net/npm/marked@15.0.7/marked.min.js"></script>
<script src="guide-data.js"></script>
<style>
body{display:flex;flex-direction:column;min-height:100vh}
.g-wrap{display:flex;flex:1}
.g-side{width:250px;position:fixed;top:0;left:0;bottom:0;background:var(--surface);border-right:1px solid var(--border);overflow-y:auto;z-index:10;padding:20px 0;transition:transform .3s}
@media(max-width:860px){.g-side{transform:translateX(-100%)}.g-side.open{transform:translateX(0)}}
.g-logo{padding:0 20px 14px;font-family:var(--font-display);font-size:17px;font-weight:900;letter-spacing:-.03em;border-bottom:1px solid var(--border)}
.g-logo b{color:var(--primary)}
.g-lbl{font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.08em;color:var(--subtle);padding:16px 20px 6px}
.g-nav{display:block;padding:8px 20px;font-size:13.5px;font-weight:600;color:var(--muted);cursor:pointer;text-decoration:none;transition:all .15s}
.g-nav:hover{background:var(--primary-weak);color:var(--primary)}
.g-nav.on{background:var(--primary-weak);color:var(--primary);font-weight:700}
.g-main{margin-left:250px;flex:1;padding:32px 48px 80px;max-width:880px}
@media(max-width:860px){.g-main{margin-left:0;padding:20px 16px 60px}}
.g-bar{display:none;position:sticky;top:0;z-index:9;background:var(--surface);border-bottom:1px solid var(--border);padding:10px 16px}
.g-bar-in{display:flex;align-items:center;gap:10px}
.g-bar button{background:none;border:none;font-size:22px;cursor:pointer;color:var(--text)}
.g-bar select{font-size:13px;padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:var(--surface);color:var(--text);font-weight:600;flex:1}
@media(max-width:860px){.g-bar{display:block}}
.g-ov{display:none;position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:9}
.g-ov.show{display:block}
.md h1{font-family:var(--font-display);font-size:26px;font-weight:950;letter-spacing:-.03em;line-height:1.25;margin:0 0 12px}
.md h2{font-size:20px;font-weight:850;letter-spacing:-.02em;margin:36px 0 14px;padding-bottom:8px;border-bottom:2px solid var(--border)}
.md h3{font-size:16px;font-weight:750;margin:24px 0 10px}
.md p{margin:10px 0;line-height:1.75}
.md blockquote{border-left:3px solid var(--primary);padding:10px 16px;margin:14px 0;background:var(--primary-weak);border-radius:0 8px 8px 0;font-size:14px;color:var(--muted)}
.md blockquote strong{color:var(--text)}
.md ul,.md ol{margin:10px 0 10px 20px;line-height:1.8}
.md li{margin:4px 0}
.md hr{border:none;border-top:1px solid var(--border);margin:28px 0}
.md code{background:var(--bg-2);padding:2px 6px;border-radius:4px;font-family:var(--font-mono);font-size:13px}
.md pre{background:var(--bg-2);border:1px solid var(--border);border-radius:8px;padding:14px 18px;overflow-x:auto;margin:12px 0;line-height:1.6}
.md pre code{background:none;padding:0}
.md table{width:100%;border-collapse:separate;border-spacing:0;margin:14px 0;font-size:13.5px;border:1px solid var(--border);border-radius:8px;overflow:hidden}
.md th{background:var(--bg-2);font-weight:750;text-align:left;padding:10px 14px;border-bottom:1px solid var(--border)}
.md td{padding:9px 14px;border-bottom:1px solid var(--border);vertical-align:top;line-height:1.6}
.md tr:last-child td{border-bottom:none}
.md tr:hover td{background:var(--primary-weak)}
.md input[type=checkbox]{margin-right:6px;accent-color:var(--primary)}
.g-top{position:fixed;bottom:24px;right:24px;width:40px;height:40px;border-radius:50%;background:var(--primary);color:#fff;border:none;font-size:18px;cursor:pointer;box-shadow:var(--shadow);display:none;z-index:20}
.g-top.show{display:block}
@media print{.g-side,.g-bar,.g-top,.g-ov{display:none!important}.g-main{margin-left:0;max-width:100%}}
</style>
</head>
<body>
<nav class="g-side" id="side">
  <div class="g-logo">🎬 <b>创作指南</b></div>
  <div class="g-lbl">指南目录</div>
  <div id="navList"></div>
  <div class="g-lbl" style="margin-top:12px">快速跳转</div>
  <a class="g-nav" href="index.html">🏠 返回首页</a>
  <a class="g-nav" href="report-list.html">📋 报告列表</a>
</nav>
<div class="g-ov" id="ov"></div>
<div class="g-bar"><div class="g-bar-in">
  <button id="hb">☰</button><select id="msel"></select>
</div></div>
<div class="g-wrap"><main class="g-main">
  <article class="md" id="md"></article>
</main></div>
<button class="g-top" id="bt" onclick="scrollTo({top:0,behavior:'smooth'})">↑</button>
<script>
const nav=document.getElementById('navList'),msel=document.getElementById('msel');
const side=document.getElementById('side'),ov=document.getElementById('ov'),md=document.getElementById('md');
if(typeof GUIDE_DATA==='undefined'){
  md.innerHTML='<h2>❌ 数据缺失</h2><p>请运行 <code>python3 scripts/build_guide_data.py</code></p>';
}else{
  GUIDE_DATA.forEach(function(c,i){
    var a=document.createElement('a');a.className='g-nav'+(i===0?' on':'');
    a.setAttribute('data-i',i);a.textContent=c.title;a.onclick=function(){go(i)};nav.appendChild(a);
    var o=document.createElement('option');o.value=i;o.textContent=c.title;msel.appendChild(o);
  });
  function go(i){
    var items=document.querySelectorAll('.g-nav[data-i]');
    for(var j=0;j<items.length;j++){items[j].className=j==i?'g-nav on':'g-nav'}
    msel.value=i;side.className='g-side';ov.className='g-ov';scrollTo({top:0});
    md.innerHTML=marked.parse(GUIDE_DATA[i].content);
  }
  msel.onchange=function(){go(Number(msel.value))};
  go(0);
}
document.getElementById('hb').onclick=function(){
  side.classList.toggle('open');ov.classList.toggle('show');
};
ov.onclick=function(){side.classList.remove('open');ov.classList.remove('show')};
window.addEventListener('scroll',function(){
  document.getElementById('bt').classList.toggle('show',window.scrollY>400);
});
</script>
</body>
</html>'''

out = Path(__file__).resolve().parent.parent / "audit-web" / "content-guide.html"
out.write_text(HTML, encoding="utf-8")
print(f"OK: {out.name} — {len(HTML)} chars, {HTML.count(chr(10))} lines")

