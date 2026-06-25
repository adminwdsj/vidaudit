"""分析执行器。

这里不再走“一次 AI 全包”。
现在改成多专家接力：
1. 输入识别
2. 数据准备
3. 风格路由
4. 剧情专家
5. 诊断专家
6. 评分专家
7. 改稿专家
8. 总编专家
9. 报告落盘
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from engine.expert_prompts import (
    build_diagnosis_prompt,
    build_editor_prompt,
    build_rewrite_prompt,
    build_scoring_prompt,
    build_story_prompt,
)
from engine.input_detector import detect_input, read_file_content
from engine.ingest import (
    extract_local_video_audio,
    extract_local_video_frame,
    find_local_sidecar_text,
    ingest_youtube,
)
from engine.llm_client import chat, chat_vision, transcribe_audio_file
from engine.report_render import extract_summary, markdown_to_html
from engine.skill_loader import load_skill
from engine.skill_router import route_skill

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _join_material_blocks(*blocks: str) -> str:
    parts = [str(block).strip() for block in blocks if str(block).strip()]
    return "\n\n".join(parts)


def _describe_image(image_path: str, *, hint: str = "") -> str:
    prompt = """
请只基于这张图片本身做观察，不要脑补没看到的内容。
直接用简体中文输出下面结构：

【画面里有什么】
- 用 2-4 条说清最重要的东西

【图片文字】
- 如果看得清就列出来；看不清就直说“没看清”

【观众第一眼会先注意什么】
- 说 1-3 个最抢眼的点

【点击冲动判断】
- 强 / 中 / 弱
- 原因只说 2-3 条

