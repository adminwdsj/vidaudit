#!/usr/bin/env python3
"""共享 LLM 客户端模块 — 消除各脚本重复的 env 加载、API 调用、提示词渲染、元数据/字幕加载。"""
from __future__ import annotations

import json, os, re, sys, time, random, urllib.request, urllib.error, uuid
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

try:
    from lib.common_utils import BASE_DIR, CACHE_DIR, normalize_cover_mode, safe_read_text, render_template
except ModuleNotFoundError:
    from common_utils import BASE_DIR, CACHE_DIR, normalize_cover_mode, safe_read_text, render_template

ENV_PATH = BASE_DIR / ".env"
PROMPT_BASE = BASE_DIR / "prompts"
SETTINGS_PATH = BASE_DIR / "model-settings.json"

_ZG_ROUTE_MODELS = {
    "Gemini-3-Flash",
    "Gemini-31-Pro",
    "Gemini-31-Pro-High",
    "Gemini-CO-46",
    "Gemini-CS-46",
}
_MODEL_QUEUE_LOCKS: dict[str, Lock] = {}
_MODEL_HEALTH: dict[str, dict] = {}
_ENDPOINT_HEALTH: dict[str, dict] = {}
_MODEL_HEALTH_LOCK = Lock()
_REQUEST_CONTEXT_UNSET = object()
_REQUEST_OBSERVER_VAR: ContextVar = ContextVar("llm_request_observer", default=None)
_REQUEST_META_VAR: ContextVar = ContextVar("llm_request_meta", default={})


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@contextmanager
def llm_request_context(*, request_observer=_REQUEST_CONTEXT_UNSET, request_meta=_REQUEST_CONTEXT_UNSET):
    """为当前执行上下文注入默认请求观察器与元信息。"""
    tokens = []
    try:
        if request_observer is not _REQUEST_CONTEXT_UNSET:
            tokens.append((_REQUEST_OBSERVER_VAR, _REQUEST_OBSERVER_VAR.set(request_observer)))
        if request_meta is not _REQUEST_CONTEXT_UNSET:
            merged_meta = dict(_REQUEST_META_VAR.get() or {})
            merged_meta.update(dict(request_meta or {}))
            tokens.append((_REQUEST_META_VAR, _REQUEST_META_VAR.set(merged_meta)))
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)



def bind_request_context(fn, *args, **kwargs):
    """捕获当前请求上下文，供线程池任务继续沿用。"""
    ctx = copy_context()

    def _runner():
        return ctx.run(fn, *args, **kwargs)

    return _runner



def _resolve_request_context(request_observer=None, request_meta: dict | None = None):
    observer = request_observer or _REQUEST_OBSERVER_VAR.get()
    merged_meta = dict(_REQUEST_META_VAR.get() or {})
    if request_meta:
        merged_meta.update(dict(request_meta))
    return observer, merged_meta



def _notify_request_observer(observer, payload: dict) -> None:
    if not callable(observer):
        return
    try:
        observer(payload)
    except Exception as exc:
        print(f"⚠ 请求观察器异常: {exc}", flush=True)



def _new_request_record(
    *,
    kind: str,
    candidate: dict,
    attempt: int,
    system_prompt: str,
    user_prompt: str,
    request_meta: dict | None = None,
    image_url: str = "",
) -> dict:
    payload = dict(request_meta or {})
    started_at = _now_iso()
    payload.update(
        {
            "request_id": uuid.uuid4().hex,
            "kind": str(kind or "chat"),
            "status": "running",
            "started_at": started_at,
            "updated_at": started_at,
            "finished_at": "",
            "attempt": int(attempt or 0),
            "model": str(candidate.get("model") or ""),
            "endpoint": str(candidate.get("endpoint") or ""),
            "base_url": str(candidate.get("base_url") or ""),
            "candidate_index": int(candidate.get("candidate_index") or 0),
            "system_prompt": str(system_prompt or ""),
            "user_prompt": str(user_prompt or ""),
            "response_text": "",
            "error": "",
            "usage": {},
        }
    )
    if image_url:
        payload["image_url"] = str(image_url)
    return payload



def _finish_request_record(
    request_record: dict,
    *,
    status: str,
    elapsed: float | None = None,
    response_text: str = "",
    error: str = "",
    usage: dict | None = None,
) -> dict:
    payload = dict(request_record or {})
    finished_at = _now_iso()
    payload["status"] = str(status or payload.get("status") or "completed")
    payload["updated_at"] = finished_at
    payload["finished_at"] = finished_at
    payload["response_text"] = str(response_text or "")
    payload["error"] = str(error or "")
    payload["usage"] = dict(usage or {})
    if elapsed is not None:
        try:
            payload["elapsed_sec"] = round(float(elapsed), 3)
        except Exception:
            pass
    return payload


class _LockReleaseContext:
    def __init__(self, lock: Lock):
        self._lock = lock

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._lock.release()


def _sleep_before_retry(wait_sec: float, *, deadline: float | None = None) -> None:
    if deadline is not None:
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError("重试循环总耗时已到上限，停止继续等待")
        wait_sec = min(wait_sec, remaining)
    time.sleep(max(0.0, float(wait_sec)))
    if deadline is not None and time.time() > deadline:
        raise TimeoutError("重试循环总耗时已到上限，停止继续等待")


# ── 按来源的调用约束 ──
# - cursor2api 免费模型：串行延迟并发，temperature 不生效
# - ZG/CLIProxyAPI：遵守上游并发与 timeout 规则
_REQUEST_COOLDOWN_SEC = float(os.environ.get("VIDAUDIT_LLM_REQUEST_COOLDOWN_SEC", "5") or "5")
_GATEWAY_COOLDOWN_WAIT_CAP_SEC = float(os.environ.get("VIDAUDIT_GATEWAY_COOLDOWN_WAIT_CAP_SEC", "60") or "60")
_GATEWAY_FAST_RETRY_BASE_SEC = float(os.environ.get("VIDAUDIT_GATEWAY_FAST_RETRY_BASE_SEC", "12") or "12")
_GATEWAY_FAST_RETRY_CAP_SEC = float(os.environ.get("VIDAUDIT_GATEWAY_FAST_RETRY_CAP_SEC", "90") or "90")
_last_request_time_by_bucket: dict[str, float] = {}
_cooldown_lock = Lock()


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "")
    if not raw:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _force_stream_for_request_stage(stage: str) -> bool:
    stage_name = str(stage or "").strip()
    if stage_name == "step_00_05_scene_tag":
        return _env_flag("VIDAUDIT_SCENE_TAG_FORCE_STREAM", True)
    if stage_name == "step_01_01_story":
        return _env_flag("VIDAUDIT_STORY_FORCE_STREAM", True)
    if stage_name == "step_01_06_scoring":
        return _env_flag("VIDAUDIT_SCORING_FORCE_STREAM", True)
    if stage_name in {"step_03_01_distill", "distill_compare_no_scoring"}:
        return _env_flag("VIDAUDIT_DISTILL_FORCE_STREAM", True)
    return False


# ── env ──

def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env

_ENV = load_env()

def get_env(key: str, default: str = "") -> str:
    return _ENV.get(key, default)

def get_llm_base_url() -> str:
    return _ENV.get("LLM_BASE_URL", "https://api.mcfan.tv/v1")

def get_llm_api_key() -> str:
    return _ENV.get("LLM_API_KEY", "sk-cursor")

# ── 密钥占位符 ──
# model-settings.json 允许写 "api_key": "${XAI_API_KEY}"。
# 读取时替换成环境变量（或 .env）里的真实值，这样密钥不用写进仓库。
# TODO(优化清单): .env 当前在模块导入时读一次，运行中新增的环境变量要重启服务才生效。
_API_KEY_PLACEHOLDER_RE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")


def resolve_api_key_placeholder(raw_value: str) -> str:
    """把 "${VAR_NAME}" 形式的密钥占位符替换为真实密钥；其他写法原样返回。"""
    if not isinstance(raw_value, str):
        return ""
    raw = raw_value.strip()
    match = _API_KEY_PLACEHOLDER_RE.match(raw)
    if not match:
        return raw
    var_name = match.group(1)
    value = str(os.environ.get(var_name) or _ENV.get(var_name) or "").strip()
    return value


def get_models() -> list[str]:
    model_env = _ENV.get("LLM_MODEL", "").strip()
    if model_env:
        return [m.strip() for m in model_env.split(",") if m.strip()]
    model_list = [m.strip() for m in _ENV.get("LLM_MODELS", "gpt-5.6-sol,gpt-5.6-luna").split(",") if m.strip()]
    return model_list or ["gpt-5.6-sol", "gpt-5.6-luna"]

# ── model-settings.json ──

_model_settings: dict | None = None


def load_model_settings(force: bool = False) -> dict:
    """读取项目根目录 model-settings.json，缓存结果。文件不存在返回空 dict。"""
    global _model_settings
    if _model_settings is not None and not force:
        return _model_settings
    if SETTINGS_PATH.exists():
        try:
            _model_settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except Exception:
            _model_settings = {}
    else:
        _model_settings = {}
    return _model_settings


