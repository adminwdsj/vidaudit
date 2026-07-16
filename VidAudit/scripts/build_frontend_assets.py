#!/usr/bin/env python3
"""同步 VidAudit 报告产物到 Astro public/reports。"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from lib.common_utils import resolve_first_path_env, resolve_path_env
from lib.translate_subtitles import (
    default_subtitle_source_is_english,
    looks_like_english_subtitle,
    normalize_subtitle_text,
    realign_zh_to_english_timeline,
)

REPORTS_DST = resolve_first_path_env(
    ("REPORTS_DIR", "AUDIT_REPORTS_DIR"),
    BASE / "audit-web-astro" / "public" / "reports",
)
CACHE_SRC = resolve_path_env("VIDAUDIT_CACHE_DIR", BASE / "docs" / ".sub_cache")

STAGE_RESULT_FILES = {
    "step_00_09_premise": ".step-00-09-premise.md",
    "step_01_01_story": ".step-01-01-story.md",
    "step_01_02_data": ".step-01-02-data.md",
    "step_01_03_cover": ".step-01-03-cover.md",
    "step_01_04_visual_precheck": ".step-01-04-visual-precheck.md",
    "step_01_05_diagnosis": ".step-01-05-diagnosis.md",
    "step_01_06_scoring": ".step-01-06-scoring.md",
    "step_03_01_distill": ".step-03-01-distill.md",
    "step_03_05_grade_fix": ".step-03-05-grade-fix.md",
    "step_03_07_highlight_calibration": ".step-03-07-highlight-calibration.md",
}

LEGACY_V7_TOP_LEVEL_KEYS = {
    "final_score_v7",
    "grade_v7",
}
LEGACY_V7_SCORE_KEYS = {
    "final_score_v7",
    "grade_v7",
    "v7_base",
    "v7_rhythm_adj",
    "v7_burst",
    "v7_ceiling",
}
SCORES_COMMENT_RE = re.compile(r"<!--scores:(.*?)-->", re.DOTALL)


def strip_legacy_v7_fields_from_summary(summary: dict) -> dict:
    if not isinstance(summary, dict):
        return summary

    cleaned = dict(summary)
    for key in LEGACY_V7_TOP_LEVEL_KEYS:
        cleaned.pop(key, None)

    scores = cleaned.get("scores")
    if isinstance(scores, dict):
        cleaned_scores = dict(scores)
        for key in LEGACY_V7_SCORE_KEYS:
            cleaned_scores.pop(key, None)
        cleaned["scores"] = cleaned_scores

    return cleaned


def strip_legacy_v7_fields_from_markdown(text: str) -> str:
    def replace_scores_comment(match: re.Match[str]) -> str:
        try:
            scores = json.loads(match.group(1))
        except Exception:
            return match.group(0)

        if not isinstance(scores, dict):
            return match.group(0)

        cleaned_scores = dict(scores)
        changed = False
        for key in LEGACY_V7_SCORE_KEYS:
            if key in cleaned_scores:
                cleaned_scores.pop(key, None)
                changed = True

        if not changed:
            return match.group(0)

        return f'<!--scores:{json.dumps(cleaned_scores, ensure_ascii=False)}-->'

    return SCORES_COMMENT_RE.sub(replace_scores_comment, text)


def copy_markdown_asset(src_file: Path, dst_file: Path) -> None:
    cleaned = strip_legacy_v7_fields_from_markdown(src_file.read_text(encoding="utf-8"))
    dst_file.write_text(cleaned, encoding="utf-8")


def copy_summary_asset(src_file: Path, dst_file: Path) -> None:
    try:
        payload = json.loads(src_file.read_text(encoding="utf-8"))
    except Exception:
        shutil.copy2(src_file, dst_file)
        return

    cleaned = strip_legacy_v7_fields_from_summary(payload)
    dst_file.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")


def load_submitted_title_map(cache_dir: Path) -> dict[str, str]:
    tasks_path = cache_dir / "tasks.json"
    if not tasks_path.exists():
        return {}
    try:
        payload = json.loads(tasks_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, list):
        return {}

    title_map: dict[str, str] = {}
    for task in payload:
        if not isinstance(task, dict):
            continue
        vid = str(task.get("vid") or "").strip()
        title = str(task.get("title") or "").strip()
        if not vid or not title or title == vid:
            continue
        title_map.setdefault(vid, title)
    return title_map


def main() -> None:
    sync_reports()
    print("✅ frontend assets refreshed")


def _source_sidecar_english_state(src: Path, vid: str) -> bool | None:
    sidecar = src / f"{vid}.default-only.source.json"
    if not sidecar.exists():
        return None
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    lang = str(payload.get("language") or payload.get("requested_language") or "").strip().lower().replace("_", "-")
    if not lang:
        return None
    return lang == "en" or lang.startswith("en-")


def sync_english_source_assets(src: Path, dst: Path, vids: set[str]) -> int:
    """若 default-only 是英文原文，则覆盖 en.txt，避免旧机器英译污染展示/导出。"""
    preserved = 0
    for vid in vids:
        source_file = src / f"{vid}.default-only.txt"
        if not source_file.exists():
            continue
        try:
            source_text = source_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sidecar_state = _source_sidecar_english_state(src, vid)
        source_is_english = sidecar_state if sidecar_state is not None else default_subtitle_source_is_english(vid) or looks_like_english_subtitle(source_text)
        if not source_is_english:
            continue
        normalized = normalize_subtitle_text(source_text)
        for base in (src, dst):
            try:
                (base / f"{vid}.en.txt").write_text(normalized, encoding="utf-8")
            except OSError:
                pass
        preserved += 1
    return preserved


def sync_chinese_alignment_assets(src: Path, dst: Path, vids: set[str]) -> int:
    """同步前确保 zh.txt 与当前 en.txt 使用同一时间轴，避免导出 SRT 断句错位。"""
    realigned = 0
    for vid in vids:
        en_file = src / f"{vid}.en.txt"
        zh_file = src / f"{vid}.zh.txt"
        if not en_file.exists() or not zh_file.exists():
            continue
        try:
            en_text = en_file.read_text(encoding="utf-8", errors="replace")
            zh_text = zh_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        aligned_zh = realign_zh_to_english_timeline(zh_text, en_text)
        if not aligned_zh or normalize_subtitle_text(aligned_zh) == normalize_subtitle_text(zh_text):
            continue
        for base in (src, dst):
            try:
                (base / f"{vid}.zh.txt").write_text(aligned_zh, encoding="utf-8")
            except OSError:
                pass
        realigned += 1
    return realigned


def sync_reports() -> None:
    """把缓存目录里的最终报告与阶段产物同步到 Astro public/reports。"""
    src = CACHE_SRC
    dst = REPORTS_DST
    dst.mkdir(parents=True, exist_ok=True)

    vids = set()
    for f in src.glob("*.report.md"):
        copy_markdown_asset(f, dst / f.name)
        vids.add(f.name.replace(".report.md", ""))
    for f in src.glob("*.meta.json"):
        vid = f.name.replace(".meta.json", "")
        if vid in vids:
            shutil.copy2(f, dst / f.name)

    for suffix in [".zh.txt", ".en.txt", ".default-only.txt", ".default-only.source.json", ".scene.txt", ".pipeline_metrics.json", ".translation_metrics.json", ".alert.json", ".report_summary.json"]:
        for f in src.glob(f"*{suffix}"):
            vid = f.name[: -len(suffix)]
            if vid in vids:
                if suffix == ".report_summary.json":
                    copy_summary_asset(f, dst / f.name)
                else:
                    shutil.copy2(f, dst / f.name)

    preserved_english_count = sync_english_source_assets(src, dst, vids)
    if preserved_english_count:
        print(f"✅ preserved {preserved_english_count} English source subtitle files")

    realigned_chinese_count = sync_chinese_alignment_assets(src, dst, vids)
    if realigned_chinese_count:
        print(f"✅ realigned {realigned_chinese_count} Chinese subtitle files to English timeline")

    stage_result_count = 0
    for suffix in STAGE_RESULT_FILES.values():
        for vid in vids:
            src_file = src / f"{vid}{suffix}"
            dst_file = dst / f"{vid}{suffix}"
            if src_file.exists():
                copy_markdown_asset(src_file, dst_file)
                stage_result_count += 1
            elif dst_file.exists():
                dst_file.unlink()
    print(f"✅ synced {stage_result_count} stage result files")

    meta_re = re.compile(r"<!--meta:(.*?)-->")
    pipeline_models_re = re.compile(r"<!--pipeline-models:(.*?)-->")
    audit_verdict_re = re.compile(r"<!--audit-verdict:(.*?)-->")

    def parse_report_meta(md: str) -> dict:
        m = meta_re.search(md)
        if not m:
            return {}
        try:
            return json.loads(m.group(1))
        except Exception:
            return {}

    def parse_pipeline_models(md: str) -> dict:
        m = pipeline_models_re.search(md)
        if not m:
            return {}
        try:
            return json.loads(m.group(1))
        except Exception:
            return {}

    def parse_audit_verdict(md: str) -> dict:
        m = audit_verdict_re.search(md)
        if not m:
            return {}
        try:
            return json.loads(m.group(1))
        except Exception:
            return {}

    def to_int(value, default: int = 0) -> int:
        try:
            if value in (None, ""):
                return default
            return int(value)
        except Exception:
            try:
                return int(float(value))
            except Exception:
                return default

    def report_generated_iso(vid: str) -> str:
        candidates = [src / f"{vid}.report.md", dst / f"{vid}.report.md"]
        for path in candidates:
            try:
                if path.exists():
                    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
            except Exception:
                continue
        return ""

    def parse_oneliner(md: str) -> str:
        # 新结构优先：## 快速定位；旧结构回退：## 一句话结论
        m = re.search(r"^##\s*快速定位\s*$\n+(.+)", md, re.M)
        if not m:
            m = re.search(r"^##\s*一句话结论\s*$\n+(.+)", md, re.M)
        return m.group(1).strip() if m else ""

    def parse_redline(md: str) -> dict:
        section_match = re.search(r"(?ms)^##\s*中国平台红线扫描\s*$\n(?P<body>.*?)(?=^##\s+|\Z)", md or "")
        if not section_match:
            return {"redline_status": "unknown", "redline_has_risk": False, "redline_label": "", "redline_summary": ""}

        body = section_match.group("body").strip()
        conclusion = ""
        conclusion_match = re.search(r"(?m)^\s*-?\s*红线结论\s*[：:]\s*(.+?)\s*$", body)
        if conclusion_match:
            conclusion = conclusion_match.group(1).strip()
        else:
            first_line = next((line.strip(" -\t") for line in body.splitlines() if line.strip()), "")
            conclusion = first_line[:120]

        text = f"{conclusion}\n{body}"
        clear_markers = ["暂无明显", "无明显", "未发现", "未命中", "没有明显", "未拿到独立红线扫描结果"]
        risk_markers = ["踩红线", "红线风险", "存在", "明显风险", "高风险", "中风险", "违规", "下架", "限流", "不建议发布", "需删改", "需要删改", "平台处罚"]
        has_clear_marker = any(marker in text for marker in clear_markers)
        has_risk_marker = any(marker in text for marker in risk_markers)
        has_risk = has_risk_marker and not has_clear_marker
        status = "risk" if has_risk else "clear"
        label = "疑似踩红线" if has_risk else "暂无明显红线"
        return {
            "redline_status": status,
            "redline_has_risk": has_risk,
            "redline_label": label,
            "redline_summary": conclusion[:140],
        }

    def days_since_yyyymmdd(d: str) -> int:
        try:
            ds = str(d)
            if len(ds) != 8:
                return 1
            dt = date(int(ds[0:4]), int(ds[4:6]), int(ds[6:8]))
            return max(1, (date.today() - dt).days)
        except Exception:
            return 1

    submitted_title_map = load_submitted_title_map(src)

    videos = []
    for vid in sorted(vids):
        md_path = dst / f"{vid}.report.md"
        meta_path = dst / f"{vid}.meta.json"
        summary_path = dst / f"{vid}.report_summary.json"

        md = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
        rm = parse_report_meta(md)
        pm = parse_pipeline_models(md)
        audit_obj = parse_audit_verdict(md)
        redline = parse_redline(md)

        upload_date = meta.get("upload_date") or ""
        view_count = meta.get("view_count") or 0
        days = days_since_yyyymmdd(upload_date)
        daily_views = round(view_count / days) if view_count else 0
        improvement_count = to_int(summary.get("improvement_count", rm.get("improvement_count", rm.get("issues", 0))), 0)
        audit_issue_count = len(audit_obj.get("issues", [])) if isinstance(audit_obj.get("issues"), list) else 0

        videos.append(
            {
                "vid": vid,
                "title": meta.get("title") or vid,
                "title_zh": summary.get("title_zh") or meta.get("title_zh") or "",
                "submitted_title": submitted_title_map.get(vid, ""),
                "channel": meta.get("channel") or "",
                "duration": meta.get("duration") or meta.get("duration_sec") or 0,
                "view_count": view_count,
                "like_count": meta.get("like_count") or 0,
                "comment_count": meta.get("comment_count") or 0,
                "upload_date": upload_date,
                "daily_views": daily_views,
                "score": summary.get("score") or rm.get("score") or "—",
                "weighted": summary.get("weighted", rm.get("weighted")),
                "audience": summary.get("audience") or rm.get("audience") or "",
                "report_improvement_count": improvement_count,
                "audit_issue_count": audit_issue_count,
                "issues": improvement_count,
                "confidence": summary.get("confidence", rm.get("confidence")),
                "oneliner": summary.get("oneliner") or parse_oneliner(md),
                "cover_model": summary.get("cover_model") or str(pm.get("cover") or ""),
                "cover_grade": summary.get("cover_grade") or "",
                "has_subs": (dst / f"{vid}.zh.txt").exists(),
                "report_schema_version": summary.get("report_schema_version", "2.0.0"),
                "content_kind": summary.get("content_kind") or meta.get("content_kind") or ("text" if vid.startswith("txt_") else "video"),
                "task_kind": summary.get("task_kind") or meta.get("task_kind") or "business",
                "visibility": summary.get("visibility") or meta.get("visibility") or "default",
                "created_by": summary.get("created_by") or meta.get("created_by") or "",
                "submitted_at": summary.get("submitted_at") or meta.get("submitted_at") or meta.get("uploaded_at") or "",
                "source_type": summary.get("source_type") or meta.get("source_type") or "",
                "text_length": summary.get("text_length") or meta.get("text_length") or 0,
                "audit_verdict_label": str(audit_obj.get("verdict") or "SKIP"),
                **redline,
            }
        )

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "videos": videos,
    }
    (dst / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    cal = dst / "heatmap-calibration.json"
    if cal.exists():
        print("✅ heatmap calibration data present")

    # 构建前端列表用 manifest（含摘要字段，列表页可秒开）
    def report_improvement_count(meta_obj: dict) -> int:
        if not isinstance(meta_obj, dict):
            return 0
        if meta_obj.get("improvement_count") not in (None, ""):
            return to_int(meta_obj.get("improvement_count"), 0)
        return to_int(meta_obj.get("issues"), 0)

    def audit_issue_count(audit_obj: dict) -> int:
        if not isinstance(audit_obj, dict):
            return 0
        issues = audit_obj.get("issues", [])
        return len(issues) if isinstance(issues, list) else 0

    def parse_cover_grade(md: str) -> str:
        m = re.search(r"\*\*总评\*\*\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?", md, re.I)
        if not m:
            m = re.search(r"\*\*总评\s*[：:]\s*(SSS|S|[A-D][+\-]?)\s*级?", md, re.I)
        return m.group(1).upper() if m else ""

    def normalize_kind(value: str, fallback: str) -> str:
        v = str(value or "").strip().lower()
        return v if v else fallback

    def score_to_numeric(score_value) -> float | None:
        text = str(score_value or "").strip().upper()
        if not text or text == "—":
            return None
        if text == "SSS":
            return 10.0
        letter = text[:1]
        base_map = {
            "S": 9.7,
            "A": 8.5,
            "B": 7.0,
            "C": 5.5,
            "D": 4.0,
            "E": 2.5,
            "F": 1.0,
        }
        base = base_map.get(letter)
        if base is None:
            return None
        if "+" in text:
            base += 0.3
        elif "-" in text:
            base -= 0.3
        return round(base, 1)

    def derive_casehub_fields(*, weighted, score, audit_verdict, improvement_count: int, audit_issue_count: int):
        weighted_num = None
        try:
            weighted_num = float(weighted) if weighted not in (None, "") else None
        except Exception:
            weighted_num = None
        score_numeric = weighted_num if weighted_num is not None else score_to_numeric(score)
        verdict = ""
        if isinstance(audit_verdict, dict):
            verdict = str(audit_verdict.get("verdict") or "").strip().upper()
        audit_verdict_label_map = {
            "PASS": "通过",
            "WARN": "预警",
            "FAIL": "不通过",
            "SKIP": "程序修正",
            "UNKNOWN": "待判断",
        }
        issue_total = max(0, int(improvement_count or 0)) + max(0, int(audit_issue_count or 0))
        risk_level = "low"
        if verdict == "FAIL" or issue_total >= 5:
            risk_level = "high"
        elif verdict == "WARN" or issue_total >= 3:
            risk_level = "medium"
        learning_value = "medium"
        if issue_total >= 5:
            learning_value = "high"
        elif issue_total <= 1 and (score_numeric or 0) >= 8:
            learning_value = "high"
        elif issue_total == 0 and (score_numeric or 0) < 6:
            learning_value = "low"
        case_label = "all_cases"
        if verdict == "PASS" and (score_numeric or 0) >= 7.5 and int(improvement_count or 0) <= 2:
            case_label = "good_cases"
        elif verdict in {"FAIL", "WARN"} or int(audit_issue_count or 0) > 0 or int(improvement_count or 0) >= 3:
            case_label = "bad_cases"
        return {
            "case_label": case_label,
            "score_numeric": score_numeric,
            "risk_level": risk_level,
            "learning_value": learning_value,
            "audit_verdict_label": audit_verdict_label_map.get(verdict, "待判断"),
        }

    def should_include_frontend(meta_obj: dict, summary_obj: dict | None) -> bool:
        meta_obj = meta_obj if isinstance(meta_obj, dict) else {}
        summary_obj = summary_obj if isinstance(summary_obj, dict) else {}
        task_kind = normalize_kind(meta_obj.get("task_kind") or summary_obj.get("task_kind"), "business")
        visibility = normalize_kind(meta_obj.get("visibility") or summary_obj.get("visibility"), "default")
        if visibility in {"hidden", "archived"}:
            return False
        return task_kind == "business"

    submitted_title_map = load_submitted_title_map(src)

    videos = []
    for vid in sorted(vids):
        # 优先读取结构化摘要
        summary_path = dst / f"{vid}.report_summary.json"
        summary = None
        if summary_path.exists():
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except Exception:
                summary = None

        meta_path = dst / f"{vid}.meta.json"
        md_path = dst / f"{vid}.report.md"
        try:
            report_md = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        except Exception:
            report_md = ""
        redline = parse_redline(report_md)

        if summary and summary.get("report_schema_version"):
            meta_from_file = {}
            try:
                meta_from_file = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            except Exception:
                meta_from_file = {}
            if not should_include_frontend(meta_from_file, summary):
                continue

            s_upload_date = meta_from_file.get("upload_date") or ""
            s_view_count = meta_from_file.get("view_count") or 0
            s_days = days_since_yyyymmdd(s_upload_date)
            s_daily_views = round(s_view_count / s_days) if s_view_count else 0
            s_improvement = summary.get("improvement_count", 0)
            try:
                s_improvement = int(s_improvement)
            except Exception:
                s_improvement = 0
            s_audit_issues = 0
            av = summary.get("audit_verdict")
            if isinstance(av, dict):
                ai = av.get("issues", [])
                s_audit_issues = len(ai) if isinstance(ai, list) else 0

            casehub_fields = derive_casehub_fields(
                weighted=summary.get("weighted"),
                score=summary.get("score"),
                audit_verdict=av,
                improvement_count=s_improvement,
                audit_issue_count=s_audit_issues,
            )

            videos.append(
                {
                    "vid": vid,
                    "title": meta_from_file.get("title") or vid,
                    "title_zh": summary.get("title_zh") or meta_from_file.get("title_zh") or "",
                    "submitted_title": submitted_title_map.get(vid, ""),
                    "channel": meta_from_file.get("channel") or "",
                    "duration": meta_from_file.get("duration") or meta_from_file.get("duration_sec") or 0,
                    "view_count": s_view_count,
                    "like_count": meta_from_file.get("like_count") or 0,
                    "comment_count": meta_from_file.get("comment_count") or 0,
                    "upload_date": s_upload_date,
                    "daily_views": s_daily_views,
                    "score": summary.get("score") or "—",
                    "weighted": summary.get("weighted"),
                    "audience": summary.get("audience") or "",
                    "report_improvement_count": s_improvement,
                    "audit_issue_count": s_audit_issues,
                    "issues": s_improvement,
                    "confidence": summary.get("confidence"),
                    "oneliner": summary.get("oneliner") or "",
                    "cover_model": summary.get("cover_model") or "",
                    "cover_grade": summary.get("cover_grade") or "",
                    "has_subs": (dst / f"{vid}.zh.txt").exists(),
                    "report_schema_version": summary.get("report_schema_version", ""),
                    "content_kind": summary.get("content_kind") or meta_from_file.get("content_kind") or ("text" if vid.startswith("txt_") else "video"),
                    "task_kind": summary.get("task_kind") or meta_from_file.get("task_kind") or "business",
                    "visibility": summary.get("visibility") or meta_from_file.get("visibility") or "default",
                    "created_by": summary.get("created_by") or meta_from_file.get("created_by") or "",
                    "submitted_at": summary.get("submitted_at") or meta_from_file.get("submitted_at") or meta_from_file.get("uploaded_at") or "",
                    "report_generated_at": summary.get("report_generated_at") or meta_from_file.get("report_generated_at") or report_generated_iso(vid),
                    "source_type": summary.get("source_type") or meta_from_file.get("source_type") or "",
                    "text_length": summary.get("text_length") or meta_from_file.get("text_length") or 0,
                    **casehub_fields,
                    **redline,
                }
            )
        else:
            md_path = dst / f"{vid}.report.md"

            md = ""
            try:
                md = md_path.read_text(encoding="utf-8")
            except Exception:
                md = ""

            rm = parse_report_meta(md)
            pm = parse_pipeline_models(md)
            audit_obj = parse_audit_verdict(md)
            oneliner = parse_oneliner(md)
            cover_grade = parse_cover_grade(md)
            improvement_count = report_improvement_count(rm)
            audit_count = audit_issue_count(audit_obj)

            cover_model = ""
            try:
                cover_model = str(pm.get("cover") or "").strip()
            except Exception:
                cover_model = ""

            meta = {}
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            except Exception:
                meta = {}

            if not should_include_frontend(meta, None):
                continue

            upload_date = meta.get("upload_date") or ""
            view_count = meta.get("view_count") or 0
            days = days_since_yyyymmdd(upload_date)
            daily_views = round(view_count / days) if view_count else 0

            casehub_fields = derive_casehub_fields(
                weighted=rm.get("weighted"),
                score=rm.get("score"),
                audit_verdict=audit_obj,
                improvement_count=improvement_count,
                audit_issue_count=audit_count,
            )

            videos.append(
                {
                    "vid": vid,
                    "title": meta.get("title") or vid,
                    "title_zh": meta.get("title_zh") or rm.get("title_zh") or "",
                    "submitted_title": submitted_title_map.get(vid, ""),
                    "channel": meta.get("channel") or "",
                    "duration": meta.get("duration") or meta.get("duration_sec") or 0,
                    "view_count": view_count,
                    "like_count": meta.get("like_count") or 0,
                    "comment_count": meta.get("comment_count") or 0,
                    "upload_date": upload_date,
                    "daily_views": daily_views,
                    "score": rm.get("score") or "—",
                    "weighted": rm.get("weighted"),
                    "audience": rm.get("audience") or "",
                    "report_improvement_count": improvement_count,
                    "audit_issue_count": audit_count,
                    "issues": improvement_count,
                    "confidence": rm.get("confidence"),
                    "oneliner": oneliner,
                    "cover_model": cover_model,
                    "cover_grade": cover_grade,
                    "has_subs": (dst / f"{vid}.zh.txt").exists(),
                    "report_schema_version": "",
                    "content_kind": meta.get("content_kind") or ("text" if vid.startswith("txt_") else "video"),
                    "task_kind": meta.get("task_kind") or "business",
                    "visibility": meta.get("visibility") or "default",
                    "created_by": meta.get("created_by") or "",
                    "submitted_at": meta.get("submitted_at") or meta.get("uploaded_at") or "",
                    "report_generated_at": meta.get("report_generated_at") or report_generated_iso(vid),
                    "source_type": meta.get("source_type") or "",
                    "text_length": meta.get("text_length") or 0,
                    **casehub_fields,
                    **redline,
                }
            )

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "videos": videos,
    }
    (dst / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"✅ synced {len(vids)} reports to {dst}")
    print(f"✅ reports manifest: {len(videos)} entries")

    # 同步热力图校准数据（如果存在）
    cal = dst / "heatmap-calibration.json"
    if cal.exists():
        print(f"✅ heatmap calibration data present")

    # 构建 patterns.json
    try:
        import sys
        sys.path.insert(0, str(BASE / "scripts"))
        from build_patterns_db import build
        build()
    except Exception as e:
        print(f"⚠ patterns build failed: {e}")


if __name__ == "__main__":
    main()
