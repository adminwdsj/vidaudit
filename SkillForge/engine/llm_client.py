"""SkillForge 的模型调用层。

先借用 VidAudit 那套更稳的接线逻辑，避免现在这版直连接口太脆。
这个文件干的事很简单：
- 读 SkillForge 自己的 `model-settings.json`
- 调老项目里已经跑稳的文字 / 图片 / 语音能力
- 把结果用 SkillForge 现在这套简单接口吐出来
"""
from __future__ import annotations

import base64
import importlib
import mimetypes
import os
import sys
from pathlib import Path

SKILLFORGE_ROOT = Path(__file__).resolve().parent.parent
VIDAUDIT_ROOT = SKILLFORGE_ROOT.parent / "VidAudit"

if str(VIDAUDIT_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDAUDIT_ROOT))

_legacy_llm = importlib.import_module("lib.llm_client")
_legacy_stt = importlib.import_module("lib.whisper_stt")


def _load_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


def _prepare_legacy_module() -> None:
    """把老项目的模型层改成读 SkillForge 自己的配置。"""
    _legacy_llm.SETTINGS_PATH = SKILLFORGE_ROOT / "model-settings.json"
    if hasattr(_legacy_llm, "_model_settings"):
        _legacy_llm._model_settings = None

    env_override = _load_env_file(SKILLFORGE_ROOT / ".env")
    for key, value in env_override.items():
        os.environ[key] = value
    if env_override and hasattr(_legacy_llm, "_ENV"):
        _legacy_llm._ENV.update(env_override)


def get_stage_candidates(stage: str) -> list[dict]:
    _prepare_legacy_module()
    return _legacy_llm.get_stage_candidates(stage)


def _split_messages(messages: list[dict]) -> tuple[str, str]:
    system_parts: list[str] = []
    user_parts: list[str] = []

    for msg in messages:
        role = str(msg.get("role") or "user").strip().lower()
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        elif role == "assistant":
            user_parts.append(f"上一步助手内容：\n{content}")
        elif role == "tool":
            user_parts.append(f"工具结果：\n{content}")
        else:
            user_parts.append(content)

    system_prompt = "\n\n".join(system_parts).strip() or "你是 SkillForge 的内容分析助手。输出要具体、少空话、别装看过没给你的材料。"
    user_prompt = "\n\n".join(user_parts).strip() or "请开始。"
    return system_prompt, user_prompt


def _local_image_to_data_url(image_path: str) -> str:
    path = Path(image_path)
    if not path.exists():
        return image_path
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def chat(
    messages: list[dict],
    *,
    stage: str = "scoring",
    temperature: float = 0.3,
    max_tokens: int = 8000,
    retries: int = 2,
    timeout: int = 300,
    result_validator=None,
) -> str:
    """SkillForge 当前统一走这个文字入口。"""
    _prepare_legacy_module()
    system_prompt, user_prompt = _split_messages(messages)
    candidates = get_stage_candidates(stage)
    primary_model = candidates[0]["model"] if candidates else os.environ.get("OPENAI_MODEL", "gpt-5.2")

    content, _elapsed, _usage = _legacy_llm.llm_chat(
        primary_model,
        system_prompt,
        user_prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        retries=retries,
        timeout=timeout,
        candidates=candidates,
        result_validator=result_validator,
    )
    return content.strip()


def chat_vision(
    messages: list[dict],
    *,
    image_path: str,
    stage: str = "cover",
    temperature: float = 0.2,
    max_tokens: int = 3000,
    retries: int = 2,
    timeout: int = 180,
) -> str:
    """图片分析入口。支持本地图片路径，也支持图片 URL。"""
    _prepare_legacy_module()
    system_prompt, user_prompt = _split_messages(messages)
    candidates = get_stage_candidates(stage)
    primary_model = candidates[0]["model"] if candidates else os.environ.get("OPENAI_MODEL", "gpt-5.2")
    prepared_image = _local_image_to_data_url(image_path)

    content, _elapsed, _usage = _legacy_llm.llm_chat_vision(
        primary_model,
        system_prompt,
        user_prompt,
        prepared_image,
        max_tokens=max_tokens,
        temperature=temperature,
        retries=retries,
        timeout=timeout,
        candidates=candidates,
    )
    return content.strip()


def transcribe_audio_file(
    audio_path: str,
    *,
    language: str | None = None,
    timeout: float = 120.0,
    max_retries: int = 2,
) -> dict:
    """语音转文字入口。返回转写文本和时间片段。"""
    _prepare_legacy_module()
    text, segments = _legacy_stt.transcribe_audio(
        audio_path,
        language=language,
        timeout=timeout,
        max_retries=max_retries,
    )
    return {"text": text, "segments": segments}
