"""输入识别器——判断用户丢进来的是什么类型的内容。

支持: YouTube 链接、脚本文档、纯文字、图片、视频文件。
"""
from __future__ import annotations

import re
from pathlib import Path


def detect_input(text: str) -> dict:
    """识别输入类型。

    返回: {
        "type": "youtube" | "script_file" | "image_file" | "video_file" | "text",
        "value": 实际内容（链接/路径/文本）,
        "display": 给用户看的描述,
    }
    """
    text = text.strip()

    # YouTube 链接
    if re.search(r'(youtube\.com|youtu\.be)', text):
        return {"type": "youtube", "value": text, "display": "YouTube 视频链接"}

    # 线 11 位视频 ID
    if re.match(r'^[\w-]{11}$', text):
        return {"type": "youtube", "value": text, "display": "YouTube 视频 ID"}

    # 文件路径
    path = Path(text)
    if path.exists() and path.is_file():
        suffix = path.suffix.lower()

        if suffix in (".txt", ".md", ".docx", ".doc"):
            return {"type": "script_file", "value": str(path), "display": f"脚本文档: {path.name}"}

        if suffix in (".jpg", ".jpeg", ".png", ".webp"):
            return {"type": "image_file", "value": str(path), "display": f"图片: {path.name}"}

        if suffix in (".mp4", ".mkv", ".webm", ".mov", ".avi"):
            return {"type": "video_file", "value": str(path), "display": f"视频文件: {path.name}"}

    # 纯文字（当作脚本内容）
    if len(text) > 20:
        preview = text[:50].replace("\n", " ")
        return {"type": "text", "value": text, "display": f"文本内容: {preview}..."}

    return {"type": "text", "value": text, "display": f"文本: {text}"}


def read_file_content(file_path: str) -> str:
    """读取文档文件内容。"""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix in (".txt", ".md"):
        return path.read_text("utf-8", errors="replace")

    if suffix in (".docx", ".doc"):
        try:
            import docx
            doc = docx.Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)
        except ImportError:
            return path.read_text("utf-8", errors="replace")

    return path.read_text("utf-8", errors="replace")
