from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_TS = ROOT / "audit-web-astro" / "src" / "lib" / "report.ts"
BUILD_ASSETS_PY = ROOT / "scripts" / "build_frontend_assets.py"


def test_report_detail_uses_source_subtitle_for_english_panel():
    source = REPORT_TS.read_text(encoding="utf-8")

    assert "const subtitleEn = loadSourceSubtitleText(vid);" in source
    assert "const subtitleEn = loadSubtitleText(vid, 'en');" not in source
    assert "assetUrls.enSubtitle = `${REPORTS_BASE_PATH}/${vid}.default-only.txt`;" in source
    assert "defaultSubtitleIsEnglish(vid, sourceSubtitle)" in source


def test_frontend_asset_sync_overwrites_machine_en_with_english_source():
    source = BUILD_ASSETS_PY.read_text(encoding="utf-8")

    assert "def sync_english_source_assets" in source
    assert "sidecar_state if sidecar_state is not None else default_subtitle_source_is_english(vid) or looks_like_english_subtitle(source_text)" in source
    assert "(base / f\"{vid}.en.txt\").write_text(normalized" in source
    assert "preserved_english_count = sync_english_source_assets(src, dst, vids)" in source


def _load_build_frontend_assets_module():
    spec = importlib.util.spec_from_file_location("build_frontend_assets", BUILD_ASSETS_PY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sync_english_source_assets_respects_sidecar_language(tmp_path, monkeypatch):
    src = tmp_path / "cache"
    dst = tmp_path / "reports"
    src.mkdir()
    dst.mkdir()
    vid = "sidecar_non_english"
    default_text = """[00:01] No me cambies estas palabras ahora.
[00:03] Este texto parece latino y no debe reemplazar el inglés.
[00:05] Pero tiene suficientes líneas y marcas de tiempo.
"""
    en_text = """[00:01] Do not change these words now.
[00:03] This is the English subtitle that should remain.
[00:05] Keep enough timestamped lines here too.
"""
    (src / f"{vid}.default-only.txt").write_text(default_text, encoding="utf-8")
    (src / f"{vid}.default-only.source.json").write_text(json.dumps({"language": "es", "source": "youtube-subs"}), encoding="utf-8")
    (src / f"{vid}.en.txt").write_text(en_text, encoding="utf-8")
    (dst / f"{vid}.en.txt").write_text(en_text, encoding="utf-8")

    module = _load_build_frontend_assets_module()
    monkeypatch.setattr(module, "CACHE_SRC", src)
    count = module.sync_english_source_assets(src, dst, {vid})

    assert count == 0
    assert (src / f"{vid}.en.txt").read_text(encoding="utf-8") == en_text
    assert (dst / f"{vid}.en.txt").read_text(encoding="utf-8") == en_text


def test_sync_english_source_assets_overwrites_stale_machine_en(tmp_path, monkeypatch):
    src = tmp_path / "cache"
    dst = tmp_path / "reports"
    src.mkdir()
    dst.mkdir()
    vid = "sidecar_english"
    original = """[00:01] I need to get my stuff before we go.
[00:03] Don't change this get or stuff line.
[00:05] We are going over there right now.
"""
    stale = """[00:01] I need to caught my thing before we go.
[00:03] Don't change this caught or thing line.
[00:05] We are going over there right now.
"""
    (src / f"{vid}.default-only.txt").write_text(original, encoding="utf-8")
    (src / f"{vid}.default-only.source.json").write_text(json.dumps({"language": "en", "source": "youtube-auto-subs"}), encoding="utf-8")
    (src / f"{vid}.en.txt").write_text(stale, encoding="utf-8")
    (dst / f"{vid}.en.txt").write_text(stale, encoding="utf-8")

    module = _load_build_frontend_assets_module()
    monkeypatch.setattr(module, "CACHE_SRC", src)
    count = module.sync_english_source_assets(src, dst, {vid})

    assert count == 1
    assert "get my stuff" in (src / f"{vid}.en.txt").read_text(encoding="utf-8")
    assert "caught my thing" not in (dst / f"{vid}.en.txt").read_text(encoding="utf-8")
