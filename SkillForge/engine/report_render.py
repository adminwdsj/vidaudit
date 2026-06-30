"""把 Markdown 正文转成网页能直接展示的 HTML。

这里不追求全功能，只把 SkillForge 现在会用到的几种格式吃稳：
- 标题
- 段落
- 无序列表
- 表格
- 代码块
- 粗体 / 行内代码
"""
from __future__ import annotations

import html
import re


def _inline(text: str) -> str:
    value = html.escape(str(text or ""))
    value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
    return value


def markdown_to_html(markdown_text: str) -> str:
    lines = (markdown_text or "").replace("\r\n", "\n").split("\n")
    parts: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            block: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            parts.append(f"<pre><code>{html.escape(chr(10).join(block))}</code></pre>")
            continue

        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?[-:\s|]+\|?$", lines[i + 1].strip()):
            table_lines = [lines[i], lines[i + 1]]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i])
                i += 1
            parts.append(_render_table(table_lines))
            continue

        if stripped.startswith("### "):
            parts.append(f"<h3>{_inline(stripped[4:])}</h3>")
            i += 1
            continue
        if stripped.startswith("## "):
            parts.append(f"<h2>{_inline(stripped[3:])}</h2>")
            i += 1
            continue
        if stripped.startswith("# "):
            parts.append(f"<h1>{_inline(stripped[2:])}</h1>")
            i += 1
            continue

        if stripped.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            parts.append("<ul>" + "".join(f"<li>{_inline(item)}</li>" for item in items) + "</ul>")
            continue

        paragraph_lines = [stripped]
        i += 1
        while i < len(lines):
            peek = lines[i].strip()
            if not peek:
                i += 1
                break
            if peek.startswith(("#", "- ", "|", "```")):
                break
            paragraph_lines.append(peek)
            i += 1
        parts.append(f"<p>{_inline(' '.join(paragraph_lines))}</p>")

    return "\n".join(parts)


def _render_table(lines: list[str]) -> str:
    def split_row(row: str) -> list[str]:
        raw = row.strip().strip("|")
        return [cell.strip() for cell in raw.split("|")]

    rows = [split_row(line) for line in lines if line.strip()]
    if len(rows) < 2:
        return f"<pre>{html.escape(chr(10).join(lines))}</pre>"

    header = rows[0]
    body = rows[2:]
    thead = "<thead><tr>" + "".join(f"<th>{_inline(cell)}</th>" for cell in header) + "</tr></thead>"
    tbody_rows = []
    for row in body:
        tbody_rows.append("<tr>" + "".join(f"<td>{_inline(cell)}</td>" for cell in row) + "</tr>")
    tbody = "<tbody>" + "".join(tbody_rows) + "</tbody>"
    return f"<table>{thead}{tbody}</table>"


def extract_summary(markdown_text: str) -> dict:
    text = markdown_text or ""
    summary = {
        "one_liner": "",
        "top_takeaway": "",
    }

    blocks = re.split(r"\n(?=##\s)", text)
    for block in blocks:
        if block.startswith("## 总评总览"):
            lines = [line.strip() for line in block.splitlines()[1:] if line.strip() and not line.strip().startswith("|")]
            if lines:
                summary["one_liner"] = lines[0]
                summary["top_takeaway"] = " ".join(lines[:2])
            break
    return summary
