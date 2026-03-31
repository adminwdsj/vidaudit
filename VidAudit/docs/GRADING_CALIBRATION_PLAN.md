# VidAudit 评级体系校准方案

> 制定日期：2026-03-30
> 问题：当前评级通货膨胀——30% 的视频被评 S（钻石），50% 被评 A（白金），B 只有 15%
> 目标：让评级分布符合真实内容质量的金字塔结构
> 本文档给执行同事看，按步骤做。

---

## 一、问题数据

当前 87 个去重样本的分布（旧阈值 SSS≥9 / S≥7.5 / A≥6 / B≥4.5 / C≥3 / D<3）：

```
SSS   2.3%  █
S    29.9%  ██████████████
A    50.6%  █████████████████████████
B    14.9%  ███████
C     0.0%
D     2.3%  █
```

分数统计：中位数 6.90，平均 6.83，范围 1.0-9.4。

**根因**：LLM 打分集中在 6-8 区间（中位数 6.9），但阈值按 1-10 均分设置，导致 S≥7.5 门槛太低。

---

## 二、新阈值设计

| 评级 | 含义 | 旧阈值 | 新阈值 | 预期占比 | 设计理由 |
|------|------|--------|--------|---------|---------|
| **SSS** | 王者，现象级 | ≥ 9.0 | **≥ 9.0** | ~2% | 不变，已合理 |
| **S** | 钻石，顶级 | ≥ 7.5 | **≥ 8.2** | ~6% | 87 样本中 ≥8.2 的约 6 个，符合 top 6% |
| **A** | 白金，中上 | ≥ 6.0 | **≥ 7.2** | ~25% | 中位数 6.9 意味着 7.2 刚好卡在中上线 |
| **B** | 黄金，及格 | ≥ 4.5 | **≥ 5.5** | ~50% | 及格线应该是大头，5.5 以上占约 50% |
| **C** | 不及格 | ≥ 3.0 | **≥ 3.5** | ~15% | 略提 |
| **D** | 劣质 | < 3.0 | **< 3.5** | ~2% | 极端低分 |

校准后预期分布：

```
SSS   ~2%   █
S     ~6%   ███
A    ~25%   ████████████
B    ~50%   █████████████████████████
C    ~15%   ███████
D     ~2%   █
```

---

## 三、影响范围

### 代码改动（2 处）

**文件 1：`VidAudit/lib/score_grading.py`**

```python
# 旧（约第 72-75 行）
_GRADE_MAP = [
    (9.0, "SSS"), (7.5, "S"), (6.0, "A"),
    (4.5, "B"), (3.0, "C"),
]

# 新
_GRADE_MAP = [
    (9.0, "SSS"), (8.2, "S"), (7.2, "A"),
    (5.5, "B"), (3.5, "C"),
]
```

**同一文件内第 254 行 `compute_score_v7` 里也有一份阈值**：

```python
# 旧
for threshold, token in [(9.0, "SSS"), (7.5, "S"), (6.0, "A"), (4.5, "B"), (3.0, "C")]:

# 新
for threshold, token in [(9.0, "SSS"), (8.2, "S"), (7.2, "A"), (5.5, "B"), (3.5, "C")]:
```

**文件 2：`VidAudit/pipeline.py`**

搜索所有 `_compute_v7_grade` 或内联的阈值映射，统一改成新阈值。

### 不需要改的

- 评分 prompt（不改模型打分行为，只改分数→评级的映射）
- 前端代码（前端只读 `grade` 字段，不关心阈值）
- report_summary.json 格式（字段不变，只是值会变）

### 会受影响的

- **所有现有报告的评级会发生变化**——大量 S 会降为 A，大量 A 会降为 B
- **回归脚本的预期值需要更新**——`-7AhPzV6yi8` 当前 SSS/9.07 可能会保持 SSS，但其他样本评级会变
- **benchmark 的 grade 字段需要校准**——`benchmarks.json` 里的 6 条标杆评级需要按新阈值重新标注

---

## 四、执行步骤

### 第 1 步：改阈值代码

修改 `score_grading.py` 里的两处 `_GRADE_MAP` 和 `compute_score_v7` 里的阈值。

搜索 `pipeline.py` 里所有硬编码的 `7.5` / `6.0` / `4.5` / `3.0` 阈值（如果有），统一改成新值。

### 第 2 步：更新测试用例

