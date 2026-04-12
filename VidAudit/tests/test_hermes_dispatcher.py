from __future__ import annotations

import json
from pathlib import Path

import pytest

from VidAudit.hermes.contracts import (
    CanonicalResult,
    CanonicalStep,
    DimScore,
    LegacyCompatBlock,
    SkillDefinition,
)
from VidAudit.hermes.dispatcher import run_analysis
from VidAudit.hermes.shadow_eval import run_shadow_analysis


DIMENSION_KEYS = ["G1", "G2", "B1", "L1", "R1", "M1", "M2"]


def _build_result() -> CanonicalResult:
    scores = {
        "G1": 7.2,
        "G2": 7.0,
        "B1": 6.8,
        "L1": 6.6,
        "R1": 6.4,
        "M1": 7.5,
        "M2": 7.1,
    }
    dimensions = {
        key: DimScore(score=value, evidence=f"{key}证据", comment=f"{key}点评")
        for key, value in scores.items()
    }
    return CanonicalResult(
        vid="demo_vid",
        skill_id="maizen",
        skill_version="0.1.0",
        channel="maizen",
        created_at="2026-04-12T10:00:00Z",
        steps=[
            CanonicalStep("translate", "translate", "ok", "translate-model", 1200, {"text": "字幕"}, "字幕", None),
            CanonicalStep("cover", "cover", "ok", "cover-model", 620, {"text": "封面分析\n\n**总评**：A级"}, "封面分析\n\n**总评**：A级", None),
            CanonicalStep("scoring", "scoring", "ok", "scoring-model", 1300, {"text": "评分正文", "scores": scores}, "评分正文", None),
            CanonicalStep("distill", "distill", "ok", "distill-model", 1400, {"markdown": "## 问题诊断\n\n- 中段说明偏长。\n\n## 主编顾问\n\n建议把中段施工压短。"}, "## 问题诊断", None),
        ],
        dimensions=dimensions,
        total_score=6.97,
        grade="B+",
        distill_markdown="## 问题诊断\n\n- 中段说明偏长。\n\n## 主编顾问\n\n建议把中段施工压短。",
        legacy_compat=LegacyCompatBlock(
            G1=scores["G1"],
            G2=scores["G2"],
            B1=scores["B1"],
            L1=scores["L1"],
            R1=scores["R1"],
            M1=scores["M1"],
            M2=scores["M2"],
            final_score=6.97,
            grade="B+",
            score_rows=[
                {"dim": key, "score": value, "evidence": f"{key}证据", "comment": f"{key}点评"}
                for key, value in scores.items()
            ],
        ),
    )


def _build_skill() -> SkillDefinition:
    return SkillDefinition(
        meta={
            "id": "maizen",
            "version": "0.1.0",
            "channel_match": {"channels": ["maizen"]},
            "description": "Maizen pilot skill",
            "status": "shadow",
        },
        pipeline=[],
        scoring={"owner": "backend", "formula": "score_v7"},
        legacy_compat={"enabled": True},
    )


def test_run_analysis_off_mode_uses_legacy_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_MODE", "off")
    monkeypatch.setenv("HERMES_PILOT_CHANNELS", "maizen")
    calls: list[dict[str, object]] = []

    def fake_run_pipeline(vid: str, **kwargs):
        calls.append({"vid": vid, "kwargs": kwargs})
        return {"vid": vid, "architecture": "triangle_v2"}

    monkeypatch.setattr("VidAudit.hermes.dispatcher.run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(
        "VidAudit.hermes.dispatcher._start_shadow_thread",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("off 模式不应触发 shadow")),
    )

    result = run_analysis(
        "demo_vid",
        "maizen",
        {"channel": "maizen"},
        cover_mode="v10_5",
        request_meta={"task_id": "task-1"},
    )

    assert result["architecture"] == "triangle_v2"
    assert calls[0]["vid"] == "demo_vid"
    assert calls[0]["kwargs"]["cover_mode"] == "v10_5"



