# VidAudit RUNBOOK

这个文档解决的是“具体怎么跑”。

## 环境准备

- Python：当前环境已验证 `Python 3.14.3`
- Node：前端要求 `>= 22.12.0`
- Python 依赖：

```bash
pip install -r "VidAudit/requirements.txt"
```

- `.env`：位置是 `VidAudit/.env`
  - 可以先复制 `VidAudit/.env.example`
  - 主要用于：
    - `YOUTUBE_API_KEY`
    - `AUDIT_BEARER_TOKEN`
    - Whisper STT 兜底配置（可选）
- `model-settings.json`：位置是 `VidAudit/model-settings.json`
  - 这是模型路由和端点配置主文件
- `ffmpeg`：需要系统单独安装，不在 `requirements.txt` 里

## 后端常用运行方式

### 0. 封面模式约定

- 稳定主线封面模式的固定写法是：展示名：`v10.5`；命令行参数值：`v10_5`。
- 不传 `--cover-mode` 时，也会默认走这条主线。
- 如果要回退到老版本，显式传 `--cover-mode v10`。
- `v11a / v11b` 只用于实验，不作为日常生产默认值。
- 主线 / 实验 / 冻结边界统一看 `VidAudit/docs/MAINLINE_STATUS.md`。


### 1. 跑单个视频

```bash
python3 "VidAudit/pipeline.py" -7AhPzV6yi8
python3 "VidAudit/pipeline.py" Dh5VQs0G37o

# 显式指定稳定主线（等价于默认值）
python3 "VidAudit/pipeline.py" -7AhPzV6yi8 --cover-mode v10_5

# 显式回退到 v10
python3 "VidAudit/pipeline.py" -7AhPzV6yi8 --cover-mode v10
```

也支持直接传 YouTube URL：

```bash
python3 "VidAudit/pipeline.py" "https://www.youtube.com/watch?v=-7AhPzV6yi8"
```

### 2. 跑批量视频

```bash
python3 "VidAudit/pipeline.py" --file urls.txt
python3 "VidAudit/pipeline.py" --all
python3 "VidAudit/pipeline.py" --retry-failed
```

### 3. 跑文本稿件

文本模式使用 `txt_` 开头的缓存 ID。

前提：
- `VidAudit/docs/.sub_cache/txt_xxx.meta.json` 存在
- `VidAudit/docs/.sub_cache/txt_xxx.default-only.txt` 存在

命令：

```bash
python3 "VidAudit/pipeline.py" txt_xxx
```

如果缓存不完整，管线会跳过并提示：
- `文本缓存不完整，跳过: txt_xxx`

### 4. 看产物在哪里

阶段产物和最终报告都在：

- `VidAudit/docs/.sub_cache/`

关键文件规则：

- 最终报告：`{vid}.report.md`
- 结构化摘要：`{vid}.report_summary.json`
- 阶段指标：`{vid}.pipeline_metrics.json`
- 阶段结果：
  - `{vid}.step-00-09-premise.md`
  - `{vid}.step-01-05-diagnosis.md`
  - `{vid}.step-01-06-scoring.md`
  - 其余阶段同理

## 前端运行方式

前端源码目录：

- `VidAudit/audit-web-astro/`

### 1. 安装依赖

```bash
cd "VidAudit/audit-web-astro"
npm install
```

### 2. 开发 / 构建 / 预览

```bash
# 开发模式
npm run dev

# 构建
npm run build

# 本地预览
npm run preview -- --host 0.0.0.0 --port 4321
```

### 3. 什么时候要先跑前端资产同步

只要这些东西变了，就先跑一次同步：
- 新跑了管线
- `docs/.sub_cache/` 里多了新报告
- 想让前端看到最新 `report_summary.json`
- 想让前端看到最新阶段结果文件

同步命令：

```bash
python3 "VidAudit/scripts/build_frontend_assets.py"
```

同步完成后，前端消费目录是：

- `VidAudit/audit-web-astro/public/reports/`

## 服务运行方式

启动本地服务：

```bash
python3 "VidAudit/serve_settings.py"
```

默认端口：

- `4100`

服务启动后会暴露：
- 静态前端
- `/reports/*`
- `/model-settings.json`
- `/api/analyze`
- `/api/analyze-text`
- `/api/tasks/*`

接口里的封面模式规则：
- `POST /api/analyze`：可传 `cover_mode`
- `POST /api/analyze-text`：可传 `cover_mode`
- 不传时默认就是 `v10.5`
- 要回退时传 `v10`

## 测试运行方式

当前测试文件：

- `VidAudit/tests/test_score_v7.py`
- `VidAudit/tests/test_predictions_parse.py`
- `VidAudit/tests/test_benchmark_store.py`

实际 test case 数量：
- `test_score_v7.py`：10 个
- `test_predictions_parse.py`：4 个
- `test_benchmark_store.py`：8 个
- 合计：22 个

### A. 直接脚本方式（必须可跑）

```bash
python3 "VidAudit/tests/test_score_v7.py"
python3 "VidAudit/tests/test_predictions_parse.py"
python3 "VidAudit/tests/test_benchmark_store.py"
```

### B. pytest 方式（推荐）

```bash
python3 -m pytest "VidAudit/tests"
```

如果报：
- `No module named pytest`

先执行：

```bash
pip install -r "VidAudit/requirements.txt"
```

## 最小故障排查

### 1. prompt 加载失败怎么办

- 先看报错里缺的是哪个目录
- 再检查 `VidAudit/prompts/step-xx-xx-xxx/` 是否存在对应 `common.md` / `distiller.md`

### 2. `.report_summary.json` 没生成怎么办

- 先看终端是否已经写出 `report.md`
- 再看 `pipeline.py` 最后是否打印了 `report_summary 已写入`
- 如果没有，优先检查评分结果和 Step3 输出是否异常

### 3. stage result 文件不见了怎么办

- 先看 `VidAudit/docs/.sub_cache/`
- 再看 `pipeline_metrics.json` 里是否有对应阶段
- 有些阶段是条件触发的，比如 `step-03-07-highlight-calibration`

### 4. 前端页面看不到最新报告怎么办

- 先跑：

```bash
python3 "VidAudit/scripts/build_frontend_assets.py"
```

- 再确认 `VidAudit/audit-web-astro/public/reports/manifest.json` 已更新
- 如果是静态预览，必要时重新 `npm run build`

### 5. pytest 跑不起来怎么办

- 确认安装了 `pytest`
- 命令：

```bash
pip install -r "VidAudit/requirements.txt"
python3 -m pytest "VidAudit/tests"
```

### 6. 想确认自己是不是还在旧封面模式怎么办

- 先看启动命令里有没有显式传 `--cover-mode`
- 不传时默认就是 `v10.5`
- 运行后再看 `docs/.sub_cache/{vid}.report_summary.json` 里的 `cover_mode`
- 如果要回退，重新执行并显式传 `--cover-mode v10`

### 7. `serve_settings.py` 提示端口被占用怎么办

- 默认端口是 `4100`
- 如果启动时报 `Address already in use`，换一个端口重启

```bash
PORT=4101 python3 "VidAudit/serve_settings.py"
```

- 如果你本地长期占用了 `4100`，也可以固定改成自己常用端口，但不要改代码里的默认值。