def resolve_endpoint(name: str, settings: dict | None = None) -> tuple[str, str]:
    """按 name 查找 endpoints 列表，返回 (base_url, api_key)。找不到则 fallback 到 .env。"""
    settings = settings or load_model_settings()
    for ep in settings.get("endpoints", []):
        if ep.get("name") == name:
            return ep.get("base_url", get_llm_base_url()), resolve_api_key_placeholder(ep.get("api_key", get_llm_api_key()))
    return get_llm_base_url(), get_llm_api_key()


def normalize_stage_config(stage_cfg: dict | None) -> dict:
    """统一 stage 配置结构，保留显式 fallbacks 配置意图。"""
    cfg = stage_cfg if isinstance(stage_cfg, dict) else {}
    raw_fallbacks = cfg.get("fallbacks")
    normalized = {
        "model": str(cfg.get("model") or "").strip(),
        "endpoint": str(cfg.get("endpoint") or "").strip(),
        "fallbacks": [],
        "has_explicit_fallbacks": isinstance(raw_fallbacks, list),
    }
    if isinstance(raw_fallbacks, list):
        for item in raw_fallbacks:
            if not isinstance(item, dict):
                continue
            model = str(item.get("model") or "").strip()
            endpoint = str(item.get("endpoint") or "").strip()
            if not model or not endpoint:
                continue
            normalized["fallbacks"].append({"model": model, "endpoint": endpoint})
    return normalized


def _default_auto_fallbacks(stage_key: str, primary_model: str, primary_endpoint: str) -> list[dict[str, str]]:
    """自动模型路由候选链：强模型优先，失败时横向/向下/必要时向上切换。"""
    ep = primary_endpoint or "mcfan"
    stage = str(stage_key or "")
    primary = str(primary_model or "").strip()
    preferred_models = ["gpt-5.6-sol", "gpt-5.6-luna", "mimo-v2.5-pro"]
    if stage == "cover":
        chain = ["gemini-3-flash", "gemini-3.6-flash-high", "gpt-5.6-luna"]
    elif stage == "scoring":
        chain = ["mimo-v2.5-pro", "gpt-5.6-terra", "gpt-5.6-luna"]
    elif stage == "distill":
        chain = ["gpt-5.6-terra", "gpt-5.6-luna"]
    else:
        chain = list(preferred_models)
    ordered = [primary] + [model for model in chain if model and model != primary]
    endpoint_order = [ep]
    if os.environ.get("VIDAUDIT_AUTO_MODEL_CROSS_ENDPOINT", "0").strip().lower() not in {"0", "false", "no", "off"}:
        settings = load_model_settings()
        disabled_endpoints = {
            item.strip()
            for item in os.environ.get("VIDAUDIT_DISABLED_MODEL_ENDPOINTS", "czyd,cursor2api").split(",")
            if item.strip()
        }
        endpoint_names = [
            str(item.get("name") or "").strip()
            for item in (settings.get("endpoints") or [])
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        ]
        endpoint_order.extend([
            name for name in endpoint_names
            if name and name != ep and name not in disabled_endpoints
        ])

    fallback_items: list[dict[str, str]] = []
    # 先横向换网关，再向下换模型：避免同一个坏网关上连续撞多个模型。
    for model in ordered:
        if not model:
            continue
        for endpoint in endpoint_order:
            if model == primary and endpoint == ep:
                continue
            fallback_items.append({"model": model, "endpoint": endpoint})
    return fallback_items


def _legacy_stage_fallbacks(stage_key: str, primary_model: str, primary_endpoint: str) -> list[dict[str, str]]:
    """旧配置缺少 fallbacks 时，提供过渡兜底链。"""
    if os.environ.get("VIDAUDIT_AUTO_MODEL_ROUTER", "1").strip().lower() not in {"0", "false", "no", "off"}:
        return _default_auto_fallbacks(stage_key, primary_model, primary_endpoint)
    if stage_key == "translate":
        return [{"model": "gpt-5.6-sol", "endpoint": primary_endpoint or "mcfan"}]
    if primary_model == "free-glm-5":
        return [
            {"model": "Gemini-31-Flash-Lite", "endpoint": primary_endpoint or "mcfan"},
            {"model": "free-qwen3.5-397b-a17b", "endpoint": primary_endpoint or "mcfan"},
            {"model": "gpt-5.6-luna", "endpoint": primary_endpoint or "mcfan"},
        ]
    if primary_model == "Gemini-31-Flash-Lite":
        return [
            {"model": "free-qwen3.5-397b-a17b", "endpoint": primary_endpoint or "mcfan"},
            {"model": "gpt-5.6-luna", "endpoint": primary_endpoint or "mcfan"},
        ]
    if primary_model == "free-qwen3.5-397b-a17b":
        return [{"model": "gpt-5.6-luna", "endpoint": primary_endpoint or "mcfan"}]
    if "gpt-oss-120b" in primary_model:
        return [{"model": "gemini-3-flash", "endpoint": primary_endpoint or "mcfan"}]
    if primary_model and primary_model != "gpt-5.6-luna":
        return [{"model": "gpt-5.6-luna", "endpoint": primary_endpoint or "mcfan"}]
    return []


def get_stage_candidates(stage_key: str) -> list[dict]:
    """返回按顺序排列的 stage 候选链。每项含 model/endpoint/base_url/api_key。"""
    settings = load_model_settings()
    current = settings.get("current", {}) if isinstance(settings.get("current"), dict) else {}
    cur = normalize_stage_config(current.get(stage_key))

    if not cur.get("model"):
        models = get_models()
        fallback_model = models[0] if models else "coder-model"
        return [
            {
                "stage": stage_key,
                "model": fallback_model,
                "endpoint": "",
                "base_url": get_llm_base_url(),
                "api_key": get_llm_api_key(),
                "is_fallback": False,
                "source": "env",
            }
        ]

    raw_chain = [{"model": cur["model"], "endpoint": cur["endpoint"]}] + list(cur.get("fallbacks") or [])
    if not cur.get("has_explicit_fallbacks"):
        raw_chain.extend(_legacy_stage_fallbacks(stage_key, cur["model"], cur["endpoint"]))

    candidates: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for idx, item in enumerate(raw_chain):
        model = str(item.get("model") or "").strip()
        endpoint = str(item.get("endpoint") or "").strip()
        if not model:
            continue
        key = (model, endpoint)
        if key in seen:
            continue
        seen.add(key)
        base_url, api_key = resolve_endpoint(endpoint, settings)
        candidates.append(
            {
                "stage": stage_key,
                "model": model,
                "endpoint": endpoint,
                "base_url": base_url,
                "api_key": api_key,
                "is_fallback": idx > 0,
                "source": "settings" if idx == 0 or cur.get("fallbacks") else ("legacy" if idx > 0 else "settings"),
                "candidate_index": idx,
            }
        )
    return candidates


def get_stage_config(stage_key: str) -> tuple[str, str, str]:
    """兼容旧接口：返回 stage 主候选项的 (model, base_url, api_key)。"""
    candidates = get_stage_candidates(stage_key)
    if not candidates:
        models = get_models()
        model = models[0] if models else "coder-model"
        return model, get_llm_base_url(), get_llm_api_key()
    first = candidates[0]
    return first["model"], first["base_url"], first["api_key"]



def _fallback_threshold(model: str) -> int:
    """旧单模型调用的切换阈值。"""
    if model in {"free-glm-5", "Gemini-31-Flash-Lite", "free-qwen3.5-397b-a17b"}:
        return 1
    return 2



def _fallback_target(model: str) -> str:
    """旧单模型调用的下一个兜底模型。"""
    if model == "free-glm-5":
        return "Gemini-31-Flash-Lite"
    if model == "Gemini-31-Flash-Lite":
        return "free-qwen3.5-397b-a17b"
    if model == "free-qwen3.5-397b-a17b":
        return "gpt-5.6-luna"
    if model == "gpt-5.6-sol":
        return "gpt-5.6-luna"
    if model == "gpt-5.6-luna":
        return "gpt-5.6-sol"
    if model == "mimo-v2.5-pro":
        return "gpt-5.6-terra"
    if "gpt-oss-120b" in model:
        return "gpt-5.6-luna"
    return "gpt-5.6-luna"



def _effective_retry_budget(initial_model: str, retries: int) -> int:
    """旧单模型调用的额外尝试次数。"""
    if initial_model == "free-glm-5":
        return max(retries, 5)
    if initial_model == "Gemini-31-Flash-Lite":
        return max(retries, 4)
    if initial_model == "free-qwen3.5-397b-a17b":
        return max(retries, 3)
    return retries



def _maybe_fallback_model(model: str, failures: int) -> tuple[str, bool]:
    """旧单模型调用达到阈值后切换到下一个兜底模型。"""
    threshold = _fallback_threshold(model)
    if failures < threshold:
        return model, False
    fallback = _fallback_target(model)
    if fallback and fallback != model:
        print(f"    ⚠ 连续失败{failures}次，{model} → {fallback} 兜底", flush=True)
        return fallback, True
    return model, False


