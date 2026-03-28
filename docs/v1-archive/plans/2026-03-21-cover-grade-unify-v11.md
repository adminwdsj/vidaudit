---
name: Phase 1.5 — 封面评级体系对齐主线 (v11)
overview: |
  把封面评级从 7 档加法模型改为 6 档乘法模型，与主线 ops v7 统一。保留 6 维评分不变，只改分组/公式/映射/红线后处理。配套 5 个可视化校准工具。
todos:
  - id: sim-formula
    content: "Task 1: 用 140 样本纯数值模拟新公式，确认分布合理"
    status: pending
  - id: prompt-v11
    content: "Task 2: 改写 v10 prompt 的评级映射部分 -> v11"
    status: pending
  - id: code-gate-cap
    content: "Task 3: 新写 gate_cap_grade 替换 waterfall_grade"
    status: pending
  - id: run-140
    content: "Task 4: 用 v11 prompt + gate_cap 重跑 140 样本"
    status: pending
  - id: viz-tools
    content: "Task 5: 5 个可视化校准工具"
    status: pending
  - id: bench50
    content: "Task 6: cover bench50 验证新体系"
    status: pending
  - id: docs
    content: "Task 7: 训练总结归档 + model-settings 更新"
    status: pending
isProject: false
---

# Phase 1.5 — 封面评级体系对齐主线

## 背景

封面评级停留在主线 v1-v5 时代的旧体系（加法 + 7 档 + 瀑布降档），主线已迭代到 v7（乘法 + 6 档 + 门槛 cap）。两套不统一导致前端/DB/人看报告都需要心理转换。

## 核心设计

### 6 维分组

| 角色 | 维度 | 原满分 | 作用 |
|------|------|--------|------|
| 底盘 (B) | 视觉钩子 + 好奇驱动 | 各 0-2 | base 分 |
| 爆发 (E) | 情绪冲击 + 关系冲突 | 各 0-2 | 爆发系数 |
| 门槛 (G) | 移动端清晰度 + 点击契约 | 各 0-1 | 评级上限 cap |

### 公式

```
base = (visual_hook + curiosity) / 4 * 10       # 0-10
burst = 1.0 + (emotion - 1) * k_e + (conflict - 1) * k_c
final_score = base * burst
```

其中 k_e, k_c 初始设 0.05，Task 1 里用数值模拟调优。

### 映射（与主线完全一致）

| final_score | 评级 |
|-------------|------|
| >= 9.0 | SSS |
| >= 7.5 | S |
| >= 6.0 | A |
| >= 4.5 | B |
| >= 3.0 | C |
| < 3.0 | D |

### 红线门槛 cap

- 命中任意强红线 -> 评级上限锁 B
- 命中 >= 2 条普通红线 -> 评级上限锁 A
- 门槛维度 cap：清晰度 = 0 或 契约 = 0 -> 上限 B；两项之和 < 1 -> 上限 A

### 破格

保留现有破格机制，但改为升 1 个主线档位（而不是旧的 7 档档位），最高不超过 S。

---

## Task 1: 纯数值模拟（不调 LLM）

**目标**: 用现有 99 个有 `ai_scores` 的样本，直接算新公式 final_score，对比 truth_group 分布，调优 k_e / k_c。

**文件**:
- Create: `scripts/cover_v11_simulate.py`

**输入**: `docs/.cover_training/calibration/annotation_samples.json`

**输出**: 
- 新旧 final_score 对比表（CSV / JSON）
- 分布统计：新体系下 top 组 vs bottom 组的评级分布
- 推荐 k_e, k_c 值

**验收**:
- top 组平均评级 >= A，bottom 组平均评级 <= B
- 两组评级有明显分离
- 不出现 bottom 组样本被评为 S/SSS 的情况

---

## Task 2: 改写 prompt（v10 -> v11）

**目标**: 只改评级映射和红线部分，不改 6 维评分定义。

**文件**:
- Modify: `prompts/cover/analyst_generic_v10.md` -> 另存为 `analyst_generic_v11.md`
- Modify: `prompts/cover/analyst_minecraft.md` -> 同步新映射（可后续 Task）
- Modify: `prompts/cover/analyst_roblox.md` -> 同步新映射（可后续 Task）

**改动点**:
1. "第三步：分数映射到评级" — 改为 6 档 + 新公式说明
2. "第四步：红线一票否决" — 改为门槛 cap 说明
3. "破格升级机制" — 调整为主线 6 档内的升级

**验收**: prompt 语义自洽，LLM 能按新格式输出评级链路

---

