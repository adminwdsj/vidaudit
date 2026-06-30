#!/usr/bin/env python3
"""轻量静态文件服务器，支持设置保存、提示词管理、Pipeline 控制与任务状态接口。"""
import base64
import builtins
import hashlib
import hmac
import json
import os
import queue
import secrets
import subprocess
import threading
import time
import urllib.parse
import urllib.request as ureq
import uuid
from datetime import date, datetime, timezone
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ingest import ingest_one
from lib.common_utils import (
    BASE_DIR,
    CACHE_DIR as DEFAULT_CACHE_DIR,
    atomic_write_json,
    extract_comment_json,
    extract_vid,
    load_env_value,
    resolve_path_env,
)
from pipeline import DEFAULT_COVER_MODE, DEFAULT_VIDEOS, normalize_cover_mode, run_pipeline, reload_model_config

REPORTS_WEB_DIR = BASE_DIR / "audit-web-astro" / "public" / "reports"
ASTRO_DIST_DIR = BASE_DIR / "audit-web-astro" / "dist"


def _resolve_path_env(env_name: str, default: Path) -> Path:
    return resolve_path_env(env_name, default)


def _resolve_web_dir() -> Path:
    explicit = os.environ.get("STATIC_WEB_DIR", "").strip()
    if explicit:
        return _resolve_path_env("STATIC_WEB_DIR", ASTRO_DIST_DIR)

    return ASTRO_DIST_DIR


PORT = int(os.environ.get("PORT", 4100))
WEB_DIR = _resolve_web_dir()
REPORTS_DIR = _resolve_path_env("REPORTS_DIR", REPORTS_WEB_DIR)
SETTINGS_FILE = _resolve_path_env("MODEL_SETTINGS_FILE", BASE_DIR / "model-settings.json")
CACHE_DIR = _resolve_path_env("VIDAUDIT_CACHE_DIR", DEFAULT_CACHE_DIR)
PROMPTS_DIR = BASE_DIR / "prompts"
TASKS_FILE = CACHE_DIR / "tasks.json"
TASK_REQUESTS_DIR = CACHE_DIR / "task_requests"
BENCH50_ARCHIVE_SOURCES = [
    {
        "path": (BASE_DIR.parent / "docs" / ".sub_cache_v1_archive" / "cover_bench50_results.json").resolve(),
        "source_type": "bench50_cover_archive",
        "task_type": "video",
    },
    {
        "path": (BASE_DIR.parent / "docs" / ".sub_cache_v1_archive" / "step3_bench50_results.json").resolve(),
        "source_type": "bench50_step3_archive",
        "task_type": "video",
    },
]
TASK_LOG_LIMIT = 200
YT_DLP_CHECK_PATH = CACHE_DIR / "yt_dlp_version_check.json"
PYPI_YT_DLP_URL = "https://pypi.org/pypi/yt-dlp/json"
YT_DLP_CHECK_INTERVAL_SEC = 24 * 60 * 60
AUTH_TOKEN = load_env_value("AUDIT_BEARER_TOKEN")
ADMIN_PASSWORD = load_env_value("AUDIT_ADMIN_PASSWORD")
SESSION_SECRET = load_env_value("AUDIT_SESSION_SECRET")
SESSION_COOKIE_NAME = "vidaudit_session"
SESSION_MAX_AGE = max(300, int(os.environ.get("AUDIT_SESSION_MAX_AGE", "604800") or "604800"))
SESSION_SECURE_COOKIE = os.environ.get("AUDIT_SESSION_SECURE", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
ALLOW_UNVERIFIED_MODEL_SAVE = os.environ.get("ALLOW_UNVERIFIED_MODEL_SAVE", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
BLOCKED_MODELS = {
    "Gemini-CS-46",
}
MANUAL_ALLOWED_MODELS = {
    "Claude-S-46",
    "claude-s46-free",
    "gemini-3-free",
}
_NO_CHANGE = object()

# Pipeline 运行状态（保留给现有 pipeline-run / pipeline-logs 使用）
TASK_WORKER_CONCURRENCY = 2

_frontend_sync_lock = threading.Lock()
_log_buffer = []
_log_lock = threading.Lock()
_task_log_context = threading.local()
_task_print_install_lock = threading.Lock()
_task_print_proxy_installed = False
_ORIGINAL_PRINT = builtins.print

# 任务状态（提交即见 + 实时进度）
_TASK_STATUSES = {"queued", "running", "completed", "failed"}
_TASK_TYPES = {"text", "video"}
_task_lock = threading.Lock()
_task_loaded = False
_tasks = []  # list[dict]
_task_map = {}  # task_id -> dict
_task_queue = queue.Queue()
_pending_task_ids: set[str] = set()
_pending_enqueue_lock = threading.Lock()
_task_workers = []
_task_worker_seq = 0
_task_worker_lock = threading.Lock()
_task_subscribers = set()  # set[queue.Queue]
_task_subscribers_lock = threading.Lock()
_task_requests_store_lock = threading.Lock()
_ytdlp_watchdog_lock = threading.Lock()
_ytdlp_watchdog_thread = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))


def _get_session_signing_key() -> str:
    return SESSION_SECRET or AUTH_TOKEN or ""


def _is_session_auth_enabled() -> bool:
    return bool(ADMIN_PASSWORD and _get_session_signing_key())


def _build_session_payload(expires_at: int) -> str:
    return json.dumps({"exp": int(expires_at)}, separators=(",", ":"), ensure_ascii=False)


def _sign_session_payload(payload: str) -> str:
    key = _get_session_signing_key().encode("utf-8")
    return _b64url_encode(hmac.new(key, payload.encode("utf-8"), hashlib.sha256).digest())


def _make_session_token(*, now_ts: int | None = None) -> str:
    current_ts = int(now_ts if now_ts is not None else time.time())
    payload = _build_session_payload(current_ts + SESSION_MAX_AGE)
    encoded_payload = _b64url_encode(payload.encode("utf-8"))
    signature = _sign_session_payload(payload)
    return f"{encoded_payload}.{signature}"