def _normalize_model_for_request(model: str) -> str:
    return str(model or "").strip()


def _is_cursor2api_claude_free(model: str) -> bool:
    name = _normalize_model_for_request(model)
    return name in {"Claude-S46-F", "Claude-S45-F"}


def _free_model_min_tokens(model: str) -> int:
    if _is_cursor2api_claude_free(model):
        return 8192
    return 0


def _reasoning_payload_for(model: str) -> dict | None:
    if _is_cursor2api_claude_free(model):
        return {"enabled": True, "output": False}
    return None


# xAI 官方接口地址；请求发到这里时按直连策略处理（不走中转站的排队 / 冷却）。
XAI_API_BASE_URL = "https://api.x.ai/v1"
# 只认官方地址，或名字正好是 "xai" 的 endpoint，避免别的端点名碰巧含 xai 被误判。
_XAI_ENDPOINT_NAMES = {"xai", "xai-official", "grok"}


def _is_xai_route(endpoint: str = "", base_url: str = "") -> bool:
    """判断请求是否发往 xAI 官方接口（按地址或 endpoint 名识别）。"""
    if "api.x.ai" in str(base_url or "").strip().lower():
        return True
    return str(endpoint or "").strip().lower() in _XAI_ENDPOINT_NAMES


def get_llm_call_policy(model: str, endpoint: str = "", base_url: str = "") -> dict:
    """返回模型调用策略，供 llm_client 与训练脚本统一使用。
    上游 2026-03-27 三模型规范：
      - Claude-S46-F / Claude-S45-F：必须非流式、timeout>=300、建议并发<=4
      - 其他来源保持原有策略
    """
    model_name = _normalize_model_for_request(model)
    route = str(endpoint or base_url or "").strip().lower()
    via_cliproxy = "mcfan" in route or (not route)
    # xAI 官方接口（Grok）：直连、不排队、不冷却，默认走非流式。
    if _is_xai_route(endpoint, base_url):
        return {
            "kind": "xai",
            "route": route,
            "serial_queue": False,
            "cooldown_sec": 0.0,
            "min_timeout": 0,
            "stream_stall_cap": 180,
            "prefer_non_stream": True,
            "force_stream": False,
            "max_parallel_hint": 4,
        }
    if _is_cursor2api_claude_free(model_name):
        return {
            "kind": "cursor2api_free_claude",
            "route": route,
            "serial_queue": False,
            "cooldown_sec": _REQUEST_COOLDOWN_SEC if via_cliproxy else 0.0,
            "min_timeout": 300,
            "stream_stall_cap": 120,
            "prefer_non_stream": True,
            "force_stream": False,
            "max_parallel_hint": 4,
        }
    if model_name == "Claude-S-46":
        return {
            "kind": "cursor2api_claude",
            "route": route,
            "serial_queue": False,
            "cooldown_sec": _REQUEST_COOLDOWN_SEC if via_cliproxy else 0.0,
            "min_timeout": 300,
            "stream_stall_cap": 120,
            "prefer_non_stream": True,
            "force_stream": False,
            "max_parallel_hint": 4,
        }
    if model_name.endswith("-F"):
        return {
            "kind": "cursor2api_free",
            "route": route,
            "serial_queue": False,
            "cooldown_sec": _REQUEST_COOLDOWN_SEC if via_cliproxy else 0.0,
            "min_timeout": 300,
            "stream_stall_cap": 120,
            "prefer_non_stream": True,
            "force_stream": False,
            "max_parallel_hint": 3,
        }
    if model_name in _ZG_ROUTE_MODELS:
        return {
            "kind": "zg",
            "route": route,
            "serial_queue": False,
            "cooldown_sec": _REQUEST_COOLDOWN_SEC,
            "min_timeout": 300,
            "stream_stall_cap": 300,
            "max_parallel_hint": 4,
        }
    return {
        "kind": "generic_mcfan" if via_cliproxy else "generic",
        "route": route,
        "serial_queue": bool(via_cliproxy),
        "cooldown_sec": _REQUEST_COOLDOWN_SEC if via_cliproxy else 0.0,
        "min_timeout": 300 if via_cliproxy else 0,
        "stream_stall_cap": 180,
        "prefer_non_stream": bool(via_cliproxy),
        "force_stream": False if via_cliproxy else None,
        "max_parallel_hint": 1 if via_cliproxy else 6,
    }


def clamp_llm_workers(requested: int, models: list[str] | tuple[str, ...] | None = None) -> int:
    """按模型来源约束并发上限，避免脚本各自发明 worker 数。"""
    workers = max(1, int(requested or 1))
    model_list = [str(m or "").strip() for m in (models or []) if str(m or "").strip()]
    if not model_list:
        return workers
    caps = [int(get_llm_call_policy(m).get("max_parallel_hint") or workers) for m in model_list]
    return max(1, min(workers, min(caps)))


def normalize_llm_timeout(requested: int, models: list[str] | tuple[str, ...] | None = None) -> int:
    """对敏感来源强制抬高 timeout，下限跟随上游约束。"""
    timeout = max(1, int(requested or 1))
    model_list = [str(m or "").strip() for m in (models or []) if str(m or "").strip()]
    if not model_list:
        return timeout
    required = [int(get_llm_call_policy(m).get("min_timeout") or 0) for m in model_list]
    return max(timeout, max(required or [0]))


def _policy_for_candidate(candidate: dict | None) -> dict:
    candidate = candidate if isinstance(candidate, dict) else {}
    return get_llm_call_policy(
        str(candidate.get("model") or ""),
        str(candidate.get("endpoint") or ""),
        str(candidate.get("base_url") or ""),
    )


def _cooldown_bucket(candidate: dict | None) -> str:
    policy = _policy_for_candidate(candidate)
    cooldown_sec = float(policy.get("cooldown_sec") or 0)
    if cooldown_sec <= 0:
        return ""
    route = str(policy.get("route") or "default").strip().lower() or "default"
    return f"{policy.get('kind') or 'generic'}::{route}"


def _wait_cooldown(candidate: dict | None = None):
    """按来源/路由维度限流，避免不同上游链路互相误伤。"""
    policy = _policy_for_candidate(candidate)
    cooldown_sec = float(policy.get("cooldown_sec") or 0)
    if cooldown_sec <= 0:
        return
    bucket = _cooldown_bucket(candidate)
    if not bucket:
        return
    with _cooldown_lock:
        now = time.time()
        last = _last_request_time_by_bucket.get(bucket, 0.0)
        gap = cooldown_sec - (now - last)
        if gap > 0:
            time.sleep(gap)
        _last_request_time_by_bucket[bucket] = time.time()


def _reasoning_effort_for(model: str) -> str | None:
    """返回该模型应使用的 reasoning_effort 值，None 表示不传此参数。"""
    model_name = _normalize_model_for_request(model)
    if model_name.endswith("-F"):
        return None
    return None


def _candidate_label(candidate: dict) -> str:
    model = str(candidate.get("model") or "").strip() or "unknown"
    endpoint = str(candidate.get("endpoint") or "").strip()
    return f"{model}@{endpoint}" if endpoint else model


def _candidate_health_key(candidate: dict) -> str:
    model = str(candidate.get("model") or "").strip() or "unknown"
    endpoint = str(candidate.get("endpoint") or candidate.get("base_url") or "").strip() or "default"
    return f"{model}@{endpoint}"


def _endpoint_health_key(candidate: dict) -> str:
    endpoint = str(candidate.get("endpoint") or "").strip()
    base_url = str(candidate.get("base_url") or "").strip()
    return endpoint or base_url or "default"


def _is_fast_fail_error(error: Exception | str) -> bool:
    text = str(error or "").lower()
    return any(marker in text for marker in [
        "502", "503", "504", "bad gateway", "service unavailable", "gateway timeout",
        "timeout", "timed out", "operation timed out", "read timed out", "重试循环总耗时",
        "eof", "ssl", "remote end closed", "connection reset", "connection aborted",
    ])


def _http_error_detail(error: urllib.error.HTTPError) -> str:
    try:
        return error.read().decode("utf-8", errors="replace").strip()[:1000]
    except Exception:
        return ""


def _is_non_retryable_model_error(error: Exception | str) -> bool:
    text = str(error or "").lower()
    return any(marker in text for marker in [
        "unknown provider for model",
        "model_not_found",
        "model not found",
        "unknown model",
        "no such model",
        "unsupported model",
        "model does not exist",
        "model is not available",
        "usage balance exhausted",
    ])


def _is_rate_limit_error(error: Exception | str) -> bool:
    text = str(error or "").lower()
    return any(marker in text for marker in ["429", "rate limit", "too many requests", "限流", "quota"])


def _candidate_cooldown_remaining(candidate: dict) -> float:
    key = _candidate_health_key(candidate)
    endpoint_key = _endpoint_health_key(candidate)
    with _MODEL_HEALTH_LOCK:
        health = _MODEL_HEALTH.get(key) or {}
        endpoint_health = _ENDPOINT_HEALTH.get(endpoint_key) or {}
        until = max(float(health.get("cooldown_until") or 0.0), float(endpoint_health.get("cooldown_until") or 0.0))
    return max(0.0, until - time.time())


