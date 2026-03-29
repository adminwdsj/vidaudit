# VidAudit 下一阶段执行计划

> 制定日期：2026-03-28
> 修订日期：2026-03-28（根据同事审核反馈修订）
> 阶段定位：从"V2 重构完成"进入"运营稳定化"
> 本文档只给执行同事看，不对外。

---

## 当前基线确认

执行前先确认这些前提成立，如果有任何一条不通，先修再动后面的：

- [x] `python3 VidAudit/pipeline.py -7AhPzV6yi8` 能跑通，默认 cover_mode 是 v10_5
- [x] `python3 -m pytest VidAudit/tests` 全部通过（以实际 pytest 收集数量为准）
- [x] `VidAudit/docs/.sub_cache/` 下有 3 份视频报告（`-7AhPzV6yi8`, `Dh5VQs0G37o`, `2C6omXxIcyE`）
- [x] `VidAudit/docs/.sub_cache/` 下有文本缓存 `txt_9fe011950538_013112.meta.json`
- [x] `python3 VidAudit/serve_settings.py` 能启动，端口 4100

> 2026-03-28 最新状态：以上基线已重新验证通过。当前项目已完成 Hotfix、P0、P0.5、P1 与 P2 阶段计划内核心收口，进入 P3 按需评估阶段。

---

## Hotfix — 阻断级 BUG（立即修，不等排期）

### Hotfix-1：Step3.7 返回值类型 BUG（会导致最后一步崩溃）

**严重程度**：🔴 必修，已在生产触发

**问题**：`pipeline.py` 第 1349 行 `step3_7_highlight_calibration()` 声明返回 `tuple[str, str]`，但在第 1372 行和第 1398 行的两个提前退出路径中只 `return report`（返回 `str`，不是 `tuple`）。

调用方在第 1681 行是：
```python
report, step37_output = step3_7_highlight_calibration(vid, report, meta, ...)
```

当视频亮点不足 2 个、或无误报/漏报时，会直接触发 `ValueError: not enough values to unpack`，导致管线在"最后一步"崩溃。

**修复方式**：

把 `pipeline.py` 中以下两处 `return report` 改为 `return report, ""`：

```python
# 第 1372 行（亮点不足 2 个）
return report, ""

# 第 1398 行（无误报/漏报）
return report, ""
```

**验证**：跑任意一个已有报告的视频（带缓存），确认不再崩溃。

---

### Hotfix-2：LLM 调用缺少全局墙钟超时（卡住根因）

**严重程度**：🔴 必修

**问题**：`llm_client.py` 的 `_retry_loop_candidates()` 和 `_retry_loop()` 都有单次请求 timeout，但 **没有整个重试循环的总超时**。最坏情况：

- 3 个候选 × 每个 3 次重试 × 每次 timeout 300s × 退避等待最高 180s
- 理论上限 = 3 × 3 × (300 + 180) = **4320 秒（72 分钟）** 才会最终放弃

加上 `_candidate_queue_guard` 的串行锁，如果前一个请求卡住，后续线程会无限等待。

**修复方式**：

1. 在 `_retry_loop_candidates()` 开头加一个 `wall_clock_deadline`：

```python
def _retry_loop_candidates(
    *,
    retries,
    candidates,
    make_payload_fn,
    send_request_fn,
    should_retry_content_fn,
    short_retry_wait_factor=10,
    attempt_prefix="",
    max_wall_clock_sec=600,  # 新增：总上限 10 分钟
) -> tuple[str, float, dict]:
    deadline = time.time() + max_wall_clock_sec
    ...
    for cand_idx, candidate in enumerate(candidates):
        ...
        for attempt in range(...):
            if time.time() > deadline:
                raise TimeoutError(f"重试循环总耗时超过 {max_wall_clock_sec}s，放弃")
            ...
```

2. `llm_chat()` 在调用 `_retry_loop_candidates()` 时传入 `max_wall_clock_sec=timeout * 3`（默认 900s = 15 分钟总上限）

3. 对 `_candidate_queue_guard()` 返回的 lock，改用 `lock.acquire(timeout=timeout)` 替代无限等待的 `with lock`：

