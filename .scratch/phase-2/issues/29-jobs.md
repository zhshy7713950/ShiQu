# 29｜跨重启继续处理任务

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m7) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m7)

**M7 自动切换与任务中心**　B1　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[28](28-first-run.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

给同一篇文章连续提交同一任务，再排入不同的后台任务。通过手机操作或对外接口展示实际结果。

- [x] 同一输入只执行一次，并发上限 1。新交互请求在当前任务结束后优先，阅读和采集不等模型。
- [x] 排队和运行中分别重启，安全任务恢复，计费不明的任务进入待核账，尝试计数持久化。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 队列状态时间线、实际出站次数和重启记录。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V29](../../../docs/PHASE-2-ACCEPTANCE.md#v29)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `12`），Mac Python 3.13 + SQLite WAL 隔离目录 + 模拟平台 `ai_transport` |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard29Jobs`）；`.venv/bin/python -m checks.verify_m7`。验证 `m7_v1` 事务回滚与幂等迁移、重复入队去重、单实例并发上限 1、慢模型期间 `/v1/posts` 非阻塞返回、交互任务插队优先、排队与运行中重启恢复（免费任务保留 `attempts` 恢复排队，付费计费不明转 `pending_reconcile` 且不重发）。 |
| 自动化、演示与实机证据 | [evidence/m7-http.txt](../../../evidence/m7-http.txt)（50/50 OK）；[evidence/m7-demo.txt](../../../evidence/m7-demo.txt)（`V29_PASS: dedupe=ok interactive_first=ok single_concurrency=ok restart_recovery=ok`）。 |
| 缺口、失败原因与复验 | 无自动化失败。未实测：Z2S NAS 容器真实重启演练与物理 iPhone 并行读文章延迟实测。 |