def get_model_health_snapshot() -> dict:
    now = time.time()
    with _MODEL_HEALTH_LOCK:
        models = []
        for key, health in sorted(_MODEL_HEALTH.items()):
            item = dict(health)
            item["key"] = key
            item["cooldown_remaining"] = max(0.0, float(item.get("cooldown_until") or 0.0) - now)
            models.append(item)
        endpoints = []
        for key, health in sorted(_ENDPOINT_HEALTH.items()):
            item = dict(health)
            item["key"] = key
            item["cooldown_remaining"] = max(0.0, float(item.get("cooldown_until") or 0.0) - now)
            endpoints.append(item)
    return {"generated_at": _now_iso(), "models": models, "endpoints": endpoints}


def _mark_candidate_success(candidate: dict) -> None:
    key = _candidate_health_key(candidate)
    endpoint_key = _endpoint_health_key(candidate)
    now = time.time()
    with _MODEL_HEALTH_LOCK:
        _MODEL_HEALTH[key] = {
            "failures": 0,
            "cooldown_until": 0.0,
            "last_success_at": now,
            "last_success_iso": _now_iso(),
        }
        endpoint_health = dict(_ENDPOINT_HEALTH.get(endpoint_key) or {})
        endpoint_health.update({
            "failures": 0,
            "cooldown_until": 0.0,
            "last_success_at": now,
            "last_success_iso": _now_iso(),
        })
        _ENDPOINT_HEALTH[endpoint_key] = endpoint_health


def _mark_candidate_failure(candidate: dict, error: Exception | str) -> None:
    key = _candidate_health_key(candidate)
    endpoint_key = _endpoint_health_key(candidate)
    text = str(error or "")
    now = time.time()
    with _MODEL_HEALTH_LOCK:
        health = dict(_MODEL_HEALTH.get(key) or {})
        failures = int(health.get("failures") or 0) + 1
        if _is_rate_limit_error(error):
            cooldown = min(2400.0, 240.0 * failures)
        elif _is_fast_fail_error(error):
            # SSL EOF / remote closed 多数是瞬时连接抖动，不应长时间冷却主模型。
            cooldown = min(45.0, 10.0 * failures)
        elif failures >= 2:
            cooldown = min(180.0, 30.0 * failures)
        else:
            cooldown = 0.0
        health.update({
            "failures": failures,
            "last_failure_at": now,
            "last_failure_iso": _now_iso(),
            "last_error": text[:500],
            "cooldown_until": now + cooldown if cooldown > 0 else float(health.get("cooldown_until") or 0.0),
        })
        _MODEL_HEALTH[key] = health

        endpoint_health = dict(_ENDPOINT_HEALTH.get(endpoint_key) or {})
        endpoint_failures = int(endpoint_health.get("failures") or 0) + 1
        endpoint_cooldown = 0.0
        if _is_rate_limit_error(error):
            endpoint_cooldown = min(2400.0, 240.0 * endpoint_failures)
        elif _is_fast_fail_error(error):
            # 不因单个模型的一次 SSL/EOF 抖动冷却整个 mcfan endpoint。
            endpoint_cooldown = min(30.0, 5.0 * max(0, endpoint_failures - 2)) if endpoint_failures >= 3 else 0.0
        elif endpoint_failures >= 3:
            endpoint_cooldown = min(180.0, 30.0 * endpoint_failures)
        endpoint_health.update({
            "failures": endpoint_failures,
            "last_failure_at": now,
            "last_failure_iso": _now_iso(),
            "last_error": text[:500],
            "cooldown_until": now + endpoint_cooldown if endpoint_cooldown > 0 else float(endpoint_health.get("cooldown_until") or 0.0),
        })
        _ENDPOINT_HEALTH[endpoint_key] = endpoint_health


def _auto_route_candidates(stage_key: str, candidates: list[dict]) -> list[dict]:
    if os.environ.get("VIDAUDIT_AUTO_MODEL_ROUTER", "1").strip().lower() in {"0", "false", "no", "off"}:
        return candidates
    now = time.time()
    available: list[dict] = []
    cooled: list[dict] = []
    for candidate in candidates:
        remaining = _candidate_cooldown_remaining(candidate)
        if remaining > 0:
            item = dict(candidate)
            item["_cooldown_remaining"] = remaining
            cooled.append(item)
        else:
            available.append(candidate)
    if available:
        if len(available) != len(candidates):
            skipped = ", ".join(f"{_candidate_label(c)}({int(c.get('_cooldown_remaining') or 0)}s)" for c in cooled)
            print(f"    ⚙ 自动模型路由: 跳过冷却中候选 {skipped}", flush=True)
        return available
    if cooled:
        best = min(cooled, key=lambda c: float(c.get("_cooldown_remaining") or 0.0))
        wait_sec = min(float(best.get("_cooldown_remaining") or 0.0), _GATEWAY_COOLDOWN_WAIT_CAP_SEC)
        if wait_sec > 1:
            print(
                f"    ⚙ 自动模型路由: 所有候选都在冷却，等待 {int(wait_sec)}s 后再试 {_candidate_label(best)}，避免连续撞坏网关",
                flush=True,
            )
            time.sleep(wait_sec)
        else:
            print(f"    ⚙ 自动模型路由: 所有候选都在冷却，使用最快恢复的 {_candidate_label(best)}", flush=True)
        return [best]
    return candidates


def _enrich_usage(usage: dict | None, candidate: dict) -> dict:
    enriched = dict(usage or {})
    enriched["_used_model"] = str(candidate.get("model") or "")
    enriched["_used_endpoint"] = str(candidate.get("endpoint") or "")
    enriched["_used_base_url"] = str(candidate.get("base_url") or "")
    enriched["_candidate_index"] = int(candidate.get("candidate_index") or 0)
    return enriched


def _queue_key_for_candidate(candidate: dict) -> str:
    policy = _policy_for_candidate(candidate)
    if not policy.get("serial_queue"):
        return ""
    route = str(candidate.get("endpoint") or candidate.get("base_url") or "").strip().lower() or "default"
    return f"serial::{policy.get('kind') or 'generic'}::{route}"


def _candidate_queue_guard(candidate: dict, *, acquire_timeout_sec: int = 300):
    queue_key = _queue_key_for_candidate(candidate)
    if not queue_key:
        return nullcontext(), False
    lock = _MODEL_QUEUE_LOCKS.setdefault(queue_key, Lock())
    is_waiting = lock.locked()
    acquired = lock.acquire(timeout=max(1, int(acquire_timeout_sec or 300)))
    if not acquired:
        raise TimeoutError(f"排队超时：{_candidate_label(candidate)}")
    return _LockReleaseContext(lock), is_waiting


