#!/usr/bin/env python3
"""字幕流程门禁工具（Python-only）：
1) 锁定源字幕文件优先级：<vid>.en.txt > <vid>.default-only.txt > <vid>.txt
2) 允许直接读取 .txt 做分析（符合当前流程）
3) 可选生成中文字幕 <vid>.zh.txt（用于联动阶段或对照）
4) 统一时间戳与空文本校验，保障缓存可复用与可调试。
5) SUB_LANG_MODE 控制读取优先级：auto | zh | source
"""

from __future__ import annotations

import os
import re
from pathlib import Path

try:
    from lib.common_utils import CACHE_DIR
    from lib.translate_subtitles import translate_subtitle
    from lib.llm_client import get_stage_candidates
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from translate_subtitles import translate_subtitle
    from llm_client import get_stage_candidates

ALLOW_LEGACY_SOURCE = os.getenv("ALLOW_LEGACY_SOURCE", "0").strip().lower() in {"1", "true", "yes"}

TS_RE = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s+.+")


def load_zh_text_if_exists(vid: str, suffix: str = "") -> tuple[str | None, Path | None]:
    zh_path = CACHE_DIR / (f"{vid}{suffix}.zh.txt" if suffix else f"{vid}.zh.txt")
    if not zh_path.exists():
        return None, None
    text = zh_path.read_text(encoding="utf-8").strip()
    if not text:
        return None, zh_path
    return text, zh_path



def source_subtitle_path(vid: str, allow_legacy: bool | None = None) -> tuple[Path | None, str]:
    """返回源字幕路径与来源标记：en/default/legacy/missing。"""
    if allow_legacy is None:
        allow_legacy = ALLOW_LEGACY_SOURCE
    en_file = CACHE_DIR / f"{vid}.en.txt"
    default_file = CACHE_DIR / f"{vid}.default-only.txt"
    legacy_file = CACHE_DIR / f"{vid}.txt"
    if en_file.exists():
        return en_file, "en"
    if default_file.exists():
        return default_file, "default"
    if allow_legacy and legacy_file.exists():
        return legacy_file, "legacy"
    return None, "missing"


def _validate_timestamp_lines(text: str, min_hits: int = 3) -> bool:
    hits = 0
    for line in text.splitlines():
        if TS_RE.match(line.strip()):
            hits += 1
            if hits >= min_hits:
                return True
    return False


def load_source_text_for_analysis(
    vid: str, require_timestamp: bool = True, allow_legacy: bool | None = None
) -> tuple[str, Path, str]:
    """加载可直接用于分析的源字幕文本（默认不再使用 legacy）。"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    src_file, src_kind = source_subtitle_path(vid, allow_legacy=allow_legacy)
    if src_file is None:
        raise FileNotFoundError(
            f"缺少默认语言字幕：{vid}.en.txt / {vid}.default-only.txt 均不存在"
        )

    text = src_file.read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError(f"源字幕为空：{src_file.name}")

    if require_timestamp and not _validate_timestamp_lines(text):
        raise RuntimeError(
            f"源字幕时间戳格式异常：{src_file.name}（未检测到足够的 [MM:SS] 行）"
        )

    return text, src_file, src_kind


def ensure_zh_optional(
    vid: str,
    model: str = "gpt-5.2",
    suffix: str = "",
    force_translate: bool = False,
    auto_translate_if_missing: bool = False,
    allow_machine_translation: bool = False,
    allow_legacy: bool | None = None,
) -> Path | None:
    """可选生成中文字幕；默认不自动翻译，需显式允许。"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    src_file, src_kind = source_subtitle_path(vid, allow_legacy=allow_legacy)
    if src_file is None:
        raise FileNotFoundError(
            f"缺少默认语言字幕：{vid}.en.txt / {vid}.default-only.txt 均不存在"
        )

    zh_path = CACHE_DIR / (f"{vid}{suffix}.zh.txt" if suffix else f"{vid}.zh.txt")
    if zh_path.exists() and not force_translate:
        return zh_path

    if not allow_machine_translation and not force_translate:
        return None

    if not auto_translate_if_missing and not force_translate:
        return None

    result = translate_subtitle(
        vid,
        force=force_translate,
        model=model,
        out_suffix=suffix,
        candidates=get_stage_candidates("translate"),
    )
    if result is None:
        raise RuntimeError(
            "翻译失败\n"
            f"src={src_file.name} ({src_kind})\n"
            f"reason=translate_subtitle 返回空结果"
        )

    if not zh_path.exists():
        raise RuntimeError(f"翻译完成但未找到输出：{zh_path}")

    return zh_path


def resolve_lang_mode(mode: str | None = None) -> str:
    """解析字幕语言模式：auto | zh | source。"""
    mode_value = (mode or os.getenv("SUB_LANG_MODE", "auto")).strip().lower()
    if mode_value not in {"auto", "zh", "source"}:
        return "auto"
    return mode_value


def resolve_analysis_settings(lang_mode: str | None = None) -> tuple[str, bool, bool]:
    """返回 (effective_mode, allow_source_fallback, auto_translate_if_missing)。

    规则：
    - auto 视为 zh（优先中文，必要时自动翻译）
    - zh 强制中文（必要时自动翻译）
    - source 仅使用源字幕
    """
    mode = resolve_lang_mode(lang_mode)
    effective_mode = "zh" if mode == "auto" else mode
    auto_translate = effective_mode != "source"
    allow_fallback = effective_mode == "source"
    return effective_mode, allow_fallback, auto_translate


def load_analysis_text(
    vid: str,
    model: str = "gpt-5.2",
    allow_source_fallback: bool | None = None,
    auto_translate_if_missing: bool | None = None,
    require_timestamp: bool = True,
    lang_mode: str | None = None,
) -> tuple[str, str, Path]:
    """加载用于分析的文本：默认不自动翻译，必要时回退源字幕。"""
    effective_mode, allow_fallback, auto_translate = resolve_analysis_settings(lang_mode)
    if allow_source_fallback is None:
        allow_source_fallback = allow_fallback
    if auto_translate_if_missing is None:
        auto_translate_if_missing = auto_translate

    if effective_mode != "source" and auto_translate_if_missing:
        ensure_zh_optional(
            vid,
            model=model,
            auto_translate_if_missing=True,
            allow_machine_translation=True,
            allow_legacy=False,
        )

    if effective_mode == "source":
        src_text, src_path, src_kind = load_source_text_for_analysis(
            vid, require_timestamp=require_timestamp, allow_legacy=False
        )
        return src_text, f"source:{src_kind}", src_path

    zh_text, zh_path = load_zh_text_if_exists(vid)
    if zh_text and zh_path:
        return zh_text, "zh", zh_path

    if effective_mode == "zh":
        raise RuntimeError(f"缺少中文字幕：{vid}.zh.txt（SUB_LANG_MODE=zh）")

    if allow_source_fallback:
        src_text, src_path, src_kind = load_source_text_for_analysis(
            vid, require_timestamp=require_timestamp, allow_legacy=False
        )
        return src_text, f"source:{src_kind}", src_path

    raise RuntimeError(f"缺少中文字幕：{vid}.zh.txt")
