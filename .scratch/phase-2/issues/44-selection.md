# 44｜生成可解释的每日选单

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m10) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m10)

**M10 A 版每日精选**　B7　｜　二期必交　｜　初估 1 人日

**直接依赖**　[39](39-quality.md)、[43](43-events.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

用跨 24 与 48 小时、重复、屏蔽、同源和少量内容的候选测试。通过手机操作或对外接口展示实际结果。

- [x] 优先 24 小时，不足放宽至 48 小时，最多 10 篇，同源至多 2 篇，同主题原则上至多 3 篇，同事件 1 条。
- [x] 已入选的稳定条目不重复，质量不足时少选，空集有解释。每篇一句理由，可本地生成。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 候选表、入选与排除依据、主题和来源统计。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V44](../../../docs/PHASE-2-ACCEPTANCE.md#v44)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `18`），Mac + iPhone 17 模拟器 `56236763-272E-4BFD-815B-DF3F8DC23799` |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestM10MigrationAndCapabilities`、`TestCard44ExplainableSelection`）；`.venv/bin/python -m checks.verify_m10`（`V44_PASS`）。使用跨 24h/48h、同源超限、同主题超限、同事件聚合、推广/低质/缺正文、已屏蔽频道、往期已发布及 `allow_ai=0` 受限来源样本，验证优先 24h、不足放宽 48h、最多 10 篇与各类上限、质量不足少选、空集解释、单次批量公开发送生成入选理由及本地规则回退。 |
| 自动化、演示与实机证据 | [evidence/m10-http.txt](../../../evidence/m10-http.txt)（69/69 OK）；[evidence/m10-demo.txt](../../../evidence/m10-demo.txt)（`V44_PASS: window=48h selected=7 excluded={'already_published': 0, 'source_cap': 1, 'topic_cap': 1, 'same_event': 1, 'below_quality': 1, 'hidden_topic': 1} batched_ai_calls=1` / `M10_DRILL_OK`）；[evidence/m10-ui.txt](../../../evidence/m10-ui.txt)（22/22 通过，含 `testM10DailyEditionAndFallback` 空刊解释与理由展示）。 |
| 缺口、失败原因与复验 | 首轮 UI 全量发现 `testSource` 空库切换 `ProgressView` 卡住问题，已由 iOS 侧修复并在 22/22 全量复验通过。未实测：物理 iPhone 真机操作/录屏、Z2S NAS 实机部署与定时出刊观察、真实 AI 模型理由质量抽查待实测。批次结论待集中验收。 |