def _retry_loop_candidates(
    *,
    retries: int,
    candidates: list[dict],
    make_payload_fn,
    send_request_fn,
    should_retry_content_fn,
    short_retry_wait_factor: int = 10,
    attempt_prefix: str = "",
    max_wall_clock_sec: int = 600,
) -> tuple[str, float, dict]:
    if not candidates:
        raise RuntimeError("缺少可用候选模型")

    stage_key = str((candidates[0] or {}).get("stage") or "")
    candidates = _auto_route_candidates(stage_key, candidates)
    deadline = time.time() + max(1, int(max_wall_clock_sec or 600))
    per_candidate_retries = max(1, int(retries or 1))
    if os.environ.get("VIDAUDIT_AUTO_MODEL_ROUTER", "1").strip().lower() not in {"0", "false", "no", "off"}:
        configured_retries = max(1, int(os.environ.get("VIDAUDIT_AUTO_MODEL_RETRIES_PER_CANDIDATE", "8") or "8"))
        per_candidate_retries = max(3, per_candidate_retries, configured_retries)
    elif any(str(candidate.get("base_url") or candidate.get("endpoint") or "").lower().find("mcfan") >= 0 for candidate in candidates):
        per_candidate_retries = max(per_candidate_retries, 6)
    last_error: Exception | None = None

    for cand_idx, candidate in enumerate(candidates):
        payload = make_payload_fn(candidate)
        label = _candidate_label(candidate)
        if cand_idx > 0:
            print(f"    ⚠ 切换兜底候选：{label}", flush=True)

        for attempt in range(1, per_candidate_retries + 1):
            if time.time() > deadline:
                raise TimeoutError(f"重试循环总耗时超过 {max_wall_clock_sec}s，放弃")
            try:
                data, elapsed, usage = send_request_fn(candidate, payload, attempt=attempt)
                content = _extract_content(data)
                should_retry, reason = should_retry_content_fn(content)
                if should_retry and attempt < per_candidate_retries:
                    print(
                        f"    ⚠ {attempt_prefix}{label} attempt {attempt}/{per_candidate_retries}: {reason}，重试...",
                        flush=True,
                    )
                    _sleep_before_retry(short_retry_wait_factor * attempt, deadline=deadline)
                    continue
                if should_retry and cand_idx < len(candidates) - 1:
                    print(
                        f"    ⚠ {attempt_prefix}{label} attempt {attempt}/{per_candidate_retries}: {reason}，切换下一个兜底...",
                        flush=True,
                    )
                    _mark_candidate_failure(candidate, reason)
                    break
                if should_retry:
                    _mark_candidate_failure(candidate, reason)
                    raise RuntimeError(reason)
                _mark_candidate_success(candidate)
                return content, elapsed, usage
            except urllib.error.HTTPError as e:
                detail = _http_error_detail(e)
                error_text = f"{e} {detail}".strip()
                last_error = RuntimeError(error_text) if detail else e
                _mark_candidate_failure(candidate, error_text)
                is_rate_limit = (e.code == 429)
                print(
                    f"    ⚠ {attempt_prefix}{label} attempt {attempt}/{per_candidate_retries}: HTTP {e.code}{' (限流)' if is_rate_limit else ''}",
                    flush=True,
                )
                if _is_non_retryable_model_error(error_text):
                    print("      模型已下线或不可用，立即切换下一个候选...", flush=True)
                    if cand_idx < len(candidates) - 1:
                        break
                    raise RuntimeError(error_text) from e
                if _is_fast_fail_error(e) and attempt < per_candidate_retries:
                    wait = min(_GATEWAY_FAST_RETRY_BASE_SEC * attempt + random.uniform(0, 5), _GATEWAY_FAST_RETRY_CAP_SEC)
                    print(f"      网关瞬断，退避 {wait:.0f}s 后重试当前候选...", flush=True)
                    _sleep_before_retry(wait, deadline=deadline)
                    continue
                if _is_fast_fail_error(e) and cand_idx < len(candidates) - 1:
                    print("      快速熔断：网关类错误，切换下一个候选...", flush=True)
                    break
                if attempt < per_candidate_retries:
                    policy = _policy_for_candidate(candidate)
                    if policy.get("kind") == "zg" and e.code == 429:
                        base_wait = min(5 * attempt, 15)
                        wait = base_wait + random.uniform(0, max(1.0, base_wait * 0.2))
                    elif policy.get("kind") == "zg" and e.code == 503:
                        wait = 10 + random.uniform(0, 2)
                    else:
                        base_wait = (30 if is_rate_limit else 5) * (2 ** (attempt - 1))
                        wait = min(base_wait + random.uniform(0, base_wait * 0.3), 60 if is_rate_limit else 45)
                    print(f"      退避 {wait:.0f}s 后重试...", flush=True)
                    _sleep_before_retry(wait, deadline=deadline)
                    continue
                if cand_idx < len(candidates) - 1:
                    print("      当前候选已耗尽，准备切换下一个兜底...", flush=True)
                    break
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_error = e
                _mark_candidate_failure(candidate, e)
                print(
                    f"    ⚠ {attempt_prefix}{label} attempt {attempt}/{per_candidate_retries}: 网络/超时 {e}",
                    flush=True,
                )
                if _is_fast_fail_error(e) and attempt < per_candidate_retries:
                    wait = min(_GATEWAY_FAST_RETRY_BASE_SEC * attempt + random.uniform(0, 5), _GATEWAY_FAST_RETRY_CAP_SEC)
                    print(f"      网络瞬断，退避 {wait:.0f}s 后重试当前候选...", flush=True)
                    _sleep_before_retry(wait, deadline=deadline)
                    continue
                if _is_fast_fail_error(e) and cand_idx < len(candidates) - 1:
                    print("      快速熔断：网络/超时类错误，切换下一个候选...", flush=True)
                    break
                if attempt < per_candidate_retries:
                    policy = _policy_for_candidate(candidate)
                    if policy.get("kind") == "zg":
                        base_wait = min(5 * attempt, 15)
                        wait = base_wait + random.uniform(0, 2)
                    else:
                        wait = min(10 * (2 ** (attempt - 1)) + random.uniform(0, 5), 45)
                    print(f"      退避 {wait:.0f}s 后重试...", flush=True)
                    _sleep_before_retry(wait, deadline=deadline)
                    continue
                if cand_idx < len(candidates) - 1:
                    print("      当前候选已耗尽，准备切换下一个兜底...", flush=True)
                    break
                raise
            except Exception as e:
                last_error = e
                _mark_candidate_failure(candidate, e)
                print(
                    f"    ⚠ {attempt_prefix}{label} attempt {attempt}/{per_candidate_retries}: {e}",
                    flush=True,
                )
                if attempt < per_candidate_retries:
                    _sleep_before_retry(5 * attempt, deadline=deadline)
                    continue
                if cand_idx < len(candidates) - 1:
                    print("      当前候选已耗尽，准备切换下一个兜底...", flush=True)
                    break
                raise

    if last_error is not None:
        raise last_error
    raise RuntimeError("所有候选模型均调用失败")


def _stream_collect(req: urllib.request.Request, timeout: int, *, stall_sec: int | None = None) -> dict:
    """发送 stream=true 请求，逐行读取 SSE 拼接完整内容，返回与非流式兼容的 dict。

    除连接超时外，还会检测 chunk 间隔：如果连续 ``_CHUNK_STALL_SEC`` 秒
    没有收到有效数据行，主动断开并抛出 ``TimeoutError``，让上层重试逻辑接管。
    """
    _CHUNK_STALL_SEC = min(timeout, int(stall_sec or 120))

    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict = {}
    finish_reason = "stop"
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        last_data_time = time.time()
        for raw_line in resp:
            now = time.time()
            line = raw_line.decode("utf-8", errors="replace").rstrip("\n\r")
            if line.startswith("data: "):
                last_data_time = now
            elif not line.strip():
                if now - last_data_time > _CHUNK_STALL_SEC:
                    raise TimeoutError(
                        f"流式响应停滞超过 {_CHUNK_STALL_SEC}s，视为挂起"
                    )
                continue
            if not line.startswith("data: "):
                continue
            payload_str = line[6:].strip()
            if payload_str == "[DONE]":
                break
            try:
                chunk = json.loads(payload_str)
            except json.JSONDecodeError:
                continue
            choices = chunk.get("choices") or []
            if choices:
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    content_parts.append(delta["content"])
                if delta.get("reasoning_content"):
                    reasoning_parts.append(delta["reasoning_content"])
                fr = choices[0].get("finish_reason")
                if fr:
                    finish_reason = fr
            if chunk.get("usage"):
                usage = chunk["usage"]
    full_content = "".join(content_parts)
    full_reasoning = "".join(reasoning_parts)
    usage_basis = full_content or full_reasoning
    if not usage:
        usage = {
            "prompt_tokens": 0,
            "completion_tokens": max(1, len(usage_basis) // 3),
            "total_tokens": max(1, len(usage_basis) // 3),
        }
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": full_content,
                "reasoning_content": full_reasoning,
            },
            "finish_reason": finish_reason,
        }],
        "usage": usage,
    }


def _should_omit_temperature(model: str) -> bool:
    """cursor2api 免费模型（-F 后缀）temperature 不生效，其余来源正常传。"""
    m = _normalize_model_for_request(str(model or ""))
    return m.endswith("-F")


def _build_chat_payload(
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    max_tokens: int,
) -> bytes:
    _re = _reasoning_effort_for(model)
    effective_max = max(max_tokens, _free_model_min_tokens(model))
    if _re and _re != "none":
        effective_max = max(effective_max, 16000)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": effective_max,
    }
    reasoning_payload = _reasoning_payload_for(model)
    if reasoning_payload:
        payload["reasoning"] = reasoning_payload
    if _re:
        payload["reasoning_effort"] = _re
    if not _should_omit_temperature(model):
        payload["temperature"] = temperature
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _build_vision_payload(
    model: str,
    system_prompt: str,
    user_text: str,
    image_url: str,
    temperature: float,
    max_tokens: int,
) -> bytes:
    _re = _reasoning_effort_for(model)
    effective_max = max(max_tokens, _free_model_min_tokens(model))
    if _re and _re != "none":
        effective_max = max(effective_max, 16000)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": image_url}},
                {"type": "text", "text": user_text},
            ]},
        ],
        "max_tokens": effective_max,
    }
    reasoning_payload = _reasoning_payload_for(model)
    if reasoning_payload:
        payload["reasoning"] = reasoning_payload
    if _re:
        payload["reasoning_effort"] = _re
    if not _should_omit_temperature(model):
        payload["temperature"] = temperature
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _strip_reasoning_artifacts(text: str) -> str:
    cleaned = re.sub(r"(?is)<think\b[^>]*>.*?</think>", "", str(text or ""))
    cleaned = re.sub(
        r"(?is)<details\b[^>]*>\s*<summary\b[^>]*>\s*thinking\s*</summary>.*?</details>",
        "",
        cleaned,
    )
    return cleaned.strip()


def _extract_content(data: dict) -> str:
    msg = data.get("choices", [{}])[0].get("message", {})
    content = str(msg.get("content", "") or "")
    reasoning = str(msg.get("reasoning_content", "") or "")
    cleaned_content = _strip_reasoning_artifacts(content)
    if cleaned_content:
        return cleaned_content
    return _strip_reasoning_artifacts(reasoning)