【明显问题】
- 只写真正会影响点击或理解的问题，没有就写“暂无明显问题”
""".strip()
    if hint:
        prompt = f"{hint}\n\n{prompt}"
    return chat_vision(
        [
            {"role": "system", "content": "你是 SkillForge 的画面观察员，只根据图片本身给判断。"},
            {"role": "user", "content": prompt},
        ],
        image_path=image_path,
        stage="cover",
        temperature=0.1,
        max_tokens=1800,
        retries=2,
        timeout=180,
    )


def analyze(user_input: str, *, force_skill: str = "", callback=None) -> dict:
    """SkillForge 主入口。"""
    report_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    result = {
        "report_id": report_id,
        "created_at": datetime.now().isoformat(),
        "input_type": None,
        "skill_used": None,
        "analysis": None,
        "scores": None,
        "report_markdown": "",
        "report_html": "",
        "summary": {},
        "stage_outputs": {},
        "error": None,
    }

    def _progress(step: str, msg: str) -> None:
        print(f"  [{step}] {msg}")
        if callback:
            callback(step, msg)

    try:
        _progress("识别输入", "判断你给的是什么...")
        detected = detect_input(user_input)
        result["input_type"] = detected["type"]
        _progress("识别输入", f"✓ {detected['display']}")

        context = _gather_data(detected, _progress)

        _progress("匹配风格", "找最像的知识包...")
        routing = route_skill(
            title=context.get("title", ""),
            channel=context.get("channel", ""),
            text_preview=context.get("text", "")[:1500],
            duration=context.get("duration", 0),
            force_skill=force_skill,
        )
        result["skill_used"] = routing
        _progress("匹配风格", f"✓ 使用: {routing['skill_id']} ({routing['reason']})")
        skill = load_skill(routing["skill_id"])

        _progress("剧情专家", "先把观众体验地图画出来...")
        story_report = _run_markdown_stage(
            stage="story",
            system_prompt="你是 SkillForge 的剧情专家，专门判断哪里会让人继续看。",
            user_prompt=build_story_prompt(skill, context),
            required_headers=[
                "## 目标观众判断",
                "## 一句话卖点",
                "## 逐段爽感地图",
                "## 记忆锚点",
                "## 冷场预警",
                "## 回报节奏诊断",
            ],
        )
        result["stage_outputs"]["story"] = story_report
        _progress("剧情专家", "✓ 已拿到剧情体验地图")

        _progress("诊断专家", "抓最强点和最大问题...")
        diagnosis_report = _run_markdown_stage(
            stage="diagnosis",
            system_prompt="你是 SkillForge 的诊断专家，专门抓最大问题和最值钱的亮点。",
            user_prompt=build_diagnosis_prompt(skill, context, story_report),
            required_headers=[
                "## 总判断",
                "## 最强点",
                "## 最大问题",
                "## 关键亮点",
                "## 关键问题",
                "## 只改一件事",
            ],
        )
        result["stage_outputs"]["diagnosis"] = diagnosis_report
        _progress("诊断专家", "✓ 已拿到问题诊断")

        _progress("评分专家", "按知识包自己的尺子打分...")
        scoring_payload = _run_json_stage(
            stage="scoring",
            system_prompt="你是 SkillForge 的评分专家，只按给定维度打分。",
            user_prompt=build_scoring_prompt(skill, context, story_report, diagnosis_report),
            validator=_scoring_validator(skill),
        )
        scoring_payload = _normalize_scoring_payload(skill, scoring_payload)
        result["stage_outputs"]["scoring"] = scoring_payload

        scores = _compute_scores(skill, scoring_payload)
        result["scores"] = scores
        _progress("评分专家", f"✓ 总分: {scores.get('total_score', 'N/A')} ({scores.get('grade', '')})")

        rewrite_payload = {"script_fixes": [], "rewrite_outline": [], "rewrite_sample": ""}
        if context.get("source_type") != "image_file":
            _progress("改稿专家", "把能改的地方落成动作...")
            rewrite_payload = _run_json_stage(
                stage="distill",
                system_prompt="你是 SkillForge 的改稿专家，专门把问题改成动作。",
                user_prompt=build_rewrite_prompt(skill, context, diagnosis_report, scoring_payload),
                validator=_rewrite_validator,
            )
            rewrite_payload = _normalize_rewrite_payload(rewrite_payload)
            result["stage_outputs"]["rewrite"] = rewrite_payload
            _progress("改稿专家", f"✓ 给出了 {len(rewrite_payload.get('script_fixes', []))} 条可执行改法")

        analysis = {
            "dimensions": scoring_payload.get("dimensions", []),
            "highlights": scoring_payload.get("highlights", []),
            "issues": scoring_payload.get("issues", []),
            "suggestions": scoring_payload.get("suggestions", []),
            "one_liner": scoring_payload.get("one_liner", ""),
            "script_fixes": rewrite_payload.get("script_fixes", []),
            "rewrite_outline": rewrite_payload.get("rewrite_outline", []),
            "rewrite_sample": rewrite_payload.get("rewrite_sample", ""),
        }
        result["analysis"] = analysis

        _progress("总编专家", "整理成真正能看的正文...")
        report_markdown = _run_markdown_stage(
            stage="distill",
            system_prompt="你是 SkillForge 的总编，负责把专家材料整理成最终正文。",
            user_prompt=build_editor_prompt(
                skill,
                context,
                story_report,
                diagnosis_report,
                scoring_payload,
                scores,
                rewrite_payload,
            ),
            required_headers=[
                "## 总评总览",
                "## 快速定位",
                "## 故事速览",
                "## 故事线 × 观众体验",
                "## 亮点深拆",
                "## 问题诊断",
                "## 如果只改一件事",
                "## 可复用的认知",
                "## 改稿动作",
                "## 延伸参考",
            ],
        )
        result["report_markdown"] = report_markdown
        result["report_html"] = markdown_to_html(report_markdown)
        result["summary"] = extract_summary(report_markdown)
        if not result["summary"].get("one_liner"):
            result["summary"]["one_liner"] = analysis.get("one_liner", "")
        result["stage_outputs"]["editor"] = report_markdown
        _progress("总编专家", "✓ 正文整理完成")

        _progress("保存报告", "写入 JSON 和 Markdown 报告...")
        paths = _save_report(result, context)
        result["report_path"] = str(paths["json"])
        result["report_markdown_path"] = str(paths["markdown"])
        _progress("完成", "✓ 报告已保存")

    except Exception as exc:
        result["error"] = str(exc)
        _progress("错误", f"✗ {exc}")

    return result


def _gather_data(detected: dict, progress) -> dict:
    context = {
        "title": "",
        "channel": "",
        "duration": 0,
        "text": "",
        "thumbnail_path": None,
        "meta": {},
        "source_type": detected["type"],
    }

    if detected["type"] == "youtube":
        progress("采集数据", "下载视频信息...")
        data = ingest_youtube(detected["value"])
        context["title"] = data["meta"].get("title", "")
        context["channel"] = data["meta"].get("channel", "")
        context["duration"] = data["meta"].get("duration", 0)
        context["meta"] = data["meta"]
        context["vid"] = data["vid"]
        if data["subtitles_path"]:
            context["text"] = data["subtitles_path"].read_text("utf-8", errors="replace")
        if data["thumbnail_path"]:
            context["thumbnail_path"] = str(data["thumbnail_path"])
        progress("采集数据", f"✓ {context['title']}")

    elif detected["type"] == "script_file":
        progress("读取文档", f"读取 {detected['value']}...")
        context["text"] = read_file_content(detected["value"])
        context["title"] = Path(detected["value"]).stem
        progress("读取文档", f"✓ 读取完成 ({len(context['text'])} 字)")

    elif detected["type"] == "text":
        context["text"] = detected["value"]
        context["title"] = detected["value"][:30]
        progress("处理文本", f"✓ 收到文本 ({len(context['text'])} 字)")

    elif detected["type"] == "image_file":
        image_path = detected["value"]
        context["thumbnail_path"] = image_path
        context["title"] = Path(image_path).stem
        progress("读取图片", "分析封面信息...")
        try:
            image_notes = _describe_image(
                image_path,
                hint="这是用户单独上传的一张图片。重点看：画面主体、文字、情绪、承诺是否一眼能懂。",
            )
        except Exception as exc:
            image_notes = f"[封面分析暂时失败：{exc}]"
        context["meta"] = {
            **context.get("meta", {}),
            "image_path": image_path,
            "image_notes": image_notes,
        }
        context["text"] = _join_material_blocks("【封面图观察】", image_notes)
        progress("读取图片", f"✓ 已拿到封面观察: {Path(image_path).name}")

    elif detected["type"] == "video_file":
        video_path = detected["value"]
        context["title"] = Path(video_path).stem
        progress("处理视频", "提取音频...")
        sidecar = find_local_sidecar_text(video_path)
        audio = extract_local_video_audio(video_path)
        frame = extract_local_video_frame(video_path)
        transcript_text = ""
        frame_notes = ""
        notes = []

        if sidecar:
            progress("处理视频", f"发现同名脚本/字幕: {sidecar.name}")
            if sidecar.suffix.lower() in (".txt", ".md", ".doc", ".docx"):
                transcript_text = read_file_content(str(sidecar)).strip()
            else:
                transcript_text = sidecar.read_text("utf-8", errors="replace").strip()
            context["meta"] = {
                **context.get("meta", {}),
                "sidecar_path": str(sidecar),
            }
            notes.append(f"已读取同名文本: {sidecar.name}")
        elif audio:
            progress("处理视频", "转写语音...")
            try:
                stt = transcribe_audio_file(str(audio))
                transcript_text = str(stt.get("text") or "").strip()
                context["meta"] = {
                    **context.get("meta", {}),
                    "audio_path": str(audio),
                    "transcript_segments": (stt.get("segments") or [])[:40],
                }
                notes.append("已拿到语音转写")
            except Exception as exc:
                notes.append(f"语音转写失败: {exc}")
        else:
            notes.append("没有提取出可用音频")

        if frame:
            progress("处理视频", "分析关键画面...")
            try:
                frame_notes = _describe_image(
                    str(frame),
                    hint="这是从视频里截出来的一帧。重点看：角色/物体、字幕文字、情绪、这帧对点击或理解有没有帮助。",
                )
                context["thumbnail_path"] = str(frame)
                context["meta"] = {
                    **context.get("meta", {}),
                    "frame_path": str(frame),
                    "frame_notes": frame_notes,
                }
                notes.append("已拿到关键画面摘要")
            except Exception as exc:
                notes.append(f"画面分析失败: {exc}")
        else:
            notes.append("没有截出关键画面")

        context["text"] = _join_material_blocks(
            "【视频处理说明】\n- " + "\n- ".join(notes),
            f"【语音转写】\n{transcript_text}" if transcript_text else "",
            f"【关键画面观察】\n{frame_notes}" if frame_notes else "",
        ) or "[本地视频暂未拿到可分析正文。]"
        progress("处理视频", "✓ 视频处理完成")

    return context


def _run_markdown_stage(
    *,
    stage: str,
    system_prompt: str,
    user_prompt: str,
    required_headers: list[str],
) -> str:
    def _validator(text: str) -> str:
        for header in required_headers:
            if header not in text:
                return f"缺少段落: {header}"
        return ""

    return chat(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        stage=stage,
        temperature=0.2,
        max_tokens=7000,
        retries=2,
        timeout=300,
        result_validator=_validator,
    )


def _run_json_stage(*, stage: str, system_prompt: str, user_prompt: str, validator) -> dict:
    response = chat(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        stage=stage,
        temperature=0.2,
        max_tokens=7000,
        retries=2,
        timeout=300,
        result_validator=validator,
    )
    return _parse_json_payload(response)


def _parse_json_payload(response: str) -> dict:
    text = (response or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        payload = json.loads(text[start:end + 1])
        if isinstance(payload, dict):
            return payload
    raise ValueError("模型没有返回可解析的 JSON")


def _match_dimension_key(skill: dict, raw_key: str) -> str | None:
    value = str(raw_key or "").strip().lower()
    if not value:
        return None
    for item in skill.get("dimensions", []):
        key = str(item.get("key", "")).strip()
        label = str(item.get("label", "")).strip()
        if value == key.lower() or value == label.lower():
            return key
        if value in key.lower() or value in label.lower():
            return key
    return None


def _normalize_scoring_payload(skill: dict, payload: dict) -> dict:
    raw_dimensions = payload.get("dimensions", []) if isinstance(payload.get("dimensions"), list) else []
    keyed: dict[str, dict] = {}
    for item in raw_dimensions:
        if not isinstance(item, dict):
            continue
        key = _match_dimension_key(skill, item.get("key", ""))
        if not key:
            continue
        keyed[key] = item

    dimensions = []
    for config in skill.get("dimensions", []):
        key = config.get("key")
        item = dict(keyed.get(key) or {})
        score = item.get("score", 5)
        try:
            score = float(score)
        except (TypeError, ValueError):
            score = 5.0
        dimensions.append(
            {
                "key": key,
                "score": score,
                "evidence": str(item.get("evidence") or "模型没给出这项证据，先保守补位。"),
                "comment": str(item.get("comment") or "这项还需要后续补充判断。"),
            }
        )

    return {
        "dimensions": dimensions,
        "highlights": _ensure_string_list(payload.get("highlights"), fallback=["当前版本还需要继续补强风格研究。"]),
        "issues": _ensure_string_list(payload.get("issues"), fallback=["当前版本还需要继续补强多步专家分析。"]),
        "suggestions": _ensure_string_list(payload.get("suggestions"), fallback=["先把承诺、节奏和回报做得更明确。"]),
        "one_liner": str(payload.get("one_liner") or "这条内容有亮点，但还没把最值钱的体验拎到最前面。"),
    }


def _normalize_rewrite_payload(payload: dict) -> dict:
    fixes = payload.get("script_fixes", []) if isinstance(payload.get("script_fixes"), list) else []
    normalized_fixes = []
    for item in fixes:
        if not isinstance(item, dict):
            continue
        normalized_fixes.append(
            {
                "location": str(item.get("location") or "待补位置"),
                "problem": str(item.get("problem") or "待补问题"),
                "fix": str(item.get("fix") or "待补改法"),
                "why": str(item.get("why") or ""),
            }
        )
    return {
        "script_fixes": normalized_fixes[:6],
        "rewrite_outline": _ensure_string_list(payload.get("rewrite_outline"), fallback=[]),
        "rewrite_sample": str(payload.get("rewrite_sample") or ""),
    }


def _ensure_string_list(value, fallback: list[str]) -> list[str]:
    if isinstance(value, list):
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if cleaned:
            return cleaned
    return list(fallback)


def _scoring_validator(skill: dict):
    expected = {str(item.get("key", "")).strip() for item in skill.get("dimensions", []) if item.get("key")}

    def _validator(text: str) -> str:
        try:
            payload = _parse_json_payload(text)
        except Exception as exc:
            return f"不是合法 JSON: {exc}"
        dims = payload.get("dimensions")
        if not isinstance(dims, list):
            return "缺少 dimensions 数组"
        found = set()
        for item in dims:
            if not isinstance(item, dict):
                continue
            key = _match_dimension_key(skill, item.get("key", ""))
            if key:
                found.add(key)
        missing = expected - found
        if missing:
            return f"缺少维度: {', '.join(sorted(missing))}"
        return ""

    return _validator


def _rewrite_validator(text: str) -> str:
    try:
        payload = _parse_json_payload(text)
    except Exception as exc:
        return f"不是合法 JSON: {exc}"
    if not isinstance(payload.get("script_fixes"), list):
        return "缺少 script_fixes"
    return ""


def _compute_scores(skill: dict, analysis: dict) -> dict:
    dims_config = {d["key"]: d for d in skill.get("dimensions", [])}
    dim_results = analysis.get("dimensions", [])

    total_weight = 0.0
    weighted_sum = 0.0
    scored_dims = []

    for dr in dim_results:
        key = dr.get("key", "")
        score = dr.get("score", 0)
        try:
            score = float(score)
        except (TypeError, ValueError):
            score = 0.0

        config = dims_config.get(key, {})
        weight = float(config.get("weight", 0.1))
        scale = skill.get("scoring", {}).get("dimension_scale", [1, 10])
        low = float(scale[0])
        high = float(scale[1])
        score = max(low, min(high, score))

        weighted_sum += score * weight
        total_weight += weight
        scored_dims.append(
            {
                "key": key,
                "label": config.get("label", key),
                "score": round(score, 2),
                "weight": weight,
                "evidence": dr.get("evidence", ""),
                "comment": dr.get("comment", ""),
            }
        )

    total = round(weighted_sum / total_weight, 2) if total_weight > 0 else 0.0
    thresholds = skill.get("scoring", {}).get("grade_thresholds", {})
    grade = _grade(total, thresholds)
    return {
        "dimensions": scored_dims,
        "total_score": total,
        "grade": grade,
    }


def _grade(score: float, thresholds: dict) -> str:
    ordered = sorted(thresholds.items(), key=lambda item: item[1], reverse=True)
    for label, threshold in ordered:
        try:
            if score >= float(threshold):
                return str(label)
        except (TypeError, ValueError):
            continue
    return "D"


def _save_report(result: dict, context: dict) -> dict[str, Path]:
    report_id = result["report_id"]
    vid = context.get("vid", report_id)
    json_path = REPORTS_DIR / f"{vid}.report.json"
    markdown_path = REPORTS_DIR / f"{vid}.report.md"

    report = {
        "report_id": report_id,
        "vid": vid,
        "title": context.get("title", ""),
        "channel": context.get("channel", ""),
        "created_at": result["created_at"],
        "input_type": result["input_type"],
        "skill_used": result["skill_used"],
        "scores": result["scores"],
        "analysis": result["analysis"],
        "summary": result.get("summary", {}),
        "report_markdown": result.get("report_markdown", ""),
        "report_html": result.get("report_html", ""),
        "stage_outputs": result.get("stage_outputs", {}),
    }

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(result.get("report_markdown", ""), encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}
