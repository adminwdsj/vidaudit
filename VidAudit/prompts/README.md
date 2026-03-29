# 提示词库

## 当前活跃目录

当前主线 prompt 目录分三类：

1. 阶段目录（按 V2 阶段名组织）
2. `translate/`（按模型子目录组织）
3. `cover/`（封面专项模板目录，服务当前主线封面链路，并作为未来独立封面分析板块的基础资产）

模型配置以 `model-settings.json` 为准，不再以旧的 `step1/step2/step3` 目录结构为准。
`cover/` 虽然不走通用阶段目录命名，但它不是历史遗留，更不是可清理目录，而是当前主线依赖与未来能力演进的受保护目录。

## 目录结构

```
prompts/
  step-00-05-scene-tag/
    common.md
  step-00-09-premise/
    common.md
  step-01-01-story/
    common.md
  step-01-02-data/
    common.md
    common_text.md
  step-01-03-cover/
    common.md
  step-01-04-visual-precheck/
    common.md
  step-01-05-diagnosis/
    common.md
  step-01-06-scoring/
    common.md
    common_text.md
  step-03-01-distill/
    distiller.md
  step-03-05-grade-fix/
    common.md
  step-03-07-highlight-calibration/
    common.md
  translate/
    <model>/
      system.md
      user_full.md
      user_chunk.md
      translate_rules.md
      polish_system.md
      polish_user.md
  cover/
    analyst_minecraft.md
    red_lines.json
    ... 封面专项模板与规则，当前主线依赖，未来独立封面分析板块继续复用
  _archived_v1_prompts/
    ... 历史归档，仅作参考
```

## 加载逻辑

- 阶段 prompt：`load_prompt(step, model)` 直接按阶段目录读取，优先 `{model}.md`，否则回退 `common.md` 或 `distiller.md`
- Translate：读取 `translate/{model}/` 下的模板文件；若模型目录不存在，则回退到默认目录
- `cover/`：由封面分析链路按专项规则读取，不走当前 V2 通用阶段目录命名，但它属于当前主线正式依赖，不可按“非标准目录”误判为历史遗留或清理对象
- `_archived_v1_prompts/`：纯历史归档，仅作参考，不参与当前主线 prompt 路由

模板变量：
- Translate: `{{style_note}}`, `{{all_text}}`, `{{chunk_text}}`, `{{context_section}}`, `{{script_text}}`

## 封面模型约定

- `Gemini-3-Flash` 是当前项目里**最适合做封面评分**的模型，也是 `cover` 阶段默认模型。
- 原因：在本项目三轮封面专项训练和实际对比测试里，`Gemini-3-Flash` 对少儿封面的**视觉钩子、巨大化猎奇、体量反差、移动端识别、点击契约**判断最稳定，整体比 `gemini-3-free` 和 `claude-s46-free` 更适合生产使用。
- 若未来同事或 agent 调整封面评分模型，除非有新的专项验证证据，否则默认继续使用 `Gemini-3-Flash`。
- 配置位置：项目根目录 `model-settings.json` 的 `current.cover`。
- 测试页面：`cover_ab_test.html` / `scripts/cover_ab_test.py` 已明确标注该约定。

## 关键设计决策

1. 受众决定标准：先判断视频给谁看，再用那个群体的视角评判
2. 尊重市场反馈：高播放量视频用"学习+优化"姿态
3. 节奏容忍度按时长动态：19 分钟视频不该用 3 分钟视频的节奏标准
4. 问题只列致命伤：不是"还能更好"就算问题
5. 精彩段落全面捕获：反派出现、反转、追逐、搞笑、牺牲都要抓住
6. 好桥段带模式标签：为未来知识库做数据准备