```python
def _candidate_queue_guard(candidate: dict):
    queue_key = _queue_key_for_candidate(candidate)
    if not queue_key:
        return nullcontext(), False
    lock = _MODEL_QUEUE_LOCKS.setdefault(queue_key, Lock())
    acquired = lock.acquire(timeout=300)  # 最多等 5 分钟
    if not acquired:
        raise TimeoutError(f"排队超时：{_candidate_label(candidate)}")
    return _LockReleaseContext(lock), False

class _LockReleaseContext:
    def __init__(self, lock): self._lock = lock
    def __enter__(self): return self
    def __exit__(self, *_): self._lock.release()
```

**验证**：模拟一个 endpoint 不可达的场景，确认 15 分钟内能超时退出而不是无限卡住。

---

### Hotfix-3：退避等待时间过于激进

**严重程度**：🟡 与 Hotfix-2 一起改

**问题**：`_retry_loop_candidates()` 中 429 限流的退避公式：

```python
base_wait = 30 * (2 ** (attempt - 1))  # attempt=3 时 = 120s
wait = min(base_wait + jitter, 180)     # 最高 3 分钟
```

三次重试的退避总和可达 30 + 60 + 120 = **210 秒**（3.5 分钟）仅等待退避。

**修复建议**：

将 429 的退避上限从 180s 降到 60s：

```python
wait = min(base_wait + jitter, 60)  # 上限 1 分钟
```

网络/超时的退避上限从 120s 降到 45s：

```python
wait = min(10 * (2 ** (attempt - 1)) + jitter, 45)
```

---

### Hotfix 检查清单

- [x] `python3 VidAudit/pipeline.py -7AhPzV6yi8` 全程不崩溃（特别是 Step3.7）
- [x] 全局墙钟超时已在 `llm_client.py` 落地（`max_wall_clock_sec`），调用侧已传 `timeout * 3`
- [x] 429 退避时间单次不超过 60s；网络/超时退避单次不超过 45s

---

## P0-clean — 仓库垃圾清理（与 P0 并行）

> V1→V2 迁移后，仓库根目录残留大量旧文件/实验产物，总计约 **330MB** 可安全删除，另有 **230MB** 需确认后删除。
> 清理前先确认 git 工作区干净（`git stash` 或提交当前改动），清理后统一一次 `git add + commit`。

### 第一步：无风险直删（约 47MB）

以下全部是缓存 / 临时文件 / 旧截图，删了可以随时重建，不影响任何功能：

```bash
# 在仓库根目录执行
rm -rf __pycache__
rm -rf .pytest_cache
rm -rf .playwright-mcp          # 62 张 2 月份旧截图，13MB
rm -rf .sub_cache               # 根目录孤立文本缓存（仅 2 个文件），V1 遗留
rm -rf .venv-transcript         # 旧虚拟环境 33MB，当前用 VidAudit/.venv
rm -rf docs/.sub_tmp            # 空目录
rm -rf docs/.tmp                # 临时文件 100K
```

### 第二步：删除根目录散落文件（约 2MB）

这些是 V1 开发时的截图、快照、临时输入文件，V2 不引用：

```bash
# 截图
rm -f pipeline-top.png
rm -f report-list-full.png
rm -f report-list-top.png
rm -f story-compare-page.png
rm -f railway-plans-full.png

# 页面快照
rm -f home-4100-before-taskdrawer.md
rm -f railway-current-page.md
rm -f story-compare-after-time-filter.md

# V1 批跑输入文件
rm -f urls_batch2.txt urls_batch3.txt urls_batch4.txt
rm -f channels.txt channels_round2.txt

# V1 封面实验页面
rm -f cover_ab_test.html
rm -f cover_annotation.html
rm -f cover_annotation_maizen.html
rm -f cover_compare.html
rm -f cover_training_dashboard.html

# 独立指南包（与管线无关）
rm -rf content-guide-pack
rm -f content-guide-pack.zip
```

### 第三步：删除 V1 实验/计划目录（约 620K）

```bash
rm -rf archive     # V1 实验脚本 24 个（prompt_test_*.py 等），V2 不依赖
rm -rf plan        # V1→V4 历史计划文档 28 个，已被 VidAudit/docs/ 取代
```

### 第四步：需确认后删除（约 227MB）

以下目录体积大，删除前需要人工确认：

**4a. `docs/.cover_training/` (81MB) + `docs/.replay_training/` (146MB)**

