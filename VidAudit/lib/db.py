#!/usr/bin/env python3
"""SQLite 结构化控制面与学习索引层。

职责：
1. 建表、连接管理
2. 维护主链最新视频索引（兼容旧前端/脚本读取）
3. 记录 task / attempt / stage / artifact / active version 控制面数据
4. 记录学习副链的 market signals / feature snapshots / proposals / evaluations

位置：data/audit.db（自动创建）
与 JSON 文件的关系：JSON 仍是主链中间产物与前端契约，SQLite 负责控制面与学习索引。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import os as _os

def _resolve_db_path() -> Path:
    override = _os.environ.get("VIDAUDIT_DB_PATH", "").strip()
    return Path(override) if override else (Path(__file__).resolve().parent.parent / "data" / "audit.db")

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS videos (
    vid             TEXT PRIMARY KEY,
    title           TEXT,
    title_zh        TEXT,
    channel         TEXT,
    duration        INTEGER,
    view_count      INTEGER,
    like_count      INTEGER,
    comment_count   INTEGER,
    upload_date     TEXT,
    d1a             REAL,
    d1b             REAL,
    d2              REAL,
    d3              REAL,
    d4              REAL,
    d5              REAL,
    d6              REAL,
    weighted        REAL,
    grade           TEXT,
    audience        TEXT,
    confidence      TEXT,
    issue_count     INTEGER,
    audit_verdict   TEXT,
    audit_issues    TEXT,
    models_json     TEXT,
    architecture    TEXT,
    oneliner        TEXT,
    cover_grade     TEXT,
    has_heatmap     INTEGER DEFAULT 0,
    has_translation INTEGER DEFAULT 0,
    report_path     TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_videos_grade ON videos(grade);
CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel);
CREATE INDEX IF NOT EXISTS idx_videos_weighted ON videos(weighted);
CREATE INDEX IF NOT EXISTS idx_videos_upload_date ON videos(upload_date);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    vid             TEXT NOT NULL REFERENCES videos(vid),
    generated_at    TEXT,
    total_sec       REAL,
    total_tokens    INTEGER,
    translate_sec   REAL,
    story_sec       REAL,
    story_tokens    INTEGER,
    data_sec        REAL,
    data_tokens     INTEGER,
    cover_sec       REAL,
    cover_tokens    INTEGER,
    ops_sec         REAL,
    ops_tokens      INTEGER,
    distill_sec     REAL,
    distill_tokens  INTEGER,
    audit_sec       REAL,
    audit_tokens    INTEGER,
    has_retry       INTEGER DEFAULT 0,
    retry_sec       REAL,
    retry_tokens    INTEGER,
    stages_json     TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_runs_vid ON pipeline_runs(vid);
CREATE INDEX IF NOT EXISTS idx_runs_generated ON pipeline_runs(generated_at);

CREATE TABLE IF NOT EXISTS translation_metrics (
    vid                 TEXT PRIMARY KEY REFERENCES videos(vid),
    generated_at        TEXT,
    en_len              INTEGER,
    zh_len              INTEGER,
    term_consistency    REAL,
    timestamp_validity  REAL,
    avg_line_length     REAL,
    fragment_ratio      REAL,
    line_count          INTEGER,
    term_expected       INTEGER,
    term_matched        INTEGER,
    term_count          INTEGER,
    term_details_json   TEXT,
    created_at          TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id               TEXT PRIMARY KEY,
    vid                   TEXT NOT NULL,
    title                 TEXT,
    task_type             TEXT,
    source_type           TEXT,
    task_kind             TEXT,
    visibility            TEXT,
    created_by            TEXT,
    source_url            TEXT,
    cover_mode            TEXT,
    status                TEXT,
    stage                 TEXT,
    progress              INTEGER,
    error                 TEXT,
    error_code            TEXT,
    failed_stage          TEXT,
    line                  TEXT,
    logs_json             TEXT,
    artifact_summary_json TEXT,
    artifact_incomplete   INTEGER DEFAULT 0,
    can_retry_sync        INTEGER DEFAULT 0,
    can_retry_pipeline    INTEGER DEFAULT 0,
    current_attempt_id    TEXT,
    active_attempt_id     TEXT,
    attempt_count         INTEGER DEFAULT 0,
    created_at            TEXT,
    updated_at            TEXT,
    finished_at           TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_vid ON tasks(vid);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_updated_at ON tasks(updated_at);

CREATE TABLE IF NOT EXISTS attempts (
    attempt_id            TEXT PRIMARY KEY,
    task_id               TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    vid                   TEXT NOT NULL,
    attempt_no            INTEGER NOT NULL,
    trigger_type          TEXT,
    status                TEXT,
    failed_stage          TEXT,
    error_code            TEXT,
    error                 TEXT,
    report_schema_version TEXT,
    score_version         TEXT,
    prompt_fingerprint    TEXT,
    config_snapshot_hash  TEXT,
    model_settings_hash   TEXT,
    cover_mode            TEXT,
    distill_scoring_mode  TEXT,
    started_at            TEXT,
    finished_at           TEXT,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_task_attempt_no ON attempts(task_id, attempt_no);
CREATE INDEX IF NOT EXISTS idx_attempts_vid ON attempts(vid);
CREATE INDEX IF NOT EXISTS idx_attempts_status ON attempts(status);
CREATE INDEX IF NOT EXISTS idx_attempts_started_at ON attempts(started_at);

CREATE TABLE IF NOT EXISTS stage_runs (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id            TEXT NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    task_id               TEXT,
    vid                   TEXT NOT NULL,
    stage_name            TEXT NOT NULL,
    status                TEXT,
    sec                   REAL,
    tokens                INTEGER,
    used_model            TEXT,
    used_endpoint         TEXT,
    used_base_url         TEXT,
    candidate_index       INTEGER,
    failed                INTEGER DEFAULT 0,
    error_code            TEXT,
    error                 TEXT
);
CREATE INDEX IF NOT EXISTS idx_stage_runs_attempt ON stage_runs(attempt_id);
CREATE INDEX IF NOT EXISTS idx_stage_runs_stage ON stage_runs(stage_name);

CREATE TABLE IF NOT EXISTS artifact_refs (
    artifact_id           TEXT PRIMARY KEY,
    attempt_id            TEXT NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    task_id               TEXT,
    vid                   TEXT NOT NULL,
    kind                  TEXT NOT NULL,
    stage_name            TEXT,
    rel_path              TEXT NOT NULL,
    file_name             TEXT NOT NULL,
    content_hash          TEXT,
    size_bytes            INTEGER,
    storage_tier          TEXT,
    retention_class       TEXT,
    is_active             INTEGER DEFAULT 0,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_artifact_refs_attempt ON artifact_refs(attempt_id);
CREATE INDEX IF NOT EXISTS idx_artifact_refs_kind ON artifact_refs(kind);
CREATE INDEX IF NOT EXISTS idx_artifact_refs_active ON artifact_refs(is_active);

CREATE TABLE IF NOT EXISTS active_versions (
    content_id            TEXT PRIMARY KEY,
    task_id               TEXT,
    attempt_id            TEXT NOT NULL REFERENCES attempts(attempt_id),
    vid                   TEXT NOT NULL,
    activated_at          TEXT,
    report_rel_path       TEXT,
    summary_rel_path      TEXT,
    meta_rel_path         TEXT,
    pipeline_metrics_rel_path TEXT,
    prompt_fingerprint    TEXT,
    config_snapshot_hash  TEXT,
    score_version         TEXT
);
CREATE INDEX IF NOT EXISTS idx_active_versions_attempt ON active_versions(attempt_id);

CREATE TABLE IF NOT EXISTS market_signals (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id            TEXT NOT NULL,
    source                TEXT NOT NULL,
    window                TEXT NOT NULL,
    captured_at           TEXT NOT NULL,
    ctr                   REAL,
    avg_watch_time        REAL,
    completion_rate       REAL,
    engagement_rate       REAL,
    conversion_rate       REAL,
    payload_json          TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_market_signals_unique ON market_signals(content_id, source, window, captured_at);
CREATE INDEX IF NOT EXISTS idx_market_signals_content_window ON market_signals(content_id, window, captured_at DESC);

CREATE TABLE IF NOT EXISTS learning_samples (
    sample_id             TEXT PRIMARY KEY,
    attempt_id            TEXT REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    task_id               TEXT,
    vid                   TEXT NOT NULL,
    sample_class          TEXT,
    source_label          TEXT,
    payload_json          TEXT NOT NULL,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_learning_samples_attempt ON learning_samples(attempt_id);
CREATE INDEX IF NOT EXISTS idx_learning_samples_class ON learning_samples(sample_class);

CREATE TABLE IF NOT EXISTS feature_snapshots (
    snapshot_id           TEXT PRIMARY KEY,
    attempt_id            TEXT NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    task_id               TEXT,
    vid                   TEXT NOT NULL,
    feature_kind          TEXT NOT NULL,
    feature_version       TEXT,
    payload_json          TEXT NOT NULL,
    source_rel_path       TEXT,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_feature_snapshots_attempt ON feature_snapshots(attempt_id);
CREATE INDEX IF NOT EXISTS idx_feature_snapshots_kind ON feature_snapshots(feature_kind);

CREATE TABLE IF NOT EXISTS learning_proposals (
    proposal_id           TEXT PRIMARY KEY,
    based_on_attempt_id   TEXT,
    content_id            TEXT,
    proposal_kind         TEXT NOT NULL,
    title                 TEXT NOT NULL,
    summary               TEXT NOT NULL,
    confidence            TEXT,
    payload_json          TEXT,
    status                TEXT DEFAULT 'draft',
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_learning_proposals_kind ON learning_proposals(proposal_kind);
CREATE INDEX IF NOT EXISTS idx_learning_proposals_status ON learning_proposals(status);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    evaluation_id         TEXT PRIMARY KEY,
    proposal_id           TEXT,
    runner_name           TEXT NOT NULL,
    baseline_label        TEXT,
    candidate_label       TEXT,
    dataset_name          TEXT,
    status                TEXT,
    result_summary_json   TEXT,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_evaluation_runs_proposal ON evaluation_runs(proposal_id);
CREATE INDEX IF NOT EXISTS idx_evaluation_runs_runner ON evaluation_runs(runner_name);

CREATE TABLE IF NOT EXISTS discovery_runs (
    discovery_run_id      TEXT PRIMARY KEY,
    source                TEXT NOT NULL,
    query                 TEXT NOT NULL,
    order_by              TEXT,
    region_code           TEXT,
    relevance_language    TEXT,
    published_after       TEXT,
    max_results           INTEGER,
    discovered_count      INTEGER DEFAULT 0,
    selected_count        INTEGER DEFAULT 0,
    status                TEXT,
    result_summary_json   TEXT,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_discovery_runs_query ON discovery_runs(query, created_at DESC);

CREATE TABLE IF NOT EXISTS discovery_candidates (
    candidate_id          TEXT PRIMARY KEY,
    discovery_run_id      TEXT NOT NULL REFERENCES discovery_runs(discovery_run_id) ON DELETE CASCADE,
    video_id              TEXT NOT NULL,
    video_url             TEXT,
    title                 TEXT,
    channel_title         TEXT,
    published_at          TEXT,
    duration_sec          INTEGER,
    view_count            INTEGER,
    daily_views           REAL,
    discovery_score       REAL,
    queued_task_id        TEXT,
    selected_for_learning INTEGER DEFAULT 0,
    payload_json          TEXT,
    created_at            TEXT DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_discovery_candidates_run_video ON discovery_candidates(discovery_run_id, video_id);
CREATE INDEX IF NOT EXISTS idx_discovery_candidates_video ON discovery_candidates(video_id, created_at DESC);
"""


