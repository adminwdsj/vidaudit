# 任务去重、停止和删除

## 背景

用户反馈：同一个分析任务可以重复提交；任务一旦开始后无法停止；最近任务列表里也缺少删除任务记录的入口。

## 改动

### 后端

- `serve_settings.py`
  - 任务状态新增 `cancelled`。
  - 新增任务取消标记 `cancel_requested`。
  - 新增提交去重逻辑：
    - YouTube/视频链接按 `vid` 复用已有 `queued` / `running` / `retry_scheduled` 任务。
    - 文本、文档、本地视频转写后按文本内容 `sha256` 指纹复用已有活动任务。
  - 新增 `POST /api/tasks/{task_id}/cancel`：
    - 排队/等待重试任务直接进入 `cancelled`。
    - 运行中任务标记为取消，在进度回调或同步前检查并退出，避免强杀线程破坏缓存。
  - 新增 `DELETE /api/tasks/{task_id}`：
    - 从最近任务记录中删除任务。
    - 如果删除时任务仍在排队/运行/等待重试，会先标记取消再移除记录。
  - 自动重试调度器会跳过已取消任务。
  - Pipeline 执行前、入库后、Pipeline 完成后同步前均检查取消状态。

### 前端

- `audit-web-astro/src/lib/api.ts`
  - 新增 `TaskSubmitResponse`，提交接口返回 `reused`。
  - 新增 `cancelTask()` 和 `deleteTask()`。
- `audit-web-astro/src/lib/report-types.ts`
  - `TaskRecord.status` 增加 `retry_scheduled` / `cancelled` 类型。
- `audit-web-astro/src/lib/task-guidance.ts`
  - 增加已停止任务的标题、说明、脚注和视觉语气。
- `audit-web-astro/src/islands/TaskDrawer.svelte`
  - 最近任务卡片增加“停止”和“删除”按钮。
  - 重复提交时显示“已复用已有任务”的提示。
  - `cancelled` 显示为“已停止”。

## 验证

本地：

- `python3 -m py_compile serve_settings.py` 通过。
- `ReadLints` 检查本次修改文件，无新增 lint 错误。
- `cd audit-web-astro && npm run build` 通过。

服务器 `macminim4`：

- 已同步修改文件并执行 `npm run build` 通过。
- 已重启 `com.vidaudit.server`。
- 接口实测：
  - 第一次提交 `03l9CwaW21s` 返回新任务。
  - 第二次提交同一视频返回同一个 `task_id`，且 `reused=true`。
  - `POST /api/tasks/{id}/cancel` 返回 `status=cancelled`。
  - `DELETE /api/tasks/{id}` 返回 `ok=true`。

## 注意

运行中的任务采用“安全停止”策略，不强杀 Python 线程。若当前已经进入一次较长的外部模型请求，需要等待该请求返回或超时后，任务才会彻底退出；但它不会再继续进入后续同步与完成展示。