def _retry_loop(
    *,
    retries: int,
    initial_model: str,
    make_payload_fn,
    send_request_fn,
    should_retry_content_fn,
    short_retry_wait_factor: int = 10,
    attempt_prefix: str = "",
    max_wall_clock_sec: int = 600,
) -> tuple[str, float, dict]:
    deadline = time.time() + max(1, int(max_wall_clock_sec or 600))
    failures = 0
    model = initial_model
    payload = make_payload_fn(model)
    total_retries = _effective_retry_budget(initial_model, retries)

    for attempt in range(1, total_retries + 1):
        if time.time() > deadline:
            raise TimeoutError(f"重试循环总耗时超过 {max_wall_clock_sec}s，放弃")
        try:
            data, elapsed, usage = send_request_fn(payload, attempt=attempt)
            content = _extract_content(data)

            should_retry, reason = should_retry_content_fn(content)
            if should_retry and attempt < total_retries:
                print(f"    ⚠ {attempt_prefix}attempt {attempt}/{total_retries}: {reason}，重试...", flush=True)
                failures += 1
                next_model, did_switch = _maybe_fallback_model(model, failures)
                if did_switch:
                    model = next_model
                    failures = 0
                payload = make_payload_fn(model)
                _sleep_before_retry(short_retry_wait_factor * attempt, deadline=deadline)
                continue

            return content, elapsed, usage

        except urllib.error.HTTPError as e:
            is_rate_limit = (e.code == 429)
            print(f"    ⚠ {attempt_prefix}attempt {attempt}/{total_retries}: HTTP {e.code}{' (限流)' if is_rate_limit else ''}", flush=True)
            failures += 1
            next_model, did_switch = _maybe_fallback_model(model, failures)
            if did_switch:
                model = next_model
                failures = 0
            payload = make_payload_fn(model)
            if attempt < total_retries:
                policy = get_llm_call_policy(model)
                if policy.get("kind") == "zg" and e.code == 429:
                    base_wait = min(5 * attempt, 15)
                    wait = base_wait + random.uniform(0, max(1.0, base_wait * 0.2))
                elif policy.get("kind") == "zg" and e.code == 503:
                    wait = 10 + random.uniform(0, 2)
                else:
                    base_wait = (30 if is_rate_limit else 5) * (2 ** (attempt - 1))
                    wait = min(base_wait + random.uniform(0, base_wait * 0.3), 60 if is_rate_limit else 45)
                print(f"      退避 {wait:.0f}s 后重试...", flush=True)
                _sleep_before_retry(wait, deadline=deadline)
            else:
                raise

        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print(f"    ⚠ {attempt_prefix}attempt {attempt}/{total_retries}: 网络/超时 {e}", flush=True)
            failures += 1
            next_model, did_switch = _maybe_fallback_model(model, failures)
            if did_switch:
                model = next_model
                failures = 0
            payload = make_payload_fn(model)
            if attempt < total_retries:
                policy = get_llm_call_policy(model)
                if policy.get("kind") == "zg":
                    base_wait = min(5 * attempt, 15)
                    wait = base_wait + random.uniform(0, 2)
                else:
                    wait = min(10 * (2 ** (attempt - 1)) + random.uniform(0, 5), 45)
                print(f"      退避 {wait:.0f}s 后重试...", flush=True)
                _sleep_before_retry(wait, deadline=deadline)
            else:
                raise

        except Exception as e:
            print(f"    ⚠ {attempt_prefix}attempt {attempt}/{total_retries}: {e}", flush=True)
            failures += 1
            next_model, did_switch = _maybe_fallback_model(model, failures)
            if did_switch:
                model = next_model
                failures = 0
            payload = make_payload_fn(model)
            if attempt < total_retries:
                _sleep_before_retry(5 * attempt, deadline=deadline)
            else:
                raise


# ── LLM 调用 ──


def llm_chat(
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 8192,
    temperature: float = 0.5,
    retries: int = 3,
    timeout: int = 300,
    base_url: str | None = None,
    api_key: str | None = None,
    min_result_len: int = 0,
    candidates: list[dict] | None = None,
    result_validator=None,
    allow_model_fallback: bool = True,
    request_observer=None,
    request_meta: dict | None = None,
) -> tuple[str, float, dict]:
    """调用 LLM chat completions，返回 (content, elapsed_sec, usage_dict)。
    min_result_len>0 时，若返回内容过短则自动重试。
    candidates 存在时，按候选链依次兜底；否则兼容旧单模型逻辑。
    allow_model_fallback=False 时，禁止在单模型调用里自动切到别的模型。
    """
    observer, resolved_request_meta = _resolve_request_context(request_observer, request_meta)
    candidate_chain = [c for c in (candidates or []) if isinstance(c, dict)]
    if not candidate_chain:
        candidate_chain = [
            {
                "model": model,
                "endpoint": "",
                "base_url": (base_url or get_llm_base_url()).rstrip('/'),
                "api_key": api_key or get_llm_api_key(),
                "candidate_index": 0,
            }
        ]
    timeout = normalize_llm_timeout(timeout, [str(c.get("model") or model) for c in candidate_chain])
    request_stage = str(resolved_request_meta.get("stage") or (candidate_chain[0] or {}).get("stage") or "")
    is_distill_request = request_stage in {"step_03_01_distill", "distill_compare_no_scoring"}
    if is_distill_request:
        timeout = max(timeout, int(os.environ.get("VIDAUDIT_DISTILL_LLM_TIMEOUT", "500") or "500"))

    def _make_payload(current_candidate: dict) -> bytes:
        request_model = _normalize_model_for_request(str(current_candidate.get("model") or model))
        return _build_chat_payload(
            request_model,
            system_prompt,
            user_prompt,
            temperature,
            max_tokens,
        )

    def _send(current_candidate: dict, payload: bytes, *, attempt: int = 1) -> tuple[dict, float, dict]:
        effective_url = str(current_candidate.get("base_url") or base_url or get_llm_base_url()).rstrip('/')
        effective_key = str(current_candidate.get("api_key") or api_key or get_llm_api_key())
        current_candidate = {
            **current_candidate,
            "base_url": effective_url,
            "api_key": effective_key,
        }
        url = f"{effective_url}/chat/completions"
        cur_model = str(current_candidate.get("model") or model).strip()
        policy = dict(_policy_for_candidate(current_candidate))
        if _force_stream_for_request_stage(request_stage):
            policy["force_stream"] = True
            policy["prefer_non_stream"] = False
            if request_stage == "step_00_05_scene_tag":
                stall_env = "VIDAUDIT_SCENE_TAG_STREAM_STALL_SEC"
            elif request_stage == "step_01_01_story":
                stall_env = "VIDAUDIT_STORY_STREAM_STALL_SEC"
            elif is_distill_request:
                stall_env = "VIDAUDIT_DISTILL_STREAM_STALL_SEC"
            else:
                stall_env = "VIDAUDIT_SCORING_STREAM_STALL_SEC"
            policy["stream_stall_cap"] = int(os.environ.get(stall_env, "240") or "240")
        force_stream = policy.get("force_stream")
        use_stream = bool(force_stream) if force_stream is not None else (not policy.get("prefer_non_stream", False))
        payload_obj = json.loads(payload)
        payload_obj["stream"] = use_stream
        payload = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
        mode_label = "流式" if use_stream else "非流式"
        request_record = _new_request_record(
            kind="chat",
            candidate=current_candidate,
            attempt=attempt,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            request_meta=resolved_request_meta,
        )
        request_record["url"] = url
        request_record["stream"] = use_stream
        _notify_request_observer(observer, request_record)
        print(f"    🔄 {mode_label}模式: {cur_model} | payload {len(payload)//1024}KB → {url}", flush=True)
        req = urllib.request.Request(url, data=payload, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {effective_key}",
        })
        queue_guard, is_waiting = _candidate_queue_guard(current_candidate, acquire_timeout_sec=timeout)
        if is_waiting:
            print(f"    ⏳ 排队等待：{_candidate_label(current_candidate)}", flush=True)
        start = time.time()
        try:
            with queue_guard:
                _wait_cooldown(current_candidate)
                if use_stream:
                    stall_cap = policy.get("stream_stall_cap") or 120
                    data = _stream_collect(req, timeout, stall_sec=stall_cap)
                else:
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - start
            content = _extract_content(data)
            usage = _enrich_usage(data.get("usage", {}), current_candidate)
            _notify_request_observer(
                observer,
                _finish_request_record(
                    request_record,
                    status="completed",
                    elapsed=elapsed,
                    response_text=content,
                    usage=usage,
                ),
            )
            return data, elapsed, usage
        except Exception as exc:
            elapsed = time.time() - start
            _notify_request_observer(
                observer,
                _finish_request_record(
                    request_record,
                    status="failed",
                    elapsed=elapsed,
                    error=str(exc),
                    usage=_enrich_usage({}, current_candidate),
                ),
            )
            raise

    def _should_retry(content: str) -> tuple[bool, str]:
        if not content:
            return True, "返回空内容"
        stripped = content.strip()
        if min_result_len > 0 and len(stripped) < min_result_len:
            return True, f"返回过短({len(stripped)}<{min_result_len})"
        if callable(result_validator):
            try:
                validate_reason = result_validator(stripped)
            except Exception as e:
                validate_reason = f"结果校验异常: {e}"
            if validate_reason:
                return True, str(validate_reason)
        return False, ""

    if candidates or not allow_model_fallback:
        return _retry_loop_candidates(
            retries=retries,
            candidates=candidate_chain,
            make_payload_fn=_make_payload,
            send_request_fn=_send,
            should_retry_content_fn=_should_retry,
            short_retry_wait_factor=3,
            attempt_prefix="",
            max_wall_clock_sec=timeout * 5,
        )

    return _retry_loop(
        retries=retries,
        initial_model=model,
        make_payload_fn=lambda current_model: _make_payload({"model": current_model}),
        send_request_fn=lambda payload, *, attempt=1: _send(candidate_chain[0], payload, attempt=attempt),
        should_retry_content_fn=_should_retry,
        short_retry_wait_factor=3,
        attempt_prefix="",
        max_wall_clock_sec=timeout * 3,
    )


