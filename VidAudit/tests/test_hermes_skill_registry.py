from __future__ import annotations

from pathlib import Path

import pytest

from VidAudit.hermes.skill_registry import find_skill_for_channel, load_skill

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
MAIZEN_DIR = SKILLS_DIR / "maizen"


def test_load_skill_returns_maizen_skill_definition() -> None:
    skill = load_skill("maizen")

    assert skill.meta["id"] == "maizen"
    assert skill.meta["version"] == "0.1.0"
    assert [step.step for step in skill.pipeline] == [
        "translate",
        "scene_tag",
        "premise",
        "heatmap_anchor",
        "story",
        "data",
        "cover",
        "visual_pre",
        "diagnosis",
        "scoring",
        "distill",
    ]
    assert skill.pipeline[3].role == "engine"
    assert skill.pipeline[3].engine == "lib.anchor_scores.compute_anchor_scores"


def test_find_skill_for_channel_matches_maizen_only() -> None:
    assert find_skill_for_channel("maizen") is not None
    assert find_skill_for_channel("  MAIZEN  ") is not None
    assert find_skill_for_channel("some_other") is None


@pytest.mark.parametrize(
    ("yaml_text", "error_text"),
    [
        (
            """
meta:
  id: bad-model
  version: 0.1.0
pipeline:
  - step: scoring
    role: scoring
    model: MiMo-V2-Omni
""".strip(),
            "model",
        ),
        (
            """
meta:
  id: bad-role
  version: 0.1.0
pipeline:
  - step: scoring
    role: made_up_role
""".strip(),
            "made_up_role",
        ),
        (
            """
meta:
  id: bad-engine
  version: 0.1.0
pipeline:
  - step: heatmap_anchor
    role: engine
    engine: os.system
""".strip(),
            "os.system",
        ),
        (
            """
meta:
  id: missing-prompt
  version: 0.1.0
pipeline:
  - step: diagnosis
    role: diagnosis
    prompt_ref: prompts/not-found.md
""".strip(),
            "prompts/not-found.md",
        ),
    ],
)
def test_load_skill_rejects_invalid_skill_yaml(tmp_path: Path, yaml_text: str, error_text: str) -> None:
    skill_dir = tmp_path / "bad_skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "skill.yaml").write_text(yaml_text, encoding="utf-8")

    with pytest.raises(ValueError, match=error_text):
        load_skill("bad_skill", skills_root=tmp_path)


def test_maizen_prompt_files_exist() -> None:
    assert (MAIZEN_DIR / "prompts" / "scoring.md").exists()
    assert (MAIZEN_DIR / "prompts" / "diagnosis.md").exists()
    assert (MAIZEN_DIR / "prompts" / "distill.md").exists()


def test_maizen_readme_exists() -> None:
    assert (MAIZEN_DIR / "README.md").exists()
