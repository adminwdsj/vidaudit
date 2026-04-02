#!/usr/bin/env python3
"""轻量静态文件服务器，支持设置保存、提示词管理、Pipeline 控制与任务状态接口。"""
import hashlib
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
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ingest import ingest_one
from lib.common_utils import (
    BASE_DIR,
    CACHE_DIR,
    atomic_write_json,
    extract_comment_json,
    extract_vid,
    load_env_value,
)
from pipeline import DEFAULT_COVER_MODE, DEFAULT_VIDEOS, REPORT_SCHEMA_VERSION, normalize_cover_mode, run_pipeline, reload_model_config
from scripts.prompt_fingerprint import collect_fingerprints
from lib.db import (
    file_artifact_payload,
    list_attempts,
    list_discovery_candidates,
    list_discovery_runs,
    list_evaluation_runs,
    list_feature_snapshots,
    list_learning_proposals,
    list_market_signals,
    update_learning_proposal_review,
    replace_artifact_refs,
    replace_stage_runs,
    replace_discovery_candidates,
    set_active_version,
    upsert_attempt,
    upsert_task,
)
from services.learning.market_signals import (
    import_market_signals as import_learning_market_signals,
    list_signals as list_learning_market_signals,
)
from services.learning.service import run_shadow_cycle
from services.learning.governance import run_learning_governance_suite
from services.learning.l1_gold import list_l1_gold_samples, sync_l1_gold_samples
from services.discovery.service import discover_keyword_candidates
from lib.youtube_data_api import build_watch_url

REPORTS_WEB_DIR = BASE_DIR / "audit-web-astro" / "public" / "reports"
ASTRO_DIST_DIR = BASE_DIR / "audit-web-astro" / "dist"


def _resolve_path_env(env_name: str, default: Path) -> Path:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raw = load_env_value(env_name, default="")
    if not raw:
        return default
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = (BASE_DIR / candidate).resolve()
    return candidate


def _resolve_web_dir() -> Path:
    explicit = os.environ.get("STATIC_WEB_DIR", "").strip()
    if explicit:
        return _resolve_path_env("STATIC_WEB_DIR", ASTRO_DIST_DIR)

    return ASTRO_DIST_DIR


PORT = int(os.environ.get("PORT", 4100))
WEB_DIR = _resolve_web_dir()
REPORTS_DIR = _resolve_path_env("REPORTS_DIR", REPORTS_WEB_DIR)
SETTINGS_FILE = _resolve_path_env("MODEL_SETTINGS_FILE", BASE_DIR / "model-settings.json")
CACHE_DIR = _resolve_path_env("VIDAUDIT_CACHE_DIR", CACHE_DIR)
DISCOVERY_CONFIG_FILE = _resolve_path_env("DISCOVERY_CONFIG_FILE", BASE_DIR / "config" / "discovery_keywords.json")
PROMPTS_DIR = BASE_DIR / "prompts"
TASKS_FILE = CACHE_DIR / "tasks.json"
DISCOVERY_STATE_FILE = CACHE_DIR / "discovery_watchdog_state.json"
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

# 任务状态（提交即见 + 实时进度）
_TASK_STATUSES = {"queued", "running", "completed", "failed"}
_TASK_TYPES = {"text", "video"}
_task_lock = threading.Lock()
_task_loaded = False
_tasks = []  # list[dict]
_task_map = {}  # task_id -> dict
_task_queue = queue.PriorityQueue()
_task_queue_seq = 0
_pending_task_ids: set[str] = set()
_pending_enqueue_lock = threading.Lock()
_task_workers = []
_task_worker_seq = 0
_task_worker_lock = threading.Lock()
_task_subscribers = set()  # set[queue.Queue]
_task_subscribers_lock = threading.Lock()
_ytdlp_watchdog_lock = threading.Lock()
_ytdlp_watchdog_thread = None
_discovery_watchdog_lock = threading.Lock()
_discovery_watchdog_thread = None
_ATTEMPT_STORAGE_DIRNAME = "attempts"
_SCORE_VERSION = "score_v7"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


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


def _default_discovery_config() -> dict:
    return {
        "enabled": False,
        "interval_sec": 1800,
        "daily_limit": 20,
        "max_results_per_query": 10,
        "select_top_n": 5,
        "order": "relevance",
        "region_code": "",
        "relevance_language": "",
        "lookback_days": 30,
        "enqueue_learning": True,
        "visibility": "hidden",
        "queries": ["minecraft for kids", "roblox for kids"],
    }