def _download_image_as_data_url(image_url: str) -> str:
    """下载图片并转为 base64 data URL，兼容所有 LLM API。"""
    import base64
    req = urllib.request.Request(image_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    # 判断 content type
    ct = resp.headers.get("Content-Type", "image/jpeg")
    if "png" in ct:
        mime = "image/png"
    elif "webp" in ct:
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def llm_chat_vision(
    model: str,
    system_prompt: str,
    user_text: str,
    image_url: str,
    *,
    max_tokens: int = 3000,
    temperature: float = 0.5,
    retries: int = 3,
    timeout: int = 300,
    base_url: str | None = None,
    api_key: str | None = None,
    candidates: list[dict] | None = None,
    request_observer=None,
    request_meta: dict | None = None,
) -> tuple[str, float, dict]:
    """调用 LLM vision chat（图片+文字），返回 (content, elapsed_sec, usage_dict)。
    自动将外部图片 URL 下载转为 base64 data URL，兼容 kimi 等不支持外部 URL 的模型。
    candidates 存在时，按候选链依次兜底；否则兼容旧单模型逻辑。
    """
    observer, resolved_request_meta = _resolve_request_context(request_observer, request_meta)
    candidate_chain = [c for c in (candidates or []) if isinstance(c, dict)]
    if not candidate_chain:
        candidate_chain = [
            {
                "model": model,
                "endpoint": "",
                "base_url": (base_url or get_llm_base_url()).rstrip('/'),
                "api_key": api_key or get_llm_api_key(),
                "candidate_index": 0,
            }
        ]
    timeout = normalize_llm_timeout(timeout, [str(c.get("model") or model) for c in candidate_chain])

    prepared_image_url = image_url
    primary_base_url = str(candidate_chain[0].get("base_url") or base_url or get_llm_base_url()).rstrip('/')

    # 默认优先传远程图片 URL，避免把缩略图转 base64 后造成 90KB+ 大 payload，
    # mcfan 等网关对大 payload 容易出现 SSL EOF / Remote closed。
    allow_data_url = os.environ.get("VIDAUDIT_VISION_DATA_URL", "auto").strip().lower()
    use_data_url = allow_data_url in {"1", "true", "yes", "on"}
    if allow_data_url == "auto" and "mcfan" not in primary_base_url and "czyd" not in primary_base_url:
        use_data_url = True
    try:
        data_url_limit = int(os.environ.get("VIDAUDIT_VISION_DATA_URL_MAX_CHARS", "60000") or "60000")
    except Exception:
        data_url_limit = 60_000
    if not prepared_image_url.startswith("data:") and use_data_url:
        try:
            data_url = _download_image_as_data_url(prepared_image_url)
            if len(data_url) <= data_url_limit:
                prepared_image_url = data_url
            else:
                print(f"    ℹ️ 图片 data URL {len(data_url)//1024}KB 超过稳定阈值，改用原始URL", flush=True)
        except Exception as e:
            print(f"    ⚠ 图片下载失败，使用原始URL: {e}", flush=True)

    def _make_payload(current_candidate: dict) -> bytes:
        request_model = _normalize_model_for_request(str(current_candidate.get("model") or model))
        return _build_vision_payload(
            request_model,
            system_prompt,
            user_text,
            prepared_image_url,
            temperature,
            max_tokens,
        )

    def _send(current_candidate: dict, payload: bytes, *, attempt: int = 1) -> tuple[dict, float, dict]:
        effective_url = str(current_candidate.get("base_url") or base_url or get_llm_base_url()).rstrip('/')
        effective_key = str(current_candidate.get("api_key") or api_key or get_llm_api_key())
        current_candidate = {
            **current_candidate,
            "base_url": effective_url,
            "api_key": effective_key,
        }
        url = f"{effective_url}/chat/completions"
        cur_model = str(current_candidate.get("model") or model).strip()
        policy = _policy_for_candidate(current_candidate)
        force_stream = policy.get("force_stream")
        use_stream = bool(force_stream) if force_stream is not None else (not policy.get("prefer_non_stream", False))
        payload_obj = json.loads(payload)
        payload_obj["stream"] = use_stream
        payload = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
        mode_label = "流式" if use_stream else "非流式"
        request_record = _new_request_record(
            kind="vision",
            candidate=current_candidate,
            attempt=attempt,
            system_prompt=system_prompt,
            user_prompt=user_text,
            request_meta=resolved_request_meta,
            image_url=image_url,
        )
        request_record["url"] = url
        request_record["stream"] = use_stream
        _notify_request_observer(observer, request_record)
        print(f"    🔄 {mode_label}模式(vision): {cur_model} | payload {len(payload)//1024}KB → {url}", flush=True)
        req = urllib.request.Request(url, data=payload, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {effective_key}",
        })
        queue_guard, is_waiting = _candidate_queue_guard(current_candidate, acquire_timeout_sec=timeout)
        if is_waiting:
            print(f"    ⏳ 排队等待：{_candidate_label(current_candidate)}", flush=True)
        start = time.time()
        try:
            with queue_guard:
                _wait_cooldown(current_candidate)
                if use_stream:
                    stall_cap = policy.get("stream_stall_cap") or 120
                    data = _stream_collect(req, timeout, stall_sec=stall_cap)
                else:
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - start
            content = _extract_content(data)
            usage = _enrich_usage(data.get("usage", {}), current_candidate)
            _notify_request_observer(
                observer,
                _finish_request_record(
                    request_record,
                    status="completed",
                    elapsed=elapsed,
                    response_text=content,
                    usage=usage,
                ),
            )
            return data, elapsed, usage
        except Exception as exc:
            elapsed = time.time() - start
            _notify_request_observer(
                observer,
                _finish_request_record(
                    request_record,
                    status="failed",
                    elapsed=elapsed,
                    error=str(exc),
                    usage=_enrich_usage({}, current_candidate),
                ),
            )
            raise

    def _should_retry(content: str) -> tuple[bool, str]:
        if len(content) < 200:
            return True, f"返回过短({len(content)}字)"
        return False, ""

    if candidates:
        return _retry_loop_candidates(
            retries=retries,
            candidates=candidate_chain,
            make_payload_fn=_make_payload,
            send_request_fn=_send,
            should_retry_content_fn=_should_retry,
            short_retry_wait_factor=3,
            attempt_prefix="vision ",
            max_wall_clock_sec=timeout * 3,
        )

    return _retry_loop(
        retries=retries,
        initial_model=model,
        make_payload_fn=lambda current_model: _make_payload({"model": current_model}),
        send_request_fn=lambda payload, *, attempt=1: _send(candidate_chain[0], payload, attempt=attempt),
        should_retry_content_fn=_should_retry,
        short_retry_wait_factor=3,
        attempt_prefix="vision ",
        max_wall_clock_sec=timeout * 3,
    )

# ── 格式化 ──

def format_count(n) -> str:
    if n is None:
        return "未知"
    n = int(n)
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)

def format_duration(sec) -> str:
    if not sec:
        return "未知"
    sec = int(sec)
    if sec >= 3600:
        return f"{sec//3600}h{(sec%3600)//60:02d}m"
    return f"{sec//60}m{sec%60:02d}s"

# ── 提示词 ──

# 兼容旧调用名：内部仍可使用 _safe_read
_safe_read = safe_read_text

def load_prompt(step: str, model: str | None = None) -> str:
    """加载提示词，直接按 step 对应目录读取。"""
    step_dir = PROMPT_BASE / step
    common = _safe_read(step_dir / "common.md")
    if model:
        model_file = step_dir / f"{model}.md"
        if not model_file.exists():
            m_lower = model.lower()
            for f in step_dir.glob("*.md"):
                if f.stem != "common" and f.stem != "distiller" and m_lower.startswith(f.stem.lower()):
                    model_file = f
                    break
        model_text = _safe_read(model_file)
        if model_text and common:
            return render_template(model_text, {"common": common})
        if model_text:
            return model_text
    distiller = _safe_read(step_dir / "distiller.md")
    if distiller:
        return distiller
    if common:
        return common
    raise RuntimeError(f"缺少提示词: {step_dir}")


