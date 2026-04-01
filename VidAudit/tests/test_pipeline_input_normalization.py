from __future__ import annotations

import io
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pipeline
from ingest import ingest_one


class _DummyParser:
    def print_help(self):
        return None


def test_ingest_one_rejects_invalid_input_before_fetch():
    with pytest.raises(ValueError):
        ingest_one("not-a-youtube-id")


def test_pipeline_main_skips_invalid_input_without_ingest(monkeypatch):
    ingest_calls: list[str] = []
    processed: list[str] = []

    def fake_ingest_one(raw: str):
        ingest_calls.append(raw)
        return {"status": "ok", "title": "should-not-run"}

    def fake_run_pipeline(vid: str, **kwargs):
        processed.append(vid)
        return {"ok": True, "vid": vid}

    monkeypatch.setattr(pipeline.argparse.ArgumentParser, "parse_args", lambda self: type("Args", (), {
        "inputs": ["not-a-youtube-id"],
        "file": None,
        "all": False,
        "retry_failed": False,
        "parallel": 1,
        "distill_scoring_mode": "with_ops",
        "cover_mode": pipeline.DEFAULT_COVER_MODE,
    })())
    monkeypatch.setattr(pipeline.argparse.ArgumentParser, "print_help", lambda self: None)
    monkeypatch.setattr(sys, "argv", ["pipeline.py", "not-a-youtube-id"])
    monkeypatch.setattr(pipeline, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(pipeline, "_primary_candidate", lambda stage_key: {"model": "fake"})

    fake_ingest_module = types.SimpleNamespace(
        extract_vid=lambda value: "",
        ingest_one=fake_ingest_one,
    )
    monkeypatch.setitem(sys.modules, "ingest", fake_ingest_module)

    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stdout)

    try:
        pipeline.main()
    except SystemExit as exc:
        assert exc.code == 1
    else:
        raise AssertionError("pipeline.main() 应该在没有有效视频时退出")

    output = stdout.getvalue()
    assert "跳过无效输入" in output
    assert ingest_calls == []
    assert processed == []