def get_connection() -> sqlite3.Connection:
    """获取数据库连接（自动建表）。调用方负责 close。"""
    db_path = _resolve_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    _init_db(conn)
    return conn


def _init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA_SQL)


def _safe_float(val) -> float | None:
    try:
        v = float(val)
        if v != v:
            return None
        return v
    except Exception:
        return None


def _safe_int(val) -> int | None:
    try:
        return int(val)
    except Exception:
        return None


def _safe_text(val) -> str:
    return str(val or "").strip()


def _json_dumps(data) -> str:
    return json.dumps(data, ensure_ascii=False)


def _to_bool_int(value) -> int:
    return 1 if bool(value) else 0


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]


def _sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_scores(report_text: str) -> dict:
    m = re.search(r'<!--scores:(.*?)-->', report_text)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}


def _parse_report_meta(report_text: str) -> dict:
    m = re.search(r'<!--meta:(.*?)-->', report_text)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}


def _parse_pipeline_models(report_text: str) -> dict:
    m = re.search(r'<!--pipeline-models:(.*?)-->', report_text)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}


def _parse_audit_verdict(report_text: str) -> dict:
    m = re.search(r'<!--audit-verdict:(.*?)-->', report_text)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}


def _parse_oneliner(report_text: str) -> str:
    m = re.search(r'^##\s*快速定位\s*$\n+(.+)', report_text, re.M)
    if not m:
        m = re.search(r'^##\s*一句话结论\s*$\n+(.+)', report_text, re.M)
    return m.group(1).strip() if m else ""


