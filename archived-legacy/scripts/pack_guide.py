#!/usr/bin/env python3
"""把内容创作指南的所有文件打包到一个独立文件夹，方便发给同事。"""
import shutil, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_HTML = ROOT / "audit-web"
SRC_MD   = ROOT / "guidelines" / "content-guide"
DST      = ROOT / "content-guide-pack"

# 清空重建
if DST.exists():
    shutil.rmtree(DST)
DST.mkdir()
(DST / "md源文件").mkdir()

# 复制 HTML 查看器（重命名为 index.html）
shutil.copy2(SRC_HTML / "content-guide.html", DST / "index.html")
print("  ok index.html")

# 复制数据和样式
for f in ["guide-data.js", "shared.css"]:
    shutil.copy2(SRC_HTML / f, DST / f)
    print(f"  ok {f}")

# 复制 MD 原文件到子目录
for f in sorted(SRC_MD.glob("*.md")):
    shutil.copy2(f, DST / "md源文件" / f.name)
    print(f"  ok md源文件/{f.name}")

# 写使用说明
(DST / "使用说明.txt").write_text(
    "内容创作团队指南书\n"
    "==================\n\n"
    "双击 index.html 即可查看全部 7 章指南。\n"
    "不需要安装任何东西，不需要启动服务。\n\n"
    "md源文件/ 里是 Markdown 原始文件，给需要编辑内容的人。\n"
    "改了 MD 后需要在项目里重新运行 python3 scripts/build_guide_data.py\n",
    encoding="utf-8"
)
print("  ok 使用说明.txt")

# 统计
files = [f for f in DST.rglob("*") if f.is_file()]
total = sum(f.stat().st_size for f in files)
print(f"\n打包完成: {DST}")
print(f"  {len(files)} 个文件, {total/1024:.0f} KB")