## Task 3: 新写 gate_cap_grade 代码

**目标**: 替代现有 `waterfall_grade`，用门槛 cap 逻辑做后处理。

**文件**:
- Modify: `lib/cover_analysis.py` — 新增 `gate_cap_grade()` 函数
- Modify: `scripts/rerun_cover_coder.py` — 新增或替换 `waterfall_grade` 调用

**函数签名**:
```python
def gate_cap_grade(
    report_md: str,
    vid: str,
    profile: str,
    *,
    ai_scores: dict | None = None,  # 若有直接传入，否则从报告中解析
) -> str:
    """v11 评级：乘法公式 + 门槛 cap + 红线 cap。"""
```

**逻辑**:
1. 从报告或 `ai_scores` 提取 6 维得分
2. 用 Task 1 确认的公式算 final_score
3. 映射到 6 档
4. 门槛 cap：清晰度/契约检查
5. 红线 cap：强红线 -> 锁 B，>=2 普通 -> 锁 A
6. 破格处理（从报告中检测破格标记，升 1 档）
7. 回写报告中的评级字段

**验收**: 单元测试覆盖：正常映射 / 门槛 cap / 红线 cap / 破格

---

## Task 4: 重跑 140 样本

**目标**: 用 v11 prompt + gate_cap_grade 对 140 样本重新评分。

**文件**:
- Create: `scripts/cover_v11_rerun.py`

**流程**: 
1. 对每个样本调 `step_cover`（使用 v11 prompt）
2. 用 `gate_cap_grade` 做后处理
3. 记录：vid / old_grade / new_grade / final_score / 6 维得分 / truth_group

**输出**: `docs/.cover_training/calibration/v11_rerun_results.json`

**验收**:
- 99 个有 truth_group 的样本：精确匹配率 > 35%（超过 v10 的 30%）
- top vs bottom 分离度提升
- 不出现明显退化

---

## Task 5: 5 个可视化校准工具

**目标**: 让人工校准有据可依。

**文件**:
- Create: `scripts/cover_v11_viz.py`

**输出到**: `docs/.cover_training/calibration/v11_unify/`

### 5 个产出:

1. **新旧评级对照表 HTML**
   - 每个样本一行：缩略图 + 标题 + v10 评级 + v11 评级 + final_score + truth_group
   - 偏差高亮

2. **分布对比图**
   - v10 分布 vs v11 分布 vs truth_group 三栏柱状图
   - 用 matplotlib 生成 PNG

3. **混淆矩阵**
   - v11 AI 评级 vs truth_group（简化为 top=A+/bottom=C-）
   - 热力图 PNG

4. **标杆样本集**
   - 每个新档位 2-3 个 "AI 和 truth 都同意" 的样本
   - 带缩略图和评分卡
   - HTML 格式

5. **人工标注校准界面**
   - 扩展现有 bench50 HTML 报告样式
   - 标注者可以看到：缩略图 + AI 六维得分 + 新旧评级 + 勾选同意/不同意
   - 输出标注结果 JSON

---

## Task 6: cover bench50 验证

**目标**: 用 bench50 标准验证 v11 体系。

**文件**:
- Modify: `scripts/cover_bench50.py` — 支持 v11 prompt + gate_cap_grade

**验收**:
- 50 样本分层抽样
- 精确匹配率统计
- 生成 HTML 报告

---

## Task 7: 收尾归档

**文件**:
- Create: `docs/阶段发现/10-当前有效/Cover-v11-训练总结归档.md`
- Modify: `audit-web/model-settings.json` — cover prompt 切换到 v11
- Modify: `lib/llm_client.py` — `load_cover_prompt_by_profile` 更新默认 prompt 路径

---

## 执行顺序与依赖

```
Task 1 (数值模拟) ──确认公式系数──> Task 2 (改 prompt) + Task 3 (改代码)
                                      │                       │
                                      └───────┬───────────────┘
                                              v
                                     Task 4 (重跑 140 样本)
                                              │
                                              v
                                     Task 5 (可视化工具)
                                              │
                                              v
                                     Task 6 (bench50)
                                              │
                                              v
                                     Task 7 (归档)
```

## 风险

1. **乘法公式系数不好调**: Task 1 先做纯数值模拟，不合适就迭代，不浪费 LLM 调用
2. **v11 prompt 改动导致 LLM 评分行为漂移**: 只改映射/红线部分，不改 6 维定义，最大限度降低漂移
3. **Minecraft/Roblox prompt 仍停在 v6**: 本次先统一 generic，品类 prompt 做标记后续迭代
