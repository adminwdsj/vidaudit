# VidAudit

VidAudit is a production LLM pipeline that audits YouTube videos end to end.

Give it a video, and it produces a structured audit report: premise extraction, diagnosis, scoring, editorial distillation, predictions, and benchmark comparison — published through a web frontend.

## How it works

```text
YouTube video
  -> ingest (metadata / subtitles / transcript / cover image)
  -> multi-stage analysis chain (12 stages, each with its own model assignment)
  -> structured report (JSON + Markdown)
  -> web frontend (report list + detail pages)
```

Every stage has its own model routing with automatic fallback, health tracking, and low-temperature settings so repeated runs stay comparable. Model endpoints are configured in `VidAudit/model-settings.json`; API keys are never committed — the file only contains `${ENV_VAR}` placeholders resolved from the environment at runtime.

## Grok / xAI integration

The xAI official API (`https://api.x.ai/v1`) is wired in as a first-class endpoint named `xai` in the stage router:

- Endpoint config: `VidAudit/model-settings.json` → `endpoints[xai]`, key via `${XAI_API_KEY}`
- Routing: add `{"model": "grok-4", "endpoint": "xai"}` to any stage's `fallbacks` (or as its primary model) in the same file
- Transport policy: direct connection, no relay queue/cooldown, non-streaming by default (`VidAudit/lib/llm_client.py` → `get_llm_call_policy`)
- Guardrail tests: `VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py`

Planned evaluation: benchmark Grok on the diagnosis and scoring stages against the current models on the existing 50-video benchmark set, and test Grok vision on the cover-analysis stage.

## Repository layout

| Path | What it is |
| --- | --- |
| `VidAudit/` | Current mainline: pipeline, local service, prompts, tests, Astro frontend |
| `SkillForge/` | Sibling tool that turns video + script + voice samples into reusable analysis skills |
| `archived-legacy/` | Historical V1 code, read-only reference |

## Run it

```bash
pip install -r VidAudit/requirements.txt

# single video (default cover mode: v10.5)
python3 VidAudit/pipeline.py -7AhPzV6yi8

# local service on port 4100
python3 VidAudit/serve_settings.py

# tests
python3 VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py
```

Copy `VidAudit/.env.example` to `VidAudit/.env` and fill in your own keys (`MCFAN_API_KEY`, `XAI_API_KEY`, YouTube API key, admin password) before running against real services.