def _parse_session_token(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    encoded_payload, signature = token.split(".", 1)
    if not encoded_payload or not signature:
        return None
    try:
        payload = _b64url_decode(encoded_payload).decode("utf-8")
    except Exception:
        return None
    expected_signature = _sign_session_payload(payload)
    if not secrets.compare_digest(signature, expected_signature):
        return None
    try:
        data = json.loads(payload)
    except Exception:
        return None
    expires_at = int(data.get("exp") or 0)
    if expires_at <= int(time.time()):
        return None
    return {"exp": expires_at}


def _json_clone(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


def _load_ytdlp_check_state() -> dict:
    if not YT_DLP_CHECK_PATH.exists():
        return {}
    try:
        payload = json.loads(YT_DLP_CHECK_PATH.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _save_ytdlp_check_state(state: dict) -> None:
    atomic_write_json(YT_DLP_CHECK_PATH, state if isinstance(state, dict) else {})


def _get_local_ytdlp_version() -> str:
    try:
        proc = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True, timeout=20, check=False)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""
    if proc.returncode != 0:
        return ""
    return str(proc.stdout or "").strip()


def _get_latest_ytdlp_version() -> str:
    with ureq.urlopen(PYPI_YT_DLP_URL, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    info = payload.get("info") if isinstance(payload, dict) else {}
    return str((info or {}).get("version") or "").strip()


def maybe_check_ytdlp_update_once_per_day() -> dict:
    today = date.today().isoformat()
    state = _load_ytdlp_check_state()
    if state.get("checked_on") == today:
        return state

    local_version = _get_local_ytdlp_version()
    latest_version = ""
    error = ""
    try:
        latest_version = _get_latest_ytdlp_version()
    except Exception as exc:
        error = str(exc)

    update_available = bool(local_version and latest_version and local_version != latest_version)
    next_state = {
        **state,
        "checked_on": today,
        "checked_at": _now_iso(),
        "local_version": local_version,
        "latest_version": latest_version,
        "update_available": update_available,
        "error": error,
    }
    _save_ytdlp_check_state(next_state)

    if local_version and latest_version:
        if update_available:
            print(f"⚠️ yt-dlp 可更新：当前 {local_version}，最新 {latest_version}", flush=True)
        else:
            print(f"ℹ️ yt-dlp 已是最新版本：{local_version}", flush=True)
    elif local_version:
        print(f"ℹ️ yt-dlp 当前版本：{local_version}（本次未拿到最新版信息）", flush=True)
    else:
        print("⚠️ 未检测到可用的 yt-dlp 命令", flush=True)

    if error:
        print(f"⚠️ yt-dlp 更新检查失败：{error}", flush=True)
    return next_state


def _ytdlp_version_watchdog_loop() -> None:
    while True:
        try:
            maybe_check_ytdlp_update_once_per_day()
        except Exception as exc:
            print(f"⚠️ yt-dlp 日检线程异常：{exc}", flush=True)
        time.sleep(YT_DLP_CHECK_INTERVAL_SEC)


def _ensure_ytdlp_watchdog() -> None:
    global _ytdlp_watchdog_thread
    with _ytdlp_watchdog_lock:
        if _ytdlp_watchdog_thread is not None and _ytdlp_watchdog_thread.is_alive():
            return
        worker = threading.Thread(target=_ytdlp_version_watchdog_loop, name="ytdlp-version-watchdog", daemon=True)
        _ytdlp_watchdog_thread = worker
        worker.start()


def _append_pipeline_log(line: str):
    with _log_lock:
        _log_buffer.append(line)


def _set_current_task_log_id(task_id: str | None) -> None:
    _task_log_context.task_id = str(task_id or "").strip()


def _get_current_task_log_id() -> str:
    return str(getattr(_task_log_context, "task_id", "") or "").strip()


def _install_task_print_proxy() -> None:
    global _task_print_proxy_installed
    if _task_print_proxy_installed:
        return
    with _task_print_install_lock:
        if _task_print_proxy_installed:
            return

        def _task_aware_print(*args, **kwargs):
            sep = kwargs.get("sep", " ")
            end = kwargs.get("end", "\n")
            text = sep.join(str(arg) for arg in args)
            if end and end != "\n":
                text += end
            _ORIGINAL_PRINT(*args, **kwargs)
            task_id = _get_current_task_log_id()
            if not task_id or not text.strip():
                return
            _append_pipeline_log(text)
            _append_task_log(task_id, text)

        builtins.print = _task_aware_print
        _task_print_proxy_installed = True


def _clip_task_logs(logs) -> list[str]:
    items = [str(x) for x in (logs or []) if str(x).strip()]
    if len(items) <= TASK_LOG_LIMIT:
        return items
    return items[-TASK_LOG_LIMIT:]


def _append_task_log(task_id: str, line: str) -> None:
    text = str(line or "").strip()
    if not text:
        return
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        if not task:
            return
        logs = list(task.get("logs") or [])
        logs.append(text)
        task["logs"] = _clip_task_logs(logs)
        task["updated_at"] = _now_iso()
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)


def _is_frontend_sync_issue(message: str) -> bool:
    text = str(message or "")
    if not text:
        return False
    markers = [
        "build_frontend_assets",
        "同步后未找到报告",
        "同步后报告为空",
        "同步后缺少摘要",
        "同步后缺少元数据",
        "同步后缺少封面阶段结果",
    ]
    return any(marker in text for marker in markers)


def _list_task_logs_public(logs) -> list[str]:
    return [str(x) for x in (logs or []) if str(x).strip()]


def _build_task_artifact_summary(task: dict) -> dict:
    vid = str(task.get("vid") or "").strip()
    if not vid:
        return {}

    def _exists(path: Path) -> bool:
        try:
            return path.exists() and path.stat().st_size > 0
        except Exception:
            return False

    report_path = CACHE_DIR / f"{vid}.report.md"
    report_summary_path = CACHE_DIR / f"{vid}.report_summary.json"
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    pipeline_metrics_path = CACHE_DIR / f"{vid}.pipeline_metrics.json"
    translation_metrics_path = CACHE_DIR / f"{vid}.translation_metrics.json"
    stage_results = sorted(CACHE_DIR.glob(f"{vid}.*.md"))
    stage_result_entries = []
    for path in stage_results:
        name = path.name
        if name.endswith(".report.md"):
            continue
        suffix = name[len(vid) + 1 : -3]
        if not suffix:
            continue
        stage_result_entries.append({
            "stage": suffix,
            "path": f"/reports/{name}",
            "size": path.stat().st_size if path.exists() else 0,
        })

    return {
        "report_ready": _exists(report_path),
        "summary_ready": _exists(report_summary_path),
        "meta_ready": _exists(meta_path),
        "pipeline_metrics_ready": _exists(pipeline_metrics_path),
        "translation_metrics_ready": _exists(translation_metrics_path),
        "stage_results": stage_result_entries,
    }


def _is_task_artifact_incomplete(task_type: str, artifact_summary: dict | None) -> bool:
    summary = artifact_summary or {}
    required = [
        bool(summary.get("report_ready")),
        bool(summary.get("summary_ready")),
        bool(summary.get("meta_ready")),
    ]
    if not all(required):
        return True
    if str(task_type or "video") == "video":
        stages = {
            str(item.get("stage") or "")
            for item in (summary.get("stage_results") or [])
            if isinstance(item, dict)
        }
        if "step-01-03-cover" not in stages:
            return True
    return False


def _normalize_request_summary(summary: dict | None = None) -> dict:
    src = summary if isinstance(summary, dict) else {}
    normalized = {}
    for key in ("total", "running", "completed", "failed"):
        try:
            normalized[key] = max(0, int(src.get(key) or 0))
        except Exception:
            normalized[key] = 0
    return normalized


def _summarize_task_requests(requests) -> dict:
    summary = _normalize_request_summary()
    for item in requests or []:
        if not isinstance(item, dict):
            continue
        summary["total"] += 1
        status = str(item.get("status") or "").strip().lower()
        if status in {"running", "completed", "failed"}:
            summary[status] += 1
    return summary


def _task_requests_path(task_id: str) -> Path:
    return TASK_REQUESTS_DIR / f"{task_id}.json"


def _empty_task_requests_payload(task_id: str, task: dict | None = None) -> dict:
    task = task if isinstance(task, dict) else {}
    return {
        "task_id": str(task_id or ""),
        "vid": str(task.get("vid") or ""),
        "title": str(task.get("title") or ""),
        "type": str(task.get("type") or ""),
        "updated_at": "",
        "summary": _normalize_request_summary(),
        "requests": [],
    }


def _load_task_requests_locked(task_id: str, task: dict | None = None) -> dict:
    base = _empty_task_requests_payload(task_id, task)
    path = _task_requests_path(task_id)
    if not path.exists():
        return base
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return base
    if not isinstance(raw, dict):
        return base
    requests = [dict(item) for item in (raw.get("requests") or []) if isinstance(item, dict)]
    base["vid"] = str(raw.get("vid") or base.get("vid") or "")
    base["title"] = str(raw.get("title") or base.get("title") or "")
    base["type"] = str(raw.get("type") or base.get("type") or "")
    base["updated_at"] = str(raw.get("updated_at") or "")
    base["requests"] = requests
    base["summary"] = _summarize_task_requests(requests)
    return base


def _save_task_requests_locked(task_id: str, payload: dict) -> dict:
    requests = [dict(item) for item in (payload.get("requests") or []) if isinstance(item, dict)]
    normalized = {
        "task_id": str(task_id or payload.get("task_id") or ""),
        "vid": str(payload.get("vid") or ""),
        "title": str(payload.get("title") or ""),
        "type": str(payload.get("type") or ""),
        "updated_at": str(payload.get("updated_at") or ""),
        "summary": _summarize_task_requests(requests),
        "requests": requests,
    }
    atomic_write_json(_task_requests_path(task_id), normalized)
    return normalized


def _apply_request_summary_to_task_locked(task: dict, summary: dict | None = None, *, updated_at: str = "") -> None:
    task["request_summary"] = _normalize_request_summary(summary)
    task["last_request_at"] = str(updated_at or "")


def _update_task_request_summary(task_id: str, summary: dict | None = None, *, updated_at: str = "") -> dict | None:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        if not task:
            return None
        _apply_request_summary_to_task_locked(task, summary, updated_at=updated_at)
        task.update(_build_task_public_fields(task))
        task["updated_at"] = _now_iso()
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    return snap


def _reset_task_requests(task_id: str, task: dict | None = None) -> dict:
    with _task_requests_store_lock:
        payload = _save_task_requests_locked(task_id, _empty_task_requests_payload(task_id, task))
    _update_task_request_summary(task_id, payload.get("summary"), updated_at="")
    return payload


def _record_task_request(task_id: str, request_payload: dict, *, task: dict | None = None) -> dict | None:
    if not isinstance(request_payload, dict):
        return None
    request_id = str(request_payload.get("request_id") or "").strip()
    if not request_id:
        return None
    with _task_requests_store_lock:
        payload = _load_task_requests_locked(task_id, task)
        requests = list(payload.get("requests") or [])
        record = _json_clone(request_payload)
        idx = next(
            (i for i, item in enumerate(requests) if str(item.get("request_id") or "").strip() == request_id),
            -1,
        )
        if idx >= 0:
            merged = dict(requests[idx])
            merged.update(record)
            requests[idx] = merged
        else:
            requests.append(record)
        payload["requests"] = requests
        payload["updated_at"] = str(
            record.get("updated_at")
            or record.get("finished_at")
            or record.get("started_at")
            or _now_iso()
        )
        if isinstance(task, dict):
            payload["vid"] = str(task.get("vid") or payload.get("vid") or "")
            payload["title"] = str(task.get("title") or payload.get("title") or "")
            payload["type"] = str(task.get("type") or payload.get("type") or "")
        payload = _save_task_requests_locked(task_id, payload)
    _update_task_request_summary(task_id, payload.get("summary"), updated_at=str(payload.get("updated_at") or ""))
    return payload


def _get_task_requests(task_id: str, task: dict | None = None) -> dict:
    with _task_requests_store_lock:
        return _load_task_requests_locked(task_id, task)


def _task_can_retry_pipeline(task: dict) -> bool:
    """是否允许对同一任务重新跑完整管线（不新增任务 ID）。"""
    status = str(task.get("status") or "")
    if status in ("queued", "running"):
        return False
    vid = str(task.get("vid") or "").strip()
    if not vid or vid == "—":
        return False
    if status == "failed":
        return True
    if status == "completed" and _is_task_artifact_incomplete(
        str(task.get("type") or "video"),
        task.get("artifact_summary") or _build_task_artifact_summary(task),
    ):
        return True
    return False


def _build_task_public_fields(task: dict) -> dict:
    if not task:
        return {}
    status = str(task.get("status") or "queued")
    error = str(task.get("error") or "")
    stage = str(task.get("stage") or "")
    progress = int(task.get("progress", 0) or 0)
    task_type = str(task.get("type") or "video")
    artifact_summary = task.get("artifact_summary") or _build_task_artifact_summary(task)
    artifact_incomplete = _is_task_artifact_incomplete(task_type, artifact_summary)
    request_summary = _normalize_request_summary(task.get("request_summary"))
    # 仅「同步/构建产物」类失败才适合只重试同步；缓存里缺摘要/封面时必须重跑管线。
    can_retry_sync = bool(status == "failed" and error.strip() and _is_frontend_sync_issue(error))
    can_retry_pipeline = _task_can_retry_pipeline(task)
    return {
        "status": status,
        "stage": stage,
        "progress": progress,
        "failed_stage": str(task.get("failed_stage") or ""),
        "artifact_summary": artifact_summary,
        "artifact_incomplete": artifact_incomplete,
        "request_summary": request_summary,
        "last_request_at": str(task.get("last_request_at") or ""),
        "has_request_details": bool(request_summary.get("total", 0)),
        "can_retry_sync": can_retry_sync,
        "can_retry_pipeline": can_retry_pipeline,
    }


def _persist_tasks_locked() -> None:
    payload = []
    for task in _tasks:
        item = dict(task)
        item["logs"] = _clip_task_logs(item.get("logs") or [])
        payload.append(item)
    atomic_write_json(TASKS_FILE, payload)


def _resolve_submission_cover_mode(_requested_cover_mode) -> str:
    return DEFAULT_COVER_MODE


def _is_public_prompt_file(path: Path) -> bool:
    rel = path.relative_to(PROMPTS_DIR).as_posix()
    if rel == "README.md":
        return False
    if "/_archive/" in rel or "/_archived/" in rel or rel.startswith("_archive/") or rel.startswith("_archived/"):
        return False
    if rel == "step-01-03-cover/common.md":
        return False
    if rel == "cover/analyst_generic_v9.md":
        return False
    if rel == "cover/training_analysis.md":
        return False
    return path.suffix == ".md"


def _iter_public_prompt_files() -> list[Path]:
    files = [path for path in PROMPTS_DIR.rglob("*.md") if _is_public_prompt_file(path)]
    return sorted({path.resolve(): path for path in files}.values(), key=lambda p: p.relative_to(PROMPTS_DIR).as_posix())


def _load_bench50_archive_items() -> list[dict]:
    items: list[dict] = []
    for source in BENCH50_ARCHIVE_SOURCES:
        path = source["path"]
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            continue
        for row in results:
            if not isinstance(row, dict):
                continue
            vid = str(row.get("vid") or "").strip()
            if not vid:
                continue
            title = str(row.get("title") or vid).strip() or vid
            items.append(
                {
                    "vid": vid,
                    "title": title,
                    "status": str(row.get("status") or "").strip().upper(),
                    "source_type": str(source.get("source_type") or "bench50_archive"),
                    "task_type": str(source.get("task_type") or "video"),
                }
            )
    return items


def _load_current_report_list_items() -> list[dict]:
    manifest_path = REPORTS_DIR / "manifest.json"
    if not manifest_path.exists():
        return []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    rows = payload.get("videos") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []

    items: list[dict] = []
    seen_vids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        vid = str(row.get("vid") or "").strip()
        if not vid or vid in seen_vids:
            continue
        report_path = REPORTS_DIR / f"{vid}.report.md"
        if not report_path.exists():
            continue

        content_kind = str(row.get("content_kind") or "").strip().lower()
        task_type = "text" if content_kind == "text" or vid.startswith("txt_") else "video"
        title = str(row.get("title_zh") or row.get("title") or vid).strip() or vid
        source_type = str(row.get("source_type") or ("paste" if task_type == "text" else "manifest_rerun")).strip()
        task_kind = str(row.get("task_kind") or "business").strip() or "business"
        visibility = str(row.get("visibility") or "default").strip() or "default"
        created_by = str(row.get("created_by") or "ops_bulk_rerun").strip() or "ops_bulk_rerun"
        items.append(
            {
                "vid": vid,
                "title": title,
                "task_type": task_type,
                "source_type": source_type,
                "task_kind": task_kind,
                "visibility": visibility,
                "created_by": created_by,
            }
        )
        seen_vids.add(vid)
    return items


def _bulk_rerun_current_list() -> dict:
    items = _load_current_report_list_items()
    if not items:
        return {"created": 0, "skipped": 0, "total": 0, "tasks": []}

    with _task_lock:
        _ensure_task_store_loaded_locked()
        active_vids = {
            str(task.get("vid") or "").strip()
            for task in _tasks
            if str(task.get("status") or "").strip() in {"queued", "running"}
        }

    created_tasks: list[dict] = []
    skipped = 0
    for item in items:
        vid = str(item.get("vid") or "").strip()
        if not vid:
            skipped += 1
            continue
        if vid in active_vids:
            skipped += 1
            continue

        task = _create_task(
            vid=vid,
            task_type=str(item.get("task_type") or "video"),
            title=str(item.get("title") or vid),
            source_type=str(item.get("source_type") or ""),
            task_kind=str(item.get("task_kind") or "business"),
            visibility=str(item.get("visibility") or "default"),
            created_by=str(item.get("created_by") or "ops_bulk_rerun"),
        )
        task = _update_task(task["task_id"], line="由 /ops 批量重跑创建，等待进入队列") or task
        _enqueue_task(task["task_id"])
        created_tasks.append(task)
        active_vids.add(vid)

    if created_tasks:
        _append_pipeline_log(
            f"🔁 bulk_rerun_current_list: created={len(created_tasks)} skipped={skipped} total={len(items)}"
        )
        _broadcast_task_event({
            "type": "snapshot",
            "tasks": _list_tasks(100),
            "ts": int(time.time() * 1000),
        })

    return {
        "created": len(created_tasks),
        "skipped": skipped,
        "total": len(items),
        "tasks": created_tasks,
    }


def _backfill_bench50_tasks() -> dict:
    created = 0
    skipped = 0
    archived_items = _load_bench50_archive_items()
    changed = False
    last_snapshot = None

    with _task_lock:
        _ensure_task_store_loaded_locked()
        existing_keys = {
            (
                str(task.get("vid") or "").strip(),
                str(task.get("source_type") or "").strip(),
                str(task.get("task_kind") or "").strip(),
            )
            for task in _tasks
        }

        for item in archived_items:
            key = (item["vid"], item["source_type"], "benchmark")
            if key in existing_keys:
                skipped += 1
                continue

            now = _now_iso()
            line = "bench50 历史任务已回填"
            task = {
                "task_id": uuid.uuid4().hex,
                "vid": item["vid"],
                "title": item["title"],
                "type": item["task_type"] if item["task_type"] in _TASK_TYPES else "video",
                "source_type": item["source_type"],
                "task_kind": "benchmark",
                "visibility": "default",
                "created_by": "agent_backfill",
                "status": "completed",
                "progress": 100,
                "stage": "completed",
                "error": "",
                "error_code": "",
                "line": line,
                "logs": [line],
                "created_at": now,
                "updated_at": now,
                "finished_at": now,
                "source_url": "",
                "request_summary": _normalize_request_summary(),
                "last_request_at": "",
            }
            task.update(_build_task_public_fields(task))
            _tasks.insert(0, task)
            _task_map[task["task_id"]] = task
            existing_keys.add(key)
            created += 1
            changed = True
            last_snapshot = _json_clone(task)

        if changed:
            _persist_tasks_locked()

    if last_snapshot is not None:
        _broadcast_task_event(last_snapshot)
        _broadcast_task_event({
            "type": "snapshot",
            "tasks": _list_tasks(100),
            "ts": int(time.time() * 1000),
        })

    return {
        "created": created,
        "skipped": skipped,
        "total": len(archived_items),
    }


def _load_tasks_from_disk_locked() -> None:
    global _task_loaded, _tasks, _task_map
    if _task_loaded:
        return
    _task_loaded = True
    _tasks = []
    _task_map = {}
    try:
        if not TASKS_FILE.exists():
            return
        raw = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return
        for item in raw:
            if not isinstance(item, dict):
                continue
            task_id = str(item.get("task_id") or "").strip()
            if not task_id:
                continue
            task = dict(item)
            task.setdefault("status", "queued")
            task.setdefault("progress", 0)
            task.setdefault("stage", "queued")
            task.setdefault("title", task.get("vid") or task_id)
            task.setdefault("logs", [])
            task.setdefault("created_at", _now_iso())
            task.setdefault("updated_at", task.get("created_at") or _now_iso())
            task.setdefault("error", "")
            task.setdefault("error_code", "")
            task.setdefault("failed_stage", "")
            task.setdefault("line", "")
            task.setdefault("finished_at", task.get("finished_at") or "")
            task.setdefault("type", "video")
            task.setdefault("source_type", "")
            task.setdefault("task_kind", "business")
            task.setdefault("visibility", "default")
            task.setdefault("created_by", "")
            task.setdefault("source_url", "")
            task.setdefault("request_summary", _normalize_request_summary(task.get("request_summary")))
            task.setdefault("last_request_at", str(task.get("last_request_at") or ""))
            task.update(_build_task_public_fields(task))
            _tasks.append(task)
            _task_map[task_id] = task
    except Exception:
        _tasks = []
        _task_map = {}


def _ensure_task_store_loaded_locked() -> None:
    _load_tasks_from_disk_locked()


def _broadcast_task_event(payload: dict) -> None:
    if not isinstance(payload, dict):
        return
    with _task_subscribers_lock:
        subscribers = list(_task_subscribers)
    for sub_q in subscribers:
        try:
            sub_q.put_nowait(_json_clone(payload))
        except Exception:
            pass


def _create_task(
    *,
    vid: str,
    task_type: str,
    title: str,
    source_type: str = "",
    task_kind: str = "business",
    visibility: str = "default",
    created_by: str = "",
) -> dict:
    if task_type not in _TASK_TYPES:
        task_type = "video"
    now = _now_iso()
    task = {
        "task_id": uuid.uuid4().hex,
        "vid": vid,
        "title": title or vid,
        "type": task_type,
        "source_type": source_type or "",
        "task_kind": task_kind or "business",
        "visibility": visibility or "default",
        "created_by": created_by or "",
        "status": "queued",
        "progress": 0,
        "stage": "queued",
        "error": "",
        "error_code": "",
        "failed_stage": "",
        "line": "任务已创建，等待执行",
        "logs": ["任务已创建，等待执行"],
        "created_at": now,
        "updated_at": now,
        "finished_at": "",
        "source_url": "",
        "request_summary": _normalize_request_summary(),
        "last_request_at": "",
    }
    with _task_lock:
        _ensure_task_store_loaded_locked()
        _tasks.insert(0, task)
        _task_map[task["task_id"]] = task
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    return snap


def _get_task(task_id: str) -> dict | None:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        return _json_clone(task) if task else None


def _list_tasks(limit: int = 30) -> list[dict]:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        items = [_json_clone(task) for task in _tasks[: max(1, min(limit, 200))]]
    return items


def _update_task(task_id: str, **updates) -> dict | None:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        if not task:
            return None
        now = _now_iso()
        status = updates.get("status", _NO_CHANGE)
        if status is not _NO_CHANGE:
            status = str(status or "").strip().lower() or task.get("status") or "queued"
            if status not in _TASK_STATUSES:
                status = task.get("status") or "queued"
            task["status"] = status
        if "stage" in updates and updates["stage"] is not _NO_CHANGE:
            task["stage"] = str(updates["stage"] or task.get("stage") or "")
        if "progress" in updates and updates["progress"] is not _NO_CHANGE:
            try:
                task["progress"] = max(0, min(100, int(updates["progress"])))
            except Exception:
                pass
        if "error" in updates and updates["error"] is not _NO_CHANGE:
            task["error"] = str(updates["error"] or "")
        if "error_code" in updates and updates["error_code"] is not _NO_CHANGE:
            task["error_code"] = str(updates["error_code"] or "")
        if "failed_stage" in updates and updates["failed_stage"] is not _NO_CHANGE:
            task["failed_stage"] = str(updates["failed_stage"] or "")
        if "line" in updates and updates["line"] is not _NO_CHANGE:
            task["line"] = str(updates["line"] or "")
            if task["line"].strip():
                logs = list(task.get("logs") or [])
                logs.append(task["line"])
                task["logs"] = _clip_task_logs(logs)
        if status == "completed" and not task.get("finished_at"):
            task["finished_at"] = now
        if status == "failed" and not task.get("finished_at"):
            task["finished_at"] = now

        task.update(_build_task_public_fields(task))
        task["updated_at"] = now
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    return snap


def _enqueue_task(task_id: str) -> None:
    with _pending_enqueue_lock:
        if task_id in _pending_task_ids:
            return
        _pending_task_ids.add(task_id)
    _task_queue.put(task_id)


def _prepare_task_for_pipeline_retry(task_id: str) -> dict | None:
    """将任务重置为排队状态并保留 vid / 来源等配置，供完整管线重跑。"""
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        if not task:
            return None
        if not _task_can_retry_pipeline(task):
            return None
        now = _now_iso()
        line = "已重新排队，将完整重跑管线（含同步）"
        task["status"] = "queued"
        task["progress"] = 0
        task["stage"] = "queued"
        task["error"] = ""
        task["error_code"] = ""
        task["failed_stage"] = ""
        task["line"] = line
        task["finished_at"] = ""
        task["request_summary"] = _normalize_request_summary()
        task["last_request_at"] = ""
        logs = list(task.get("logs") or [])
        logs.append(line)
        task["logs"] = _clip_task_logs(logs)
        task.update(_build_task_public_fields(task))
        task["updated_at"] = now
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    return snap


def _safe_load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _fetch_endpoint_models(base_url: str, api_key: str = "") -> tuple[list[str], str | None]:
    url = f"{base_url.rstrip('/')}/models"
    req = ureq.Request(url, headers={})
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with ureq.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
            models = [str(item.get("id") or "").strip() for item in payload.get("data", []) if str(item.get("id") or "").strip()]
            return models, None
    except Exception as e:
        return [], str(e)


def _validate_model_refs(settings_data: dict, *, include_presets: bool = False) -> dict:
    endpoints = {}
    for ep in settings_data.get("endpoints", []) or []:
        name = str(ep.get("name") or "").strip()
        if not name:
            continue
        endpoints[name] = {
            "base_url": str(ep.get("base_url") or "").strip(),
            "api_key": str(ep.get("api_key") or ""),
        }

    endpoint_models: dict[str, set[str] | None] = {}
    fetch_errors: list[dict] = []
    invalid_refs: list[dict] = []

    def load_models(endpoint_name: str) -> set[str] | None:
        endpoint_name = str(endpoint_name or "").strip()
        if not endpoint_name:
            return None
        if endpoint_name in endpoint_models:
            return endpoint_models[endpoint_name]
        ep = endpoints.get(endpoint_name)
        if not ep or not ep.get("base_url"):
            endpoint_models[endpoint_name] = None
            return None
        models, err = _fetch_endpoint_models(ep["base_url"], ep.get("api_key") or "")
        if err:
            fetch_errors.append({
                "endpoint": endpoint_name,
                "error": err,
            })
            endpoint_models[endpoint_name] = None
            return None
        endpoint_models[endpoint_name] = set(models)
        return endpoint_models[endpoint_name]

    def check_ref(path_label: str, endpoint_name: str, model_name: str):
        endpoint_name = str(endpoint_name or "").strip()
        model_name = str(model_name or "").strip()
        if not endpoint_name or not model_name:
            return
        allowed = load_models(endpoint_name)
        if allowed is None:
            if model_name in MANUAL_ALLOWED_MODELS:
                return
            invalid_refs.append({
                "path": path_label,
                "endpoint": endpoint_name,
                "model": model_name,
                "reason": "endpoint_unreachable_or_missing",
            })
            return
        if model_name in BLOCKED_MODELS:
            invalid_refs.append({
                "path": path_label,
                "endpoint": endpoint_name,
                "model": model_name,
                "reason": "model_blocked",
            })
            return
        if model_name not in allowed:
            invalid_refs.append({
                "path": path_label,
                "endpoint": endpoint_name,
                "model": model_name,
                "reason": "model_not_found",
            })

    for stage_key, stage_cfg in (settings_data.get("current") or {}).items():
        if isinstance(stage_cfg, dict):
            check_ref(f"current.{stage_key}", stage_cfg.get("endpoint"), stage_cfg.get("model"))
            for idx, item in enumerate(stage_cfg.get("fallbacks", []) or []):
                if isinstance(item, dict):
                    check_ref(
                        f"current.{stage_key}.fallbacks[{idx}]",
                        item.get("endpoint"),
                        item.get("model"),
                    )

    if include_presets:
        for preset_idx, preset in enumerate(settings_data.get("presets", []) or []):
            stages = preset.get("stages") if isinstance(preset, dict) else {}
            if not isinstance(stages, dict):
                continue
            for stage_key, stage_cfg in stages.items():
                if isinstance(stage_cfg, dict):
                    check_ref(
                        f"presets[{preset_idx}].stages.{stage_key}",
                        stage_cfg.get("endpoint"),
                        stage_cfg.get("model"),
                    )
                    for idx, item in enumerate(stage_cfg.get("fallbacks", []) or []):
                        if isinstance(item, dict):
                            check_ref(
                                f"presets[{preset_idx}].stages.{stage_key}.fallbacks[{idx}]",
                                item.get("endpoint"),
                                item.get("model"),
                            )

    return {
        "valid": not invalid_refs,
        "invalid_refs": invalid_refs,
        "fetch_errors": fetch_errors,
        "checked_endpoints": sorted(endpoint_models.keys()),
    }


def _run_task_pipeline(task_id: str) -> None:
    task = _get_task(task_id)
    if not task:
        return

    vid = str(task.get("vid") or "").strip()
    source_type = str(task.get("source_type") or "")
    source_url = str(task.get("source_url") or "").strip()
    task_type = str(task.get("type") or "video")
    # 展示名 v10.5 ↔ API/CLI 参数值 v10_5，两者等价；任务内统一归一成 v10_5。
    cover_mode = normalize_cover_mode(task.get("cover_mode") or DEFAULT_COVER_MODE)

    _reset_task_requests(task_id, task)
    _update_task(task_id, status="running", stage="starting", progress=3, error="", error_code="", line="任务已开始，准备读取输入")
    _install_task_print_proxy()

    def progress_cb(payload: dict | None = None, *, stage: str = "", percent=None, detail: str = ""):
        payload = payload or {}
        stage_name = str(stage or payload.get("stage") or "")
        progress = percent if percent is not None else payload.get("progress")
        line = str(detail or payload.get("line") or payload.get("message") or payload.get("status") or "")
        stage_map = {
            "step-00-01": 12,
            "step-00-05": 20,
            "step-00-08-09": 30,
            "step-01": 42,
            "step-01-06": 70,
            "step-03-01": 82,
            "step-03-05": 90,
            "step-03-07": 97,
            "write_report": 94,
        }
        progress_val = stage_map.get(stage_name, progress if progress is not None else _NO_CHANGE)
        line_text = line or stage_name or "处理中"
        _update_task(task_id, stage=stage_name or "running", progress=progress_val, line=str(line_text))

    def request_observer(request_payload: dict | None = None):
        payload = dict(request_payload or {})
        if not payload:
            return
        payload.setdefault("task_id", task_id)
        payload.setdefault("vid", vid)
        payload.setdefault("task_type", task_type)
        payload.setdefault("cover_mode", cover_mode)
        _record_task_request(task_id, payload, task=task)

    _set_current_task_log_id(task_id)
    try:
        if source_type == "url" and source_url:
            _update_task(task_id, stage="ingest", progress=8, line="正在入库视频信息")
            ok = ingest_one(source_url)
            if not ok:
                raise RuntimeError("入库失败，无法继续分析")
            _update_task(task_id, stage="ingest_done", progress=10, line="视频入库完成，准备执行 Pipeline")

        cover_mode_label = "v10.5（CLI/API 值: v10_5）" if cover_mode == "v10_5" else cover_mode
        _update_task(task_id, stage="pipeline_running", progress=11, line=f"Pipeline 运行中（封面模式: {cover_mode_label}）")
        run_pipeline(
            vid,
            on_progress=progress_cb,
            cover_mode=cover_mode,
            request_observer=request_observer,
            request_meta={
                "task_id": task_id,
                "task_type": task_type,
                "source_type": source_type,
                "cover_mode": cover_mode,
            },
        )
        _update_task(task_id, status="running", progress=99, stage="sync_assets", error="", line="正在同步前端资源")
        _append_pipeline_log("🔄 sync_assets: 正在刷新前端资源")
        _sync_frontend_assets_for_vid(vid)
        _verify_synced_report_bundle(vid, task_type=task.get("type") or "video")
        _update_task(task_id, status="completed", progress=100, stage="completed", failed_stage="", error="", error_code="", line="任务已完成，前端资源已同步")
    except Exception as e:
        code = "sync_failed" if _is_frontend_sync_issue(str(e)) else "pipeline_failed"
        failed_stage = str((_get_task(task_id) or {}).get("stage") or task.get("stage") or "")
        _update_task(
            task_id,
            status="failed",
            stage=failed_stage or "failed",
            failed_stage=failed_stage,
            progress=99 if code == "sync_failed" else 95,
            error=str(e),
            error_code=code,
            line=f"任务失败：{e}",
        )
        _append_pipeline_log(f"❌ task_failed: {task_id} {e}")
    finally:
        _set_current_task_log_id(None)


def _spawn_task_worker() -> None:
    global _task_worker_seq
    with _task_worker_lock:
        _task_worker_seq += 1
        name = f"task-worker-{_task_worker_seq}"
    worker = threading.Thread(target=_task_worker_loop, name=name, daemon=True)
    _task_workers.append(worker)
    worker.start()


def _ensure_task_workers() -> None:
    with _task_worker_lock:
        alive = [worker for worker in _task_workers if worker.is_alive()]
        _task_workers[:] = alive
        needed = max(1, TASK_WORKER_CONCURRENCY) - len(alive)
    for _ in range(max(0, needed)):
        _spawn_task_worker()


def _task_worker_loop():
    while True:
        task_id = _task_queue.get()
        try:
            if task_id is None:
                return
            _run_task_pipeline(task_id)
        except Exception as e:
            failed_stage = str((_get_task(task_id) or {}).get("stage") or "")
            _update_task(task_id, status="failed", stage=failed_stage or "failed", failed_stage=failed_stage, error=str(e), line=f"Worker 异常：{e}")
        finally:
            if task_id is not None:
                with _pending_enqueue_lock:
                    _pending_task_ids.discard(task_id)
            _task_queue.task_done()


def _sync_frontend_assets_for_vid(vid: str) -> None:
    scripts_dir = BASE_DIR / "scripts"
    cmd = ["python3", str(scripts_dir / "build_frontend_assets.py")]
    with _frontend_sync_lock:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"build_frontend_assets 失败(code={proc.returncode}): {msg}")


def _verify_synced_report_bundle(vid: str, *, task_type: str = "video") -> None:
    report_path = REPORTS_DIR / f"{vid}.report.md"
    if not report_path.exists():
        raise RuntimeError(f"同步后未找到报告: {report_path.name}")
    try:
        text = report_path.read_text(encoding="utf-8").strip()
    except Exception as e:
        raise RuntimeError(f"读取同步报告失败: {report_path.name}: {e}") from e
    if not text:
        raise RuntimeError(f"同步后报告为空: {report_path.name}")

    summary_path = REPORTS_DIR / f"{vid}.report_summary.json"
    if not summary_path.exists() or summary_path.stat().st_size <= 0:
        raise RuntimeError(f"同步后缺少摘要: {summary_path.name}")

    meta_path = REPORTS_DIR / f"{vid}.meta.json"
    if not meta_path.exists() or meta_path.stat().st_size <= 0:
        raise RuntimeError(f"同步后缺少元数据: {meta_path.name}")

    if str(task_type or "video") == "video":
        cover_stage_path = REPORTS_DIR / f"{vid}.step-01-03-cover.md"
        if not cover_stage_path.exists() or cover_stage_path.stat().st_size <= 0:
            raise RuntimeError(f"同步后缺少封面阶段结果: {cover_stage_path.name}")


class Handler(SimpleHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB_DIR), **kw)

    def guess_type(self, path):
        mime = super().guess_type(path)
        text_types = {
            ".md": "text/markdown; charset=utf-8",
            ".txt": "text/plain; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".csv": "text/csv; charset=utf-8",
            ".xml": "text/xml; charset=utf-8",
            ".yaml": "text/yaml; charset=utf-8",
            ".yml": "text/yaml; charset=utf-8",
            ".srt": "text/plain; charset=utf-8",
            ".vtt": "text/vtt; charset=utf-8",
        }
        ext = os.path.splitext(path)[1].lower()
        if ext in text_types:
            return text_types[ext]
        if isinstance(mime, str) and mime.startswith("text/") and "charset" not in mime:
            return f"{mime}; charset=utf-8"
        return mime

    def _resolve_special_static_path(self, request_path: str):
        parsed = urllib.parse.urlparse(request_path)
        raw_path = urllib.parse.unquote(parsed.path)

        if raw_path == "/model-settings.json":
            return SETTINGS_FILE.resolve()

        if raw_path == "/reports" or raw_path.startswith("/reports/"):
            reports_root = REPORTS_DIR.resolve()
            relative = raw_path[len("/reports") :].lstrip("/")
            target = (reports_root / relative).resolve() if relative else reports_root
            if not target.is_relative_to(reports_root):
                return reports_root / "__blocked__"
            return target

        return None

    def translate_path(self, path):
        special = self._resolve_special_static_path(path)
        if special is not None:
            return str(special)
        return super().translate_path(path)

    # ---------- CORS ----------
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    # ---------- helpers ----------
    def _json_ok(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

    def _json_err(self, code, msg, extra=None):
        payload = {"error": msg}
        if isinstance(extra, dict):
            payload.update(extra)
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode())

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length)

    def _get_cookie_jar(self) -> SimpleCookie:
        cookie = SimpleCookie()
        raw_cookie = str(self.headers.get("Cookie") or "").strip()
        if raw_cookie:
            try:
                cookie.load(raw_cookie)
            except Exception:
                return SimpleCookie()
        return cookie

    def _extract_auth_token(self) -> str:
        auth_header = str(self.headers.get("Authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()

        parsed = urllib.parse.urlparse(self.path)
        query_token = urllib.parse.parse_qs(parsed.query).get("token", [""])[0].strip()
        if query_token:
            return query_token
        return ""

    def _extract_session_token(self) -> str:
        cookie = self._get_cookie_jar()
        morsel = cookie.get(SESSION_COOKIE_NAME)
        if morsel is None:
            return ""
        return str(morsel.value or "").strip()

    def _check_bearer_auth(self, *, allow_missing_when_disabled: bool = True) -> bool:
        if not AUTH_TOKEN:
            return allow_missing_when_disabled
        token = self._extract_auth_token()
        return bool(token) and secrets.compare_digest(token, AUTH_TOKEN)

    def _check_session_auth(self, *, allow_missing_when_disabled: bool = True) -> bool:
        if not _is_session_auth_enabled():
            return allow_missing_when_disabled
        token = self._extract_session_token()
        return _parse_session_token(token) is not None

    def _check_auth(self, *, allow_missing_when_disabled: bool = True) -> bool:
        if self._check_bearer_auth(allow_missing_when_disabled=False):
            return True
        if self._check_session_auth(allow_missing_when_disabled=False):
            return True
        if AUTH_TOKEN or _is_session_auth_enabled():
            return False
        return allow_missing_when_disabled

    def _session_status_payload(self) -> dict:
        session_data = _parse_session_token(self._extract_session_token())
        bearer_ok = self._check_bearer_auth(allow_missing_when_disabled=False)
        return {
            "authenticated": session_data is not None or bearer_ok,
            "mode": "session" if session_data is not None else ("token" if bearer_ok else "none"),
            "session_enabled": _is_session_auth_enabled(),
            "token_enabled": bool(AUTH_TOKEN),
            "expires_at": datetime.fromtimestamp(session_data["exp"], tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
            if session_data is not None
            else None,
        }

    def _send_session_cookie(self, token: str, *, max_age: int | None = None) -> None:
        cookie = SimpleCookie()
        cookie[SESSION_COOKIE_NAME] = token
        cookie[SESSION_COOKIE_NAME]["httponly"] = True
        cookie[SESSION_COOKIE_NAME]["path"] = "/"
        cookie[SESSION_COOKIE_NAME]["samesite"] = "Lax"
        if SESSION_SECURE_COOKIE:
            cookie[SESSION_COOKIE_NAME]["secure"] = True
        if max_age is not None:
            cookie[SESSION_COOKIE_NAME]["max-age"] = str(int(max_age))
        self.send_header("Set-Cookie", cookie.output(header="").strip())

    def _clear_session_cookie(self) -> None:
        self._send_session_cookie("", max_age=0)

    def _handle_session_login(self):
        if not _is_session_auth_enabled():
            return self._json_err(503, "当前服务未启用管理员密码登录", {"session_enabled": False})
        body = self._read_body()
        try:
            data = json.loads(body or b"{}")
        except Exception:
            return self._json_err(400, "invalid JSON")
        password = str((data or {}).get("password") or "")
        if not password or not secrets.compare_digest(password, ADMIN_PASSWORD):
            return self._json_err(401, "管理员密码不正确")
        token = _make_session_token()
        self.send_response(200)
        self._send_session_cookie(token, max_age=SESSION_MAX_AGE)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {
                    "ok": True,
                    "authenticated": True,
                    "expires_in": SESSION_MAX_AGE,
                    "session_enabled": True,
                    "token_enabled": bool(AUTH_TOKEN),
                },
                ensure_ascii=False,
            ).encode()
        )
        return None

    def _handle_session_logout(self):
        self.send_response(200)
        self._clear_session_cookie()
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps({"ok": True, "authenticated": False, "session_enabled": _is_session_auth_enabled()}, ensure_ascii=False).encode()
        )
        return None

    def _require_auth(self) -> bool:
        if self._check_auth():
            return True
        self._json_err(
            401,
            "未授权，请先登录或提供有效访问令牌",
            {
                "login_required": _is_session_auth_enabled(),
                "token_supported": bool(AUTH_TOKEN),
                "session_enabled": _is_session_auth_enabled(),
            },
        )
        return False

    def _validate_stage_config_shape(self, stage_cfg, path):
        if not isinstance(stage_cfg, dict):
            return f"{path} 必须是对象"
        if not str(stage_cfg.get("model") or "").strip():
            return f"{path}.model 不能为空"
        if not str(stage_cfg.get("endpoint") or "").strip():
            return f"{path}.endpoint 不能为空"
        fallbacks = stage_cfg.get("fallbacks", [])
        if fallbacks is None:
            fallbacks = []
        if not isinstance(fallbacks, list):
            return f"{path}.fallbacks 必须是数组"
        for idx, item in enumerate(fallbacks):
            if not isinstance(item, dict):
                return f"{path}.fallbacks[{idx}] 必须是对象"
            if not str(item.get("model") or "").strip():
                return f"{path}.fallbacks[{idx}].model 不能为空"
            if not str(item.get("endpoint") or "").strip():
                return f"{path}.fallbacks[{idx}].endpoint 不能为空"
        return None

    def _validate_settings_payload(self, data):
        """基础 schema 校验，返回错误信息；通过时返回 None。"""
        if not isinstance(data, dict):
            return "settings 必须是 JSON 对象"

        required = {
            "endpoints": list,
            "current": dict,
            "presets": list,
        }
        for key, expected_type in required.items():
            if key not in data:
                return f"缺少字段: {key}"
            if not isinstance(data[key], expected_type):
                type_name = "数组" if expected_type is list else "对象"
                return f"字段类型错误: {key} 必须是{type_name}"

        for i, ep in enumerate(data["endpoints"]):
            if not isinstance(ep, dict):
                return f"endpoints[{i}] 必须是对象"
            if not str(ep.get("name") or "").strip():
                return f"endpoints[{i}].name 不能为空"
            if not str(ep.get("base_url") or "").strip():
                return f"endpoints[{i}].base_url 不能为空"

        for stage_key, stage_cfg in data["current"].items():
            err = self._validate_stage_config_shape(stage_cfg, f"current.{stage_key}")
            if err:
                return err

        for i, preset in enumerate(data["presets"]):
            if not isinstance(preset, dict):
                return f"presets[{i}] 必须是对象"
            if "stages" in preset and not isinstance(preset["stages"], dict):
                return f"presets[{i}].stages 必须是对象"
            for stage_key, stage_cfg in (preset.get("stages") or {}).items():
                err = self._validate_stage_config_shape(stage_cfg, f"presets[{i}].stages.{stage_key}")
                if err:
                    return err

        return None

    # ---------- GET ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "/api/session/me":
            return self._json_ok(self._session_status_payload())

        if path == "/model-settings.json":
            if not self._require_auth():
                return

        protected_api = path.startswith("/api/") and path not in {"/api/session/me"}
        if protected_api:
            if not self._require_auth():
                return

        # GET /api/tasks/events - 全局任务 SSE
        if path == "/api/tasks/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            sub_q = queue.Queue(maxsize=512)
            with _task_subscribers_lock:
                _task_subscribers.add(sub_q)

            # 首包推送最近任务快照，便于页面立即渲染
            snapshot = {
                "type": "snapshot",
                "tasks": _list_tasks(30),
                "ts": int(time.time()),
            }
            try:
                self.wfile.write(f"data: {json.dumps(snapshot, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                with _task_subscribers_lock:
                    _task_subscribers.discard(sub_q)
                return

            try:
                while True:
                    try:
                        evt = sub_q.get(timeout=15)
                        self.wfile.write(f"data: {json.dumps(evt, ensure_ascii=False)}\n\n".encode("utf-8"))
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except Exception:
                pass
            finally:
                with _task_subscribers_lock:
                    _task_subscribers.discard(sub_q)
            return

        # GET /api/tasks?limit=30
        if path == "/api/tasks":
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                limit = int(qs.get("limit", ["30"])[0])
            except Exception:
                limit = 30
            limit = max(1, min(200, limit))
            return self._json_ok({"tasks": _list_tasks(limit)})

        # GET /api/tasks/{task_id}/logs?limit=100
        if path.startswith("/api/tasks/") and path.endswith("/logs"):
            task_id = path[len("/api/tasks/") : -len("/logs")].strip().strip("/")
            if not task_id:
                return self._json_err(400, "missing task_id")
            task = _get_task(task_id)
            if not task:
                return self._json_err(404, "task not found")
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                limit = int(qs.get("limit", ["100"])[0])
            except Exception:
                limit = 100
            limit = max(1, min(TASK_LOG_LIMIT, limit))
            logs = list(task.get("logs") or [])
            truncated = len(logs) > limit
            if truncated:
                logs = logs[-limit:]
            return self._json_ok({"task_id": task_id, "logs": logs, "truncated": truncated})

        # GET /api/tasks/{task_id}/requests
        if path.startswith("/api/tasks/") and path.endswith("/requests"):
            task_id = path[len("/api/tasks/") : -len("/requests")].strip().strip("/")
            if not task_id:
                return self._json_err(400, "missing task_id")
            task = _get_task(task_id)
            if not task:
                return self._json_err(404, "task not found")
            payload = _get_task_requests(task_id, task)
            return self._json_ok(payload)

        # GET /api/tasks/{task_id}
        if path.startswith("/api/tasks/"):
            task_id = path[len("/api/tasks/") :].strip()
            if not task_id:
                return self._json_err(400, "missing task_id")
            task = _get_task(task_id)
            if not task:
                return self._json_err(404, "task not found")
            task["artifact_summary"] = _build_task_artifact_summary(task)
            return self._json_ok({"task": task})

        # GET /api/prompts — 列出所有提示词文件
        if path == "/api/prompts":
            tree = {}
            for md in _iter_public_prompt_files():
                rel = md.relative_to(PROMPTS_DIR).as_posix()
                parts = rel.split("/")
                group = parts[0] if len(parts) > 1 else "_root"
                tree.setdefault(group, []).append(
                    {
                        "path": rel,
                        "size": md.stat().st_size,
                    }
                )
            return self._json_ok(tree)

        # GET /api/prompts/content?file=step1/common.md
        if path == "/api/prompts/content":
            qs = urllib.parse.parse_qs(parsed.query)
            file_rel = qs.get("file", [""])[0]
            if not file_rel:
                return self._json_err(400, "missing ?file=")
            target = (PROMPTS_DIR / file_rel).resolve()
            if not target.is_relative_to(PROMPTS_DIR):
                return self._json_err(403, "path traversal blocked")
            if not target.exists():
                return self._json_err(404, f"not found: {file_rel}")
            content = target.read_text(encoding="utf-8")
            return self._json_ok({"file": file_rel, "content": content})

        # GET /api/test-endpoint
        if path == "/api/test-endpoint":
            qs = urllib.parse.parse_qs(parsed.query)
            base_url = qs.get("url", [""])[0].rstrip("/")
            api_key = qs.get("key", [""])[0]
            if not base_url:
                return self._json_err(400, "missing ?url=")

            models, err = _fetch_endpoint_models(base_url, api_key)
            if err:
                return self._json_err(502, err)

            return self._json_ok(
                {
                    "object": "list",
                    "data": [{"id": model_id, "object": "model"} for model_id in models],
                }
            )

        # GET /api/pipeline-logs - SSE
        if path == "/api/pipeline-logs":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            # 先发已有日志，并初始化游标，后续只推送增量
            with _log_lock:
                snapshot = list(_log_buffer)
            for line in snapshot:
                self.wfile.write(f"data: {line}\n\n".encode())
            last_idx = len(snapshot)

            # 保持连接推送新日志（基于游标，避免切片永远为空）
            try:
                for _ in range(300):
                    time.sleep(1)
                    with _log_lock:
                        current_len = len(_log_buffer)
                        if current_len < last_idx:
                            # 运行新任务时日志缓冲可能被 clear，游标回退
                            last_idx = 0
                        new_logs = list(_log_buffer[last_idx:current_len])
                        last_idx = current_len
                    for line in new_logs:
                        self.wfile.write(f"data: {line}\n\n".encode())
                    self.wfile.flush()
            except Exception:
                pass
            return

        # GET /api/compare?vids=vid1,vid2
        if path == "/api/compare":
            qs = urllib.parse.parse_qs(parsed.query)
            vids_str = qs.get("vids", [""])[0]
            if not vids_str:
                return self._json_err(400, "missing ?vids=vid1,vid2")
            vid_list = [v.strip() for v in vids_str.split(",") if v.strip()]
            if len(vid_list) < 2:
                return self._json_err(400, "need at least 2 vids separated by comma")

            conn = None
            try:
                from lib.db import get_connection

                conn = get_connection()
            except Exception:
                conn = None

            try:
                results = []
                for vid in vid_list[:5]:
                    summary_path = CACHE_DIR / f"{vid}.report_summary.json"
                    meta_path = CACHE_DIR / f"{vid}.meta.json"
                    report_path = CACHE_DIR / f"{vid}.report.md"
                    entry = {
                        "vid": vid,
                        "score": "—",
                        "weighted": None,
                        "d2": None,
                        "d3": None,
                        "d6": None,
                        "oneliner": "",
                        "improvement_count": 0,
                        "cover_grade": "",
                        "audience": "",
                        "confidence": None,
                        "total_sec": None,
                        "architecture": "",
                        "title": vid,
                        "title_zh": "",
                        "channel": "",
                        "view_count": 0,
                        "duration": 0,
                        "source": "fallback",
                    }

                    summary = _safe_load_json(summary_path) or {}
                    meta = _safe_load_json(meta_path) or {}

                    db_row = None
                    if conn is not None:
                        try:
                            db_row = conn.execute(
                                "SELECT vid, title_zh, channel, duration, view_count, weighted, d2, d3, d6, grade, audience, confidence, issue_count, oneliner, cover_grade, architecture FROM videos WHERE vid = ?",
                                (vid,),
                            ).fetchone()
                        except Exception:
                            db_row = None

                    if db_row is not None:
                        entry["score"] = db_row["grade"] or entry["score"]
                        entry["weighted"] = db_row["weighted"]
                        entry["d2"] = db_row["d2"]
                        entry["d3"] = db_row["d3"]
                        entry["d6"] = db_row["d6"]
                        entry["oneliner"] = db_row["oneliner"] or ""
                        entry["improvement_count"] = db_row["issue_count"] or 0
                        entry["cover_grade"] = db_row["cover_grade"] or ""
                        entry["audience"] = db_row["audience"] or ""
                        entry["confidence"] = db_row["confidence"]
                        entry["architecture"] = db_row["architecture"] or ""
                        entry["title_zh"] = db_row["title_zh"] or ""
                        entry["channel"] = db_row["channel"] or ""
                        entry["view_count"] = db_row["view_count"] or 0
                        entry["duration"] = db_row["duration"] or 0
                        entry["source"] = "sqlite"

                    if summary:
                        score_obj = summary.get("scores") if isinstance(summary.get("scores"), dict) else {}
                        if entry["score"] in ("", "—"):
                            entry["score"] = summary.get("score") or entry["score"]
                        if entry["weighted"] is None:
                            entry["weighted"] = summary.get("weighted", score_obj.get("weighted"))
                        if entry["d2"] is None:
                            entry["d2"] = summary.get("d2", score_obj.get("d2"))
                        if entry["d3"] is None:
                            entry["d3"] = summary.get("d3", score_obj.get("d3"))
                        if entry["d6"] is None:
                            entry["d6"] = summary.get("d6", score_obj.get("d6"))
                        if not entry["oneliner"]:
                            entry["oneliner"] = summary.get("oneliner", "")
                        if not entry["improvement_count"]:
                            entry["improvement_count"] = summary.get("improvement_count", 0) or 0
                        if not entry["cover_grade"]:
                            entry["cover_grade"] = summary.get("cover_grade", "")
                        if not entry["audience"]:
                            entry["audience"] = summary.get("audience", "")
                        if entry["confidence"] is None:
                            entry["confidence"] = summary.get("confidence")
                        if entry["total_sec"] is None:
                            entry["total_sec"] = summary.get("total_sec")
                        if not entry["architecture"]:
                            entry["architecture"] = summary.get("architecture", "")
                        if not entry["title_zh"]:
                            entry["title_zh"] = summary.get("title_zh", "")
                        if entry["source"] == "fallback":
                            entry["source"] = "summary"

                    if report_path.exists() and (
                        entry["weighted"] is None
                        or entry["d2"] is None
                        or entry["d3"] is None
                        or entry["score"] in ("", "—")
                    ):
                        try:
                            md = report_path.read_text(encoding="utf-8")
                            rm, _ = extract_comment_json(md, "meta")
                            rs, _ = extract_comment_json(md, "scores")
                            if entry["score"] in ("", "—"):
                                entry["score"] = rm.get("score", "—")
                            if not entry["audience"]:
                                entry["audience"] = rm.get("audience", "")
                            if entry["confidence"] is None:
                                entry["confidence"] = rm.get("confidence")
                            if not entry["improvement_count"]:
                                entry["improvement_count"] = rm.get("improvement_count", rm.get("issues", 0)) or 0
                            if entry["weighted"] is None:
                                entry["weighted"] = rs.get("weighted")
                            if entry["d2"] is None:
                                entry["d2"] = rs.get("d2")
                            if entry["d3"] is None:
                                entry["d3"] = rs.get("d3")
                            if entry["d6"] is None:
                                entry["d6"] = rs.get("d6")
                            if entry["source"] == "fallback":
                                entry["source"] = "report"
                        except Exception:
                            pass

                    entry["title"] = meta.get("title") or entry["title"]
                    entry["title_zh"] = meta.get("title_zh") or entry["title_zh"]
                    entry["channel"] = meta.get("channel") or entry["channel"]
                    entry["view_count"] = meta.get("view_count") or entry["view_count"] or 0
                    entry["duration"] = meta.get("duration") or meta.get("duration_sec") or entry["duration"] or 0

                    results.append(entry)

                return self._json_ok({"videos": results})
            finally:
                if conn is not None:
                    conn.close()

        # 静态文件
        super().do_GET()

    # ---------- PUT ----------
    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        if not self._require_auth():
            return

        if path == "/api/prompts/content":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")
            file_rel = data.get("file", "")
            content = data.get("content", "")
            if not file_rel:
                return self._json_err(400, "missing file field")
            target = (PROMPTS_DIR / file_rel).resolve()
            if not target.is_relative_to(PROMPTS_DIR):
                return self._json_err(403, "path traversal blocked")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return self._json_ok({"ok": True, "file": file_rel, "size": len(content.encode("utf-8"))})

        self._json_err(404, "not found")

    # ---------- POST ----------
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "/api/session/login":
            return self._handle_session_login()

        if path == "/api/session/logout":
            return self._handle_session_logout()

        if not self._require_auth():
            return

        # POST /api/validate-settings - 校验 settings JSON
        if path == "/api/validate-settings":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")

            err = self._validate_settings_payload(data)
            if err:
                return self._json_err(400, err)

            model_validation = _validate_model_refs(data, include_presets=True)
            if not model_validation.get("valid") and not ALLOW_UNVERIFIED_MODEL_SAVE:
                return self._json_err(
                    400,
                    "模型配置校验失败",
                    {
                        "invalid_refs": model_validation.get("invalid_refs", []),
                        "model_validation": model_validation,
                    },
                )
            return self._json_ok({"ok": True, "model_validation": model_validation})

        # POST /api/analyze - 提交视频分析任务（统一入队）
        # 展示名 v10.5 ↔ API/CLI 参数值 v10_5，两者等价。
        if path == "/api/analyze":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")

            url = data.get("url", "")
            vid = extract_vid(url, data.get("vid", ""))
            if not vid:
                return self._json_err(400, "无法解析视频 ID")

            title = (data.get("title", "") or "").strip() or f"视频分析 {vid}"
            source_kind = str(data.get("task_kind") or "business").strip() or "business"
            visibility = str(data.get("visibility") or "default").strip() or "default"
            cover_mode = _resolve_submission_cover_mode(data.get("cover_mode"))
            task = _create_task(vid=vid, task_type="video", title=title, source_type="url", task_kind=source_kind, visibility=visibility)
            task = _update_task(task["task_id"], line="任务已进入队列，等待自动入库与执行")
            with _task_lock:
                _ensure_task_store_loaded_locked()
                stored = _task_map.get(task["task_id"])
                if stored is not None:
                    stored["source_url"] = str(url or data.get("vid", "") or vid)
                    stored["cover_mode"] = cover_mode
                    stored["updated_at"] = _now_iso()
                    _persist_tasks_locked()
                    task = _json_clone(stored)
            _enqueue_task(task["task_id"])

            return self._json_ok(
                {
                    "ok": True,
                    "queued": True,
                    "vid": vid,
                    "task_id": task["task_id"],
                    "status": task["status"],
                    "progress": task["progress"],
                    "stage": task["stage"],
                }
            )

        # POST /api/analyze-text - 分析文本/剧本内容（统一入队）
        # 展示名 v10.5 ↔ API/CLI 参数值 v10_5，两者等价。
        if path == "/api/analyze-text":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")

            text = (data.get("text", "") or "").strip()
            title = (data.get("title", "") or "").strip()
            source_type = data.get("source_type", "paste") or "paste"
            cover_mode = _resolve_submission_cover_mode(data.get("cover_mode"))

            if not text or len(text) < 50:
                return self._json_err(400, "内容太短，至少 50 个字符")

            # 文本长度上限，避免超大输入拖垮流水线
            max_len = 200000
            if len(text) > max_len:
                return self._json_err(400, f"内容过长，最多 {max_len} 字符")

            # 生成更稳妥的文本 vid（hash + 时间戳）
            vid_hash = hashlib.md5(text[:500].encode("utf-8")).hexdigest()[:12]
            vid_suffix = time.strftime("%H%M%S")
            vid = f"txt_{vid_hash}_{vid_suffix}"

            # 写入统一缓存目录 docs/.sub_cache
            cache_dir = CACHE_DIR
            cache_dir.mkdir(parents=True, exist_ok=True)

            # 写入源字幕占位（default-only.txt），供 pipeline_guard 通过校验
            source_path = cache_dir / f"{vid}.default-only.txt"
            source_path.write_text(text, encoding="utf-8")

            # 写入中文文本（与源一致）
            zh_path = cache_dir / f"{vid}.zh.txt"
            zh_path.write_text(text, encoding="utf-8")

            # 写入 meta.json（前端列表依赖这些字段）
            meta_path = cache_dir / f"{vid}.meta.json"
            task_kind = str(data.get("task_kind") or "business").strip() or "business"
            visibility = str(data.get("visibility") or "default").strip() or "default"
            created_by = str(data.get("created_by") or "").strip()
            submitted_at = _now_iso()
            meta = {
                "title": title or f"文本分析 {vid}",
                "title_zh": title or "",
                "channel": "文本输入",
                "upload_date": time.strftime("%Y%m%d"),
                "duration": 0,
                "view_count": 0,
                "like_count": 0,
                "comment_count": 0,
                "source_type": source_type,
                "uploaded_at": time.strftime("%Y%m%d%H%M%S"),
                "text_length": len(text),
                "content_kind": "text",
                "task_kind": task_kind,
                "visibility": visibility,
                "created_by": created_by,
                "submitted_at": submitted_at,
                "cover_mode": cover_mode,
            }
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

            task_title = meta.get("title_zh") or meta.get("title") or vid
            task = _create_task(vid=vid, task_type="text", title=task_title, source_type=source_type, task_kind=task_kind, visibility=visibility)
            with _task_lock:
                _ensure_task_store_loaded_locked()
                stored = _task_map.get(task["task_id"])
                if stored is not None:
                    stored["cover_mode"] = cover_mode
                    stored["updated_at"] = _now_iso()
                    _persist_tasks_locked()
                    task = _json_clone(stored)
            _enqueue_task(task["task_id"])

            return self._json_ok(
                {
                    "ok": True,
                    "queued": True,
                    "vid": vid,
                    "task_id": task["task_id"],
                    "status": task["status"],
                    "progress": task["progress"],
                    "stage": task["stage"],
                }
            )

        # POST /api/pipeline-run
        if path == "/api/pipeline-run":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")

            vid = str(data.get("vid", "") or "").strip()
            if not vid:
                vid = DEFAULT_VIDEOS[0]

            task = _create_task(vid=vid, task_type="video", title=f"Pipeline 运行 {vid}", source_type="pipeline_run")
            _enqueue_task(task["task_id"])
            return self._json_ok(
                {
                    "ok": True,
                    "task_id": task["task_id"],
                    "status": task["status"],
                    "stage": task["stage"],
                    "progress": task["progress"],
                    "run_mode": "task",
                    "stoppable": False,
                }
            )

        # POST /api/pipeline-stop
        if path == "/api/pipeline-stop":
            return self._json_err(404, "当前仅支持任务队列模式，未提供可中止的直调 Pipeline")

        # POST /api/tasks/{task_id}/retry-sync
        if path.startswith("/api/tasks/") and path.endswith("/retry-sync"):
            task_id = path[len("/api/tasks/") : -len("/retry-sync")].strip().strip("/")
            if not task_id:
                return self._json_err(400, "missing task_id")
            task = _get_task(task_id)
            if not task:
                return self._json_err(404, "task not found")
            if not task.get("can_retry_sync"):
                return self._json_err(400, "当前任务不支持仅重试同步")

            vid = str(task.get("vid") or "").strip()
            if not vid:
                return self._json_err(400, "任务缺少 vid")

            try:
                _update_task(
                    task_id,
                    status="running",
                    stage="sync_assets_retrying",
                    progress=max(99, int(task.get("progress", 99) or 99)),
                    error="",
                    line="正在重试同步前端资源",
                )
                _append_pipeline_log(f"🔁 retry_sync: {task_id} -> {vid}")
                _sync_frontend_assets_for_vid(vid)
                _verify_synced_report_bundle(vid, task_type=str(task.get("type") or "video"))
                snap = _update_task(
                    task_id,
                    status="completed",
                    stage="completed",
                    progress=100,
                    error="",
                    line="重试同步成功，任务完成",
                )
                return self._json_ok({"ok": True, "task": snap})
            except Exception as e:
                snap = _update_task(
                    task_id,
                    status="failed",
                    stage="failed",
                    progress=99,
                    error=str(e),
                    line=f"同步重试失败：{e}",
                )
                return self._json_err(400, str(e), {"task": snap})

        # POST /api/tasks/{task_id}/retry-pipeline
        if path.startswith("/api/tasks/") and path.endswith("/retry-pipeline"):
            task_id = path[len("/api/tasks/") : -len("/retry-pipeline")].strip().strip("/")
            if not task_id:
                return self._json_err(400, "missing task_id")
            task = _get_task(task_id)
            if not task:
                return self._json_err(404, "task not found")
            if not task.get("can_retry_pipeline"):
                return self._json_err(400, "当前任务不支持完整重跑管线")

            snap = _prepare_task_for_pipeline_retry(task_id)
            if not snap:
                return self._json_err(400, "无法重置任务状态")

            _append_pipeline_log(f"🔁 retry_pipeline: {task_id} -> {task.get('vid')}")
            _enqueue_task(task_id)
            return self._json_ok({"ok": True, "task": snap})

        # POST /api/tasks/bulk-rerun-current-list
        if path == "/api/tasks/bulk-rerun-current-list":
            payload = _bulk_rerun_current_list()
            return self._json_ok({"ok": True, **payload})

        # POST /model-settings.json
        if path == "/model-settings.json":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")

            err = self._validate_settings_payload(data)
            if err:
                return self._json_err(400, err)

            model_validation = _validate_model_refs(data, include_presets=True)
            if not model_validation.get("valid") and not ALLOW_UNVERIFIED_MODEL_SAVE:
                return self._json_err(
                    400,
                    "模型配置校验失败，已阻止保存",
                    {
                        "invalid_refs": model_validation.get("invalid_refs", []),
                        "model_validation": model_validation,
                    },
                )

            try:
                SETTINGS_FILE.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                reload_model_config()
                print("  🔄 模型配置已热更新，下一个任务将使用新配置", flush=True)
                return self._json_ok({"ok": True, "model_validation": model_validation})
            except Exception as e:
                return self._json_err(400, str(e))

        self._json_err(404, "not found")


if __name__ == "__main__":
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with _task_lock:
        _ensure_task_store_loaded_locked()
    backfill_summary = _backfill_bench50_tasks()
    _ensure_task_workers()
    _ensure_ytdlp_watchdog()

    print(f"Serving static root {WEB_DIR} on http://localhost:{PORT}")
    print(f"bench50 历史任务回填：created={backfill_summary['created']} skipped={backfill_summary['skipped']}")
    print(f"GET/POST /model-settings.json -> {SETTINGS_FILE}")
    print(f"GET      /reports/*           -> {REPORTS_DIR}")
    print("GET  /api/prompts             -> list prompts")
    print("GET  /api/prompts/content     -> read prompt")
    print("PUT  /api/prompts/content     -> write prompt")
    print("POST /api/validate-settings   -> validate settings")
    print("POST /api/session/login       -> login with admin password")
    print("POST /api/session/logout      -> clear login session")
    print("GET  /api/session/me          -> current session state")
    print("POST /api/analyze             -> submit video task")
    print("POST /api/analyze-text        -> submit text task")
    print("GET  /api/tasks               -> list recent tasks")
    print("GET  /api/tasks/{id}          -> task detail")
    print("GET  /api/tasks/{id}/logs     -> task recent logs")
    print("GET  /api/tasks/{id}/requests -> task request details")
    print("GET  /api/tasks/events        -> task SSE events")
    print("POST /api/tasks/{id}/retry-sync -> retry sync only")
    print("POST /api/tasks/{id}/retry-pipeline -> re-run full pipeline (same task id)")
    print("POST /api/tasks/bulk-rerun-current-list -> enqueue rerun for current manifest list")
    print("POST /api/pipeline-run        -> run pipeline")
    print("GET  /api/pipeline-logs       -> SSE logs")
    print("POST /api/pipeline-stop       -> stop pipeline")
    if _is_session_auth_enabled():
        print("🔐 已启用管理员密码登录 + Session Cookie", flush=True)
    else:
        print("⚠ 未配置 AUDIT_ADMIN_PASSWORD / AUDIT_SESSION_SECRET，密码登录未启用", flush=True)
    if AUTH_TOKEN:
        print("🔐 已启用 AUDIT_BEARER_TOKEN 兼容访问入口", flush=True)
    elif not _is_session_auth_enabled():
        print("⚠ 未配置 AUDIT_BEARER_TOKEN，接口鉴权处于关闭状态", flush=True)

    class QuietServer(ThreadingHTTPServer):
        """抑制客户端断开连接产生的 stderr 噪音"""
        def handle_error(self, request, client_address):
            import sys
            exc = sys.exc_info()[1]
            if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            super().handle_error(request, client_address)

    QuietServer(("0.0.0.0", PORT), Handler).serve_forever()