# ── 封面提示词路由 ──

_COVER_PROMPT_FILES: dict[str, str] = {
    "minecraft": "analyst_minecraft.md",
    "roblox": "analyst_roblox.md",
    "generic": "analyst_generic_v10.md",
}

_COVER_PROMPT_DELTA_FILES: dict[str, dict[str, str]] = {
    "v10_5": {
        "minecraft": "analyst_minecraft_v10_5.md",
        "roblox": "analyst_roblox_v10_5.md",
        "generic": "analyst_generic_v10_5.md",
    },
}

_COVER_STAGE_PROMPT_FILES: dict[str, dict[str, str]] = {
    "diagnosis": {
        "minecraft": "diagnosis_minecraft_v11.md",
        "roblox": "diagnosis_roblox_v11.md",
        "generic": "diagnosis_generic_v11.md",
    },
    "scoring": {
        "minecraft": "scoring_minecraft_v11.md",
        "roblox": "scoring_roblox_v11.md",
        "generic": "scoring_generic_v11.md",
    },
}

_MINECRAFT_KWS = (
    "minecraft", "我的世界", "苦力怕", "凋灵", "守卫者", "末影", "红石",
    "creeper", "wither", "warden", "enderman", "ender", "nether", "redstone",
)

_ROBLOX_KWS = (
    "roblox", "罗布乐思", "robux", "obby", "brookhaven", "blox fruits",
    "adopt me", "dress to impress", "pet simulator", "doors",
)


def _hits(text: str, keywords: tuple[str, ...]) -> int:
    return sum(1 for k in keywords if k in text)


def detect_cover_prompt_profile(title: str, meta: dict | None = None) -> str:
    """根据标题/元数据做轻量路由：minecraft / roblox / generic。"""
    m = meta or {}
    parts = [
        title,
        m.get("title", ""),
        m.get("channel", ""),
        m.get("uploader", ""),
        m.get("categories", ""),
    ]
    text = " ".join(str(x) for x in parts if x).lower()

    mc_hits = _hits(text, _MINECRAFT_KWS)
    rb_hits = _hits(text, _ROBLOX_KWS)

    if rb_hits == 0 and mc_hits == 0:
        return "generic"
    if rb_hits > mc_hits:
        return "roblox"
    if mc_hits > rb_hits:
        return "minecraft"

    # 平票时优先显式品牌词
    if "roblox" in text or "罗布乐思" in text:
        return "roblox"
    if "minecraft" in text or "我的世界" in text:
        return "minecraft"
    return "generic"


def _resolve_cover_profile_candidates(profile: str | None = None) -> list[str]:
    profile_norm = (profile or "generic").strip().lower()
    if profile_norm not in _COVER_PROMPT_FILES:
        profile_norm = "generic"
    candidates = [profile_norm]
    if profile_norm != "generic":
        candidates.append("generic")
    return candidates


def _load_cover_base_prompt(profile: str | None = None) -> tuple[str, str]:
    cover_dir = PROMPT_BASE / "cover"
    candidates: list[Path] = []
    for profile_norm in _resolve_cover_profile_candidates(profile):
        candidates.append(cover_dir / _COVER_PROMPT_FILES[profile_norm])
    candidates.append(cover_dir / "analyst.md")

    for p in candidates:
        text = _safe_read(p).strip()
        if text:
            return text, p.stem

    tried = " | ".join(str(p) for p in candidates)
    raise RuntimeError(f"缺少封面提示词（尝试过：{tried}）")


def load_cover_prompt_by_profile(
    profile: str | None = None,
    cover_mode: str | None = None,
    stage: str | None = None,
) -> tuple[str, str]:
    """按 profile、版本、阶段读取封面提示词，返回 (prompt_text, prompt_name)。"""
    cover_dir = PROMPT_BASE / "cover"
    cover_mode_norm = normalize_cover_mode(cover_mode, default_mode="v10", strict=False)
    if cover_mode_norm == "compare":
        cover_mode_norm = "v10"
    profile_candidates = _resolve_cover_profile_candidates(profile)

    if cover_mode_norm in {"v11a", "v11b"}:
        stage_norm = (stage or "scoring").strip().lower()
        if stage_norm not in _COVER_STAGE_PROMPT_FILES:
            raise RuntimeError(f"未知的封面 v11 阶段: {stage_norm}")
        stage_map = _COVER_STAGE_PROMPT_FILES[stage_norm]
        for profile_norm in profile_candidates:
            prompt_file = stage_map.get(profile_norm)
            if not prompt_file:
                continue
            p = cover_dir / prompt_file
            text = _safe_read(p).strip()
            if text:
                return text, p.stem
        tried = " | ".join(str(cover_dir / stage_map[p]) for p in profile_candidates if stage_map.get(p))
        raise RuntimeError(f"缺少封面 v11 提示词（阶段={stage_norm}，尝试过：{tried}）")

    base_text, base_name = _load_cover_base_prompt(profile)
    if cover_mode_norm == "v10":
        return base_text, base_name

    delta_candidates: list[Path] = []
    delta_map = _COVER_PROMPT_DELTA_FILES.get(cover_mode_norm, {})
    for profile_norm in profile_candidates:
        delta_file = delta_map.get(profile_norm)
        if delta_file:
            delta_candidates.append(cover_dir / delta_file)

    for p in delta_candidates:
        text = _safe_read(p).strip()
        if text:
            return f"{base_text.rstrip()}\n\n{text}\n", p.stem

    return base_text, base_name


def resolve_cover_prompt_for_video(
    title: str,
    meta: dict | None = None,
    cover_mode: str | None = None,
    stage: str | None = None,
) -> tuple[str, str, str]:
    """返回 (prompt_text, detected_profile, prompt_name)。"""
    profile = detect_cover_prompt_profile(title, meta)
    prompt_text, prompt_name = load_cover_prompt_by_profile(profile, cover_mode=cover_mode, stage=stage)
    return prompt_text, profile, prompt_name


# ── 元数据 / 字幕 ──

def load_metadata(vid: str) -> dict:
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    return {}

def load_title(vid: str) -> str:
    title_path = CACHE_DIR / f"{vid}.title"
    if title_path.exists():
        return title_path.read_text(encoding="utf-8").strip()
    meta = load_metadata(vid)
    return meta.get("title", vid)

def estimate_duration(sub_text: str) -> int:
    last_sec = 0
    for m in re.finditer(r'\[(\d{1,3}):(\d{2})\]', sub_text):
        mins, secs = int(m.group(1)), int(m.group(2))
        t = mins * 60 + secs
        if t > last_sec:
            last_sec = t
    return last_sec + 10 if last_sec > 0 else 0

def get_hook_deadline(duration_sec: int) -> int:
    if duration_sec <= 0:
        return 30
    mins = duration_sec / 60
    if mins <= 2: return 3
    if mins <= 5: return 15
    if mins <= 10: return 30
    return 45

def get_rhythm_tolerance(duration_sec: int) -> str:
    if duration_sec <= 0:
        return "中等（默认）"
    mins = duration_sec / 60
    if mins <= 3:
        return "极低（每秒都要有事发生）"
    if mins <= 8:
        return "低（超过30秒没刺激就会走人）"
    if mins <= 15:
        return "中等（可以有1-2分钟的铺垫，但必须有回报）"
    return "较高（观众愿意等，但超过3分钟没高光也会走）"

# ── Step1/Step2 输出解析 ──

def parse_step_outputs(path: Path, sep_len: int = 70) -> dict[tuple[str, str], str]:
    """解析 Step1/Step2 输出文件，返回 {(vid, model): content}。"""
    text = path.read_text(encoding="utf-8")
    blocks = text.split('=' * sep_len)
    outputs: dict[tuple[str, str], str] = {}
    for block in blocks:
        vm = re.search(r'\(`([^`]+)`\)', block)
        if not vm:
            continue
        vid = vm.group(1)
        # Step1 格式: — model_name
        mm = re.search(r'—\s*(\S+)\s*$', block[:400], re.M)
        if not mm:
            # Step2 格式: S1:xxx → S2:model
            mm2 = re.search(r'S2:(\S+)', block[:400])
            if mm2:
                mm = mm2
        if not mm:
            continue
        model = mm.group(1)
        # 跳过标题/元信息行，取正文
        lines = block.strip().split('\n')
        content_lines = []
        skip = True
        for line in lines:
            if skip and (line.startswith('#') or line.startswith('>') or line.startswith('## 字幕来源') or not line.strip()):
                if line.startswith('## 字幕来源'):
                    # 跳过字幕来源块（3行）
                    continue
                continue
            if skip and line.startswith('- 模式:') or line.startswith('- 来源:') or line.startswith('- 文件:'):
                continue
            skip = False
            content_lines.append(line)
        outputs[(vid, model)] = '\n'.join(content_lines).strip()
    return outputs
