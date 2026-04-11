# maizen skill

这张 skill 是给 `maizen` 频道用的 Hermes M0 试点配方。

## 用途

- 只给 `maizen` 频道命中
- 复用老管线的翻译、分镜、前提、诊断、评分、主编顾问主链
- 只覆写 `diagnosis / scoring / distill` 三步 prompt
- 非 LLM 的锚点计算继续走 `lib.anchor_scores.compute_anchor_scores`

## 维护人

- VidAudit 团队（Hermes M0 试点维护）

## 维护口径

- 模型分配不写死在 skill 里，统一走 `model-settings.json`
- 只允许在本目录的 `prompts/` 下维护频道特化说明
- 如果要新增或删减 step，先回看 `VidAudit/docs/HERMES_M0_PLAN.md` 的 C-1 ~ C-4

## 回归方式

1. `./.venv/bin/python -m pytest "VidAudit/tests/test_hermes_skill_registry.py" -q`
2. 如果本轮改了 prompt，额外跑：`./.venv/bin/python "VidAudit/scripts/regression_check.py"`
3. 后续接入 shadow 后，再看 `maizen` holdout 的 Hermes vs legacy 对比结果
