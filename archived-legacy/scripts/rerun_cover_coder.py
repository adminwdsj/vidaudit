#!/usr/bin/env python3
"""
仅重跑封面分析（coder-model），并替换报告中的封面章节。

用法：
  python3 scripts/rerun_cover_coder.py                 # 处理 manifest 中所有视频
  python3 scripts/rerun_cover_coder.py eMekNbFFTdI     # 处理指定 vid
  python3 scripts/rerun_cover_coder.py --dry-run       # 仅预览，不写文件
"""
from __future__ import annotations

import re
import sys
import json
import base64
import time
import argparse
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# SSL/TLS workaround for macOS Python missing root certs
try:
    import ssl
    ssl._create_default_https_context = ssl._create_unverified_context
except Exception:
    pass

from lib.llm_client import load_metadata, load_title, get_stage_config, load_model_settings, llm_chat_vision, format_duration, resolve_cover_prompt_for_video  # noqa: E402

CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
MANIFEST_PATH = BASE_DIR / "audit-web" / "reports" / "manifest.json"


def ensure_cover_prefix(text: str) -> str:
    body = (text or "").strip()
    if not body:
        return ""
    if body.startswith("## 封面分析"):
        return body
    return "## 封面分析\n\n" + body


def _download_image_data_url(url: str, timeout: int = 40) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        content_type = (resp.headers.get("Content-Type") or "").lower()

    if "png" in content_type:
        mime = "image/png"
    elif "webp" in content_type:
        mime = "image/webp"
    else:
        mime = "image/jpeg"

    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _call_cover_once(
    model: str,
    cover_url: str,
    cover_key: str,
    prompt: str,
    user_msg: str,
    image_url: str,
    *,
    temperature: float,
) -> tuple[str, float, dict]:
    return llm_chat_vision(
        model,
        prompt,
        user_msg,
        image_url,
        max_tokens=8000,
        temperature=temperature,
        timeout=300,
        base_url=cover_url,
        api_key=cover_key,
        retries=2,
    )


def generate_cover_with_coder(vid: str, meta: dict, override_model: str = "") -> tuple[str, str]:
    cover_model, cover_url, cover_key = get_stage_config("cover")
    if override_model:
        cover_model = override_model

    title = load_title(vid)
    thumb_url = f"https://i.ytimg.com/vi/{vid}/sddefault.jpg"
    channel = meta.get("channel", meta.get("uploader", "未知"))
    dur = meta.get("duration", 0)

    prompt, cover_profile, cover_prompt_name = resolve_cover_prompt_for_video(title, meta)

    # PIL 结构指标注入（证据层，按品类阈值）
    structural_info = _format_structural_metrics(vid, cover_profile)

    user_msg = (
        f"## 视频信息\n"
        f"- 标题: {title}\n"
        f"- 频道: {channel}\n"
        f"- 时长: {format_duration(dur)}\n"
        f"- 封面路由: {cover_profile}\n"
        f"- 提示词: {cover_prompt_name}\n\n"
    )
    if structural_info:
        user_msg += structural_info + "\n\n"
    user_msg += "请分析上面这张封面缩略图。"

    attempts = []

    # 尝试1：直接 URL（成本最低）
    attempts.append(("direct-url", thumb_url, 0.3))

    # 尝试2：base64 data-url，规避部分端点 400
    try:
        data_url = _download_image_data_url(thumb_url)
        attempts.append(("data-url", data_url, 0.3))
    except Exception as e:
        print(f"    ⚠ 下载封面失败[{vid}]：{e}", flush=True)

    # 尝试3：兜底再用 direct-url，稍降温度
    attempts.append(("direct-url-low-temp", thumb_url, 0.2))

    last_err = None
    for idx, (tag, img, temp) in enumerate(attempts, 1):
        try:
            out, elapsed, usage = _call_cover_once(
                cover_model, cover_url, cover_key, prompt, user_msg, img, temperature=temp
            )
            tokens = usage.get("total_tokens", "?")
            print(
                f"  封面重算[{vid}] [{cover_profile}/{cover_prompt_name}] ✓ {len(out)}字 | {elapsed:.1f}s | tokens: {tokens} | attempt={idx}:{tag}",
                flush=True,
            )
            return ensure_cover_prefix(out), cover_profile
        except Exception as e:
            last_err = e
            print(f"    ⚠ 封面重算尝试失败[{vid}] attempt={idx}:{tag} -> {e}", flush=True)
            time.sleep(min(5 * idx, 12))

    raise RuntimeError(f"封面分析失败[{vid}]：{last_err}")


