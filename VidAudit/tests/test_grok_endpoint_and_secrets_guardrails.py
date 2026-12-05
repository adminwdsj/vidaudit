#!/usr/bin/env python3
"""Grok（xAI 官方接口）接入与密钥占位符保护测试。

背景：仓库要公开（用于申请 Grok for Builders），所以：
1. model-settings.json 里不允许出现真实密钥，只能写 "${VAR}" 占位符；
2. xAI 官方端点必须配置正确，并且按"直连"策略调用（不走中转站排队/冷却）。

运行：python3 VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from lib import llm_client  # noqa: E402

_PLACEHOLDER = re.compile(r"^\$\{[A-Za-z_][A-Za-z0-9_]*\}$")
# 看起来像真实密钥的值（占位符和明显是示例的中文除外）
_SECRET_LIKE = re.compile(r"^(sk-|xai-|ghp_|gho_|AKIA|AIza)[A-Za-z0-9_\-]{6,}$")


def _settings_paths() -> list[Path]:
    return [
        REPO_ROOT / "VidAudit" / "model-settings.json",
        REPO_ROOT / "SkillForge" / "model-settings.json",
    ]


def test_main_settings_has_xai_endpoint_with_placeholder_key():
    data = json.loads((REPO_ROOT / "VidAudit" / "model-settings.json").read_text(encoding="utf-8"))
    xai = [ep for ep in data.get("endpoints", []) if ep.get("name") == "xai"]
    assert len(xai) == 1, "主线 model-settings.json 必须有且只有一个 name=xai 的端点"
    assert xai[0].get("base_url", "").rstrip("/") == llm_client.XAI_API_BASE_URL
    assert xai[0].get("api_key") == "${XAI_API_KEY}", "xAI 端点密钥必须用 ${XAI_API_KEY} 占位符"


def test_no_real_secrets_committed_in_settings_files():
    offenders: list[str] = []
    for path in _settings_paths():
        data = json.loads(path.read_text(encoding="utf-8"))
        for ep in data.get("endpoints", []):
            raw = str(ep.get("api_key") or "")
            if not raw:
                continue
            if _PLACEHOLDER.match(raw):
                continue
            # 历史上写死过真实密钥的端点，现在必须是占位符；其他端点也不许像真实密钥
            if ep.get("name") in {"mcfan", "xai", "cursor2api", "czyd"} or _SECRET_LIKE.match(raw):
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{ep.get('name')}")
    assert not offenders, f"发现写死的密钥: {offenders}"


def test_resolve_placeholder_reads_env(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai-unit-test-key")
    assert llm_client.resolve_api_key_placeholder("${XAI_API_KEY}") == "xai-unit-test-key"
    # 普通字符串原样返回；没设环境变量时返回空串（不会把占位符当密钥发出去）
    assert llm_client.resolve_api_key_placeholder("plain-value") == "plain-value"
    monkeypatch.delenv("XAI_API_KEY")
    assert llm_client.resolve_api_key_placeholder("${XAI_API_KEY}") == ""


def test_stage_candidates_resolve_xai_key_from_env(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai-unit-test-key")
    settings = {
        "endpoints": [
            {"name": "mcfan", "base_url": "https://api.mcfan.tv/v1", "api_key": "${MCFAN_API_KEY}"},
            {"name": "xai", "base_url": "https://api.x.ai/v1", "api_key": "${XAI_API_KEY}"},
        ],
        "current": {
            "diagnosis": {
                "model": "grok-4",
                "endpoint": "xai",
                "fallbacks": [{"model": "gpt-5.6-luna", "endpoint": "mcfan"}],
            }
        },
    }
    monkeypatch.setattr(llm_client, "_model_settings", settings)
    candidates = llm_client.get_stage_candidates("diagnosis")
    assert candidates[0]["model"] == "grok-4"
    assert candidates[0]["endpoint"] == "xai"
    assert candidates[0]["base_url"] == "https://api.x.ai/v1"
    assert candidates[0]["api_key"] == "xai-unit-test-key"
    assert candidates[1]["endpoint"] == "mcfan"


def test_xai_route_uses_direct_policy(monkeypatch):
    policy = llm_client.get_llm_call_policy("grok-4", endpoint="xai", base_url="https://api.x.ai/v1")
    assert policy["kind"] == "xai"
    assert policy["serial_queue"] is False
    assert policy["cooldown_sec"] == 0.0
    # 别的端点名碰巧含 "xai" 不应被误判成官方直连
    other = llm_client.get_llm_call_policy("some-model", endpoint="xai-mirror", base_url="https://example.com/v1")
    assert other["kind"] != "xai"


class _MP:
    """极简 monkeypatch 替身，让本文件可以直接用 python3 运行。"""

    def __init__(self):
        self._undo_env: list[tuple[str, str | None]] = []
        self._undo_attr: list[tuple[object, str, object]] = []

    def setenv(self, key: str, value: str):
        self._undo_env.append((key, os.environ.get(key)))
        os.environ[key] = value

    def delenv(self, key: str, raising: bool = True):
        if key in os.environ:
            self._undo_env.append((key, os.environ.get(key)))
            del os.environ[key]
        elif raising:
            raise KeyError(key)

    def setattr(self, obj: object, name: str, value):
        self._undo_attr.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for key, old in self._undo_env:
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        for obj, name, old in self._undo_attr:
            setattr(obj, name, old)
        self._undo_env.clear()
        self._undo_attr.clear()


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_") and callable(fn):
            mp = _MP()
            try:
                if fn.__code__.co_argcount:
                    fn(mp)
                else:
                    fn()
                print(f"PASS {name}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
            finally:
                mp.undo()
    print("RESULT", "ALL PASS" if failures == 0 else f"{failures} FAILED")
    sys.exit(1 if failures else 0)
