#!/usr/bin/env python3
"""
用 GPT 翻译英文字幕为中文，存储到缓存文件。
借鉴 Rust：换风格（内容类型→风格指令）、自适应 max_tokens、术语统一、缺陷修补。
"""
import sys, time, re
from pathlib import Path

try:
    from lib.llm_client import llm_chat, get_stage_candidates
    from lib.common_utils import BASE_DIR, CACHE_DIR, safe_read_text, render_template
    from lib.term_resolver import enforce_term_consistency, resolve_all_terms
    from lib.translation_metrics import compute_translation_metrics, save_translation_metrics
    from lib.translation_rework import run_targeted_rework
except ModuleNotFoundError:
    from llm_client import llm_chat, get_stage_candidates
    from common_utils import BASE_DIR, CACHE_DIR, safe_read_text, render_template
    from term_resolver import enforce_term_consistency, resolve_all_terms
    from translation_metrics import compute_translation_metrics, save_translation_metrics
    from translation_rework import run_targeted_rework

sys.stdout.reconfigure(line_buffering=True)

# ---------- 内容类型分类（关键词启发式，不调 API）----------
def classify_content_type(title: str, sample_text: str) -> str:
    """根据标题与字幕前文推断内容类型，用于注入风格指令。"""
    combined = (title + " " + sample_text[:800]).lower()
    if any(k in combined for k in ("minecraft", "roblox", "游戏", "game", "实况", "playthrough")):
        return "gaming"
    if any(k in combined for k in ("tutorial", "教程", "how to", "guide", "步骤")):
        return "tutorial"
    if any(k in combined for k in ("story", "解说", "narration", "讲述")):
        return "narration"
    if any(k in combined for k in ("documentary", "纪录片")):
        return "documentary"
    if any(k in combined for k in ("interview", "访谈", "播客", "podcast")):
        return "interview"
    return "dialogue"  # 默认：对话/剧情

def style_instruction_for_classification(content_type: str) -> str:
    """与 Rust style_instruction_for_classification 对齐。"""
    return {
        "gaming": "语气口语化、简单好懂，保留语气词但不要拗口。",
        "dialogue": "语气口语化、简单好懂，保留语气词但不要拗口。",
        "narration": "像讲故事一样自然，句子短，容易听懂。",
        "tutorial": "说清楚步骤，用短句；必要术语保留并用括号解释一次。",
        "documentary": "语气客观，但用简单句表达，避免长句堆叠。",
        "interview": "对话体，通俗易懂，不要书面腔。",
    }.get(content_type, "语句简短清楚，通俗易懂。")