def _resolve_endpoint_name(base_url: str, settings: dict) -> str:
    normalized = (base_url or "").rstrip("/")
    for ep in settings.get("endpoints", []):
        if (ep.get("base_url") or "").rstrip("/") == normalized:
            return ep.get("name", "?")
    return "?"


def _sync_models_header(report_text: str, cover_model: str, cover_endpoint: str) -> str:
    src = report_text or ""

    # 1) 同步 JSON 头 <!--pipeline-models:{...}-->
    pm_match = re.search(r"<!--pipeline-models:(.*?)-->", src)
    if pm_match:
        try:
            pm = json.loads(pm_match.group(1))
            pm["cover"] = f"{cover_model}@{cover_endpoint}"
            new_pm = f"<!--pipeline-models:{json.dumps(pm, ensure_ascii=False)}-->"
            src = src[:pm_match.start()] + new_pm + src[pm_match.end():]
        except Exception:
            pass

    # 2) 同步人类可读摘要中的“封面: xxx (endpoint)”
    src = re.sub(
        r"(\|\s*封面:\s*)([^\n|]+?)(\s*\([^\n)]*\))?(\s*$)",
        rf"\1{cover_model} ({cover_endpoint})\4",
        src,
        count=1,
        flags=re.MULTILINE,
    )

    return src


def replace_cover_section(report_text: str, new_cover_md: str, cover_model: str, cover_endpoint: str) -> str:
    src = _sync_models_header(report_text or "", cover_model, cover_endpoint)
    if not new_cover_md:
        return src

    # 匹配从“## 封面分析”到文末
    m = re.search(r"\n##\s*封面分析\b[\s\S]*$", src)
    if m:
        return src[: m.start()] + "\n\n" + new_cover_md + "\n"

    # 未找到则追加
    return src.rstrip() + "\n\n" + new_cover_md + "\n"


