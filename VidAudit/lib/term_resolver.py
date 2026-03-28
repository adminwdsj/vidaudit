#!/usr/bin/env python3
"""术语抽取与一致性处理。"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

try:
    from lib.common_utils import CACHE_DIR
    from lib.llm_client import llm_chat
except ModuleNotFoundError:
    from common_utils import CACHE_DIR
    from llm_client import llm_chat

TERM_DICT: list[tuple[str, str]] = [
    ("minecraft", "我的世界"),
    ("roblox", "罗布乐思"),
    ("hardcore", "极限模式"),
    ("creeper", "苦力怕"),
    ("warden", "守卫者"),
]

MAX_DYNAMIC_TERMS = 15
MIN_CONFIDENCE = 0.6


def _terms_cache_path(vid: str, out_suffix: str = "", cache_dir: Path = CACHE_DIR) -> Path:
    return cache_dir / (f"{vid}{out_suffix}.terms.json" if out_suffix else f"{vid}.terms.json")


def _en_signature(en_text: str) -> dict[str, str | int]:
    trimmed = (en_text[:200] + en_text[-200:]) if len(en_text) > 400 else en_text
    en_hash = hashlib.md5(trimmed.encode("utf-8")).hexdigest()[:12]
    return {
        "en_len": len(en_text),
        "en_hash": en_hash,
    }


def _sample_text_for_extraction(en_text: str, zh_text: str, max_front_lines: int = 150, max_tail_lines: int = 50) -> tuple[str, str]:
    en_lines = [line for line in en_text.splitlines() if line.strip()]
    zh_lines = [line for line in zh_text.splitlines() if line.strip()]

    def _sample(lines: list[str]) -> str:
        if len(lines) <= max_front_lines + max_tail_lines:
            return "\n".join(lines)
        head = lines[:max_front_lines]
        tail = lines[-max_tail_lines:]
        return "\n".join(head + ["...（中段省略）..."] + tail)

    return _sample(en_lines), _sample(zh_lines)


def _build_term_extract_prompt(
    en_text: str,
    zh_text: str,
    existing_terms: list[tuple[str, str]],
    max_terms: int = MAX_DYNAMIC_TERMS,
) -> str:
    existing = ", ".join(f"{en}->{zh}" for en, zh in existing_terms) or "无"
    return f"""你是游戏视频术语抽取助手。请从英文字幕与对应中文台词中提取专有名词术语对。

仅允许提取：游戏术语、角色名、道具名、地点名。不要普通词汇。

要求：
1) 最多返回 {max_terms} 个术语
2) 不要重复已知术语：{existing}
3) 输出严格 JSON 数组，不要解释文字
4) 每个元素格式：
   {{"en":"...", "zh":"...", "domain":"minecraft|roblox|generic", "confidence":0.0}}
5) 不确定时 confidence < 0.5

英文字幕（采样）：
{en_text}