这是封面和重播模型的训练数据。确认条件：
- [ ] v10.5 封面模式已定稿，不再需要重新训练 → 可删
- [ ] 重播热点校准已稳定，不再需要训练数据 → 可删
- 如果还可能回溯训练过程，先压缩归档：
  ```bash
  tar czf docs/training-archive-2026-03.tar.gz docs/.cover_training docs/.replay_training docs/.step35_training docs/.step37_training
  rm -rf docs/.cover_training docs/.replay_training docs/.step35_training docs/.step37_training
  ```

**4b. `docs/.sub_cache/` (45MB，根目录的，不是 VidAudit 的)**

这是 V1 管线产出的 83 份旧报告。与 `VidAudit/docs/.sub_cache/`（V2 当前产物，4 份）**不是同一个目录**。

确认条件：
- [ ] 前端当前没有从根目录 `docs/.sub_cache/` 读数据 → 可删
- [ ] 不需要保留 V1 报告做对比参考 → 可删
- 如果想保留 V1 报告做参考：
  ```bash
  mv docs/.sub_cache docs/.sub_cache_v1_archive
  ```

**4c. `docs/` 下的历史文档**

`docs/` 下有大量 V1 时代的设计/计划/发现文档（`阶段发现/`, `设计稿/`, `设计需求/`, `plans/`, `plan-v2/`, `archive/`, `screenshots/` 等），加上一批散落 `.md`。这些不影响运行，但如果要清理：

- [ ] 确认这些文档不会再被人查阅 → 全部移入 `docs/v1-archive/`
- 如果不确定，暂时不动

### 第五步：更新 `.gitignore`

清理后在 `.gitignore` 末尾加上防止垃圾回流：

```gitignore
# V1 遗留（已清理，防回流）
.playwright-mcp/
.sub_cache/
.venv-transcript/
docs/.sub_tmp/
docs/.tmp/
docs/.cover_training/
docs/.replay_training/
docs/.step35_training/
docs/.step37_training/
```

### 不要动的

| 路径 | 原因 |
|------|------|
| `VidAudit/` | 唯一主项目 |
| `archived-legacy/` (267MB) | MAINLINE_STATUS 明确"只读参考"，暂不删 |
| `.env` | 根目录环境变量，可能被 IDE 或脚本引用 |
| `.gitignore`, `pytest.ini` | 仓库级配置 |
| `VIDAUDIT-MIGRATION.md` | 迁移边界文档，还有参考价值 |
| `skills/` | agent skill，与管线无关但仍在用 |
| `data/` (根目录) | 含 `audit.db`，被 `.gitignore` 排除，本地数据 |

### 清理验收

- [x] `python3 VidAudit/pipeline.py -7AhPzV6yi8` 正常运行（确认没误删 VidAudit 内的文件）
- [x] `python3 -m pytest VidAudit/tests` 全部通过
- [x] `python3 VidAudit/serve_settings.py` 能启动
- [x] `git status` 没有发现超出预期范围的代码异常变更（当前仓库尚未初始提交，按未跟踪目录整体呈现）

---

## P0 — 收尾遗留（Hotfix 修完后，本周内完成）

### P0-1：回归样本补齐

**目标**：固定 4 个回归样本，写死到 RELEASE_CHECKLIST，以后每次发布必跑。

**执行步骤**：

1. 从 `DEFAULT_VIDEOS` 里选一个"普通中等水平"的视频，建议 `as_aJ40JyWQ`（I Turned my Smallest Army Into the Biggest），原因是它不极端、不猎奇、属于常规竞技类
2. 跑一次完整管线：
   ```bash
   python3 VidAudit/pipeline.py as_aJ40JyWQ
   ```
3. 确认产物完整：`as_aJ40JyWQ.report.md` + `as_aJ40JyWQ.report_summary.json` + `as_aJ40JyWQ.pipeline_metrics.json` 都存在
4. 跑一次文本样本：
   ```bash
   python3 VidAudit/pipeline.py txt_9fe011950538_013112
   ```
5. 确认文本报告产物完整

   > **⚠ 已知风险**：文本样本存在模型输出过短的波动，不一定每次都能一次成功。如果首次失败，再跑一次即可。不要因为一次失败就改流程。

6. 更新 `VidAudit/docs/RELEASE_CHECKLIST.md`，把"样本回归检查"部分改成：

