# 37｜卡片摘要和详情速读

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m8) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m8)

**M8 中文阅读与速读**　B3　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[34](34-cache.md)、[35](35-titles.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

从候选集提供完整长文、只有摘录、短帖及信息不足样本。通过手机操作或对外接口展示实际结果。

- [x] 尽量一次生成 40～80 字短摘要和 3～5 个可折叠要点，显示依据、模型和时间。候选由 39 接入。
- [x] 仅摘录明确标注，短帖保留原帖，缺内容不补写。抽查人名、数字、否定和不确定性。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 原文与双层摘要对照、错误清单和调用次数。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V37](../../../docs/PHASE-2-ACCEPTANCE.md#v37)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `16`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard37DualLayerSummary`）；`.venv/bin/python -m checks.verify_m8`；`testM8ChineseReadingAndSummary`。覆盖全文（单次调用返回短摘要 + 3～5 区分事实/观点/推测要点）、仅摘录（显式 `基于摘录` 标注）、短帖（零调用保留原帖）、内容不足（零调用不补写）及异步 `summary` 队列任务。 |
| 自动化、演示与实机证据 | [evidence/m8-http.txt](../../../evidence/m8-http.txt)（57/57 OK）；[evidence/m8-demo.txt](../../../evidence/m8-demo.txt)（`V37_PASS: dual_layer_single_call=ok excerpt_short_insufficient=ok`）；[evidence/m8-ui-recheck.txt](../../../evidence/m8-ui-recheck.txt)（`testM8ChineseReadingAndSummary` 含 `M8-Excerpt-Summary` 附件通过）。 |
| 缺口、失败原因与复验 | 初次 UI 样本正文较短被本地规则判为 `short_post`（符合保护短帖预期），补充完整长文样本后验证通过。未实测：真实模型双层摘要人工事实抽查（人名/数字/否定/不确定性）与候选 39 接入。 |
