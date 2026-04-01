#!/usr/bin/env python3
"""主链共享工具：统一路径常量与通用函数。"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE_DIR = Path(__file__).resolve().parent.parent
_cache_override = os.environ.get("VIDAUDIT_CACHE_DIR", "").strip()
CACHE_DIR = Path(_cache_override) if _cache_override else (BASE_DIR / "docs" / ".sub_cache")


def safe_read_text(path: Path, encoding: str = "utf-8") -> str:
    try:
        return path.read_text(encoding=encoding)
    except Exception:
        return ""


def render_template(text: str, vars_map: Mapping[str, str]) -> str:
    for k, v in vars_map.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(
        mode="w",
        suffix=".tmp",
        dir=path.parent,
        delete=False,
        encoding="utf-8",
    )
    try:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.close()
        Path(tmp.name).replace(path)
    except BaseException:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise


def extract_vid(url_or_vid: str, fallback_vid: str = "") -> str:
    vid = (fallback_vid or "").strip()
    s = (url_or_vid or "").strip()

    if re.match(r"^[a-zA-Z0-9_-]{11}$", vid):
        return vid
    if re.match(r"^[a-zA-Z0-9_-]{11}$", s):
        return s

    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/|/v/|/live/)([a-zA-Z0-9_-]{11})", s)
    if m:
        return m.group(1)
    return ""


def normalize_cover_mode_alias(
    cover_mode: str | None = None,
    *,
    default_mode: str = "v10",
    allow_compare: bool = True,
    strict: bool = False,
) -> str:
    mode = str(cover_mode or default_mode).strip().lower().replace(".", "_")
    if mode in {"v10", "a"}:
        return "v10"
    if mode in {"v10_5", "v105", "b"}:
        return "v10_5"
    if allow_compare and mode == "compare":
        return "compare"
    if mode in {"v11", "v11a", "c"}:
        return "v11a"
    if mode in {"v11b", "v11_text"}:
        return "v11b"
    if strict:
        raise ValueError(f"不支持的 cover_mode: {cover_mode}")
    return default_mode


def _read_env_file(path: Path, name: str) -> str | None:
    """从单个 .env 文件中读取指定变量，找不到返回 None。"""
    if not path.exists():
        return None
    try:
        for raw_line in path.read_text("utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == name:
                return value.strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def load_env_value(name: str, *, default: str = "", env_path: Path | None = None) -> str:
    direct = os.environ.get(name, "").strip()
    if direct:
        return direct

    candidates = []
    if env_path:
        candidates.append(env_path)
    candidates.append(BASE_DIR / ".env")
    # 生产部署时 etc/.env 由环境变量 VIDAUDIT_ENV_FILE 指定，或按约定路径查找
    srv_env = os.environ.get("VIDAUDIT_ENV_FILE", "").strip()
    if srv_env:
        candidates.append(Path(srv_env))

    for path in candidates:
        val = _read_env_file(path, name)
        if val is not None:
            return val

    return default


def extract_comment_json(text: str, tag: str) -> tuple[dict, str | None]:
    matched = re.search(rf'<!--{re.escape(tag)}:(.*?)-->', text or "", re.DOTALL)
    if not matched:
        return {}, None
    try:
        payload = json.loads(matched.group(1))
        return (payload if isinstance(payload, dict) else {}), matched.group(0)
    except Exception:
        return {}, matched.group(0)
