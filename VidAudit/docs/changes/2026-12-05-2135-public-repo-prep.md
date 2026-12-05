# 仓库公开准备：清理归档区残留密钥并补根目录说明

- 改动时间：2026-12-05 21:35 CST
- 背景 / 目的：申请 Grok for Builders 需要把仓库设为公开。公开前复查发现归档区还有两处残留密钥，且仓库根目录没有说明文件，审核方打开看不懂项目。本次补齐。

## 修改文件

- `archived-legacy/audit-web/model-settings.json`：三个端点的真实密钥改为 `${MCFAN_API_KEY}` / `${CURSOR2API_API_KEY}` / `${CZYD_API_KEY}` 占位符。
- `archived-legacy/guidelines/06-session-handoff.md`：czyd 密钥改为指向环境变量说明。
- `README.md`（新增，仓库根目录）：项目一句话说明、管线结构、Grok/xAI 接入位置与计划、目录说明、运行方式。
- `VidAudit/docs/AGENT_CHANGELOG.md`：追加本条记录。

## 验证方式与结果

- 全仓扫描 `sk-*` / 旧密钥值：归档区两处已清除；主线与 SkillForge 的 settings 均为占位符（由 `test_grok_endpoint_and_secrets_guardrails.py` 守住）。
- 说明：代码里的默认兜底值 `sk-cursor` / `sk-ampcode` 是中转站的通用默认口令，散落在主线与归档代码多处，本次未改动，公开后等同于已公开，建议后续在网关侧轮换。
- 重新跑 Grok guardrail 测试确认未受影响。

## 部署情况

- 未部署。本次只做仓库公开准备，随后将仓库可见性改为 Public。

## 后续注意事项

1. 历史提交里仍有旧密钥（公开后可被翻出），建议在中转站侧轮换 `MCFAN_API_KEY` 等密钥；本次未改写 git 历史，避免破坏既有提交引用。
2. 生产机 `.env` 需补齐 `MCFAN_API_KEY` 等真实值（见上一条改动文档）。
