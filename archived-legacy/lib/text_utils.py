#!/usr/bin/env python3
"""翻译链文本工具：统一正则与行文本处理。"""
from __future__ import annotations

import re

TS_LINE_RE = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s*(.*)$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PUNCT_RE = re.compile(r"[。！？!?，,；;：:…]")


def normalize_lines(text: str) -> list[str]:
    """规范化行文本，保留空值防御。"""
    return [
        line.strip()
        for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").splitlines()
        if line.strip()
    ]


def line_text_len(content: str) -> int:
    """按中英文场景返回可读长度（中文按字，英文按去空格字符）。"""
    cjk_len = len(CJK_RE.findall(content))
    if cjk_len > 0:
        return cjk_len
    return len(content.replace(" ", ""))