```markdown
## 样本回归检查

固定回归样本（4 个，不可替换）：

- [ ] `-7AhPzV6yi8`（强前提对抗视频，预期 S 级）
- [ ] `Dh5VQs0G37o`（猎奇禁忌视频，预期 A 级）
- [ ] `as_aJ40JyWQ`（常规竞技视频，预期 B-A 级）
- [ ] `txt_9fe011950538_013112`（固定文本样本）
```

**验收标准**：4 个样本都有完整报告产物，RELEASE_CHECKLIST 已更新。

---

### P0-2：Ops 验证器升级

**目标**：`pipeline.py` 里的 `_validate_ops_output()` 函数当前依赖 V1 时代的字符串标记，需要兼容 V2 视频版和文本版两套实际输出结构。

**背景**：当前函数在 `pipeline.py` 约第 95-131 行。文本评分 prompt 和视频评分 prompt 的章节结构不同，不能只按视频结构去换词。

**执行步骤**：

1. 分别拿到视频模式和文本模式的 `step_01_06_scoring` 实际输出：
   - 视频：`.sub_cache/-7AhPzV6yi8.step-01-06-scoring.md`
   - 文本：`.sub_cache/txt_9fe011950538_013112.step-01-06-scoring.md`（如果有）
2. 对照两套实际输出的章节标题，更新 `_validate_ops_output()` 的检查标记
3. 保持"视频模式 / 文本模式"的分支结构（已有 `is_text_mode` 判断），两条路径的标记分别对齐
4. 跑 `python3 -m pytest VidAudit/tests` 确认没破坏现有测试

**验收标准**：验证器对视频和文本两种模式的实际 scoring 输出都不误报，测试通过。

**注意**：不重写验证器架构，但需要兼容两套输出结构——这比"只换几个字"范围更大一些。

---

### P0-3：命名一致性标注

**状态**：已完成（README / RUNBOOK / MAINLINE_STATUS / `pipeline.py` / `serve_settings.py` 已对齐说明）

**目标**：消除 `v10.5`（展示名）和 `v10_5`（代码/CLI 参数值）之间的混淆。

**执行步骤**：

1. 在以下文件中，所有首次出现 `v10.5` 或 `v10_5` 的地方，确保附近有一句说明两者关系：
   - `VidAudit/README.md`（已有，确认即可）
   - `VidAudit/docs/RUNBOOK.md`（已有，确认即可）
   - `VidAudit/docs/MAINLINE_STATUS.md`（检查是否缺失说明）
2. 在 `pipeline.py` 的 `normalize_cover_mode()` 函数上方加一行注释：
   ```python
   # 展示名 v10.5 ↔ CLI/代码参数值 v10_5，两者等价
   ```
3. 在 `serve_settings.py` 的 API 文档注释里（如果有）也加同样说明

**验收标准**：新同事只看文档就能理解 v10.5 = v10_5，不需要口头解释。

**注意**：不要改变量名、不要改 CLI 参数名、不要改展示名。只加注释/说明。

---

## P0.5 — 调试体验优化（可与 P0 并行）

### P0.5-1：管线关键节点加时间戳

**严重程度**：🟡 排查必需

**问题**：当前管线 print 输出大量 `✓ / ⚠ / ❌`，但没有时间戳，批跑多个视频时无法定位"卡在哪一步、卡了多久"。

**修复方式**：

在 `pipeline.py` 中新增一个模块级的日志函数，不要用猴子补丁替换 `builtins.print`：

```python
from datetime import datetime

def _log(msg: str, **kwargs) -> None:
    """管线专用带时间戳打印。"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True, **kwargs)
```

然后把 `run_pipeline()` 和 `main()` 中的关键节点 print（阶段开始/完成/失败/汇总）改成 `_log()`。不需要改所有 print，只改关键路径上的。

**不要做的事**：
- 不要猴子补丁 `builtins.print`，污染范围不可控
- 不需要改 `llm_client.py` 里的 print，那边已经有足够的上下文信息

**验证**：跑一个视频，确认阶段开始/完成行有 `[HH:MM:SS]` 时间戳。

---

### P0.5-2：`build_frontend_assets.py` 去除重复定义

**状态**：已完成（重复 helper 已收敛，前端同步脚本已重新验证通过）

**严重程度**：🟢 顺手整理