def _thumbnail_metrics(vid: str) -> dict | None:
    """计算缩略图结构复杂度指标（纯视觉，独立于标题/播放量/内容）"""
    try:
        from PIL import Image
        import io
        import math

        url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        data = urllib.request.urlopen(url, timeout=20).read()
        img = Image.open(io.BytesIO(data)).convert("RGB").resize((168, 94))

        w, h = img.size
        rgb = list(img.getdata())
        gray = list(img.convert("L").getdata())

        def _grad_density(gray_vals: list[int], ww: int, hh: int, thr: float = 28.0) -> float:
            cnt = 0
            total = ww * hh
            for y in range(hh):
                for x in range(ww):
                    idx = y * ww + x
                    v = gray_vals[idx]
                    vx = gray_vals[y * ww + (x - 1 if x > 0 else x)]
                    vy = gray_vals[(y - 1 if y > 0 else y) * ww + x]
                    g = math.hypot(v - vx, v - vy)
                    if g > thr:
                        cnt += 1
            return cnt / total if total else 0.0

        def _quant_unique(rgb_vals: list[tuple[int, int, int]], step: int = 32) -> int:
            s = set()
            for r, g, b in rgb_vals:
                s.add((r // step, g // step, b // step))
            return len(s)

        rgb_l, rgb_r = [], []
        gray_l, gray_r = [], []
        split = w // 2
        for y in range(h):
            for x in range(w):
                idx = y * w + x
                if x < split:
                    rgb_l.append(rgb[idx])
                    gray_l.append(gray[idx])
                else:
                    rgb_r.append(rgb[idx])
                    gray_r.append(gray[idx])

        return {
            "grad_t": _grad_density(gray, w, h),
            "grad_l": _grad_density(gray_l, split, h),
            "grad_r": _grad_density(gray_r, w - split, h),
            "uq_l": _quant_unique(rgb_l),
            "uq_r": _quant_unique(rgb_r),
        }
    except Exception:
        return None


def _format_structural_metrics(vid: str, profile: str) -> str:
    """计算缩略图结构指标并格式化为提示词注入文本（证据层）。"""
    m = _thumbnail_metrics(vid)
    if not m:
        return ""

    thresholds = _get_profile_thresholds(profile)
    clutter_edge = thresholds["edge_density_clutter"]
    noisy_colors = int(thresholds["color_fragments_noisy"])
    clean_edge = thresholds["edge_density_clean"]
    clean_colors = int(thresholds["color_fragments_clean"])

    edge = m["grad_t"]
    edge_l = m["grad_l"]
    edge_r = m["grad_r"]
    colors_l = m["uq_l"]
    colors_r = m["uq_r"]
    colors_total = colors_l + colors_r

    if edge >= clutter_edge:
        edge_label = "高（线条密集/元素交织可能性大）"
    elif edge >= (clean_edge + 0.02):
        edge_label = "中"
    else:
        edge_label = "低（画面简洁）"

    if colors_total >= noisy_colors:
        color_label = "高（色块碎，视觉噪音大）"
    elif colors_total >= clean_colors:
        color_label = "中"
    else:
        color_label = "低（色块干净）"

    balance = abs(edge_l - edge_r)
    balance_label = "左右差异大" if balance >= 0.10 else "左右均衡"

    parts = [
        "## 结构指标（PIL 自动计算，证据层）",
        f"- profile: {profile}",
        f"- edge_density: {edge:.3f} -> {edge_label}",
        f"- edge_left/right: {edge_l:.3f} / {edge_r:.3f} -> {balance_label}",
        f"- color_fragments: L={colors_l} R={colors_r} total={colors_total} -> {color_label}",
        "",
        (
            f"WARNING: edge_density>={clutter_edge:.2f} AND color_fragments>={noisy_colors} "
            "=> 可能杂乱（仅作证据层，不直接单独降档）"
        ),
        (
            f"WARNING: edge_density<={clean_edge:.2f} AND color_fragments<={clean_colors} "
            "=> 可能极简清晰（仅作证据层）"
        ),
    ]
    return "\n".join(parts)

def _load_red_lines_config() -> dict:
    """从 red_lines.json 加载红线配置。"""
    cfg_path = BASE_DIR / "prompts" / "cover" / "red_lines.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def _get_profile_red_lines(profile: str) -> tuple[list[str], list[str]]:
    """返回 (强红线名称列表, 普通红线名称列表)。"""
    cfg = _load_red_lines_config()
    p = cfg.get(profile, cfg.get("generic", {}))
    hard = [r["name"] for r in p.get("hard", [])]
    normal = [r["name"] for r in p.get("normal", p.get("soft", []))]
    return hard, normal


def _get_profile_thresholds(profile: str) -> dict[str, float]:
    """读取 profile 阈值；不存在时回退到 generic 和默认值。"""
    cfg = _load_red_lines_config()
    p = cfg.get(profile, cfg.get("generic", {}))
    t = p.get("thresholds", {}) if isinstance(p, dict) else {}
    g = cfg.get("generic", {}).get("thresholds", {}) if isinstance(cfg, dict) else {}

    def _v(name: str, default: float) -> float:
        val = t.get(name, g.get(name, default))
        try:
            return float(val)
        except Exception:
            return default

    return {
        "edge_density_clutter": _v("edge_density_clutter", 0.28),
        "color_fragments_noisy": _v("color_fragments_noisy", 260),
        "edge_density_clean": _v("edge_density_clean", 0.18),
        "color_fragments_clean": _v("color_fragments_clean", 150),
    }


def _is_item_checked(text: str, name: str) -> bool:
    return re.search(rf"-\s*\[[xX✓✔]\]\s*{re.escape(name)}", text) is not None


def _mark_item_checked(text: str, name: str) -> str:
    return re.sub(
        rf"(-\s*)\[\s*\](\s*{re.escape(name)})",
        r"\1[x]\2",
        text,
        count=1,
    )


def _update_hit_count_line(text: str, label: str, count: int) -> str:
    pattern = rf"({re.escape(label)}[：:][ \t]*\*{{0,2}}[ \t]*)\d+([ \t]*\*{{0,2}}[ \t]*条)"
    return re.sub(pattern, rf"\g<1>{count}\g<2>", text, count=1)


def waterfall_grade(report_md: str, vid: str, profile: str) -> str:
    """v10：强红线每条降 2 档，普通红线每条降 1 档。6 档制：SSS/S/A/B/C/D。"""
    grade_order = ["SSS", "S", "A", "B", "C", "D"]

    text = re.sub(r"\s*\[已硬裁剪至[^\]]+\]", "", report_md)
    text = re.sub(r"\s*\[瀑布裁剪[^\]]+\]", "", text)
    text = re.sub(r"\s*\[红线降档[^\]]+\]", "", text)
    text = re.sub(r"\s*\[兜底降档[^\]]+\]", "", text)

    cfg = _load_red_lines_config()
    p = cfg.get(profile, cfg.get("generic", {})) if isinstance(cfg, dict) else {}

    hard_items = p.get("hard", []) if isinstance(p, dict) else []
    hard_names = [str(r.get("name", "")).strip() for r in hard_items if isinstance(r, dict)]
    normal_items = p.get("normal", []) if isinstance(p, dict) else []
    normal_names = [str(r.get("name", "")).strip() for r in normal_items if isinstance(r, dict)]

    hard_hits = {n for n in hard_names if n and _is_item_checked(text, n)}
    normal_hits = {n for n in normal_names if n and _is_item_checked(text, n)}
    hard_count = len(hard_hits)
    normal_count = len(normal_hits)

    # v10 格式：「强 X 条 · 普通 X 条」
    text = re.sub(
        r"(红线命中[^\n]*?强[^\d]*?)\d+([^\d]*?条[^\n]*?普通[^\d]*?)\d+([^\d]*?条)",
        r"\g<1>" + str(hard_count) + r"\g<2>" + str(normal_count) + r"\g<3>",
        text,
        count=1,
    )
    # 兼容 v6 格式
    text = _update_hit_count_line(text, "命中硬红线", hard_count)

    grade_match = re.search(
        r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(SSS|S|[A-D][+-]?)(?:/[^\s]*)?[ \t]*(?:级)?",
        text,
    )
    if not grade_match:
        return text

    current = grade_match.group(1)
    try:
        current_idx = grade_order.index(current)
    except ValueError:
        current_idx = 0

    # 强红线降 2 档，普通红线降 1 档
    total_drop = 2 * hard_count + 1 * normal_count
    drop = min(total_drop, len(grade_order) - 1 - current_idx)
    final_idx = min(current_idx + drop, len(grade_order) - 1)
    final_grade = grade_order[final_idx]

    text = re.sub(
        r"\*\*总评\*{0,2}[：:][ \t]*\*{0,2}[ \t]*(?:SSS|S|[A-D][+-]?)(?:/[^\s]*)?[ \t]*(?:级)?[ \t]*\*{0,2}",
        "**总评**：" + final_grade + "级",
        text,
        count=1,
    )

    if final_grade != current:
        detail = []
        if hard_count:
            detail.append(f"强{hard_count}条")
        if normal_count:
            detail.append(f"普通{normal_count}条")
        text = re.sub(
            r"(\*\*总评\*\*[：:][^\n]+)",
            r"\1 [红线降档：" + "·".join(detail) + f"，降{drop}档]",
            text,
            count=1,
        )

    return text



def resolve_vids(cli_vids: list[str]) -> list[str]:
    if cli_vids:
        return list(dict.fromkeys([v.strip() for v in cli_vids if v.strip()]))

    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"缺少 manifest: {MANIFEST_PATH}")

    mf = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    videos = mf.get("videos", []) if isinstance(mf, dict) else mf
    vids = []
    for item in videos:
        if isinstance(item, dict) and item.get("vid"):
            vids.append(item["vid"])
    return list(dict.fromkeys(vids))


def run(vids: list[str], dry_run: bool = False, sync_only: bool = False, override_model: str = "") -> tuple[int, int]:
    ok = 0
    fail = 0

    settings = load_model_settings()
    cover_model, cover_url, _ = get_stage_config("cover")
    if override_model:
        cover_model = override_model
    cover_endpoint = _resolve_endpoint_name(cover_url, settings)

    for vid in vids:
        if vid.startswith("txt_"):
            print(f"  ⏭ 跳过文本报告[{vid}]", flush=True)
            ok += 1
            continue

        report_path = CACHE_DIR / f"{vid}.report.md"
        if not report_path.exists():
            print(f"  ⚠ 跳过[{vid}]：报告不存在 {report_path}", flush=True)
            fail += 1
            continue

        try:
            meta = load_metadata(vid)
            if not meta:
                print(f"  ⚠ 跳过[{vid}]：meta 缺失", flush=True)
                fail += 1
                continue

            old = report_path.read_text(encoding="utf-8")

            if sync_only:
                new_report = _sync_models_header(old, cover_model, cover_endpoint)
                if new_report == old:
                    print(f"  标注已一致[{vid}]（无需更新）", flush=True)
                elif dry_run:
                    print(f"  [dry-run] 将同步标注 {report_path.name}", flush=True)
                else:
                    report_path.write_text(new_report, encoding="utf-8")
                    print(f"  已同步标注 {report_path}", flush=True)
                ok += 1
                continue

            new_cover, cover_profile = generate_cover_with_coder(vid, meta, override_model=override_model)

            # 强制同步：后端实际 cover 模型 -> 报告头部 -> 前端徽标
            new_report = replace_cover_section(old, new_cover, cover_model, cover_endpoint)

            # 新瀑布：LLM红线 + PIL红线共同参与决策
            new_report = waterfall_grade(new_report, vid=vid, profile=cover_profile)

            if dry_run:
                print(f"  [dry-run] 将更新 {report_path.name}", flush=True)
            else:
                report_path.write_text(new_report, encoding="utf-8")
                print(f"  已写入 {report_path}", flush=True)

            ok += 1
        except Exception as e:
            print(f"  ❌ 失败[{vid}]：{e}", flush=True)
            fail += 1

    return ok, fail


def main() -> None:
    parser = argparse.ArgumentParser(description="仅重跑封面分析并替换报告章节（coder-model）")
    parser.add_argument("vids", nargs="*", help="视频 ID 列表；为空则取 manifest 全量")
    parser.add_argument("--dry-run", action="store_true", help="仅预览，不写入")
    parser.add_argument("--model", type=str, default="", help="覆盖封面分析模型（如 gpt-5.2, gemini-3.1-pro-low）")
    parser.add_argument("--sync-meta-only", action="store_true", help="只同步报告头部模型标注，不重算封面内容")
    args = parser.parse_args()

    vids = resolve_vids(args.vids)
    if not vids:
        print("❌ 未找到可处理视频")
        sys.exit(1)

    actual_model = args.model or get_stage_config('cover')[0]
    if args.sync_meta_only:
        print(f"🔄 仅同步封面模型标注：{len(vids)} 个视频", flush=True)
    else:
        print(f"🚀 封面重算开始：{len(vids)} 个视频 | 模型: {actual_model}", flush=True)

    ok, fail = run(vids, dry_run=args.dry_run, sync_only=args.sync_meta_only, override_model=args.model)
    print(f"\n📊 完成：成功 {ok} / 失败 {fail}", flush=True)

    if fail > 0:
        sys.exit(2)


if __name__ == "__main__":
    main()