def _load_discovery_config() -> dict:
    try:
        payload = json.loads(DISCOVERY_CONFIG_FILE.read_text(encoding="utf-8")) if DISCOVERY_CONFIG_FILE.exists() else {}
    except Exception:
        payload = {}
    merged = {**_default_discovery_config(), **(payload if isinstance(payload, dict) else {})}
    merged["queries"] = [str(item or "").strip() for item in merged.get("queries", []) if str(item or "").strip()]
    merged["enabled"] = bool(merged.get("enabled"))
    merged["enqueue_learning"] = bool(merged.get("enqueue_learning", True))
    merged["interval_sec"] = max(60, int(merged.get("interval_sec", 1800) or 1800))
    merged["daily_limit"] = max(1, int(merged.get("daily_limit", 20) or 20))
    merged["max_results_per_query"] = max(1, min(50, int(merged.get("max_results_per_query", 10) or 10)))
    merged["select_top_n"] = max(1, int(merged.get("select_top_n", 5) or 5))
    merged["lookback_days"] = max(0, int(merged.get("lookback_days", 30) or 30))
    merged["order"] = str(merged.get("order") or "relevance")
    merged["region_code"] = str(merged.get("region_code") or "").strip()
    merged["relevance_language"] = str(merged.get("relevance_language") or "").strip()
    merged["visibility"] = str(merged.get("visibility") or "hidden").strip() or "hidden"
    return merged


def _save_discovery_config(config: dict) -> dict:
    merged = {**_default_discovery_config(), **(config if isinstance(config, dict) else {})}
    atomic_write_json(DISCOVERY_CONFIG_FILE, merged)
    return _load_discovery_config()