`tests/test_score_v7.py` 里的断言需要按新阈值调整：

```python
# 例如原来的：
def test_high_all_around():
    r = compute_score_v7({"B1": 8, "R1": 8, "M1": 7, "M2": 7, "G1": 7, "G2": 8})
    assert r["grade_v7"] == "S"   # 旧阈值下 S
    # 新阈值下：final_score 约 8.5-9.5，可能还是 S 或 SSS，需要重新算
```

具体做法：先改完阈值，跑一次 `pytest`，看哪些 case 断言失败，再逐个调整预期值。

### 第 3 步：更新 benchmarks.json

`VidAudit/data/benchmarks.json` 里每条标杆的 `grade` 和 `final_score` 需要按新阈值重新标注。

做法：用 `final_score` 直接按新阈值查表，不需要重跑管线。

### 第 4 步：对现有报告执行评级修正

两种方案选一个：

**方案 A（推荐）：批量重算评级，不重跑 LLM**

写一个一次性脚本，扫描所有 `.report_summary.json`，按新阈值重算 `grade` / `grade_v7`，覆盖写回。然后对 `.report.md` 跑 `auto_fix_score_grade` 修正正文里的评级文字。

```python
# 伪代码
for summary in all_report_summaries:
    score = summary["weighted"]
    summary["score"] = new_grade(score)  # 按新阈值
    write_back(summary)
```

**方案 B：全量重跑管线**

成本高，需要重新调 LLM，但结果最干净。不推荐，除非有其他原因需要重跑。

### 第 5 步：验证

```bash
python3 -m pytest VidAudit/tests                    # 测试通过（预期值已更新）
python3 VidAudit/scripts/regression_check.py        # 4/4 PASS
python3 VidAudit/scripts/score_drift_report.py      # 看新分布是否符合预期
```

跑完 `score_drift_report.py` 确认分布接近：SSS ~2% / S ~6% / A ~25% / B ~50% / C ~15% / D ~2%。

### 第 6 步：刷新前端

```bash
python3 VidAudit/scripts/build_frontend_assets.py
```

确认 manifest 里的评级已更新。

---

## 五、同步改进：评分 prompt 加台词引导力扣分规则

**与阈值校准同步做**，在 `prompts/step-01-06-scoring/common.md` 的 B1 评分指引里加一条：

> **台词引导力检查（B1 扣分项）**：
> 如果视频的剧情推进主要靠画面堆砌，角色台词没有起到"替观众说话、定节拍、造期待"的作用（即关掉画面只听台词无法理解剧情走向和情绪节拍），B1 最高不超过 6.0。
>
> 好的台本标准：角色在关键时刻有反应性台词（"发生了什么？""让我看看！"），通过对白引导观众注意力，而不是让观众纯靠视觉跟进。

改完 prompt 后：
```bash
python3 VidAudit/scripts/prompt_fingerprint.py --update   # 刷新指纹
```

---

## 六、注意事项

1. **阈值改完后，之前所有报告的评级都会"降级"**——这是预期行为，不是 bug。做好心理准备，manifest 里会出现大量 B 级报告。

2. **不要同时改 LLM 打分行为和阈值映射**——一次只改一个变量，否则无法判断效果来自哪里。这次只改阈值映射 + 加一条 B1 扣分规则。

3. **改完后的第一个验证样本**：用 `ByAlOzPdav0`（Jollibee 视频），新阈值下应该从 S(8.08) 降为 A。如果还想验证台词引导力扣分是否生效，需要清除该视频的 scoring 缓存重跑一次。

4. **回归样本的预期评级需要更新**：
   - `-7AhPzV6yi8`：V6=6.66 → 旧 A → 新 **B**
   - `Dh5VQs0G37o`：V6=6.80 → 旧 A → 新 **B**
   - `as_aJ40JyWQ`：V6=6.50 → 旧 A → 新 **B**
   - `2C6omXxIcyE`：V6=10.0 → 旧 SSS → 新 **SSS**

---

## 七、相关文件索引

- 阈值代码：`VidAudit/lib/score_grading.py` 第 72-75 行 + 第 254 行
- 评分 prompt：`VidAudit/prompts/step-01-06-scoring/common.md`
- 测试：`VidAudit/tests/test_score_v7.py`
- 标杆数据：`VidAudit/data/benchmarks.json`
- 偏离分析：`VidAudit/scripts/score_drift_report.py`