def sync_video(
    vid: str,
    meta: dict,
    report_text: str,
    pipeline_metrics: dict | None = None,
    translation_metrics: dict | None = None,
):
    """Pipeline 完成后调用：将结构化视频索引同步到 SQLite。"""
    conn = get_connection()
    try:
        _sync_videos_table(conn, vid, meta, report_text)
        if pipeline_metrics:
            _sync_runs_table(conn, vid, pipeline_metrics)
        if translation_metrics:
            _sync_translation_table(conn, vid, translation_metrics)
        conn.commit()
    finally:
        conn.close()


def _sync_videos_table(conn: sqlite3.Connection, vid: str, meta: dict, report_text: str) -> None:
    rm = _parse_report_meta(report_text)
    scores = _parse_scores(report_text)
    pm = _parse_pipeline_models(report_text)
    av = _parse_audit_verdict(report_text)
    oneliner = _parse_oneliner(report_text)

    cover_grade = ""
    cg = re.search(r'\*\*总评\*\*\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?', report_text, re.I)
    if not cg:
        cg = re.search(r'\*\*总评\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?', report_text, re.I)
    if cg:
        cover_grade = cg.group(1).upper()

    conn.execute(
        """INSERT INTO videos (
            vid, title, title_zh, channel, duration,
            view_count, like_count, comment_count, upload_date,
            d1a, d1b, d2, d3, d4, d5, d6, weighted,
            grade, audience, confidence, issue_count,
            audit_verdict, audit_issues, models_json, architecture,
            oneliner, cover_grade, report_path, updated_at
        ) VALUES (
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, datetime('now')
        ) ON CONFLICT(vid) DO UPDATE SET
            title=excluded.title, title_zh=excluded.title_zh, channel=excluded.channel,
            duration=excluded.duration, view_count=excluded.view_count,
            like_count=excluded.like_count, comment_count=excluded.comment_count,
            upload_date=excluded.upload_date,
            d1a=excluded.d1a, d1b=excluded.d1b, d2=excluded.d2, d3=excluded.d3,
            d4=excluded.d4, d5=excluded.d5, d6=excluded.d6, weighted=excluded.weighted,
            grade=excluded.grade, audience=excluded.audience, confidence=excluded.confidence,
            issue_count=excluded.issue_count, audit_verdict=excluded.audit_verdict,
            audit_issues=excluded.audit_issues, models_json=excluded.models_json,
            architecture=excluded.architecture, oneliner=excluded.oneliner,
            cover_grade=excluded.cover_grade, report_path=excluded.report_path,
            updated_at=datetime('now')
        """,
        (
            vid,
            meta.get("title", ""),
            rm.get("title_zh") or meta.get("title_zh", ""),
            meta.get("channel", ""),
            _safe_int(meta.get("duration") or meta.get("duration_sec")),
            _safe_int(meta.get("view_count")),
            _safe_int(meta.get("like_count")),
            _safe_int(meta.get("comment_count")),
            meta.get("upload_date", ""),
            _safe_float(scores.get("d1a")),
            _safe_float(scores.get("d1b")),
            _safe_float(scores.get("d2")),
            _safe_float(scores.get("d3")),
            _safe_float(scores.get("d4")),
            _safe_float(scores.get("d5")),
            _safe_float(scores.get("d6")),
            _safe_float(scores.get("weighted")),
            rm.get("score", ""),
            rm.get("audience", ""),
            rm.get("confidence", ""),
            _safe_int(rm.get("improvement_count") or rm.get("issues", 0)),
            av.get("verdict", ""),
            json.dumps(av.get("issues", []), ensure_ascii=False) if av.get("issues") else "[]",
            json.dumps(pm, ensure_ascii=False) if pm else "{}",
            pm.get("architecture", ""),
            oneliner,
            cover_grade,
            f"{vid}.report.md",
        ),
    )


