<!--pipeline-models:{"architecture": "degraded_fallback", "cover_mode": "v10_5", "reason": "model_gateway_failure"}-->
<!--audit-verdict:{"verdict": "DEGRADED", "issues": ["模型网关不可用，已生成降级报告"]}-->
<!--audit-status:{"mode": "degraded_fallback", "label": "降级报告", "changed": false, "issues": ["HTTP Error 502: Bad Gateway"]}-->
<!--meta:{"title_zh": "守卫者大战最安全的房子", "score": "—", "audience": "模型网关不可用，暂无法判断", "confidence": 0, "improvement_count": 0, "degraded": true}-->
<!--scores:{"weighted": null, "degraded": true}-->
- 架构: degraded_fallback（模型网关失败时生成的可打开降级报告）

# 守卫者大战最安全的房子

## 快速定位

本次审计没有完成完整 AI 分析，因为外部模型网关连续返回错误；系统已保留视频信息并生成降级报告，避免任务卡在 95%。

## 当前状态

- 视频 ID：`-7AhPzV6yi8`
- 视频链接：—
- 失败原因：`HTTP Error 502: Bad Gateway`
- 生成时间：2026-06-11T08:22:42Z

## 建议操作

1. 等模型网关恢复后，在页面点击“重跑 Pipeline”。
2. 如果频繁出现 502/SSL EOF，优先更换 `model-settings.json` 中的模型网关或 API Key。
3. 该报告只是兜底占位，不代表完整内容审计结果。