**问题**：`build_frontend_assets.py` 中 `parse_report_meta()`, `parse_pipeline_models()`, `parse_audit_verdict()`, `to_int()`, `parse_oneliner()` 等函数在文件内被**定义了两次**（第 75-115 行和第 197-248 行），逻辑完全相同。

**修复方式**：删除第二组重复定义（第 193-248 行），保留第一组即可。同时删除第 193-195 行的重复正则编译。

---

### P0.5-3：benchmark 测试断言加强

**状态**：已完成（断言报错信息已加强，`tests/test_benchmark_store.py` 已通过）

**严重程度**：🟢 顺手整理

**问题**：`test_benchmark_store.py` 的 `test_load_not_empty` 中 `assert len(items) >= 5` 在路径异常时会静默返回空列表导致假通过。

**修复方式**：加一句 message：

```python
def test_load_not_empty():
    items = load_benchmarks()
    assert len(items) >= 5, f"benchmarks.json 只加载了 {len(items)} 条，路径可能不对"
```

不需要引入 `pytest-timeout`，当前测试都是纯计算，没有卡住风险。

---

## 当前阶段说明（2026-03-28 更新）

- Hotfix-1 / Hotfix-2 / Hotfix-3：已完成
- P0-clean / P0-1 / P0-2 / P0-3：已完成
- P0.5-1 / P0.5-2 / P0.5-3：已完成
- P1-1 / P1-2 / P1-3：已完成
- P2-1 / P2-2 / P2-3：已完成
- P2-4 命名统一 + 模型配置拆分：已完成（12 个 stage key、主力/兜底链、`pipeline_models` 新 key 已在 main 验证）
- P2-5 翻译后 5 路并行优化：已完成（锚点 / 前提 / 编剧 / 数据 / 封面并发启动，main 已重验通过）
- 当前执行入口：**维护态待命（无主动排期）**

---

## P1 — 回归自动化（P0 完成后一周内）

### P1-1：Dry-run 回归脚本

**状态**：已完成（4/4 PASS；已兼容低评级文本样本宽容逻辑）

**目标**：新增 `VidAudit/scripts/regression_check.py`，对固定 4 样本做缓存级回归检查。

**设计要求**：

1. 不重新调用 LLM，只读取已有的 `.report_summary.json` 做断言
2. 检查项：
   - `report_summary.json` 存在且可解析
   - `score` 字段非空
   - `final_score_v7` 字段存在且为数字
   - `grade_v7` 字段存在且非空
   - `predictions` 字段存在且包含 `channel_rank`
   - `architecture` 字段值为 `triangle_v2`
   - 视频样本的 `scores` 里 G1/G2/B1/R1/M1/M2 都有值
3. 文本样本检查项可适当放宽（比如不检查 heatmap 相关字段）
4. 脚本输出格式：每个样本一行 PASS/FAIL + 原因，最终 exit code 0（全过）或 1（有失败）
5. 固定样本列表硬编码在脚本里，与 RELEASE_CHECKLIST 保持一致

**文件位置**：`VidAudit/scripts/regression_check.py`

**验收标准**：
```bash
python3 VidAudit/scripts/regression_check.py
# 输出 4 行 PASS，exit code 0
```

---

### P1-2：Prompt 变更守卫

**目标**：在回归脚本里增加 prompt 指纹检查，prompt 文件内容变了就告警。

**执行步骤**：

1. 在 `VidAudit/scripts/` 下新增 `prompt_fingerprint.py`
2. 功能：
   - 扫描 `VidAudit/prompts/` 下所有 `common.md` 和 `distiller.md`
   - 计算每个文件的 SHA256
   - 与 `VidAudit/data/prompt_fingerprints.json` 里存储的上次指纹对比
   - 如果有变更，打印变更文件列表 + 提示"请跑一次完整回归"
   - 提供 `--update` 参数来刷新指纹文件
3. 在 `regression_check.py` 开头调用指纹检查，如果指纹变了打印 WARNING 但不阻断

**验收标准**：
```bash
# 首次建立指纹
python3 VidAudit/scripts/prompt_fingerprint.py --update

# 改一个 prompt 后再检查
python3 VidAudit/scripts/prompt_fingerprint.py
# 输出 WARNING: prompts/step-xx-xx/common.md 已变更，请跑完整回归
```

