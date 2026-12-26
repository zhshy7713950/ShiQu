# 45｜按北京时间准时出刊并补发

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m10) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m10)

**M10 A 版每日精选**　B7　｜　二期必交　｜　初估 1 人日

**直接依赖**　[44](44-selection.md)、[33](33-center.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

模拟 06:30、06:45、07:00，跨日、重复启动和断电恢复。通过手机操作或对外接口展示实际结果。

- [x] 每天只有一份已发布版本，07:00 未完成则用本地规则标注出刊，顺序固定，恢复后只补译文与摘要。
- [x] 错过时间只补当天一次，不补历史，重复执行不重复入榜。生成失败时仍能读其他栏目。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 可控时钟轨迹、当期快照和重跑前后 ID。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V45](../../../docs/PHASE-2-ACCEPTANCE.md#v45)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `18`），Mac + iPhone 17 模拟器 `56236763-272E-4BFD-815B-DF3F8DC23799` |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard45ScheduleAndBackfill`）；`.venv/bin/python -m checks.verify_m10`（`V45_PASS`）。使用可控北京时间时钟依次模拟 06:15、06:30（preparing）、06:45（curating 超时）、07:00（本地规则准时出刊并固定 ID 与顺序）、重复触发/重启幂等、AI 恢复后 `POST /v1/editions/{date_key}/supplement` 仅补译文与摘要不改顺序，以及跨日断电至 09:30 仅补刊当天一次、不补前一日历史，同时确认其他栏目持续可读。 |
| 自动化、演示与实机证据 | [evidence/m10-http.txt](../../../evidence/m10-http.txt)（69/69 OK）；[evidence/m10-demo.txt](../../../evidence/m10-demo.txt)（`V45_PASS: id=1 local_fallback=ok idempotent=ok supplement=1t/1s backfill_today_only=ok` / `M10_DRILL_OK`）；[evidence/m10-ui.txt](../../../evidence/m10-ui.txt)（22/22 通过）。 |
| 缺口、失败原因与复验 | 首轮 UI 全量发现 `testSource` 空库切换 `ProgressView` 卡住问题，已修复并在 22/22 全量复验通过。未实测：物理 iPhone 真机操作/录屏、Z2S NAS 实机部署与定时出刊观察、真实 AI 模型理由质量抽查待实测。批次结论待集中验收。 |
