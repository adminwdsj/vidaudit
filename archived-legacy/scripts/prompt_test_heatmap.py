#!/usr/bin/env python3
"""
prompt_test_heatmap.py — 热力图校准测试
跑新 prompt → 提取精彩段落时间戳 → 和 YouTube 热力图对比 → 输出 F1

调用约束（CLIProxyAPI -> ZG）：
  - 默认复用 `lib.llm_client` 的流式与重试逻辑，不再脚本内手写请求
  - 默认 `max_tokens=8000`、`timeout=300`
  - 维持低温与最小结果长度校验，减少空壳响应
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.pipeline_guard import load_analysis_text, resolve_lang_mode, resolve_analysis_settings
from lib.llm_client import llm_chat as shared_llm_chat

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / "audit-api-rust" / ".env"
CACHE_DIR = BASE_DIR / "docs" / ".sub_cache"
PROMPT_DIR = BASE_DIR / "prompts" / "step1"

VIDEOS = [
    # 旧 3 个（基线）
    ("ZyVjEdcFSO0", "https://www.youtube.com/watch?v=ZyVjEdcFSO0"),
    ("-7AhPzV6yi8", "https://www.youtube.com/watch?v=-7AhPzV6yi8"),
    ("Dh5VQs0G37o", "https://www.youtube.com/watch?v=Dh5VQs0G37o"),
    # 新 8 个（扩大样本）
    ("sEXJWhEIPk4", "https://www.youtube.com/watch?v=sEXJWhEIPk4"),
    ("2C6omXxIcyE", "https://www.youtube.com/watch?v=2C6omXxIcyE"),
    ("as_aJ40JyWQ", "https://www.youtube.com/watch?v=as_aJ40JyWQ"),
    ("pGndNqqQbaI", "https://www.youtube.com/watch?v=pGndNqqQbaI"),
    ("eMekNbFFTdI", "https://www.youtube.com/watch?v=eMekNbFFTdI"),
    ("dEQRn7XrT-0", "https://www.youtube.com/watch?v=dEQRn7XrT-0"),
    ("81HYjxroLSM", "https://www.youtube.com/watch?v=81HYjxroLSM"),
    ("KlLMiN9nuyA", "https://www.youtube.com/watch?v=KlLMiN9nuyA"),
]

# ── ENV ──
def load_env():
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"): continue
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    for k in ("LLM_BASE_URL","LLM_API_KEY","LLM_MODEL","LLM_MODELS",
              "LLM_BASE_MODELS","LLM_ALT_BASE_URL","LLM_ALT_API_KEY","LLM_ALT_MODELS"):
        val = os.getenv(k)
        if val: env[k] = val
    return env

ENV = load_env()
LLM_BASE_URL = ENV.get("LLM_BASE_URL", "https://api.mcfan.tv/v1")
LLM_API_KEY  = ENV.get("LLM_API_KEY", "sk-cursor")
ALT_BASE_URL = ENV.get("LLM_ALT_BASE_URL", "").strip()
ALT_API_KEY  = ENV.get("LLM_ALT_API_KEY", "").strip()
ALT_MODELS   = [m.strip() for m in ENV.get("LLM_ALT_MODELS", "").split(",") if m.strip()]

# 只用一个模型跑（快速验证）
MODEL = os.environ.get("HEATMAP_MODEL", "").strip()
if not MODEL:
    MODEL = ENV.get("LLM_MODEL", "").strip()
if not MODEL:
    base = [m.strip() for m in ENV.get("LLM_BASE_MODELS", "").split(",") if m.strip()]
    MODEL = base[0] if base else "Gemini-3-Flash"

OUT_PATH = BASE_DIR / "docs" / f"prompt-test-heatmap-{MODEL.replace('/', '-')}.md"
DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT = 300
DEFAULT_TEMPERATURE = 0.3
MIN_RESULT_LEN = 200


def resolve_llm_endpoint(model: str):
    m = model.lower().strip()
    if ALT_BASE_URL and ALT_API_KEY and any(am.lower() in m for am in ALT_MODELS):
        base = ALT_BASE_URL
        if base.startswith("https://"): base = "http://" + base[len("https://"):]
        return base, ALT_API_KEY
    return LLM_BASE_URL, LLM_API_KEY

def llm_chat(model, system_prompt, user_prompt, max_tokens=DEFAULT_MAX_TOKENS, temperature=DEFAULT_TEMPERATURE, retries=3, timeout=DEFAULT_TIMEOUT):
    base_url, api_key = resolve_llm_endpoint(model)
    return shared_llm_chat(
        model,
        system_prompt,
        user_prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        retries=retries,
        timeout=timeout,
        base_url=base_url,
        api_key=api_key,
        min_result_len=MIN_RESULT_LEN,
        candidates=[
            {
                "model": model,
                "endpoint": "heatmap",
                "base_url": base_url,
                "api_key": api_key,
                "candidate_index": 0,
            }
        ],
        allow_model_fallback=False,
    )

# ── Prompt 加载 ──
def _safe_read(p): 
    try: return p.read_text("utf-8")
    except: return ""

def _render(text, m):
    for k, v in m.items(): text = text.replace("{{" + k + "}}", v)
    return text

def get_prompt(model):
    common = _safe_read(PROMPT_DIR / "common.md")
    # 找模型特化文件
    m = model.lower().strip()
    model_file = PROMPT_DIR / f"{m}.md"
    if not model_file.exists():
        for f in PROMPT_DIR.glob("*.md"):
            if f.stem != "common" and m.startswith(f.stem.lower()):
                model_file = f; break
    model_text = _safe_read(model_file) if model_file.exists() else ""
    if not common: raise RuntimeError(f"缺少 common.md: {PROMPT_DIR / 'common.md'}")
    if not model_text: raise RuntimeError(f"缺少模型 prompt: {model_file}")
    return _render(model_text, {"common": common})

# ── 热力图校准 ──
def parse_timestamps(text):
    """从 LLM 输出中提取所有时间范围"""
    pattern = r'[\[【\(]?(\d{1,3}):(\d{2})\s*[-–—~到]\s*(\d{1,3}):(\d{2})[\]】\)]?'
    ranges = []
    for m in re.finditer(pattern, text):
        s = int(m.group(1)) * 60 + int(m.group(2))
        e = int(m.group(3)) * 60 + int(m.group(4))
        if e > s: ranges.append((float(s), float(e)))
    return ranges

def extract_highlights_from_output(text):
    """从 LLM 输出中提取精彩段落部分的时间戳（不含改法建议中的时间戳）"""
    idx = -1
    for kw in ['精彩段落', '别动这些', '热力高峰']:
        pos = text.find(kw)
        if pos >= 0 and (idx < 0 or pos < idx):
            idx = pos
    
    if idx >= 0:
        after = text[idx:]
        # 结束标志：下一个大章节（需要改/改法/标题/整体/开头/节奏等）
        end_patterns = [
            r'\n#{1,3}\s+(?:\d+[)）]?\s*)?(?:需要改|改法|标题|整体|开头|节奏|数据|观众|内核|问题)',
            r'\n━{3,}',
            r'\n(?:需要改的地方|改法建议|标题建议)',
            r'\n\*{0,2}(?:需要改|改法|标题建议)',
        ]
        end_pos = len(after)
        for ep in end_patterns:
            m = re.search(ep, after)
            if m and m.start() < end_pos:
                end_pos = m.start()
        section = after[:end_pos]
    else:
        section = text
    
    highlights = []
    for line in section.split('\n'):
        line = line.strip()
        if not line: continue
        # 跳过明显是改法建议的行
        if re.match(r'^[-*]\s*\*{0,2}(?:问题|改法|在哪|建议|现状)', line):
            continue
        ranges = parse_timestamps(line)
        if not ranges: continue
        s, e = ranges[0]
        highlights.append({"start": s, "end": e, "text": line[:80]})
    return highlights

def calibrate(vid, highlights):
    """和热力图对比，计算命中率/覆盖率/F1
    
    规则：
    1. 热力值 > 0.35 才算高峰（之前是 0.4）
    2. 精彩段落前推 45 秒有回溯高峰也算命中（观众看到后面精彩回头重看前面）
    3. 容忍度 ±15 秒（时间戳偏移）
    """
    meta_path = CACHE_DIR / f"{vid}.meta.json"
    if not meta_path.exists(): return None
    meta = json.loads(meta_path.read_text("utf-8"))
    hm = meta.get("heatmap", [])
    if not hm: return None

    threshold = 0.35
    backtrace_window = 45  # 前推45秒检查回溯高峰
    # 排除开头30秒的自然高峰
    peaks = [h for h in hm if h["value"] > threshold and h["start_time"] > 30]

    # 命中率：每个预测是否落在热力高峰
    tolerance = 15
    hits = []
    for hl in highlights:
        # 正向匹配：精彩段落 ±tolerance 范围内有热力高峰
        exp_s = max(0, hl["start"] - tolerance)
        exp_e = hl["end"] + tolerance
        max_hm = 0.0
        for h in hm:
            if h["start_time"] < exp_e and h["end_time"] > exp_s:
                max_hm = max(max_hm, h["value"])
        forward_hit = max_hm > threshold

        # 回溯匹配：精彩段落前推 backtrace_window 秒有热力高峰
        # （观众看到后面精彩内容后回头重看前面的铺垫/线索）
        backtrace_hm = 0.0
        bt_start = max(0, hl["start"] - backtrace_window - tolerance)
        bt_end = hl["start"]  # 到精彩段落开始位置
        if bt_end > bt_start:
            for h in hm:
                if h["start_time"] < bt_end and h["end_time"] > bt_start:
                    backtrace_hm = max(backtrace_hm, h["value"])
        backtrace_hit = backtrace_hm > threshold

        hit = forward_hit or backtrace_hit
        hit_type = "forward" if forward_hit else ("backtrace" if backtrace_hit else "miss")
        hits.append({
            **hl,
            "heatmap_value": round(max_hm, 3),
            "backtrace_value": round(backtrace_hm, 3),
            "hit": hit,
            "hit_type": hit_type,
        })

    hit_rate = sum(1 for h in hits if h["hit"]) / len(hits) if hits else 0

    # 覆盖率：每个热力高峰是否被预测覆盖（也考虑回溯）
    covered = 0
    for p in peaks:
        for hl in highlights:
            # 正向覆盖
            exp_s = max(0, hl["start"] - tolerance)
            exp_e = hl["end"] + tolerance
            if p["start_time"] < exp_e and p["end_time"] > exp_s:
                covered += 1; break
            # 回溯覆盖：高峰在精彩段落前 backtrace_window 范围内
            bt_start = max(0, hl["start"] - backtrace_window - tolerance)
            bt_end = hl["start"]
            if bt_end > bt_start and p["start_time"] < bt_end and p["end_time"] > bt_start:
                covered += 1; break
            if p["start_time"] < exp_e and p["end_time"] > exp_s:
                covered += 1; break
    coverage = covered / len(peaks) if peaks else 0

    f1 = 2 * hit_rate * coverage / (hit_rate + coverage) if (hit_rate + coverage) > 0 else 0
    return {
        "vid": vid, "num_highlights": len(highlights), "num_peaks": len(peaks),
        "hit_rate": round(hit_rate, 3), "coverage": round(coverage, 3),
        "f1": round(f1, 3), "hits": hits,
    }

# ── 辅助 ──
def format_count(n):
    if not n or n == 0: return "未知"
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 1_000: return f"{n/1_000:.1f}K"
    return str(n)

def format_duration(sec):
    if not sec: return "未知"
    m, s = divmod(int(sec), 60)
    return f"{m}分{s:02d}秒"

def get_rhythm_tolerance(dur):
    if not dur or dur <= 0: return "每30-60秒需要有变化"
    mins = dur / 60
    if mins <= 3: return "每15-20秒需要有变化"
    elif mins <= 7: return "每30-40秒需要有变化"
    elif mins <= 12: return "每40-60秒需要有变化"
    elif mins <= 20: return "每60-90秒需要有变化"
    else: return "每60-90秒需要有变化"

def get_hook_deadline(dur):
    if dur <= 0: return 30
    mins = dur / 60
    if mins <= 2: return 3
    elif mins <= 5: return 15
    elif mins <= 10: return 30
    else: return 45

# ── 主流程 ──
def run():
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"🔬 热力图校准测试 | 模型: {MODEL} | {now}\n", flush=True)

    results = []
    for vid, url in VIDEOS:
        # 加载字幕
        mode_value = resolve_lang_mode()
        effective_mode, allow_fallback, auto_translate = resolve_analysis_settings(mode_value)
        try:
            sub_text, sub_kind, sub_path = load_analysis_text(
                vid, allow_source_fallback=allow_fallback,
                auto_translate_if_missing=auto_translate, lang_mode=effective_mode,
            )
        except (FileNotFoundError, RuntimeError) as e:
            print(f"  ⚠ {vid}: {e}", flush=True); continue

        # 标题 + 元数据
        title_file = CACHE_DIR / f"{vid}.title"
        title = title_file.read_text("utf-8").strip() if title_file.exists() else vid
        meta_file = CACHE_DIR / f"{vid}.meta.json"
        meta = json.loads(meta_file.read_text("utf-8")) if meta_file.exists() else {}

        dur = meta.get("duration", 0)
        hook = get_hook_deadline(dur)
        rhythm = get_rhythm_tolerance(dur)

        print(f"{'='*60}", flush=True)
        print(f"🎬 {title} ({vid}) | {MODEL}", flush=True)
        print(f"{'='*60}", flush=True)

        prompt = get_prompt(MODEL)
        user_msg = (
            f"## 视频信息（元数据）\n"
            f"- 标题: {title}\n- ID: {vid}\n"
            f"- 频道: {meta.get('channel','未知')}\n"
            f"- 视频时长: {format_duration(dur)}\n"
            f"- 播放量: {format_count(meta.get('view_count'))}\n"
            f"- 点赞: {format_count(meta.get('like_count'))}\n"
            f"- 评论: {format_count(meta.get('comment_count'))}\n"
            f"- 开头钩子标准: 前{hook}秒内必须抓住人\n"
            f"- 节奏容忍度: {rhythm}\n"
            f"\n## 字幕来源\n- 模式: {effective_mode}\n- 来源: {sub_kind}\n- 文件: {sub_path.name}\n"
            f"\n## 完整字幕\n{sub_text}"
        )

        try:
            out, elapsed, usage = llm_chat(MODEL, prompt, user_msg)
            print(f"  ✓ {len(out)} 字 | {elapsed:.1f}s | tokens: {usage.get('total_tokens','?')}", flush=True)
        except Exception as e:
            out = f"[失败: {e}]"
            elapsed = 0; usage = {}
            print(f"  ✗ {e}", flush=True)

        # 提取精彩段落 + 校准
        highlights = extract_highlights_from_output(out)
        cal = calibrate(vid, highlights)

        if cal:
            hit_n = sum(1 for h in cal["hits"] if h["hit"])
            print(f"\n  📊 精彩段落: {cal['num_highlights']} 个 | 热力高峰: {cal['num_peaks']} 个")
            print(f"  命中率: {cal['hit_rate']:.0%} ({hit_n}/{cal['num_highlights']})")
            print(f"  覆盖率: {cal['coverage']:.0%}")
            print(f"  F1: {cal['f1']:.0%}")
            for h in cal["hits"]:
                m1,s1 = divmod(int(h["start"]),60)
                m2,s2 = divmod(int(h["end"]),60)
                ht = h.get("hit_type", "miss")
                if ht == "forward":
                    icon = "✅"
                elif ht == "backtrace":
                    icon = "🔄"
                else:
                    icon = "❌"
                bt_info = f" bt={h.get('backtrace_value',0):.3f}" if h.get("backtrace_value",0) > 0.2 else ""
                print(f"    {icon} [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] hm={h['heatmap_value']:.3f}{bt_info} | {h['text'][:50]}")
        else:
            print(f"  ⚠ 无法校准（缺热力图数据）")

        results.append({
            "vid": vid, "title": title, "content": out,
            "elapsed": elapsed, "usage": usage, "cal": cal,
        })

    # 汇总
    cals = [r["cal"] for r in results if r["cal"]]
    if cals:
        total_hits = sum(sum(1 for h in c["hits"] if h["hit"]) for c in cals)
        total_preds = sum(c["num_highlights"] for c in cals)
        total_covered = sum(int(c["coverage"] * c["num_peaks"]) for c in cals)
        total_peaks = sum(c["num_peaks"] for c in cals)
        avg_hit = total_hits / total_preds if total_preds else 0
        avg_cov = total_covered / total_peaks if total_peaks else 0
        avg_f1 = 2 * avg_hit * avg_cov / (avg_hit + avg_cov) if (avg_hit + avg_cov) > 0 else 0

        print(f"\n{'═'*60}")
        print(f"  📊 汇总: {len(cals)} 个视频 | 模型: {MODEL}")
        print(f"  总命中率: {avg_hit:.0%} ({total_hits}/{total_preds})")
        print(f"  总覆盖率: {avg_cov:.0%} ({total_covered}/{total_peaks})")
        print(f"  总 F1: {avg_f1:.0%}")
        print(f"{'═'*60}")

    # 写 MD 报告
    md = [f"# 热力图校准测试 v1（{now}）\n",
          f"- 模型: {MODEL}", f"- 视频: {len(results)} 个\n"]
    if cals:
        md.append(f"## 汇总: F1={avg_f1:.0%} 命中={avg_hit:.0%} 覆盖={avg_cov:.0%}\n")
    for r in results:
        md.append(f"\n{'='*70}")
        md.append(f"\n# {r['title']} (`{r['vid']}`)\n")
        md.append(f"> {r['elapsed']:.1f}s · {len(r['content'])}字\n")
        if r["cal"]:
            c = r["cal"]
            md.append(f"**F1={c['f1']:.0%}** | 命中={c['hit_rate']:.0%} ({sum(1 for h in c['hits'] if h['hit'])}/{c['num_highlights']}) | 覆盖={c['coverage']:.0%} ({int(c['coverage']*c['num_peaks'])}/{c['num_peaks']})\n")
            for h in c["hits"]:
                m1,s1=divmod(int(h["start"]),60); m2,s2=divmod(int(h["end"]),60)
                ht = h.get("hit_type", "miss")
                icon = "✅" if ht == "forward" else ("🔄" if ht == "backtrace" else "❌")
                bt_info = f" bt={h.get('backtrace_value',0):.3f}" if h.get("backtrace_value",0) > 0.2 else ""
                md.append(f"- {icon} [{m1:02d}:{s1:02d}-{m2:02d}:{s2:02d}] hm={h['heatmap_value']:.3f}{bt_info}")
        md.append(f"\n---\n\n{r['content']}\n")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(md), "utf-8")
    print(f"\n✅ 报告: {OUT_PATH}", flush=True)

if __name__ == "__main__":
    run()