---

### P1-3：前端冒烟测试

**状态**：已完成（`build_frontend_assets.py` + `astro build` + `pytest tests/test_frontend_smoke.py -q` 已 fresh 验收通过）

**目标**：用 Playwright 对构建后的前端做 3 个基本断言。

**前提**：需要先跑 `python3 VidAudit/scripts/build_frontend_assets.py` 同步产物。

**执行步骤**：

1. 在 `VidAudit/tests/` 下新增 `test_frontend_smoke.py`
2. 使用 `subprocess` 启动 `npm run preview -- --host 127.0.0.1 --port 4321`（在 `audit-web-astro/` 目录下）
3. 用 Playwright（Python 版 `playwright`）做 3 个断言：
   - 首页（`/`）加载后，页面内有至少 1 个报告卡片或列表项
   - 点进任意一个报告详情页，页面内包含"评分"或"预测"文字
   - 详情页的 StageResults 区域显示至少 5 个阶段标签
4. 测试结束后 kill preview 进程
5. 在 `requirements.txt` 里加上 `playwright`（如果还没有）

**验收标准**：`python3 -m pytest VidAudit/tests/test_frontend_smoke.py` 通过。

**注意**：这个测试依赖构建产物，不适合放进常规 `pytest` 跑，加一个 `@pytest.mark.smoke` 标记，常规 `pytest` 默认跳过。

---

## P2 — 质量提升（P1 完成后，1-2 周内）

### P2-1：V7 vs V6 双轨偏离分析

**状态**：已完成（4 个可比样本平均偏离 `+0.11`，平均绝对偏离 `0.12`，等级不一致数量 `0`）

**目标**：统计所有已有报告的 V6/V7 分数偏离，为将来淘汰一套做数据支撑。

**执行步骤**：

1. 新增 `VidAudit/scripts/score_drift_report.py`
2. 扫描 `.sub_cache/*.report_summary.json`
3. 提取每份报告的 `final_score`（V6）和 `final_score_v7`
4. 输出一个表格：`vid | title_zh | V6 | V7 | 偏离 | grade_v6 | grade_v7 | 等级是否一致`
5. 最后输出汇总：平均偏离、等级不一致数量、最大偏离样本

**验收标准**：脚本可运行，输出人类可读的表格。不需要写测试。

---

### P2-2：Benchmark 扩充

**状态**：已完成（`benchmarks.json` 已扩到 12 条，覆盖 `A / A+B / B / C / D`，`tests/test_benchmark_store.py` 10/10 通过）

**目标**：把 `VidAudit/data/benchmarks.json` 从 6 条扩充到 12-15 条。

**扩充方向**：

1. 当前缺失的 `content_type`：
   - C 类（教程/How-to）：至少加 2 条
   - 混合类型（A+B）：至少加 1 条
2. 当前缺失的 `premise_type`：
   - 教学型前提：至少 1 条
   - 社交实验型：至少 1 条
3. 每条新增 benchmark 必须是已经跑过管线且有完整报告的视频
4. 字段格式与现有条目完全一致

**执行步骤**：

1. 从 `DEFAULT_VIDEOS` 和已有报告里筛选候选
2. 人工确认每个候选的 `content_type` / `premise_type` / `grade` 是否准确
3. 写入 `benchmarks.json`
4. 跑 `python3 -m pytest VidAudit/tests/test_benchmark_store.py` 确认没破坏匹配逻辑

**验收标准**：`benchmarks.json` 有 12+ 条，覆盖至少 4 种 `content_type`，测试通过。

---

### P2-3：Cover v11b 受控对照实验

**状态**：已完成（5 样本对照已完成，实验文档与 JSON/HTML 产物齐备，结论为“本轮不升级默认值，`v11b` 继续冻结”）

**目标**：在不改默认值的前提下，收集 v10.5 vs v11b 的对照数据，人工盲评后决定是否升级。

**执行步骤**：

1. 选 5 个覆盖不同类型的视频（建议从回归样本 + DEFAULT_VIDEOS 里选）
2. 对每个视频分别跑两次封面分析：
   ```bash
   python3 VidAudit/pipeline.py {vid} --cover-mode v10_5
   python3 VidAudit/pipeline.py {vid} --cover-mode v11b
   ```