def test_run_analysis_shadow_mode_runs_legacy_and_starts_shadow_for_pilot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_MODE", "shadow")
    monkeypatch.setenv("HERMES_PILOT_CHANNELS", "maizen")
    calls: dict[str, list[dict[str, object]]] = {"legacy": [], "shadow": []}

    def fake_run_pipeline(vid: str, **kwargs):
        calls["legacy"].append({"vid": vid, "kwargs": kwargs})
        return {"vid": vid, "architecture": "triangle_v2"}

    def fake_start_shadow_thread(**kwargs):
        calls["shadow"].append(dict(kwargs))
        return None

    monkeypatch.setattr("VidAudit.hermes.dispatcher.run_pipeline", fake_run_pipeline)
    monkeypatch.setattr("VidAudit.hermes.dispatcher._start_shadow_thread", fake_start_shadow_thread)

    result = run_analysis(
        "demo_vid",
        "maizen",
        {"channel": "maizen", "title": "Demo"},
        cover_mode="v10",
        request_meta={"task_id": "task-2"},
    )

    assert result["architecture"] == "triangle_v2"
    assert [item["vid"] for item in calls["legacy"]] == ["demo_vid"]
    assert len(calls["shadow"]) == 1
    assert calls["shadow"][0]["vid"] == "demo_vid"
    assert calls["shadow"][0]["channel"] == "maizen"
    assert calls["shadow"][0]["cover_mode"] == "v10"



def test_run_analysis_shadow_mode_skips_non_pilot_channel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_MODE", "shadow")
    monkeypatch.setenv("HERMES_PILOT_CHANNELS", "maizen")
    calls: dict[str, int] = {"legacy": 0, "shadow": 0}

    monkeypatch.setattr(
        "VidAudit.hermes.dispatcher.run_pipeline",
        lambda vid, **kwargs: calls.__setitem__("legacy", calls["legacy"] + 1) or {"vid": vid, "architecture": "triangle_v2"},
    )
    monkeypatch.setattr(
        "VidAudit.hermes.dispatcher._start_shadow_thread",
        lambda **kwargs: calls.__setitem__("shadow", calls["shadow"] + 1),
    )

    result = run_analysis("demo_vid", "mrbeast", {"channel": "mrbeast"})

    assert result["architecture"] == "triangle_v2"
    assert calls == {"legacy": 1, "shadow": 0}



def test_run_shadow_analysis_writes_result_and_shadow_log(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    legacy_summary = {
        "weighted": 7.2,
        "scores": {
            "G1": 7.0,
            "G2": 7.0,
            "B1": 6.8,
            "L1": 6.6,
            "R1": 6.5,
            "M1": 7.5,
            "M2": 7.0,
        },
    }
    (cache_dir / "demo_vid.report_summary.json").write_text(
        json.dumps(legacy_summary, ensure_ascii=False),
        encoding="utf-8",
    )

    result = _build_result()
    skill = _build_skill()

    monkeypatch.setattr("VidAudit.hermes.shadow_eval.find_skill_for_channel", lambda channel: skill)

    class FakeHermesRunner:
        def __init__(self, *, skill, vid, channel, work_dir, extra_context=None):
            assert skill.meta["id"] == "maizen"
            assert vid == "demo_vid"
            assert channel == "maizen"
            self.work_dir = work_dir

        def run(self) -> CanonicalResult:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            (self.work_dir / "hermes_result.json").write_text(
                json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return result

    monkeypatch.setattr("VidAudit.hermes.shadow_eval.HermesRunner", FakeHermesRunner)

    payload = run_shadow_analysis("demo_vid", "maizen", cache_dir=cache_dir, cover_mode="v10_5")

    shadow_result_path = cache_dir / "demo_vid" / "hermes_shadow" / "hermes_result.json"
    assert shadow_result_path.exists()
    assert payload["status"] == "ok"
    assert payload["skill"] == "maizen"
    assert payload["legacy_score"] == 7.2
    assert payload["hermes_score"] == 6.97
    assert payload["mae_dim"]["G1"] == pytest.approx(0.2)

    log_path = cache_dir / "hermes_shadow_log.jsonl"
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["vid"] == "demo_vid"
    assert entry["status"] == "ok"
    assert entry["mae_dim"]["M2"] == pytest.approx(0.1)



def test_run_shadow_analysis_logs_failure_without_raising(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    skill = _build_skill()

    monkeypatch.setattr("VidAudit.hermes.shadow_eval.find_skill_for_channel", lambda channel: skill)

    class FailingHermesRunner:
        def __init__(self, *, skill, vid, channel, work_dir, extra_context=None):
            self.work_dir = work_dir

        def run(self) -> CanonicalResult:
            raise RuntimeError("shadow boom")

    monkeypatch.setattr("VidAudit.hermes.shadow_eval.HermesRunner", FailingHermesRunner)

    payload = run_shadow_analysis("demo_vid", "maizen", cache_dir=cache_dir)

    assert payload["status"] == "failed"
    assert "shadow boom" in payload["error"]

    log_path = cache_dir / "hermes_shadow_log.jsonl"
    entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])
    assert entry["status"] == "failed"
    assert "shadow boom" in entry["error"]