def _load_discovery_state() -> dict:
    if not DISCOVERY_STATE_FILE.exists():
        return {}
    try:
        payload = json.loads(DISCOVERY_STATE_FILE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _save_discovery_state(state: dict) -> None:
    atomic_write_json(DISCOVERY_STATE_FILE, state if isinstance(state, dict) else {})


def _has_business_pressure() -> bool:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        for task in _tasks:
            task_kind = str(task.get("task_kind") or "business").strip().lower()
            status = str(task.get("status") or "").strip().lower()
            if task_kind == "learning":
                continue
            if status in {"queued", "running"}:
                return True
    return False


def _run_auto_discovery_once() -> dict:
    config = _load_discovery_config()
    state = _load_discovery_state()
    today = date.today().isoformat()
    if not config.get("enabled"):
        result = {"status": "disabled", "config": config}
        _save_discovery_state({**state, "last_status": "disabled", "last_checked_at": _now_iso()})
        return result
    if not config.get("queries"):
        result = {"status": "no_queries", "config": config}
        _save_discovery_state({**state, "last_status": "no_queries", "last_checked_at": _now_iso()})
        return result
    if _has_business_pressure():
        result = {"status": "busy", "reason": "business_tasks_present"}
        _save_discovery_state({**state, "last_status": "busy", "last_checked_at": _now_iso()})
        return result

    if state.get("date") != today:
        state = {**state, "date": today, "queued_today": 0}
    queued_today = int(state.get("queued_today", 0) or 0)
    if queued_today >= int(config.get("daily_limit", 20) or 20):
        result = {"status": "daily_limit_reached", "queued_today": queued_today}
        _save_discovery_state({**state, "last_status": "daily_limit_reached", "last_checked_at": _now_iso()})
        return result

    result = discover_keyword_candidates(
        queries=config.get("queries") or [],
        max_results_per_query=int(config.get("max_results_per_query", 10) or 10),
        order=str(config.get("order") or "relevance"),
        region_code=str(config.get("region_code") or "").strip(),
        relevance_language=str(config.get("relevance_language") or "").strip(),
        lookback_days=int(config.get("lookback_days", 30) or 30),
        select_top_n=int(config.get("select_top_n", 5) or 5),
    )
    queued: list[dict] = []
    if bool(config.get("enqueue_learning", True)):
        queued, updated_candidates = _queue_learning_tasks_from_candidates(result.get("candidates") or [], visibility=str(config.get("visibility") or "hidden"))
        replace_discovery_candidates(discovery_run_id=str(result.get("discovery_run_id") or ""), candidates=updated_candidates)
        result["candidates"] = updated_candidates
    state = {
        **state,
        "date": today,
        "queued_today": queued_today + len(queued),
        "last_status": "completed",
        "last_checked_at": _now_iso(),
        "last_run": {
            "discovery_run_id": result.get("discovery_run_id"),
            "discovered_count": result.get("discovered_count"),
            "selected_count": result.get("selected_count"),
            "queued_learning_tasks": len(queued),
        },
    }
    _save_discovery_state(state)
    return {"status": "completed", **result, "queued_learning_tasks": queued, "config": config, "state": state}


def _discovery_watchdog_loop() -> None:
    while True:
        config = _load_discovery_config()
        interval_sec = max(60, int(config.get("interval_sec", 1800) or 1800))
        try:
            result = _run_auto_discovery_once()
            print(f"ℹ️ discovery 自动巡航: {json.dumps(result.get('last_run') or {'status': result.get('status')}, ensure_ascii=False)}", flush=True)
        except Exception as exc:
            print(f"⚠️ discovery 巡航线程异常：{exc}", flush=True)
        time.sleep(interval_sec)


def _ensure_discovery_watchdog() -> None:
    global _discovery_watchdog_thread
    with _discovery_watchdog_lock:
        if _discovery_watchdog_thread is not None and _discovery_watchdog_thread.is_alive():
            return
        worker = threading.Thread(target=_discovery_watchdog_loop, name="discovery-watchdog", daemon=True)
        _discovery_watchdog_thread = worker
        worker.start()


def _append_pipeline_log(line: str):
    with _log_lock:
        _log_buffer.append(line)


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
    # 仅「同步/构建产物」类失败才适合只重试同步；缓存里缺摘要/封面时必须重跑管线。
    can_retry_sync = bool(status == "failed" and error.strip() and _is_frontend_sync_issue(error))
    can_retry_pipeline = _task_can_retry_pipeline(task)
    return {
        "status": status,
        "stage": stage,
        "progress": progress,
        "failed_stage": str(task.get("failed_stage") or ""),
        "current_attempt_id": str(task.get("current_attempt_id") or ""),
        "active_attempt_id": str(task.get("active_attempt_id") or ""),
        "attempt_count": int(task.get("attempt_count", 0) or 0),
        "artifact_summary": artifact_summary,
        "artifact_incomplete": artifact_incomplete,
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


def _attempts_dir() -> Path:
    path = CACHE_DIR / _ATTEMPT_STORAGE_DIRNAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _task_attempt_dir(task_id: str, attempt_id: str) -> Path:
    path = _attempts_dir() / task_id / attempt_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _collect_prompt_fingerprint_digest() -> str:
    files = collect_fingerprints()
    payload = json.dumps(files, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _collect_model_settings_hash() -> str:
    try:
        raw = SETTINGS_FILE.read_bytes()
    except Exception:
        return ""
    return hashlib.sha256(raw).hexdigest()


def _build_config_snapshot_hash(*, cover_mode: str, task_type: str, source_type: str) -> str:
    snapshot = {
        "cover_mode": str(cover_mode or ""),
        "task_type": str(task_type or ""),
        "source_type": str(source_type or ""),
        "model_settings_hash": _collect_model_settings_hash(),
        "prompt_fingerprint": _collect_prompt_fingerprint_digest(),
    }
    return hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _next_attempt_number(task: dict) -> int:
    try:
        return max(1, int(task.get("attempt_count") or 0) + 1)
    except Exception:
        return 1


def _new_attempt_id(task_id: str, attempt_no: int) -> str:
    seed = f"{task_id}:{attempt_no}:{time.time_ns()}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _prepare_task_attempt(task_id: str, *, trigger_type: str) -> tuple[dict, dict] | tuple[None, None]:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        task = _task_map.get(task_id)
        if not task:
            return None, None
        attempt_no = _next_attempt_number(task)
        attempt_id = _new_attempt_id(task_id, attempt_no)
        now = _now_iso()
        task["current_attempt_id"] = attempt_id
        task["attempt_count"] = attempt_no
        task["updated_at"] = now
        task.update(_build_task_public_fields(task))
        _persist_tasks_locked()
        task_snapshot = _json_clone(task)

    cover_mode = normalize_cover_mode(task_snapshot.get("cover_mode") or DEFAULT_COVER_MODE)
    attempt = {
        "attempt_id": attempt_id,
        "task_id": task_id,
        "vid": str(task_snapshot.get("vid") or "").strip(),
        "attempt_no": attempt_no,
        "trigger_type": trigger_type,
        "status": "queued",
        "failed_stage": "",
        "error_code": "",
        "error": "",
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "score_version": _SCORE_VERSION,
        "prompt_fingerprint": _collect_prompt_fingerprint_digest(),
        "config_snapshot_hash": _build_config_snapshot_hash(
            cover_mode=cover_mode,
            task_type=str(task_snapshot.get("type") or "video"),
            source_type=str(task_snapshot.get("source_type") or ""),
        ),
        "model_settings_hash": _collect_model_settings_hash(),
        "cover_mode": cover_mode,
        "distill_scoring_mode": "with_ops",
        "started_at": "",
        "finished_at": "",
    }
    upsert_attempt(**attempt)
    _broadcast_task_event(task_snapshot)
    _sync_task_control_plane(task_snapshot)
    return task_snapshot, attempt


def _mark_attempt_status(task_id: str, attempt: dict | None, *, status: str, failed_stage: str = "", error_code: str = "", error: str = "", started_at: str | None = None, finished_at: str | None = None) -> None:
    if not attempt:
        return
    upsert_attempt(
        attempt_id=str(attempt.get("attempt_id") or ""),
        task_id=task_id,
        vid=str(attempt.get("vid") or ""),
        attempt_no=int(attempt.get("attempt_no") or 1),
        trigger_type=str(attempt.get("trigger_type") or "initial"),
        status=status,
        failed_stage=failed_stage,
        error_code=error_code,
        error=error,
        report_schema_version=str(attempt.get("report_schema_version") or REPORT_SCHEMA_VERSION),
        score_version=str(attempt.get("score_version") or _SCORE_VERSION),
        prompt_fingerprint=str(attempt.get("prompt_fingerprint") or ""),
        config_snapshot_hash=str(attempt.get("config_snapshot_hash") or ""),
        model_settings_hash=str(attempt.get("model_settings_hash") or ""),
        cover_mode=str(attempt.get("cover_mode") or DEFAULT_COVER_MODE),
        distill_scoring_mode=str(attempt.get("distill_scoring_mode") or "with_ops"),
        started_at=started_at if started_at is not None else str(attempt.get("started_at") or ""),
        finished_at=finished_at if finished_at is not None else str(attempt.get("finished_at") or ""),
    )


def _copy_attempt_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())


def _collect_attempt_artifacts(vid: str, *, task_type: str, task_id: str, attempt_id: str, mark_active: bool = False) -> list[dict]:
    attempt_dir = _task_attempt_dir(task_id, attempt_id)
    artifacts: list[dict] = []

    canonical_files: list[tuple[str, Path, str]] = [
        ("report", CACHE_DIR / f"{vid}.report.md", ""),
        ("summary", CACHE_DIR / f"{vid}.report_summary.json", ""),
        ("meta", CACHE_DIR / f"{vid}.meta.json", ""),
        ("pipeline_metrics", CACHE_DIR / f"{vid}.pipeline_metrics.json", ""),
    ]
    optional_files: list[tuple[str, Path, str]] = [
        ("translation_metrics", CACHE_DIR / f"{vid}.translation_metrics.json", ""),
        ("alert", CACHE_DIR / f"{vid}.alert.json", ""),
        ("subtitle_zh", CACHE_DIR / f"{vid}.zh.txt", ""),
        ("subtitle_en", CACHE_DIR / f"{vid}.en.txt", ""),
        ("scene", CACHE_DIR / f"{vid}.scene.txt", ""),
        ("source_subtitle", CACHE_DIR / f"{vid}.default-only.txt", ""),
    ]

    for kind, src, stage_name in [*canonical_files, *optional_files]:
        if not src.exists() or src.stat().st_size <= 0:
            continue
        dst = attempt_dir / src.name
        _copy_attempt_file(src, dst)
        artifact = file_artifact_payload(
            dst,
            base_dir=attempt_dir,
            kind=kind,
            stage_name=stage_name,
            storage_tier="warm",
                retention_class="attempt_archive",
                is_active=mark_active and kind in {"report", "summary", "meta", "pipeline_metrics"},
            )
        artifact["rel_path"] = dst.relative_to(CACHE_DIR).as_posix()
        artifacts.append(artifact)

    for path in sorted(CACHE_DIR.glob(f"{vid}.*.md")):
        if path.name.endswith(".report.md") or path.stat().st_size <= 0:
            continue
        dst = attempt_dir / path.name
        _copy_attempt_file(path, dst)
        suffix = path.name[len(vid) + 1 : -3]
        artifact = file_artifact_payload(
            dst,
            base_dir=attempt_dir,
            kind="stage_result",
            stage_name=suffix,
            storage_tier="warm",
                retention_class="attempt_archive",
                is_active=mark_active,
            )
        artifact["rel_path"] = dst.relative_to(CACHE_DIR).as_posix()
        artifacts.append(artifact)

    replace_artifact_refs(attempt_id=attempt_id, task_id=task_id, vid=vid, artifacts=artifacts)
    return artifacts


def _sync_task_control_plane(task: dict) -> None:
    try:
        upsert_task(task)
    except Exception:
        pass


def _find_existing_task_for_vid(vid: str, *, task_kind: str, source_type: str) -> dict | None:
    with _task_lock:
        _ensure_task_store_loaded_locked()
        for task in _tasks:
            if str(task.get("vid") or "").strip() != vid:
                continue
            if str(task.get("task_kind") or "").strip() != task_kind:
                continue
            if str(task.get("source_type") or "").strip() != source_type:
                continue
            return _json_clone(task)
    return None


def _queue_learning_tasks_from_candidates(candidates: list[dict], *, visibility: str = "hidden") -> tuple[list[dict], list[dict]]:
    queued: list[dict] = []
    reused: list[dict] = []
    updated_candidates: list[dict] = []
    for item in candidates or []:
        candidate = dict(item)
        if not candidate.get("selected_for_learning"):
            updated_candidates.append(candidate)
            continue
        vid = str(candidate.get("video_id") or "").strip()
        if not vid:
            updated_candidates.append(candidate)
            continue
        existing = _find_existing_task_for_vid(vid, task_kind="learning", source_type="youtube_keyword_discovery")
        if existing:
            candidate["queued_task_id"] = existing.get("task_id") or existing.get("task_id", "")
            reused.append({
                "video_id": vid,
                "task_id": existing.get("task_id"),
                "status": existing.get("status"),
            })
            updated_candidates.append(candidate)
            continue
        title = str(candidate.get("title") or "").strip() or f"关键词学习采样 {vid}"
        task = _create_task(
            vid=vid,
            task_type="video",
            title=title,
            source_type="youtube_keyword_discovery",
            task_kind="learning",
            visibility=visibility,
            created_by="discovery_collector",
        )
        with _task_lock:
            _ensure_task_store_loaded_locked()
            stored = _task_map.get(task["task_id"])
            if stored is not None:
                stored["source_url"] = str(candidate.get("video_url") or build_watch_url(vid))
                stored["updated_at"] = _now_iso()
                _persist_tasks_locked()
                task = _json_clone(stored)
        _enqueue_task(task["task_id"], priority=100)
        candidate["queued_task_id"] = task["task_id"]
        queued.append({
            "video_id": vid,
            "task_id": task["task_id"],
            "status": task.get("status"),
        })
        updated_candidates.append(candidate)
    return queued, updated_candidates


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
                "cover_mode": DEFAULT_COVER_MODE,
                "current_attempt_id": "",
                "active_attempt_id": "",
                "attempt_count": 0,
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
            task.setdefault("cover_mode", DEFAULT_COVER_MODE)
            task.setdefault("current_attempt_id", "")
            task.setdefault("active_attempt_id", "")
            task.setdefault("attempt_count", 0)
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
        "cover_mode": DEFAULT_COVER_MODE,
        "current_attempt_id": "",
        "active_attempt_id": "",
        "attempt_count": 0,
    }
    with _task_lock:
        _ensure_task_store_loaded_locked()
        _tasks.insert(0, task)
        _task_map[task["task_id"]] = task
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    _sync_task_control_plane(snap)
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
        if "current_attempt_id" in updates and updates["current_attempt_id"] is not _NO_CHANGE:
            task["current_attempt_id"] = str(updates["current_attempt_id"] or "")
        if "active_attempt_id" in updates and updates["active_attempt_id"] is not _NO_CHANGE:
            task["active_attempt_id"] = str(updates["active_attempt_id"] or "")
        if "attempt_count" in updates and updates["attempt_count"] is not _NO_CHANGE:
            try:
                task["attempt_count"] = max(0, int(updates["attempt_count"] or 0))
            except Exception:
                pass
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
    _sync_task_control_plane(snap)
    return snap


def _task_queue_priority(task: dict | None) -> int:
    task_kind = str((task or {}).get("task_kind") or "business").strip().lower()
    if task_kind == "learning":
        return 100
    if task_kind == "benchmark":
        return 50
    return 10


def _enqueue_task(task_id: str, *, priority: int | None = None) -> None:
    global _task_queue_seq
    task = _get_task(task_id)
    effective_priority = int(priority) if priority is not None else _task_queue_priority(task)
    with _pending_enqueue_lock:
        if task_id in _pending_task_ids:
            return
        _pending_task_ids.add(task_id)
        _task_queue_seq += 1
        queue_seq = _task_queue_seq
    _task_queue.put((effective_priority, queue_seq, task_id))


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
        task["current_attempt_id"] = ""
        task["line"] = line
        task["finished_at"] = ""
        logs = list(task.get("logs") or [])
        logs.append(line)
        task["logs"] = _clip_task_logs(logs)
        task.update(_build_task_public_fields(task))
        task["updated_at"] = now
        _persist_tasks_locked()
        snap = _json_clone(task)
    _broadcast_task_event(snap)
    _sync_task_control_plane(snap)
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

    trigger_type = "retry_pipeline" if int(task.get("attempt_count") or 0) > 0 else "initial"
    task, attempt = _prepare_task_attempt(task_id, trigger_type=trigger_type)
    if not task or not attempt:
        return

    vid = str(task.get("vid") or "").strip()
    task_type = str(task.get("type") or "video")
    source_type = str(task.get("source_type") or "")
    source_url = str(task.get("source_url") or "").strip()
    cover_mode = normalize_cover_mode(task.get("cover_mode") or DEFAULT_COVER_MODE)
    started_at = _now_iso()

    _mark_attempt_status(task_id, attempt, status="running", started_at=started_at)
    _update_task(
        task_id,
        status="running",
        stage="starting",
        progress=3,
        error="",
        error_code="",
        current_attempt_id=attempt["attempt_id"],
        line="任务已开始，准备读取输入",
    )

    original_print = print

    def task_print(*args, **kwargs):
        sep = kwargs.get("sep", " ")
        end = kwargs.get("end", "\n")
        text = sep.join(str(arg) for arg in args)
        if end and end != "\n":
            text += end
        original_print(*args, **kwargs)
        _append_pipeline_log(text)
        _append_task_log(task_id, text)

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

    import builtins

    old_print = builtins.print
    builtins.print = task_print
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
            attempt_context={
                "attempt_id": attempt["attempt_id"],
                "task_id": task_id,
                "attempt_no": attempt["attempt_no"],
                "prompt_fingerprint": attempt["prompt_fingerprint"],
                "config_snapshot_hash": attempt["config_snapshot_hash"],
                "model_settings_hash": attempt["model_settings_hash"],
                "score_version": attempt["score_version"],
            },
        )
        _update_task(task_id, status="running", progress=99, stage="sync_assets", error="", line="正在同步前端资源")
        _append_pipeline_log("🔄 sync_assets: 正在刷新前端资源")
        _sync_frontend_assets_for_vid(vid)
        _verify_synced_report_bundle(vid, task_type=task_type)

        pipeline_metrics_path = CACHE_DIR / f"{vid}.pipeline_metrics.json"
        pipeline_metrics = _safe_load_json(pipeline_metrics_path) or {}
        replace_stage_runs(
            attempt_id=attempt["attempt_id"],
            task_id=task_id,
            vid=vid,
            stages=pipeline_metrics.get("stages") if isinstance(pipeline_metrics, dict) else {},
        )
        artifacts = _collect_attempt_artifacts(vid, task_type=task_type, task_id=task_id, attempt_id=attempt["attempt_id"], mark_active=True)
        set_active_version(
            content_id=vid,
            task_id=task_id,
            attempt_id=attempt["attempt_id"],
            vid=vid,
            activated_at=_now_iso(),
            artifact_refs=artifacts,
            prompt_fingerprint=str(attempt.get("prompt_fingerprint") or ""),
            config_snapshot_hash=str(attempt.get("config_snapshot_hash") or ""),
            score_version=str(attempt.get("score_version") or _SCORE_VERSION),
        )
        finished_at = _now_iso()
        _mark_attempt_status(task_id, attempt, status="completed", started_at=started_at, finished_at=finished_at)
        _update_task(
            task_id,
            status="completed",
            progress=100,
            stage="completed",
            failed_stage="",
            error="",
            error_code="",
            active_attempt_id=attempt["attempt_id"],
            line="任务已完成，前端资源已同步",
        )
    except Exception as e:
        code = "sync_failed" if _is_frontend_sync_issue(str(e)) else "pipeline_failed"
        failed_stage = str((_get_task(task_id) or {}).get("stage") or task.get("stage") or "")
        pipeline_metrics_path = CACHE_DIR / f"{vid}.pipeline_metrics.json"
        pipeline_metrics = _safe_load_json(pipeline_metrics_path) or {}
        replace_stage_runs(
            attempt_id=attempt["attempt_id"],
            task_id=task_id,
            vid=vid,
            stages=pipeline_metrics.get("stages") if isinstance(pipeline_metrics, dict) else {},
            failed_stage=failed_stage,
            error_code=code,
            error=str(e),
        )
        _collect_attempt_artifacts(vid, task_type=task_type, task_id=task_id, attempt_id=attempt["attempt_id"], mark_active=False)
        finished_at = _now_iso()
        _mark_attempt_status(
            task_id,
            attempt,
            status="failed",
            failed_stage=failed_stage,
            error_code=code,
            error=str(e),
            started_at=started_at,
            finished_at=finished_at,
        )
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
        builtins.print = old_print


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
        item = _task_queue.get()
        task_id = item[2] if isinstance(item, tuple) else item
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

    def _extract_auth_token(self) -> str:
        auth_header = str(self.headers.get("Authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()

        parsed = urllib.parse.urlparse(self.path)
        query_token = urllib.parse.parse_qs(parsed.query).get("token", [""])[0].strip()
        if query_token:
            return query_token
        return ""

    def _check_auth(self, *, allow_missing_when_disabled: bool = True) -> bool:
        if not AUTH_TOKEN:
            return allow_missing_when_disabled
        token = self._extract_auth_token()
        return bool(token) and secrets.compare_digest(token, AUTH_TOKEN)

    def _require_auth(self) -> bool:
        if self._check_auth():
            return True
        self._json_err(401, "未授权，请提供有效的访问令牌")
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

        if path == "/model-settings.json":
            if not self._require_auth():
                return

        if path.startswith("/api/"):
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

        # GET /api/discovery/config
        if path == "/api/discovery/config":
            return self._json_ok({"config": _load_discovery_config(), "state": _load_discovery_state()})

        # GET /api/discovery/runs?query=xxx&limit=50
        if path == "/api/discovery/runs":
            qs = urllib.parse.parse_qs(parsed.query)
            query = str(qs.get("query", [""])[0] or "").strip()
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except Exception:
                limit = 50
            limit = max(1, min(500, limit))
            return self._json_ok({"runs": list_discovery_runs(query=query, limit=limit)})

        # GET /api/discovery/candidates?discovery_run_id=xxx&selected_only=1&limit=100
        if path == "/api/discovery/candidates":
            qs = urllib.parse.parse_qs(parsed.query)
            discovery_run_id = str(qs.get("discovery_run_id", [""])[0] or "").strip()
            selected_only = str(qs.get("selected_only", [""])[0] or "").strip() in {"1", "true", "yes", "on"}
            try:
                limit = int(qs.get("limit", ["100"])[0])
            except Exception:
                limit = 100
            limit = max(1, min(1000, limit))
            return self._json_ok({"candidates": list_discovery_candidates(discovery_run_id=discovery_run_id, selected_only=selected_only, limit=limit)})

        # GET /api/learning/market-signals?content_id=vid&window=7d&source=youtube&limit=100
        if path == "/api/learning/market-signals":
            qs = urllib.parse.parse_qs(parsed.query)
            content_id = str(qs.get("content_id", [""])[0] or "").strip()
            window = str(qs.get("window", [""])[0] or "").strip()
            source = str(qs.get("source", [""])[0] or "").strip()
            try:
                limit = int(qs.get("limit", ["100"])[0])
            except Exception:
                limit = 100
            limit = max(1, min(1000, limit))
            return self._json_ok({"rows": list_learning_market_signals(content_id=content_id, window=window, source=source, limit=limit)})

        # GET /api/learning/proposals?status=draft&proposal_kind=l1_gold_mismatch&limit=50
        if path == "/api/learning/proposals":
            qs = urllib.parse.parse_qs(parsed.query)
            status = str(qs.get("status", [""])[0] or "").strip()
            proposal_kind = str(qs.get("proposal_kind", [""])[0] or "").strip()
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except Exception:
                limit = 50
            limit = max(1, min(500, limit))
            return self._json_ok({"proposals": list_learning_proposals(status=status, proposal_kind=proposal_kind, limit=limit)})

        # GET /api/learning/evaluations?runner_name=learning_governance_suite&limit=50
        if path == "/api/learning/evaluations":
            qs = urllib.parse.parse_qs(parsed.query)
            runner_name = str(qs.get("runner_name", [""])[0] or "").strip()
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except Exception:
                limit = 50
            limit = max(1, min(500, limit))
            return self._json_ok({"evaluations": list_evaluation_runs(runner_name=runner_name, limit=limit)})

        # GET /api/learning/l1-gold?limit=50
        if path == "/api/learning/l1-gold":
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except Exception:
                limit = 50
            limit = max(1, min(200, limit))
            return self._json_ok({"samples": list_l1_gold_samples(limit=limit)})

        # GET /api/learning/features?kind=report_features&limit=50
        if path == "/api/learning/features":
            qs = urllib.parse.parse_qs(parsed.query)
            feature_kind = str(qs.get("kind", [""])[0] or "").strip()
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except Exception:
                limit = 50
            limit = max(1, min(500, limit))
            return self._json_ok({"snapshots": list_feature_snapshots(feature_kind=feature_kind, limit=limit)})

        # GET /api/learning/attempts?status=completed&active_only=1&limit=100
        if path == "/api/learning/attempts":
            qs = urllib.parse.parse_qs(parsed.query)
            status_values = [str(item or "").strip() for item in qs.get("status", []) if str(item or "").strip()]
            active_only = str(qs.get("active_only", [""])[0] or "").strip() in {"1", "true", "yes", "on"}
            try:
                limit = int(qs.get("limit", ["100"])[0])
            except Exception:
                limit = 100
            limit = max(1, min(1000, limit))
            statuses = tuple(status_values) if status_values else None
            return self._json_ok({"attempts": list_attempts(statuses=statuses, only_active=active_only, limit=limit)})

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

        # POST /api/discovery/config
        if path == "/api/discovery/config":
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                return self._json_err(400, "invalid JSON")
            config = _save_discovery_config(data if isinstance(data, dict) else {})
            return self._json_ok({"ok": True, "config": config})

        # POST /api/discovery/run-once
        if path == "/api/discovery/run-once":
            result = _run_auto_discovery_once()
            return self._json_ok({"ok": True, **result})

        # POST /api/discovery/keyword-run
        if path == "/api/discovery/keyword-run":
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                return self._json_err(400, "invalid JSON")
            queries = [str(item or "").strip() for item in (data or {}).get("queries", []) if str(item or "").strip()]
            if not queries:
                return self._json_err(400, "queries 不能为空")
            try:
                max_results_per_query = int((data or {}).get("max_results_per_query", 10))
            except Exception:
                max_results_per_query = 10
            try:
                lookback_days = int((data or {}).get("lookback_days", 30))
            except Exception:
                lookback_days = 30
            try:
                select_top_n = int((data or {}).get("select_top_n", 5))
            except Exception:
                select_top_n = 5
            enqueue_learning = bool((data or {}).get("enqueue_learning", True))
            result = discover_keyword_candidates(
                queries=queries,
                max_results_per_query=max(1, min(50, max_results_per_query)),
                order=str((data or {}).get("order") or "relevance"),
                region_code=str((data or {}).get("region_code") or "").strip(),
                relevance_language=str((data or {}).get("relevance_language") or "").strip(),
                lookback_days=max(0, lookback_days),
                select_top_n=max(1, select_top_n),
            )
            queued: list[dict] = []
            candidates = result.get("candidates") or []
            if enqueue_learning:
                queued, updated_candidates = _queue_learning_tasks_from_candidates(candidates)
                replace_discovery_candidates(discovery_run_id=str(result.get("discovery_run_id") or ""), candidates=updated_candidates)
                result["candidates"] = updated_candidates
            return self._json_ok({"ok": True, **result, "queued_learning_tasks": queued})

        # POST /api/learning/market-signals/import
        if path == "/api/learning/market-signals/import":
            body = self._read_body()
            try:
                data = json.loads(body)
            except Exception:
                return self._json_err(400, "invalid JSON")
            rows = data.get("rows") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                return self._json_err(400, "rows 必须是数组")
            result = import_learning_market_signals([row for row in rows if isinstance(row, dict)])
            return self._json_ok({"ok": True, **result})

        # POST /api/learning/shadow-cycle
        if path == "/api/learning/shadow-cycle":
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                return self._json_err(400, "invalid JSON")
            try:
                limit = int((data or {}).get("limit", 100))
            except Exception:
                limit = 100
            limit = max(1, min(1000, limit))
            market_window = str((data or {}).get("market_window") or "7d").strip()
            result = run_shadow_cycle(limit=limit, market_window=market_window)
            return self._json_ok({"ok": True, **result})

        # POST /api/learning/l1-gold/sync
        if path == "/api/learning/l1-gold/sync":
            result = sync_l1_gold_samples()
            return self._json_ok({"ok": True, **result})

        # POST /api/learning/proposals/{proposal_id}/review
        if path.startswith("/api/learning/proposals/") and path.endswith("/review"):
            proposal_id = path[len("/api/learning/proposals/") : -len("/review")].strip().strip("/")
            if not proposal_id:
                return self._json_err(400, "missing proposal_id")
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                return self._json_err(400, "invalid JSON")
            status = str((data or {}).get("status") or "").strip()
            review_note = str((data or {}).get("note") or "").strip()
            if status not in {"accepted", "rejected", "draft"}:
                return self._json_err(400, "status 必须是 accepted / rejected / draft")
            updated = update_learning_proposal_review(proposal_id=proposal_id, status=status, review_note=review_note)
            if not updated:
                return self._json_err(404, "proposal not found")
            return self._json_ok({"ok": True, "proposal": updated})

        # POST /api/learning/governance/run
        if path == "/api/learning/governance/run":
            body = self._read_body()
            try:
                data = json.loads(body) if body else {}
            except Exception:
                return self._json_err(400, "invalid JSON")
            result = run_learning_governance_suite(
                include_cover_benchmark=bool((data or {}).get("include_cover_benchmark")),
                include_heatmap=bool((data or {}).get("include_heatmap")),
                proposal_id=str((data or {}).get("proposal_id") or "").strip(),
            )
            status_code = 200 if result.get("passed") else 400
            if status_code == 200:
                return self._json_ok({"ok": True, **result})
            return self._json_err(status_code, "学习治理门禁未通过", result)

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
    _ensure_discovery_watchdog()

    print(f"Serving static root {WEB_DIR} on http://localhost:{PORT}")
    print(f"bench50 历史任务回填：created={backfill_summary['created']} skipped={backfill_summary['skipped']}")
    print(f"GET/POST /model-settings.json -> {SETTINGS_FILE}")
    print(f"GET      /reports/*           -> {REPORTS_DIR}")
    print("GET  /api/prompts             -> list prompts")
    print("GET  /api/prompts/content     -> read prompt")
    print("PUT  /api/prompts/content     -> write prompt")
    print("POST /api/validate-settings   -> validate settings")
    print("POST /api/analyze             -> submit video task")
    print("POST /api/analyze-text        -> submit text task")
    print("GET  /api/tasks               -> list recent tasks")
    print("GET  /api/tasks/{id}          -> task detail")
    print("GET  /api/tasks/{id}/logs     -> task recent logs")
    print("GET  /api/tasks/events        -> task SSE events")
    print("GET  /api/discovery/config    -> discovery watchdog config + state")
    print("GET  /api/discovery/runs      -> discovery run history")
    print("GET  /api/discovery/candidates -> discovery candidates")
    print("POST /api/discovery/config    -> update discovery watchdog config")
    print("POST /api/discovery/run-once  -> trigger one discovery watchdog cycle")
    print("POST /api/discovery/keyword-run -> run one keyword discovery job")
    print("POST /api/tasks/{id}/retry-sync -> retry sync only")
    print("POST /api/tasks/{id}/retry-pipeline -> re-run full pipeline (same task id)")
    print("POST /api/pipeline-run        -> run pipeline")
    print("GET  /api/pipeline-logs       -> SSE logs")
    print("POST /api/pipeline-stop       -> stop pipeline")
    if AUTH_TOKEN:
        print("🔐 已启用 AUDIT_BEARER_TOKEN 访问保护", flush=True)
    else:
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