3. 把两份封面分析结果做匿名处理（去掉模式标识），交给 2 个人盲评打分
4. 汇总盲评结果，记录到 `VidAudit/docs/COVER_V11B_EXPERIMENT.md`
5. 如果 v11b 在 ≥3/5 样本上优于 v10.5，可以考虑升级默认值；否则继续冻结

**验收标准**：实验文档写完，有明确的"升级/不升级"结论。

**注意**：不管实验结论如何，都不要在这一轮改 `DEFAULT_COVER_MODE`。升级决策单独审批。

---

## P3 — 中期探索（按需启动，不设硬性时间线）

以下条目不要求在本轮完成，仅记录方向，等前面的 P0-P2 稳定后再评估启动时机。其中特别说明：封面分析不是边缘实验项，而是当前主线的重要支线，后续条件成熟后将演进为与视频分析平级的独立能力板块。

| 编号 | 方向 | 启动条件 |
|------|------|----------|
| P3-1 | 多语言字幕支持（非英语频道） | 有明确的非英语频道接入需求时 |
| P3-2 | 批量仪表盘（前端汇总看板） | 批量跑视频 ≥20 个成为常态时 |
| P3-3 | 任务队列持久化（SQLite） | `serve_settings.py` 因重启丢任务成为实际痛点时 |
| P3-4 | V6 评分公式淘汰 | P2-1 的偏离分析结果出来且偏离可控时 |
| P3-5 | 独立封面分析板块 | 前端架构支持多入口，或业务明确提出独立测图需求时 |

---

## 执行顺序总览

```text
[已完成] Hotfix-1 / Hotfix-2 / Hotfix-3
  ↓
[已完成] P0-clean / P0-1 / P0-2 / P0-3
  ↓
[已完成] P0.5-1 / P0.5-2 / P0.5-3
  ↓
[已完成] P1-1 / P1-2 / P1-3
  ↓
[已完成] P2-1 V7/V6 偏离分析
  ↓
[已完成] P2-2 Benchmark 扩充
  ↓
[已完成] P2-3 Cover v11b 实验
  ↓
[当前入口] P3 按需评估
```

---

## 修订记录

| 日期 | 变更 |
|------|------|
| 2026-03-28 初版 | 完整计划制定 |
| 2026-03-28 修订 | 根据同事审核反馈修订：(1) 拆分 Hotfix 层与 P0 层；(2) 时间戳改用 `_log()` 函数；(3) 删除 pytest-timeout；(4) P0-2 兼容视频/文本两套结构；(5) 文本样本补充波动风险说明；(6) 测试数量以 pytest 实际收集为准 |
| 2026-03-28 补充 | 新增 P0-clean 仓库垃圾清理章节：分 5 步清理 V1 遗留文件（约 330MB 可直删 + 230MB 需确认），含 .gitignore 防回流规则 |
| 2026-03-28 状态同步 | 根据正式验收结果更新状态：P1-3 / P2-1 / P2-2 / P2-3 全部改为已完成，当前入口切换为 P3 按需评估 |
| 2026-03-29 主线重构收口 | `main` 已完成命名统一 + 模型配置拆分 + 旧 prompt 归档 + 翻译后 5 路并行优化；实测 `37 passed`、`4/4 PASS`、`pipeline -7AhPzV6yi8` 跑通，且 `step_03_01_distill.used_model = Claude-S-46` |
| 2026-03-29 评分稳定性观察 | `-7AhPzV6yi8` 在主线重验中出现 `A → S / SSS` 的单样本跳变；已确认分数抬升发生在 `step-01-06-scoring` 阶段，不是 `distill` 改写，先记录为模型波动观察项，后续再决定是否加护栏 |
| 2026-03-29 封面模块定位收口 | 明确 `cover` 为当前主线关键支线，并预留后续演进为独立封面分析板块的规划口径；`prompts/cover/` 与相关实验脚本纳入受保护资产 |

---

## 相关文档索引

- 主线边界定义：`VidAudit/docs/MAINLINE_STATUS.md`
- 发布自检清单：`VidAudit/docs/RELEASE_CHECKLIST.md`
- 操作手册：`VidAudit/docs/RUNBOOK.md`
- 项目入口说明：`VidAudit/README.md`
- 迁移边界：仓库根目录 `VIDAUDIT-MIGRATION.md`
