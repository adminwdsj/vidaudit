"""核心库模块 — LLM 客户端、字幕翻译、流水线门禁。"""
from lib.llm_client import (  # noqa: F401
    llm_chat, llm_chat_vision, load_prompt, load_metadata, load_title,
    format_count, format_duration, get_models,
    estimate_duration, get_hook_deadline, get_rhythm_tolerance,
    get_stage_config, load_model_settings,
    get_llm_base_url, get_llm_api_key, resolve_endpoint,
    detect_cover_prompt_profile, load_cover_prompt_by_profile, resolve_cover_prompt_for_video,
)
from lib.pipeline_guard import (  # noqa: F401
    load_analysis_text, resolve_lang_mode, resolve_analysis_settings,
    ensure_zh_optional, CACHE_DIR,
)
