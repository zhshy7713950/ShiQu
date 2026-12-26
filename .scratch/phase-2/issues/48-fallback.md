# 48｜整条阅读链路降级与恢复

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m10) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m10)

**M10 A 版每日精选**　B1、B2、B3、B4、B5、B6、B7　｜　二期必交　｜　初估 1 人日

**直接依赖**　[47](47-archive.md)、[42](42-discussion.md)、[32](32-controls.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

分别关闭 AI、模拟平台超时、免费资源用尽和预算达到上限。通过手机操作或对外接口展示实际结果。

- [x] 原文、搜索、采集、收藏、缓存译文可用。评分和精选回退本地，原评论和已聚合内容可读。
- [x] 关闭后无新调用，在途结果正常核账，恢复不补刷历史或重排已发布刊物。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 四类故障与功能矩阵、出站计数及恢复录像。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V48](../../../docs/PHASE-2-ACCEPTANCE.md#v48)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `18`），Mac + iPhone 17 模拟器 `56236763-272E-4BFD-815B-DF3F8DC23799` |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard48DegradationAndRecovery`）；`.venv/bin/python -m checks.verify_m10`（`V48_PASS`）；`./checks/ui.sh 56236763-272E-4BFD-815B-DF3F8DC23799`（`testM10DailyEditionAndFallback` 降级场景）。逐一验证关闭 AI、平台超时、免费资源耗尽与月预算到顶四类故障下原文/搜索/收藏/缓存译文/原评论/已有事件聚合均可用，评分与每日精选回退本地规则，关闭后各入口零出站调用且在途账本正常核账，恢复开启刷新 `ai_enabled_at` 不批量补刷历史且不重排已发布刊物。 |
| 自动化、演示与实机证据 | [evidence/m10-http.txt](../../../evidence/m10-http.txt)（69/69 OK）；[evidence/m10-demo.txt](../../../evidence/m10-demo.txt)（`V48_PASS: ai_off_0calls=ok inflight_settled=ok timeout=ok free_exhausted=ok budget_cap=ok` / `M10_DRILL_OK`）；[evidence/m10-ui.txt](../../../evidence/m10-ui.txt)（22/22 通过，含 `M10-Edition-Fallback` 截图附件）。 |
| 缺口、失败原因与复验 | 首轮 UI 全量发现 `testSource` 空库切换 `ProgressView` 卡住问题，已修复并在 22/22 全量复验通过。未实测：物理 iPhone 真机操作/录屏、Z2S NAS 实机部署与定时出刊观察、真实 AI 模型理由质量抽查待实测。批次结论待集中验收。 |