中文字幕（采样）：
{zh_text}
"""


def _safe_json_loads_array(text: str) -> list[dict]:
    text = (text or "").strip()
    if not text:
        return []
    try:
        loaded = json.loads(text)
        if isinstance(loaded, list):
            return [item for item in loaded if isinstance(item, dict)]
    except json.JSONDecodeError:
        pass

    code_block_match = re.search(r"```(?:json)?\s*(\[.*\])\s*```", text, re.S)
    if code_block_match:
        try:
            loaded = json.loads(code_block_match.group(1))
            if isinstance(loaded, list):
                return [item for item in loaded if isinstance(item, dict)]
        except json.JSONDecodeError:
            return []

    bracket_match = re.search(r"(\[\s*\{[\s\S]*\}\s*\])", text)
    if bracket_match:
        try:
            loaded = json.loads(bracket_match.group(1))
            if isinstance(loaded, list):
                return [item for item in loaded if isinstance(item, dict)]
        except json.JSONDecodeError:
            return []

    return []


def _normalize_dynamic_terms(raw_terms: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen_en: set[str] = set()
    for item in raw_terms:
        en = str(item.get("en", "")).strip()
        zh = str(item.get("zh", "")).strip()
        domain = str(item.get("domain", "generic")).strip() or "generic"
        confidence_val = item.get("confidence", 0)
        try:
            confidence = float(confidence_val)
        except (TypeError, ValueError):
            confidence = 0.0

        if not en or not zh:
            continue
        en_key = en.lower()
        if en_key in seen_en:
            continue
        if len(en) > 64 or len(zh) > 64:
            continue

        seen_en.add(en_key)
        out.append(
            {
                "en": en,
                "zh": zh,
                "domain": domain,
                "confidence": confidence,
            }
        )
    return out[:MAX_DYNAMIC_TERMS]


def _dedupe_dynamic_against_static(dynamic_terms: list[dict], static_terms: list[tuple[str, str]]) -> list[dict]:
    static_set = {en.lower() for en, _ in static_terms}
    return [term for term in dynamic_terms if term["en"].lower() not in static_set]


def load_term_cache(
    vid: str,
    en_text: str,
    out_suffix: str = "",
    cache_dir: Path = CACHE_DIR,
) -> list[dict] | None:
    path = _terms_cache_path(vid, out_suffix=out_suffix, cache_dir=cache_dir)
    if not path.exists():
        return None

    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None

    expected_sig = _en_signature(en_text)
    sig = obj.get("source_signature", {})
    if not isinstance(sig, dict):
        return None
    if sig.get("en_len") != expected_sig["en_len"]:
        return None
    if sig.get("en_hash") != expected_sig["en_hash"]:
        return None

    dynamic_terms = obj.get("dynamic_terms", [])
    if not isinstance(dynamic_terms, list):
        return None
    return [term for term in dynamic_terms if isinstance(term, dict)]


def save_term_cache(
    vid: str,
    model: str,
    en_text: str,
    zh_text: str,
    dynamic_terms: list[dict],
    out_suffix: str = "",
    cache_dir: Path = CACHE_DIR,
) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _terms_cache_path(vid, out_suffix=out_suffix, cache_dir=cache_dir)
    payload = {
        "vid": vid,
        "model": model,
        "generated_at": datetime.now().isoformat(),
        "source_signature": {
            **_en_signature(en_text),
            "zh_len": len(zh_text),
        },
        "dynamic_terms": dynamic_terms,
        "fallback_terms": [[en, zh] for en, zh in TERM_DICT],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def extract_dynamic_terms(
    en_text: str,
    zh_text: str,
    model: str,
    candidates: list[dict] | None = None,
    existing_terms: list[tuple[str, str]] | None = None,
) -> list[dict]:
    existing_terms = existing_terms or TERM_DICT
    sampled_en, sampled_zh = _sample_text_for_extraction(en_text, zh_text)
    prompt = _build_term_extract_prompt(sampled_en, sampled_zh, existing_terms)

    try:
        out, _elapsed, _usage = llm_chat(
            model,
            "你是严谨的术语抽取器。",
            prompt,
            max_tokens=1200,
            temperature=0.1,
            min_result_len=10,
            retries=2,
            candidates=candidates,
        )
    except Exception:
        return []

    parsed = _safe_json_loads_array(out)
    normalized = _normalize_dynamic_terms(parsed)
    normalized = _dedupe_dynamic_against_static(normalized, TERM_DICT)
    return normalized


def domain_term_resolver(en_text: str, zh_text: str) -> list[tuple[str, str]]:
    """静态兜底术语匹配。"""
    scope = (en_text + "\n" + zh_text).lower()
    return [pair for pair in TERM_DICT if pair[0] in scope]


def resolve_all_terms(
    vid: str,
    en_text: str,
    zh_text: str,
    model: str,
    candidates: list[dict] | None = None,
    out_suffix: str = "",
    force_refresh: bool = False,
) -> list[tuple[str, str]]:
    """统一术语入口：静态优先，动态补充；带缓存与降级。"""
    static_terms = domain_term_resolver(en_text, zh_text)

    dynamic_terms: list[dict]
    if force_refresh:
        dynamic_terms = extract_dynamic_terms(en_text, zh_text, model, candidates=candidates, existing_terms=TERM_DICT)
        save_term_cache(vid, model, en_text, zh_text, dynamic_terms, out_suffix=out_suffix)
    else:
        cached = load_term_cache(vid, en_text, out_suffix=out_suffix)
        if cached is not None:
            dynamic_terms = cached
        else:
            dynamic_terms = extract_dynamic_terms(en_text, zh_text, model, candidates=candidates, existing_terms=TERM_DICT)
            save_term_cache(vid, model, en_text, zh_text, dynamic_terms, out_suffix=out_suffix)

    accepted_dynamic: list[tuple[str, str]] = []
    static_en_set = {en.lower() for en, _ in static_terms}
    for term in dynamic_terms:
        try:
            confidence = float(term.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < MIN_CONFIDENCE:
            continue

        en = str(term.get("en", "")).strip()
        zh = str(term.get("zh", "")).strip()
        if not en or not zh:
            continue
        if en.lower() in static_en_set:
            continue
        accepted_dynamic.append((en, zh))

    return static_terms + accepted_dynamic


def enforce_term_consistency(zh_text: str, term_pairs: list[tuple[str, str]]) -> str:
    """强制术语一致：英文统一替换为中文。"""
    out = zh_text
    for en, zh in term_pairs:
        if not en or not zh:
            continue
        out = out.replace(en, zh).replace(en.capitalize(), zh)
    return out