# ---------- 自适应 max_tokens（借鉴 Rust）----------
def adaptive_max_tokens(text: str) -> int:
    """按输入长度估算输出上限，避免 TPM 超限。"""
    n = len(text)
    est_in = max(1, (n // 3))  # 保守估算 token
    out = int(est_in * 2.0)
    return max(2000, min(8000, out))

def _normalize_model_name(model: str) -> str:
    return (model or "").strip().lower()


def _model_prompt_dir(model: str) -> Path:
    """将模型名映射到提示词目录；若不存在则回退 default。"""
    m = _normalize_model_name(model)
    prompt_root = BASE_DIR / "prompts" / "translate"
    alias_map = {
        "gemini-3-flash-f": "gemini-3.0-pro",
        "gemini-3-flash": "gemini-3.0-pro",
    }
    if m:
        direct = prompt_root / m
        if direct.exists():
            return direct
        alias = alias_map.get(m)
        if alias:
            aliased = prompt_root / alias
            if aliased.exists():
                return aliased
        # 若没有完全同名目录，则尝试做前缀匹配：例如 gpt-5.2-xxx → gpt-5.2
        # 这里只做目录匹配，不维护额外的模型别名映射表
        for child in prompt_root.iterdir():
            if child.is_dir() and m.startswith(child.name):
                return child
    default_dir = prompt_root / "gpt-5.2"
    return default_dir


def _load_prompt_file(model: str, name: str) -> str:
    prompt_dir = _model_prompt_dir(model)
    path = prompt_dir / name
    return safe_read_text(path).strip()


def build_translate_system(style_note: str, model: str = "gpt-5.2") -> str:
    """系统提示：二配台本导演，不是字幕翻译员。优先读取外部模板。"""
    tpl = _load_prompt_file(model, "system.md")
    if tpl:
        return render_template(tpl, {"style_note": style_note})
    return f"""你是资深中文配音导演，为少儿游戏二创频道产出可直接录音的「中文二配台本」。

你的工作不是逐句翻译，而是：
1. 先通读全部字幕，理解整个场景、剧情走向和角色关系；
2. 然后用地道的中国小朋友听得懂的口语重新写台词——就像这个节目本来就是中文拍的一样。

核心能力：音画同步 > 中文表达自然 > 理解场景和故事。
风格：{style_note}"""

FULL_LINES_THRESHOLD = 375  # ≤375 行一次翻全文，>375 行分块
OVERLAP_LINES = 20          # 分块重叠行数

TRANSLATE_RULES = """【你的身份】中文配音导演——不是翻译员。你要做的是「二配」：根据剧情和场景，用应景的中文重新写台词。
【风格】{style_note}

【核心原则——按优先级】
1. 音画同步：中文台词念出来的时长要和对应画面段落匹配。粗略标准：每秒约 3~4 个中文字。如果原文 [00:00]-[00:04] 跨 4 秒，中文大约 12~16 字。
2. 中文表达自然：写出来的台词要像中国小朋友日常说话一样——口语、短句、有语气词。绝不能有翻译腔。
3. 理解场景和故事：先通读全文理解剧情走向、角色关系和情绪变化，再动笔。不同角色的说话风格要有区分（急躁的快、呆萌的慢、搞笑的夸张）。
4. 去机械化改写：
   - 优先用中国口语常见表达（比如“快跑！赶紧走！”而不是“立即撤离”）。
   - 允许补少量语气词（啊、呀、欸、哎呀、天哪），但不要过度。
   - 不要逐词照搬英文语序，要重组为中文自然语序。

【硬性要求】
1. 时间戳：每行保留起始时间戳 [MM:SS]。允许合并相邻碎句（同一角色连续说的碎片可合为一行），但不要丢失段落的起始时间。
2. 输出格式：只输出台本正文（[MM:SS] 台词），不要任何解释/标题/列表/序号/markdown。
3. 禁止项目符号（• - * 1.）。
4. 不要输出说话人标签（禁止「旁白：」「角色名：」等前缀）。
5. 断句原则：
   - 按角色切换或画面切换断行——不同人说的话必须分行。
   - **只在你非常确定是同一人连续说话时才允许合并**；只要不确定，就宁可分行，不要硬合并。
   - 同一人连续说的短句可以合并成一行自然的中文台词。
   - 一行台词不超过 25 个中文字（太长念不完）。
6. 人名不翻译：Mikey, JJ, Benny, Val, KC, Noi, Kim, Aphmau 等保留英文。
7. 游戏/道具专有名词：首次出现时 英文（中文）如 Warden（守卫者），后续直接用中文。
8. 音效标记：[music]→[音乐]、[applause]→[掌声]。
9. 允许意译和重组：可以调换语序、合并碎句、拆分长句，只要中文听起来自然且时长匹配。
10. 语言风格黑名单（必须避免）：
   - 生硬直译句式（如“这是为什么我...”）
   - 书面腔/公文腔（如“因此我们将立即执行”）
   - 机械重复连接词（例如连续多句都以“然后/接着/之后”开头）

【示例】

输入（3 行碎片，同一人说的）：
[00:00] So this cartoon cat
[00:02] is coming tonight to attack
[00:04] Mikey we need to build a safe house

输出（合并碎片 + 口语化）：
[00:00] 那只卡通猫今晚要来搞事了！
[00:04] Mikey，赶紧建安全屋！"""

def _build_translate_rules(style_note: str, model: str = "gpt-5.2") -> str:
    """翻译规则：优先读取外部模板。"""
    tpl = _load_prompt_file(model, "translate_rules.md")
    if tpl:
        return render_template(tpl, {"style_note": style_note})
    return TRANSLATE_RULES.format(style_note=style_note)


def build_user_prompt_full(style_note: str, all_text: str, humanize: bool = False, model: str = "gpt-5.2") -> str:
    """一次翻全文用的 user prompt。

注意：原字幕可能是英文原文，也可能是机器翻译后的中文碎片。
无论是哪一种，都要产出高质量中文二配台本。
    """
    rules = _build_translate_rules(style_note, model=model)
    tpl = _load_prompt_file(model, "user_full.md")
    if tpl:
        return render_template(
            tpl,
            {
                "style_note": style_note,
                "all_text": all_text,
                "rules": rules,
            },
        )
    extra = ""
    if humanize:
        extra = """
【本次加严：只对 GPT-5.3 的去机械化增强】
- 你写的是"台词"，不是"翻译文本"。每句都要让中国观众一听就像真人在说话。
- 多用自然口语："这啥啊/不对劲/快撤/要完了"，少用"因此/立即/执行/发现"这类书面词。
- 有情绪就给情绪：惊讶就"啊？/天哪"，慌张就"快快快"，别平铺直叙。
- 可以轻微增补语气词，但不要堆砌；避免同一句里重复3次以上同类词。
- 优先短促、顺口、可配音，一口气能念完。
"""
    return f"""请为以下视频字幕写出中文二配台本。

你能看到全部字幕——先通读理解完整剧情和角色关系，再从头开始写台词。
像这个节目本来就是中文配的一样。

{rules}
{extra}
字幕原文（全文）：
{all_text}"""


def build_user_prompt_chunk(style_note: str, context_text: str, chunk_text: str, humanize: bool = False, model: str = "gpt-5.2") -> str:
    """分块翻译用的 user prompt，带上下文参考。"""
    rules = _build_translate_rules(style_note, model=model)
    tpl = _load_prompt_file(model, "user_chunk.md")
    if tpl:
        ctx_section = ""
        if context_text:
            ctx_section = f"""
【前文参考（已写好的台本，不要重复，仅供你理解上下文和角色状态）】
{context_text}
--- 分隔线 ---
"""
        return render_template(
            tpl,
            {
                "style_note": style_note,
                "chunk_text": chunk_text,
                "context_section": ctx_section,
                "rules": rules,
            },
        )
    extra = ""
    if humanize:
        extra = """
【本次加严：只对 GPT-5.3 的去机械化增强】
- 你写的是"台词"，不是"翻译文本"。每句都要让中国观众一听就像真人在说话。
- 多用自然口语："这啥啊/不对劲/快撤/要完了"，少用"因此/立即/执行/发现"这类书面词。
- 有情绪就给情绪：惊讶就"啊？/天哪"，慌张就"快快快"，别平铺直叙。
- 可以轻微增补语气词，但不要堆砌；避免同一句里重复3次以上同类词。
- 优先短促、顺口、可配音，一口气能念完。
"""
    ctx_section = ""
    if context_text:
        ctx_section = f"""
【前文参考（已写好的台本，不要重复，仅供你理解上下文和角色状态）】
{context_text}
--- 分隔线 ---
"""
    return f"""请为以下视频字幕写出中文二配台本。
接续前文的剧情和角色语气，保持一致。

注意：输入字幕可能是英文原文，也可能是机器翻译后的中文碎片。
无论是哪一种，都要产出高质量中文二配台本。

{ctx_section}
{rules}
{extra}
【待写台本的字幕（从这里开始）】
{chunk_text}"""

# ---------- 字幕规范化（借鉴 Rust normalize_subtitle_text）----------
def normalize_subtitle_text(text: str) -> str:
    return "\n".join(line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines() if line.strip())

# ---------- 缺陷修补：碎片合并、去重、时间戳回填（借鉴 Rust repair_subtitle_defects）----------
def repair_subtitle_defects(translated_zh: str, source_text: str) -> str:
    ts_re = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s*(.*)")
    sentence_end_re = re.compile(r"[。！？!?]$")

    class Line:
        __slots__ = ("ts", "text", "raw")
        def __init__(self, ts, text, raw):
            self.ts = ts
            self.text = text
            self.raw = raw

    parsed = []
    for raw_line in translated_zh.splitlines():
        t = raw_line.strip()
        if not t:
            continue
        m = ts_re.match(t)
        if m:
            ts, text = m.group(1), (m.group(2) or "").strip()
            parsed.append(Line(ts, text, t))
        else:
            parsed.append(Line(None, t, t))

    if not parsed:
        return translated_zh

    # Pass 2: 合并极端碎片（≤5 字且无句末标点、无时间戳 → 并入上一行）
    merged = []
    for line in parsed:
        is_fragment = len(line.text) <= 5 and not sentence_end_re.search(line.text) and line.ts is None
        if is_fragment and merged:
            last = merged[-1]
            last.text = (last.text or "") + line.text
            last.raw = f"[{last.ts}] {last.text}" if last.ts else last.text
        else:
            merged.append(Line(line.ts, line.text, line.raw))

    # Pass 3: 连续重复行去重
    deduped = []
    for line in merged:
        if deduped and deduped[-1].text == line.text and line.text:
            continue
        deduped.append(line)

    # Pass 4: 无时间戳行从源字幕按比例回填
    src_ts = re.findall(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]", source_text)
    out = []
    n_lines, n_ts = len(deduped), len(src_ts)
    for i, line in enumerate(deduped):
        if line.ts:
            out.append(line.raw)
        elif src_ts:
            idx = min((i * n_ts // n_lines) if n_lines else 0, n_ts - 1)
            out.append(f"[{src_ts[idx]}] {line.text}")
        else:
            out.append(line.raw)
    return "\n".join(out)

def is_chinese(text):
    """判断字幕是否已经是中文"""
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    total_chars = len(text.replace(' ', '').replace('\n', ''))
    if total_chars == 0: return False
    return chinese_chars / total_chars > 0.3


def pick_source_subtitle_file(vid: str):
    """优先使用人工拉取的英文字幕 *.en.txt，其次 default-only，再到 legacy。"""
    en_file = CACHE_DIR / f"{vid}.en.txt"
    default_file = CACHE_DIR / f"{vid}.default-only.txt"
    legacy_file = CACHE_DIR / f"{vid}.txt"
    if en_file.exists():
        return en_file, "en"
    if default_file.exists():
        return default_file, "default"
    if legacy_file.exists():
        return legacy_file, "legacy"
    return None, None


def timestamp_signature(text: str):
    ts_re = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s*(.*)$")
    sig = []
    for raw in normalize_subtitle_text(text).splitlines():
        m = ts_re.match(raw)
        if m:
            sig.append(m.group(1))
    return sig


def build_polish_system(style_note: str, model: str = "gpt-5.2") -> str:
    tpl = _load_prompt_file(model, "polish_system.md")
    if tpl:
        return render_template(tpl, {"style_note": style_note})
    return f"""你是中文配音台词润色编辑。
你的任务是：在不改变剧情事实和时间戳结构的前提下，把台词润得更像中国本土配音。
风格要求：{style_note}
核心目标：口语自然、情绪到位、可直接录音。"""


def build_polish_user(script_text: str, model: str = "gpt-5.2") -> str:
    tpl = _load_prompt_file(model, "polish_user.md")
    if tpl:
        return render_template(tpl, {"script_text": script_text})
    return f"""请对下面台词进行二次润色，严格遵守：
1) 每一行都必须保留原有 [MM:SS] 起始时间戳；
2) 时间戳数量、顺序必须与输入完全一致；
3) 不要新增、删除、合并、拆分时间戳行；
4) 只润色中文表达，不改剧情事实；
5) 清理异常噪声（如行首孤立字母 H,/A,）；
6) 输出仅保留台词正文，不要解释。

待润色台词：
{script_text}"""


def polish_script_if_needed(model: str, style_note: str, zh_text: str, source_text: str):
    """仅对 GPT-5.3 执行二次润色；若时间戳结构异常则自动回退。"""
    if "gpt-5.3" not in model.lower():
        return zh_text, False

    before_sig = timestamp_signature(zh_text)
    if not before_sig:
        return zh_text, False

    system_prompt = build_polish_system(style_note, model=model)
    user_prompt = build_polish_user(zh_text, model=model)

    try:
        polished, elapsed, _usage = llm_chat(
            model,
            system_prompt,
            user_prompt,
            max_tokens=max(3000, adaptive_max_tokens(zh_text)),
            temperature=0.45,
            min_result_len=120,
        )
        print(f"  二次润色: ✓ {elapsed:.1f}s | {len(polished)} 字", flush=True)
    except Exception as e:
        print(f"  ⚠ 二次润色失败，回退初稿: {e}", flush=True)
        return zh_text, False

    polished = normalize_subtitle_text(polished)
    polished = repair_subtitle_defects(polished, source_text)

    after_sig = timestamp_signature(polished)
    if after_sig != before_sig:
        print("  ⚠ 二次润色时间戳结构异常，已回退初稿", flush=True)
        return zh_text, False

    return polished, True


def _translate_min_result_len(source_text: str, line_count: int) -> int:
    compact = normalize_subtitle_text(source_text)
    if not compact:
        return 0
    if line_count <= 3 or len(compact) <= 80:
        return 0
    if line_count <= 12 or len(compact) <= 240:
        return 40
    return 100


def translate_subtitle(vid, force=False, model="gpt-5.2", out_suffix="", candidates=None):
    source_file, source_kind = pick_source_subtitle_file(vid)
    translate_candidates = [c for c in (candidates or []) if isinstance(c, dict)]
    if not translate_candidates:
        translate_candidates = get_stage_candidates("translate")
    primary = translate_candidates[0] if translate_candidates else {"model": model, "base_url": "", "api_key": "", "endpoint": ""}

    zh_file = CACHE_DIR / f"{vid}{out_suffix}.zh.txt" if out_suffix else CACHE_DIR / f"{vid}.zh.txt"
    title_file = CACHE_DIR / f"{vid}.title"

    if zh_file.exists() and not force:
        print(f"📦 中文字幕已存在: {zh_file.name}（加 --force 强制重翻）", flush=True)
        return zh_file.read_text(encoding="utf-8")

    if source_file is None:
        print(f"❌ 原文字幕不存在: {vid}（需 {vid}.en.txt 或 {vid}.txt）", flush=True)
        return None

    en_text = source_file.read_text(encoding="utf-8")
    en_normalized = normalize_subtitle_text(en_text)

    if source_kind == "en":
        print(f"📄 字幕源: {source_file.name}（英文默认字幕）", flush=True)
    else:
        print(f"⚠ 未找到 {vid}.en.txt，暂用 {source_file.name} 回退；建议先抓英文默认字幕", flush=True)
        if is_chinese(en_text):
            print("⚠ 当前源字幕疑似中文机翻，将继续走二配重写流程（不直接透传）", flush=True)


    title = title_file.read_text(encoding="utf-8").strip() if title_file.exists() else ""
    content_type = classify_content_type(title, en_normalized[:800])
    style_note = style_instruction_for_classification(content_type)
    system_prompt = build_translate_system(style_note, model=model)

    lines = en_normalized.split("\n")
    n_lines = len(lines)
    total_start = time.time()
    # 模型特定温度：GPT-5.3 更容易出"机械感"，适当提高温度增进口语自然度
    m = model.lower()
    is_gpt53 = "gpt-5.3" in m
    if "gemini" in m:
        temp = 0.15
    elif is_gpt53:
        temp = 0.35
    elif "kimi" in m:
        temp = 0.25
    elif "coder" in m:
        temp = 0.2
    else:
        temp = 0.25

    print(f"🔄 翻译字幕: {vid} ({n_lines} 行, {len(en_normalized)} 字)", flush=True)
    print(f"  模型: {model} | 候选链: {len(translate_candidates)} 个 | 温度: {temp} | 内容类型: {content_type} | 风格: {style_note}", flush=True)
    translate_usage = {}
    translate_min_result_len = _translate_min_result_len(en_normalized, n_lines)

    if n_lines <= FULL_LINES_THRESHOLD:
        # ===== 一次翻全文 =====
        print(f"  策略: 一次翻全文（{n_lines} 行 ≤ {FULL_LINES_THRESHOLD}）", flush=True)
        max_tok = adaptive_max_tokens(en_normalized)
        max_tok = max(max_tok, 8000)  # 全文翻译给足 token
        user_prompt = build_user_prompt_full(style_note, en_normalized, humanize=is_gpt53, model=model)
        translated, elapsed, usage = llm_chat(
            model,
            system_prompt,
            user_prompt,
            max_tokens=max_tok,
            temperature=temp,
            min_result_len=translate_min_result_len,
            base_url=primary.get("base_url"),
            api_key=primary.get("api_key"),
            candidates=translate_candidates,
        )
        print(f"    ✓ {elapsed:.1f}s | {len(translated)} 字", flush=True)
        translate_usage = usage
        zh_text = translated
    else:
        # ===== 智能分块 + 20 行重叠 =====
        n_chunks = max(2, -(-n_lines // FULL_LINES_THRESHOLD))  # 向上取整
        chunk_size = -(-n_lines // n_chunks)  # 每块行数（向上取整）
        print(f"  策略: 分 {n_chunks} 块（每块 ~{chunk_size} 行 + {OVERLAP_LINES} 行上下文重叠）", flush=True)

        translated_chunks = []
        prev_zh_tail = ""  # 前一块翻译结果的最后 20 行，作为中文上下文

        for ci in range(n_chunks):
            start = ci * chunk_size
            end = min(start + chunk_size, n_lines)
            chunk = lines[start:end]
            chunk_text = "\n".join(chunk)

            # 上下文：前一块的最后 OVERLAP_LINES 行英文 + 已翻译的中文尾部
            if ci > 0:
                ctx_start = max(0, start - OVERLAP_LINES)
                en_context = "\n".join(lines[ctx_start:start])
                context_text = f"（英文前文）\n{en_context}"
                if prev_zh_tail:
                    context_text += f"\n（对应中文翻译）\n{prev_zh_tail}"
            else:
                context_text = ""

            print(f"  翻译 {ci+1}/{n_chunks}（第 {start+1}-{end} 行，共 {len(chunk)} 行）...", flush=True)
            max_tok = adaptive_max_tokens(chunk_text)
            user_prompt = build_user_prompt_chunk(style_note, context_text, chunk_text, humanize=is_gpt53, model=model)
            translated, elapsed, usage = llm_chat(
                model,
                system_prompt,
                user_prompt,
                max_tokens=max_tok,
                temperature=temp,
                min_result_len=50,
                base_url=primary.get("base_url"),
                api_key=primary.get("api_key"),
                candidates=translate_candidates,
            )
            print(f"    ✓ {elapsed:.1f}s | {len(translated)} 字", flush=True)
            translate_usage = usage
            translated_chunks.append(translated)

            # 缓存翻译尾部供下一块参考
            zh_lines = translated.strip().split("\n")
            prev_zh_tail = "\n".join(zh_lines[-OVERLAP_LINES:]) if len(zh_lines) >= OVERLAP_LINES else translated.strip()

            if ci < n_chunks - 1:
                time.sleep(1)

        zh_text = "\n".join(translated_chunks)

    # ===== 后处理：规范化 + 术语统一 + 缺陷修补 =====
    zh_text = normalize_subtitle_text(zh_text)
    term_pairs = resolve_all_terms(
        vid,
        en_normalized,
        zh_text,
        model=model,
        candidates=translate_candidates,
        out_suffix=out_suffix,
        force_refresh=force,
    )

    polished_applied = False

    def _postprocess_and_measure(candidate_text: str):
        nonlocal polished_applied
        candidate = normalize_subtitle_text(candidate_text)
        if term_pairs:
            candidate = enforce_term_consistency(candidate, term_pairs)
        candidate = repair_subtitle_defects(candidate, en_normalized)
        candidate, polished_now = polish_script_if_needed(model, style_note, candidate, en_normalized)
        polished_applied = polished_applied or polished_now
        measured = compute_translation_metrics(en_normalized, candidate, term_pairs=term_pairs)
        return candidate, measured

    zh_text, metrics = _postprocess_and_measure(zh_text)

    zh_text, metrics, rework_meta = run_targeted_rework(
        vid=vid,
        model=model,
        candidates=translate_candidates,
        en_text=en_normalized,
        zh_text=zh_text,
        term_pairs=term_pairs,
        baseline_metrics=metrics,
        postprocess_and_measure=_postprocess_and_measure,
    )

    if term_pairs:
        print(f"  术语统一: {[f'{e}→{z}' for e,z in term_pairs]}", flush=True)
    if rework_meta.get("rework_triggered"):
        selected = rework_meta.get("before_after", {}).get("selected", "baseline")
        stop_reason = rework_meta.get("before_after", {}).get("stop_reason", "unknown")
        rounds_n = len(rework_meta.get("rework_rounds", []))
        print(f"  定向返工: 已触发 | 轮次 {rounds_n} | 选用 {selected} | 停止原因 {stop_reason}", flush=True)

    metrics_path = save_translation_metrics(
        vid,
        metrics,
        en_text=en_normalized,
        zh_text=zh_text,
        out_suffix=out_suffix,
        rework_meta=rework_meta,
        used_model=str(translate_usage.get("_used_model") or model),
        used_endpoint=str(translate_usage.get("_used_endpoint") or primary.get("endpoint") or ""),
    )

    total_elapsed = time.time() - total_start
    zh_lines_n = len(zh_text.strip().split("\n"))
    zh_file.write_text(zh_text, encoding="utf-8")
    print(f"✅ 完成: {zh_file}", flush=True)
    print(f"   原文 {n_lines} 行 → 中文 {zh_lines_n} 行 | 总耗时 {total_elapsed:.1f}s | 术语 {len(term_pairs)} 项 | 缺陷修补已执行 | 二次润色 {'已执行' if polished_applied else '未执行'}", flush=True)
    print(
        f"   质量: 术语一致率 {metrics['term_consistency']:.2%} | 时间戳合规率 {metrics['timestamp_validity']:.2%} | 平均行长 {metrics['avg_line_length']:.2f} | 碎片率 {metrics['fragment_ratio']:.2%} | 指标文件 {metrics_path.name}",
        flush=True,
    )
    return zh_text

if __name__ == "__main__":
    # 兼容以 "-" 开头的视频 ID（如 -7AhPzV6yi8）：只解析已知选项，其余都视为 video 参数
    force = False
    model_arg = "gpt-5.2"
    suffix_arg = ""
    vids = []

    for a in sys.argv[1:]:
        if a in ("--force", "-f"):
            force = True
        elif a.startswith("--model="):
            model_arg = a.split("=", 1)[1]
        elif a.startswith("--suffix="):
            suffix_arg = a.split("=", 1)[1]
        else:
            vids.append(a)

    if not vids:
        vids = ["Dh5VQs0G37o"]

    for vid in vids:
        translate_subtitle(vid, force=force, model=model_arg, out_suffix=suffix_arg)

    print("\n🎉 全部完成", flush=True)
