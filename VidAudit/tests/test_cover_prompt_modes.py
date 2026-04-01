"""封面 prompt 路由测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.llm_client import load_cover_prompt_by_profile, resolve_cover_prompt_for_video


def test_default_prompt_follows_v10_5_mainline():
    text, name = load_cover_prompt_by_profile("generic")
    assert name == "analyst_generic_v10_5"
    assert "## 对赌预测" in text
    assert "## 如果只改一个方向" in text


def test_v10_5_generic_prompt_has_new_sections():
    text, name = load_cover_prompt_by_profile("generic", cover_mode="v10_5")
    assert name == "analyst_generic_v10_5"
    assert "## 对赌预测" in text
    assert "## 如果只改一个方向" in text


def test_v10_5_minecraft_route_uses_delta_prompt():
    text, profile, name = resolve_cover_prompt_for_video(
        "IF YOU CHOOSE THE WRONG STAIR, YOU DIE! - Minecraft",
        {"channel": "Maizen"},
        cover_mode="v10_5",
    )
    assert profile == "minecraft"
    assert name == "analyst_minecraft_v10_5"
    assert "Minecraft" in text
    assert "## 对赌预测" in text


def test_v10_5_roblox_route_uses_delta_prompt():
    text, profile, name = resolve_cover_prompt_for_video(
        "ROBLOX ESCAPE POLICE FOR BRAINROTS..",
        {"channel": "LankyBox"},
        cover_mode="v10_5",
    )
    assert profile == "roblox"
    assert name == "analyst_roblox_v10_5"
    assert "Roblox" in text
    assert "## 如果只改一个方向" in text


def test_v11_diagnosis_prompt_route_for_minecraft():
    text, profile, name = resolve_cover_prompt_for_video(
        "WARDEN vs SECRET HOUSE in Minecraft",
        {"channel": "Maizen"},
        cover_mode="v11a",
        stage="diagnosis",
    )
    assert profile == "minecraft"
    assert name == "diagnosis_minecraft_v11"
    assert "只做诊断，不要打分" in text


def test_v11_scoring_prompt_route_for_roblox():
    text, profile, name = resolve_cover_prompt_for_video(
        "ROBLOX but I ESCAPE THE GIANT OBBY",
        {"channel": "LankyBox"},
        cover_mode="v11b",
        stage="scoring",
    )
    assert profile == "roblox"
    assert name == "scoring_roblox_v11"
    assert "## 对赌预测" in text
    assert "诊断结论" in text


def test_v11_generic_scoring_prompt_load_by_profile():
    text, name = load_cover_prompt_by_profile("generic", cover_mode="v11a", stage="scoring")
    assert name == "scoring_generic_v11"
    assert "v11 评分原则" in text


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  PASS: {name}")
    print("All tests passed.")
