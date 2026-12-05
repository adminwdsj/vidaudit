# Grok（xAI 官方接口）接入准备与密钥去硬编码

- 改动时间：2026-12-05 21:13 CST
- 背景 / 目的：申请 xAI 的 Grok for Builders 开发者计划需要公开仓库并展示"正在用 Grok"。原仓库两个问题挡路：1）主线与 SkillForge 的 `model-settings.json` 里写死了第三方中转站的真实密钥，公开仓库等于公开钥匙；2）项目从未接过 xAI 官方接口。本次做完准备工作。

## 修改文件

- `VidAudit/lib/llm_client.py`
  - 新增 `resolve_api_key_placeholder()`：`model-settings.json` 里允许写 `"api_key": "${XAI_API_KEY}"` 占位符，读取时从环境变量（或 `.env`）解析为真实值；占位符没配时返回空串，不会把占位符当密钥发出去。
  - 新增 `XAI_API_BASE_URL = "https://api.x.ai/v1"` 与 `_is_xai_route()`：只认官方地址 `api.x.ai` 或端点名正好是 `xai` / `xai-official` / `grok`，避免别的名字含 `xai` 被误判。
  - `get_llm_call_policy()` 新增 xAI 分支：直连、不排队、不冷却、默认非流式、`min_timeout=0`（不走中转站的排队与 240 秒超时地板）。
  - `resolve_endpoint()` 接入占位符解析：所有上层拿到的都是解析后的真实密钥。
- `VidAudit/serve_settings.py`
  - `_validate_model_refs()` 对端点 `api_key` 先做占位符解析再调 `/models` 验证：网页后台保存配置时，占位符不会触发校验失败。
  - 顶部新增 `from lib.llm_client import resolve_api_key_placeholder` 导入。
- `VidAudit/model-settings.json`
  - `mcfan` 端点真实密钥改为 `${MCFAN_API_KEY}` 占位符；新增 `xai` 端点（`https://api.x.ai/v1`，密钥 `${XAI_API_KEY}`）。未切换任何 stage 的主模型，避免动线上口径。
- `SkillForge/model-settings.json`
  - `mcfan` / `cursor2api` / `czyd` 三个端点的真实密钥改为 `${MCFAN_API_KEY}` / `${CURSOR2API_API_KEY}` / `${CZYD_API_KEY}` 占位符。
- `VidAudit/.env.example`
  - 新增 `MCFAN_API_KEY` / `CURSOR2API_API_KEY` / `CZYD_API_KEY` / `XAI_API_KEY` 说明；Whisper 内网地址与密钥改为占位提示。
- `VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py`（新增）
  - 5 条用例：主线必须有 xai 端点且用占位符；两个 settings 文件不许再出现真实密钥；占位符解析读环境变量；`get_stage_candidates` 能走 xai 端点并拿到解析后的密钥；xAI 路由用直连策略且不误判别的端点名。

## 验证方式与结果

- Python 语法：`python3 -m py_compile VidAudit/lib/llm_client.py VidAudit/serve_settings.py` 通过；`serve_settings` 可正常导入，`resolve_api_key_placeholder('${XAI_API_KEY}')` 在未设 env 时返回空串。
- 新测试：`python3 VidAudit/tests/test_grok_endpoint_and_secrets_guardrails.py` 5/5 PASS（pytest 模式同样通过）。
- 相关旧测试：`test_translate_short_response_guardrails.py`、`test_cover_failure_guardrails.py`、`test_serve_settings_paths.py`、`test_script_entrypoints.py` 合计 25 条全部通过（含 login 测试连跑 3 次稳定通过）。
- 全量回归对比：本次改动前后各跑一遍 `VidAudit/tests`。结论：改动后 12 failed + 2 errors 全部与改动前一致（均依赖未入库的本地数据：标杆样本库、前端构建产物）；"改动前失败而改动后通过"的只有本次新增的 5 条测试。确认没有弄坏任何原有逻辑。
- 未跑 `regression_check.py`：本次没改 prompt，按规则不需要。

## 部署情况

- 未部署。本次只在本地克隆中完成，未动生产机器。

## 后续注意事项（重要）

1. **生产机器必须配环境变量**：`MCFAN_API_KEY` 已从仓库文件中移除，生产部署前必须在正式机的 `.env` 里补上真实密钥，否则所有模型调用会退回默认 `sk-cursor` 并失败。同理 `CURSOR2API_API_KEY` / `CZYD_API_KEY`（不跑 SkillForge 可不填）。
2. **Grok 还没真正跑通**：xAI 端点已配好，但官方 API Key 尚未取得，任何 stage 还没有实际调用 Grok。需要到 https://console.x.ai 建 API Key，填进 `.env` 的 `XAI_API_KEY`，再把某个 stage（如 diagnosis / scoring）的 fallbacks 加一条 `{model: "grok-4", endpoint: "xai"}` 即可开始测试。
3. **仓库仍为私有**：申请 Grok for Builders 前需设为公开，或准备可公开访问的演示链接与报告截图。
4. 优化清单（已用 TODO 标注，未修改）：
   - `.env` 在模块导入时读一次，运行中新增环境变量要重启服务才生效。
   - 没配真实密钥时占位符解析为空串会退回默认 `sk-cursor`，报错会偏 401 而不是清晰提示，后续可改成"指名要直连的端点缺密钥就直接报错"。
