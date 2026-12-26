# 33｜在任务中心暂停与排查

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m7) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m7)

**M7 自动切换与任务中心**　B1　｜　二期必交　｜　初估 1 人日

**直接依赖**　[29](29-jobs.md)、[32](32-controls.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

建立等待、执行、完成、失败、取消和待核账任务。通过手机操作或对外接口展示实际结果。

- [x] 手机查看按状态统计、实际模型、分段进度与失败原因，暂停后台后主动请求仍可处理。
- [x] 取消等待项，恢复后台，批量重试只处理安全可重试项，待核账项不能直接重发。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 任务中心录屏与重启后的任务清单。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V33](../../../docs/PHASE-2-ACCEPTANCE.md#v33)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `12`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard33TaskCenter`）；`.venv/bin/python -m checks.verify_m7`；`bash checks/ui.sh 56236763-272E-4BFD-815B-DF3F8DC23799`（`testM7RoutingControlsAndTaskCenter`）。预置等待、运行中、完成、安全失败、安全拒绝失败、取消、待核账样本，验证 6 类状态统计、暂停后台后主动交互优先完成、取消等待项、恢复后台、批量重试仅处理安全失败项并跳过待核账与安全拒绝项、待核账单独重试返回 409。 |
| 自动化、演示与实机证据 | [evidence/m7-http.txt](../../../evidence/m7-http.txt)（50/50 OK）；[evidence/m7-demo.txt](../../../evidence/m7-demo.txt)（`V33_PASS: pause_cancel_retry_safe=ok pending_blocked=ok`）；[evidence/m7-ui.txt](../../../evidence/m7-ui.txt)（`testM7RoutingControlsAndTaskCenter` 58.555s 通过，含 `M7-Task-Center` 截图附件）；[evidence/m7-ui-recheck.txt](../../../evidence/m7-ui-recheck.txt)（M6 复验通过，合计 18/18 通过）。 |
| 缺口、失败原因与复验 | 无自动化失败。未实测：物理 iPhone 真机操作录屏与 Z2S 重启后任务清单人工核对。 |
