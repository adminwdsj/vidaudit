#!/usr/bin/env python3
"""SQLite 结构化索引层。

职责：建表、连接管理、Pipeline 产出同步。
位置：data/audit.db（自动创建）
与 JSON 文件的关系：加法层，JSON 继续作为 Pipeline 中间产物。
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import os as _os
_db_override = _os.environ.get("VIDAUDIT_DB_PATH", "").strip()
DB_PATH = Path(_db_override) if _db_override else (Path(__file__).resolve().parent.parent / "data" / "audit.db")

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
    g1              REAL,
    g2              REAL,
    b1              REAL,
    l1              REAL,
    r1              REAL,
    m1              REAL,
    m2              REAL,
    final_score     REAL,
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
"""


def get_connection() -> sqlite3.Connection:
    """获取数据库连接（自动建表）。调用方负责 close。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    _init_db(conn)
    return conn


def _init_db(conn: sqlite3.Connection):
    conn.executescript(_SCHEMA_SQL)
    _ensure_video_columns(conn)


def _ensure_video_columns(conn: sqlite3.Connection) -> None:
    existing = {
        row[1]
        for row in conn.execute("PRAGMA table_info(videos)").fetchall()
    }
    required_columns = {
        "g1": "REAL",
        "g2": "REAL",
        "b1": "REAL",
        "l1": "REAL",
        "r1": "REAL",
        "m1": "REAL",
        "m2": "REAL",
        "final_score": "REAL",
    }
    for column, column_type in required_columns.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE videos ADD COLUMN {column} {column_type}")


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
    """Pipeline 完成后调用：将结构化数据同步到 SQLite。"""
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


def _sync_videos_table(conn: sqlite3.Connection, vid: str, meta: dict, report_text: str):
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
            d1a, d1b, d2, d3, d4, d5, d6,
            g1, g2, b1, l1, r1, m1, m2, final_score, weighted,
            grade, audience, confidence, issue_count,
            audit_verdict, audit_issues, models_json, architecture,
            oneliner, cover_grade, report_path, updated_at
        ) VALUES (
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, datetime('now')
        ) ON CONFLICT(vid) DO UPDATE SET
            title=excluded.title, title_zh=excluded.title_zh, channel=excluded.channel,
            duration=excluded.duration, view_count=excluded.view_count,
            like_count=excluded.like_count, comment_count=excluded.comment_count,
            upload_date=excluded.upload_date,
            d1a=excluded.d1a, d1b=excluded.d1b, d2=excluded.d2, d3=excluded.d3,
            d4=excluded.d4, d5=excluded.d5, d6=excluded.d6,
            g1=excluded.g1, g2=excluded.g2, b1=excluded.b1, l1=excluded.l1,
            r1=excluded.r1, m1=excluded.m1, m2=excluded.m2,
            final_score=excluded.final_score, weighted=excluded.weighted,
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
            _safe_float(scores.get("G1")),
            _safe_float(scores.get("G2")),
            _safe_float(scores.get("B1")),
            _safe_float(scores.get("L1")),
            _safe_float(scores.get("R1")),
            _safe_float(scores.get("M1")),
            _safe_float(scores.get("M2")),
            _safe_float(scores.get("final_score")),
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


def _sync_runs_table(conn: sqlite3.Connection, vid: str, metrics: dict):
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


def _sync_translation_table(conn: sqlite3.Connection, vid: str, tm: dict):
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