def _sync_runs_table(conn: sqlite3.Connection, vid: str, metrics: dict) -> None:
    stages = metrics.get("stages", {})

    def _stage_sec(key: str) -> float | None:
        s = stages.get(key)
        if isinstance(s, dict):
            return _safe_float(s.get("sec"))
        return None

    def _stage_tokens(key: str) -> int | None:
        s = stages.get(key)
        if isinstance(s, dict):
            return _safe_int(s.get("tokens"))
        return None

    total_tokens = sum(
        _safe_int(s.get("tokens")) or 0
        for s in stages.values()
        if isinstance(s, dict) and s.get("tokens")
    )

    has_retry = 1 if any("retry" in k for k in stages) else 0

    conn.execute(
        """INSERT INTO pipeline_runs (
            vid, generated_at, total_sec, total_tokens,
            translate_sec, story_sec, story_tokens,
            data_sec, data_tokens, cover_sec, cover_tokens,
            ops_sec, ops_tokens, distill_sec, distill_tokens,
            audit_sec, audit_tokens, has_retry,
            retry_sec, retry_tokens, stages_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            vid,
            metrics.get("generated_at", ""),
            _safe_float(metrics.get("total_sec")),
            total_tokens or None,
            _stage_sec("step_00_01_translate"),
            _stage_sec("step_01_01_story"),
            _stage_tokens("step_01_01_story"),
            _stage_sec("step_01_02_data"),
            _stage_tokens("step_01_02_data"),
            _stage_sec("step_01_03_cover"),
            _stage_tokens("step_01_03_cover"),
            _stage_sec("step_01_06_scoring"),
            _stage_tokens("step_01_06_scoring"),
            _stage_sec("step_03_01_distill"),
            _stage_tokens("step_03_01_distill"),
            _stage_sec("step_03_05_grade_fix"),
            _stage_tokens("step_03_05_grade_fix"),
            has_retry,
            _stage_sec("step3_retry"),
            _stage_tokens("step3_retry"),
            json.dumps(stages, ensure_ascii=False),
        ),
    )


def _sync_translation_table(conn: sqlite3.Connection, vid: str, tm: dict) -> None:
    conn.execute(
        """INSERT INTO translation_metrics (
            vid, generated_at, en_len, zh_len,
            term_consistency, timestamp_validity,
            avg_line_length, fragment_ratio, line_count,
            term_expected, term_matched, term_count,
            term_details_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(vid) DO UPDATE SET
            generated_at=excluded.generated_at, en_len=excluded.en_len, zh_len=excluded.zh_len,
            term_consistency=excluded.term_consistency, timestamp_validity=excluded.timestamp_validity,
            avg_line_length=excluded.avg_line_length, fragment_ratio=excluded.fragment_ratio,
            line_count=excluded.line_count, term_expected=excluded.term_expected,
            term_matched=excluded.term_matched, term_count=excluded.term_count,
            term_details_json=excluded.term_details_json
        """,
        (
            vid,
            tm.get("generated_at", ""),
            _safe_int(tm.get("en_len")),
            _safe_int(tm.get("zh_len")),
            _safe_float(tm.get("term_consistency")),
            _safe_float(tm.get("timestamp_validity")),
            _safe_float(tm.get("avg_line_length")),
            _safe_float(tm.get("fragment_ratio")),
            _safe_int(tm.get("line_count")),
            _safe_int(tm.get("term_expected")),
            _safe_int(tm.get("term_matched")),
            _safe_int(tm.get("term_count")),
            json.dumps(tm.get("term_details", []), ensure_ascii=False)
            if tm.get("term_details")
            else None,
        ),
    )


def upsert_task(task: dict) -> None:
    task_id = _safe_text(task.get("task_id"))
    if not task_id:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO tasks (
                task_id, vid, title, task_type, source_type, task_kind, visibility,
                created_by, source_url, cover_mode, status, stage, progress, error,
                error_code, failed_stage, line, logs_json, artifact_summary_json,
                artifact_incomplete, can_retry_sync, can_retry_pipeline,
                current_attempt_id, active_attempt_id, attempt_count,
                created_at, updated_at, finished_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?
            )
            ON CONFLICT(task_id) DO UPDATE SET
                vid=excluded.vid,
                title=excluded.title,
                task_type=excluded.task_type,
                source_type=excluded.source_type,
                task_kind=excluded.task_kind,
                visibility=excluded.visibility,
                created_by=excluded.created_by,
                source_url=excluded.source_url,
                cover_mode=excluded.cover_mode,
                status=excluded.status,
                stage=excluded.stage,
                progress=excluded.progress,
                error=excluded.error,
                error_code=excluded.error_code,
                failed_stage=excluded.failed_stage,
                line=excluded.line,
                logs_json=excluded.logs_json,
                artifact_summary_json=excluded.artifact_summary_json,
                artifact_incomplete=excluded.artifact_incomplete,
                can_retry_sync=excluded.can_retry_sync,
                can_retry_pipeline=excluded.can_retry_pipeline,
                current_attempt_id=excluded.current_attempt_id,
                active_attempt_id=excluded.active_attempt_id,
                attempt_count=excluded.attempt_count,
                created_at=COALESCE(tasks.created_at, excluded.created_at),
                updated_at=excluded.updated_at,
                finished_at=excluded.finished_at
            """,
            (
                task_id,
                _safe_text(task.get("vid")),
                _safe_text(task.get("title")),
                _safe_text(task.get("type")),
                _safe_text(task.get("source_type")),
                _safe_text(task.get("task_kind")),
                _safe_text(task.get("visibility")),
                _safe_text(task.get("created_by")),
                _safe_text(task.get("source_url")),
                _safe_text(task.get("cover_mode")),
                _safe_text(task.get("status")),
                _safe_text(task.get("stage")),
                _safe_int(task.get("progress")) or 0,
                _safe_text(task.get("error")),
                _safe_text(task.get("error_code")),
                _safe_text(task.get("failed_stage")),
                _safe_text(task.get("line")),
                _json_dumps(task.get("logs") or []),
                _json_dumps(task.get("artifact_summary") or {}),
                _to_bool_int(task.get("artifact_incomplete")),
                _to_bool_int(task.get("can_retry_sync")),
                _to_bool_int(task.get("can_retry_pipeline")),
                _safe_text(task.get("current_attempt_id")),
                _safe_text(task.get("active_attempt_id")),
                _safe_int(task.get("attempt_count")) or 0,
                _safe_text(task.get("created_at")),
                _safe_text(task.get("updated_at")),
                _safe_text(task.get("finished_at")),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def upsert_attempt(
    *,
    attempt_id: str,
    task_id: str,
    vid: str,
    attempt_no: int,
    trigger_type: str,
    status: str,
    failed_stage: str = "",
    error_code: str = "",
    error: str = "",
    report_schema_version: str = "",
    score_version: str = "",
    prompt_fingerprint: str = "",
    config_snapshot_hash: str = "",
    model_settings_hash: str = "",
    cover_mode: str = "",
    distill_scoring_mode: str = "",
    started_at: str = "",
    finished_at: str = "",
) -> None:
    if not attempt_id or not task_id or not vid:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO attempts (
                attempt_id, task_id, vid, attempt_no, trigger_type, status,
                failed_stage, error_code, error, report_schema_version,
                score_version, prompt_fingerprint, config_snapshot_hash,
                model_settings_hash, cover_mode, distill_scoring_mode,
                started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(attempt_id) DO UPDATE SET
                task_id=excluded.task_id,
                vid=excluded.vid,
                attempt_no=excluded.attempt_no,
                trigger_type=excluded.trigger_type,
                status=excluded.status,
                failed_stage=excluded.failed_stage,
                error_code=excluded.error_code,
                error=excluded.error,
                report_schema_version=excluded.report_schema_version,
                score_version=excluded.score_version,
                prompt_fingerprint=excluded.prompt_fingerprint,
                config_snapshot_hash=excluded.config_snapshot_hash,
                model_settings_hash=excluded.model_settings_hash,
                cover_mode=excluded.cover_mode,
                distill_scoring_mode=excluded.distill_scoring_mode,
                started_at=COALESCE(attempts.started_at, excluded.started_at),
                finished_at=excluded.finished_at
            """,
            (
                attempt_id,
                task_id,
                vid,
                int(attempt_no),
                _safe_text(trigger_type),
                _safe_text(status),
                _safe_text(failed_stage),
                _safe_text(error_code),
                _safe_text(error),
                _safe_text(report_schema_version),
                _safe_text(score_version),
                _safe_text(prompt_fingerprint),
                _safe_text(config_snapshot_hash),
                _safe_text(model_settings_hash),
                _safe_text(cover_mode),
                _safe_text(distill_scoring_mode),
                _safe_text(started_at),
                _safe_text(finished_at),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def replace_stage_runs(
    *,
    attempt_id: str,
    task_id: str,
    vid: str,
    stages: dict | None,
    failed_stage: str = "",
    error_code: str = "",
    error: str = "",
) -> None:
    if not attempt_id or not vid:
        return
    conn = get_connection()
    try:
        conn.execute("DELETE FROM stage_runs WHERE attempt_id = ?", (attempt_id,))
        rows = []
        stages = stages or {}
        for stage_name in sorted(stages.keys()):
            payload = stages.get(stage_name)
            if not isinstance(payload, dict):
                continue
            rows.append(
                (
                    attempt_id,
                    task_id,
                    vid,
                    stage_name,
                    "failed" if payload.get("failed") else "completed",
                    _safe_float(payload.get("sec")),
                    _safe_int(payload.get("tokens")),
                    _safe_text(payload.get("used_model")),
                    _safe_text(payload.get("used_endpoint")),
                    _safe_text(payload.get("used_base_url")),
                    _safe_int(payload.get("candidate_index")),
                    _to_bool_int(payload.get("failed")),
                    _safe_text(payload.get("error_code")),
                    _safe_text(payload.get("error")),
                )
            )

        if failed_stage and not any(row[3] == failed_stage for row in rows):
            rows.append(
                (
                    attempt_id,
                    task_id,
                    vid,
                    failed_stage,
                    "failed",
                    None,
                    None,
                    "",
                    "",
                    "",
                    None,
                    1,
                    _safe_text(error_code),
                    _safe_text(error),
                )
            )

        if rows:
            conn.executemany(
                """INSERT INTO stage_runs (
                    attempt_id, task_id, vid, stage_name, status, sec, tokens,
                    used_model, used_endpoint, used_base_url, candidate_index,
                    failed, error_code, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        conn.commit()
    finally:
        conn.close()


def replace_artifact_refs(
    *,
    attempt_id: str,
    task_id: str,
    vid: str,
    artifacts: list[dict],
) -> None:
    if not attempt_id or not vid:
        return
    conn = get_connection()
    try:
        conn.execute("DELETE FROM artifact_refs WHERE attempt_id = ?", (attempt_id,))
        rows = []
        for item in artifacts or []:
            rel_path = _safe_text(item.get("rel_path"))
            file_name = _safe_text(item.get("file_name"))
            if not rel_path or not file_name:
                continue
            rows.append(
                (
                    _safe_text(item.get("artifact_id")) or hashlib.sha256(f"{attempt_id}:{rel_path}".encode("utf-8")).hexdigest()[:32],
                    attempt_id,
                    task_id,
                    vid,
                    _safe_text(item.get("kind")),
                    _safe_text(item.get("stage_name")),
                    rel_path,
                    file_name,
                    _safe_text(item.get("content_hash")),
                    _safe_int(item.get("size_bytes")),
                    _safe_text(item.get("storage_tier")) or "warm",
                    _safe_text(item.get("retention_class")) or "attempt_archive",
                    _to_bool_int(item.get("is_active")),
                )
            )
        if rows:
            conn.executemany(
                """INSERT INTO artifact_refs (
                    artifact_id, attempt_id, task_id, vid, kind, stage_name,
                    rel_path, file_name, content_hash, size_bytes,
                    storage_tier, retention_class, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        conn.commit()
    finally:
        conn.close()


def set_active_version(
    *,
    content_id: str,
    task_id: str,
    attempt_id: str,
    vid: str,
    activated_at: str,
    artifact_refs: list[dict],
    prompt_fingerprint: str = "",
    config_snapshot_hash: str = "",
    score_version: str = "",
) -> None:
    if not content_id or not attempt_id or not vid:
        return

    report_rel = ""
    summary_rel = ""
    meta_rel = ""
    pipeline_metrics_rel = ""
    for item in artifacts_by_kind(artifact_refs).values():
        kind = item.get("kind")
        if kind == "report":
            report_rel = item.get("rel_path", "")
        elif kind == "summary":
            summary_rel = item.get("rel_path", "")
        elif kind == "meta":
            meta_rel = item.get("rel_path", "")
        elif kind == "pipeline_metrics":
            pipeline_metrics_rel = item.get("rel_path", "")

    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO active_versions (
                content_id, task_id, attempt_id, vid, activated_at,
                report_rel_path, summary_rel_path, meta_rel_path,
                pipeline_metrics_rel_path, prompt_fingerprint,
                config_snapshot_hash, score_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(content_id) DO UPDATE SET
                task_id=excluded.task_id,
                attempt_id=excluded.attempt_id,
                vid=excluded.vid,
                activated_at=excluded.activated_at,
                report_rel_path=excluded.report_rel_path,
                summary_rel_path=excluded.summary_rel_path,
                meta_rel_path=excluded.meta_rel_path,
                pipeline_metrics_rel_path=excluded.pipeline_metrics_rel_path,
                prompt_fingerprint=excluded.prompt_fingerprint,
                config_snapshot_hash=excluded.config_snapshot_hash,
                score_version=excluded.score_version
            """,
            (
                content_id,
                task_id,
                attempt_id,
                vid,
                _safe_text(activated_at),
                report_rel,
                summary_rel,
                meta_rel,
                pipeline_metrics_rel,
                _safe_text(prompt_fingerprint),
                _safe_text(config_snapshot_hash),
                _safe_text(score_version),
            ),
        )
        conn.execute(
            "UPDATE artifact_refs SET is_active = CASE WHEN attempt_id = ? THEN 1 ELSE 0 END WHERE vid = ?",
            (attempt_id, vid),
        )
        conn.commit()
    finally:
        conn.close()


def artifacts_by_kind(artifact_refs: list[dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for item in artifact_refs or []:
        kind = _safe_text(item.get("kind"))
        if kind and kind not in result:
            result[kind] = item
    return result


def store_market_signal_rows(rows: list[dict]) -> int:
    conn = get_connection()
    inserted = 0
    try:
        for row in rows or []:
            content_id = _safe_text(row.get("content_id") or row.get("vid"))
            source = _safe_text(row.get("source")) or "unknown"
            window = _safe_text(row.get("window")) or "unknown"
            captured_at = _safe_text(row.get("captured_at")) or _safe_text(row.get("observed_at"))
            if not content_id or not captured_at:
                continue
            conn.execute(
                """INSERT INTO market_signals (
                    content_id, source, window, captured_at,
                    ctr, avg_watch_time, completion_rate,
                    engagement_rate, conversion_rate, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(content_id, source, window, captured_at) DO UPDATE SET
                    ctr=excluded.ctr,
                    avg_watch_time=excluded.avg_watch_time,
                    completion_rate=excluded.completion_rate,
                    engagement_rate=excluded.engagement_rate,
                    conversion_rate=excluded.conversion_rate,
                    payload_json=excluded.payload_json
                """,
                (
                    content_id,
                    source,
                    window,
                    captured_at,
                    _safe_float(row.get("ctr")),
                    _safe_float(row.get("avg_watch_time")),
                    _safe_float(row.get("completion_rate")),
                    _safe_float(row.get("engagement_rate")),
                    _safe_float(row.get("conversion_rate")),
                    _json_dumps(row),
                ),
            )
            inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()


def upsert_learning_sample(
    *,
    sample_id: str,
    attempt_id: str,
    task_id: str,
    vid: str,
    sample_class: str,
    source_label: str,
    payload: dict,
) -> None:
    if not sample_id or not vid:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO learning_samples (
                sample_id, attempt_id, task_id, vid, sample_class, source_label, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sample_id) DO UPDATE SET
                attempt_id=excluded.attempt_id,
                task_id=excluded.task_id,
                vid=excluded.vid,
                sample_class=excluded.sample_class,
                source_label=excluded.source_label,
                payload_json=excluded.payload_json
            """,
            (
                sample_id,
                _safe_text(attempt_id) or None,
                _safe_text(task_id) or None,
                vid,
                _safe_text(sample_class),
                _safe_text(source_label),
                _json_dumps(payload),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def upsert_feature_snapshot(
    *,
    snapshot_id: str,
    attempt_id: str,
    task_id: str,
    vid: str,
    feature_kind: str,
    feature_version: str,
    payload: dict,
    source_rel_path: str = "",
) -> None:
    if not snapshot_id or not attempt_id or not vid:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO feature_snapshots (
                snapshot_id, attempt_id, task_id, vid, feature_kind,
                feature_version, payload_json, source_rel_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                attempt_id=excluded.attempt_id,
                task_id=excluded.task_id,
                vid=excluded.vid,
                feature_kind=excluded.feature_kind,
                feature_version=excluded.feature_version,
                payload_json=excluded.payload_json,
                source_rel_path=excluded.source_rel_path
            """,
            (
                snapshot_id,
                attempt_id,
                _safe_text(task_id),
                vid,
                _safe_text(feature_kind),
                _safe_text(feature_version),
                _json_dumps(payload),
                _safe_text(source_rel_path),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def insert_learning_proposal(
    *,
    proposal_id: str,
    based_on_attempt_id: str,
    content_id: str,
    proposal_kind: str,
    title: str,
    summary: str,
    confidence: str,
    payload: dict,
    status: str = "draft",
) -> None:
    if not proposal_id or not proposal_kind or not title or not summary:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO learning_proposals (
                proposal_id, based_on_attempt_id, content_id, proposal_kind,
                title, summary, confidence, payload_json, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(proposal_id) DO UPDATE SET
                based_on_attempt_id=excluded.based_on_attempt_id,
                content_id=excluded.content_id,
                proposal_kind=excluded.proposal_kind,
                title=excluded.title,
                summary=excluded.summary,
                confidence=excluded.confidence,
                payload_json=excluded.payload_json,
                status=excluded.status
            """,
            (
                proposal_id,
                _safe_text(based_on_attempt_id),
                _safe_text(content_id),
                _safe_text(proposal_kind),
                title,
                summary,
                _safe_text(confidence),
                _json_dumps(payload),
                _safe_text(status),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def insert_evaluation_run(
    *,
    evaluation_id: str,
    proposal_id: str,
    runner_name: str,
    baseline_label: str,
    candidate_label: str,
    dataset_name: str,
    status: str,
    result_summary: dict,
) -> None:
    if not evaluation_id or not runner_name:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO evaluation_runs (
                evaluation_id, proposal_id, runner_name, baseline_label,
                candidate_label, dataset_name, status, result_summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(evaluation_id) DO UPDATE SET
                proposal_id=excluded.proposal_id,
                runner_name=excluded.runner_name,
                baseline_label=excluded.baseline_label,
                candidate_label=excluded.candidate_label,
                dataset_name=excluded.dataset_name,
                status=excluded.status,
                result_summary_json=excluded.result_summary_json
            """,
            (
                evaluation_id,
                _safe_text(proposal_id),
                _safe_text(runner_name),
                _safe_text(baseline_label),
                _safe_text(candidate_label),
                _safe_text(dataset_name),
                _safe_text(status),
                _json_dumps(result_summary),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_attempts(*, statuses: tuple[str, ...] | None = None, only_active: bool = False, limit: int = 200) -> list[dict]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[object] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"a.status IN ({placeholders})")
            params.extend(statuses)
        if only_active:
            clauses.append("av.attempt_id IS NOT NULL")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT a.*, t.title, t.task_type, t.source_type, t.task_kind, t.visibility,
                   CASE WHEN av.attempt_id IS NOT NULL THEN 1 ELSE 0 END AS is_active
            FROM attempts a
            LEFT JOIN tasks t ON t.task_id = a.task_id
            LEFT JOIN active_versions av ON av.content_id = a.vid AND av.attempt_id = a.attempt_id
            {where_sql}
            ORDER BY COALESCE(a.started_at, a.created_at) DESC
            LIMIT ?
        """
        params.append(max(1, int(limit)))
        rows = conn.execute(sql, tuple(params)).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_artifact_refs(*, attempt_id: str) -> list[dict]:
    if not attempt_id:
        return []
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM artifact_refs WHERE attempt_id = ? ORDER BY kind, file_name",
            (attempt_id,),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def get_active_version(content_id: str) -> dict | None:
    if not content_id:
        return None
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM active_versions WHERE content_id = ?",
            (content_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_market_signals(*, content_id: str = "", window: str = "", source: str = "", limit: int = 500) -> list[dict]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[object] = []
        if content_id:
            clauses.append("content_id = ?")
            params.append(content_id)
        if window:
            clauses.append("window = ?")
            params.append(window)
        if source:
            clauses.append("source = ?")
            params.append(source)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM market_signals {where_sql} ORDER BY captured_at DESC LIMIT ?",
            tuple([*params, max(1, int(limit))]),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def latest_market_signal_map(*, window: str = "", source: str = "") -> dict[str, dict]:
    rows = list_market_signals(window=window, source=source, limit=5000)
    result: dict[str, dict] = {}
    for row in rows:
        content_id = _safe_text(row.get("content_id"))
        if content_id and content_id not in result:
            result[content_id] = row
    return result


def list_feature_snapshots(*, feature_kind: str = "", limit: int = 500) -> list[dict]:
    conn = get_connection()
    try:
        if feature_kind:
            rows = conn.execute(
                "SELECT * FROM feature_snapshots WHERE feature_kind = ? ORDER BY created_at DESC LIMIT ?",
                (feature_kind, max(1, int(limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM feature_snapshots ORDER BY created_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_learning_proposals(*, status: str = "", proposal_kind: str = "", limit: int = 200) -> list[dict]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[object] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if proposal_kind:
            clauses.append("proposal_kind = ?")
            params.append(proposal_kind)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM learning_proposals {where_sql} ORDER BY created_at DESC LIMIT ?",
            tuple([*params, max(1, int(limit))]),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def update_learning_proposal_review(*, proposal_id: str, status: str, review_note: str = "") -> dict | None:
    if not proposal_id:
        return None
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM learning_proposals WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        if row is None:
            return None
        payload = {}
        try:
            payload = json.loads(str(row["payload_json"] or "{}"))
        except Exception:
            payload = {}
        payload["review"] = {
            "status": _safe_text(status),
            "note": _safe_text(review_note),
        }
        conn.execute(
            "UPDATE learning_proposals SET status = ?, payload_json = ? WHERE proposal_id = ?",
            (_safe_text(status), _json_dumps(payload), proposal_id),
        )
        attempt_id = _safe_text(row["based_on_attempt_id"])
        if attempt_id:
            exists = conn.execute("SELECT 1 FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
            if exists is None:
                attempt_id = ""
        conn.execute(
            """INSERT INTO learning_samples (
                sample_id, attempt_id, task_id, vid, sample_class, source_label, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sample_id) DO UPDATE SET
                attempt_id=excluded.attempt_id,
                task_id=excluded.task_id,
                vid=excluded.vid,
                sample_class=excluded.sample_class,
                source_label=excluded.source_label,
                payload_json=excluded.payload_json
            """,
            (
                f"proposal_review::{proposal_id}",
                attempt_id or None,
                None,
                _safe_text(row["content_id"]) or f"proposal_review::{proposal_id}",
                "proposal_review",
                "proposal_review",
                _json_dumps(
                    {
                        "proposal_id": proposal_id,
                        "proposal_kind": _safe_text(row["proposal_kind"]),
                        "content_id": _safe_text(row["content_id"]),
                        "direction": _safe_text(payload.get("l1_mismatch_direction")),
                        "review": payload.get("review") or {},
                    }
                ),
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM learning_proposals WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        return dict(updated) if updated else None
    finally:
        conn.close()


def list_learning_samples(*, sample_class: str = "", source_label: str = "", limit: int = 200) -> list[dict]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[object] = []
        if sample_class:
            clauses.append("sample_class = ?")
            params.append(sample_class)
        if source_label:
            clauses.append("source_label = ?")
            params.append(source_label)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM learning_samples {where_sql} ORDER BY created_at DESC LIMIT ?",
            tuple([*params, max(1, int(limit))]),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_evaluation_runs(*, runner_name: str = "", limit: int = 200) -> list[dict]:
    conn = get_connection()
    try:
        if runner_name:
            rows = conn.execute(
                "SELECT * FROM evaluation_runs WHERE runner_name = ? ORDER BY created_at DESC LIMIT ?",
                (runner_name, max(1, int(limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM evaluation_runs ORDER BY created_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def insert_discovery_run(
    *,
    discovery_run_id: str,
    source: str,
    query: str,
    order_by: str,
    region_code: str,
    relevance_language: str,
    published_after: str,
    max_results: int,
    discovered_count: int,
    selected_count: int,
    status: str,
    result_summary: dict,
) -> None:
    if not discovery_run_id or not source or not query:
        return
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO discovery_runs (
                discovery_run_id, source, query, order_by, region_code,
                relevance_language, published_after, max_results,
                discovered_count, selected_count, status, result_summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(discovery_run_id) DO UPDATE SET
                source=excluded.source,
                query=excluded.query,
                order_by=excluded.order_by,
                region_code=excluded.region_code,
                relevance_language=excluded.relevance_language,
                published_after=excluded.published_after,
                max_results=excluded.max_results,
                discovered_count=excluded.discovered_count,
                selected_count=excluded.selected_count,
                status=excluded.status,
                result_summary_json=excluded.result_summary_json
            """,
            (
                discovery_run_id,
                _safe_text(source),
                _safe_text(query),
                _safe_text(order_by),
                _safe_text(region_code),
                _safe_text(relevance_language),
                _safe_text(published_after),
                max(1, int(max_results)),
                max(0, int(discovered_count)),
                max(0, int(selected_count)),
                _safe_text(status),
                _json_dumps(result_summary),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def replace_discovery_candidates(*, discovery_run_id: str, candidates: list[dict]) -> None:
    if not discovery_run_id:
        return
    conn = get_connection()
    try:
        conn.execute("DELETE FROM discovery_candidates WHERE discovery_run_id = ?", (discovery_run_id,))
        rows = []
        for item in candidates or []:
            video_id = _safe_text(item.get("video_id") or item.get("vid"))
            if not video_id:
                continue
            rows.append(
                (
                    _safe_text(item.get("candidate_id")) or hashlib.sha256(f"{discovery_run_id}:{video_id}".encode("utf-8")).hexdigest()[:24],
                    discovery_run_id,
                    video_id,
                    _safe_text(item.get("video_url") or item.get("url")),
                    _safe_text(item.get("title")),
                    _safe_text(item.get("channel_title") or item.get("channel")),
                    _safe_text(item.get("published_at")),
                    _safe_int(item.get("duration_sec") or item.get("duration")),
                    _safe_int(item.get("view_count")),
                    _safe_float(item.get("daily_views")),
                    _safe_float(item.get("discovery_score")),
                    _safe_text(item.get("queued_task_id")),
                    _to_bool_int(item.get("selected_for_learning")),
                    _json_dumps(item),
                )
            )
        if rows:
            conn.executemany(
                """INSERT INTO discovery_candidates (
                    candidate_id, discovery_run_id, video_id, video_url, title,
                    channel_title, published_at, duration_sec, view_count,
                    daily_views, discovery_score, queued_task_id,
                    selected_for_learning, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        conn.commit()
    finally:
        conn.close()


def list_discovery_runs(*, query: str = "", limit: int = 100) -> list[dict]:
    conn = get_connection()
    try:
        if query:
            rows = conn.execute(
                "SELECT * FROM discovery_runs WHERE query = ? ORDER BY created_at DESC LIMIT ?",
                (query, max(1, int(limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM discovery_runs ORDER BY created_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def list_discovery_candidates(*, discovery_run_id: str = "", selected_only: bool = False, limit: int = 500) -> list[dict]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[object] = []
        if discovery_run_id:
            clauses.append("discovery_run_id = ?")
            params.append(discovery_run_id)
        if selected_only:
            clauses.append("selected_for_learning = 1")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM discovery_candidates {where_sql} ORDER BY discovery_score DESC, created_at DESC LIMIT ?",
            tuple([*params, max(1, int(limit))]),
        ).fetchall()
        return _rows_to_dicts(rows)
    finally:
        conn.close()


def file_artifact_payload(path: Path, *, base_dir: Path, kind: str, stage_name: str = "", storage_tier: str = "warm", retention_class: str = "attempt_archive", is_active: bool = False) -> dict:
    rel_path = path.relative_to(base_dir).as_posix() if path.is_relative_to(base_dir) else path.as_posix()
    return {
        "artifact_id": hashlib.sha256(f"{rel_path}:{path.stat().st_size}:{int(path.stat().st_mtime)}".encode("utf-8")).hexdigest()[:32],
        "kind": kind,
        "stage_name": stage_name,
        "rel_path": rel_path,
        "file_name": path.name,
        "content_hash": _sha256_path(path),
        "size_bytes": path.stat().st_size,
        "storage_tier": storage_tier,
        "retention_class": retention_class,
        "is_active": is_active,
    }
