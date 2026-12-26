# 40｜解释推荐并稳定翻页

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m9) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m9)

**M9 推荐、讨论与事件**　B4　｜　二期必交　｜　初估 1 人日

**直接依赖**　[39](39-quality.md)、[38](38-feedback.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

同批样本对比一期推荐、二期推荐、最新和热议。通过手机操作或对外接口展示实际结果。

- [x] 推荐解释具体依据，卡片最多两个标签，详情可查评分并纠错。低分仍可从最新或搜索进入。
- [x] 翻页中新增评分不重不漏，刷新才切换新顺序，屏蔽偏好有效，最新时间和热议信号不变。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 同批排序、页间 ID 和标签截图。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V40](../../../docs/PHASE-2-ACCEPTANCE.md#v40)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `17`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard40ExplainableRecommendAndPaging`）；`.venv/bin/python -m checks.verify_m9`（`V40_COMPARE` / `V40_PASS`）；`testM9RecommendDiscussionAndEvents`。验证 4 段快照游标冻结排序，翻页中途写入高分/低分不重不漏，刷新后切换新顺序，卡片最多 2 个标签、低分在 `latest`/`search` 可达、屏蔽偏好与热议信号不变。 |
| 自动化、演示与实机证据 | [evidence/m9-http.txt](../../../evidence/m9-http.txt)（62/62 OK）；[evidence/m9-demo.txt](../../../evidence/m9-demo.txt)（`V40_PASS: page1=[1, 2, 3, 7, 6, 9, 10, 11, 12, 13] page2=[14, 15, 16, 4] overlap=0 promo_in_search=ok`）；[evidence/m9-ui-recheck.txt](../../../evidence/m9-ui-recheck.txt)（含 `M9-Recommend-Card` / `M9-Detail-Score` 附件通过）。 |
| 缺口、失败原因与复验 | 首次 UI 测试因 `detail-score-card` 缺少 `.accessibilityElement(children: .contain)` 导致子按钮标识不可见，已修复并按原型将评分卡移至正文下方后复验通过。未实测：物理 iPhone 真机操作与真实 Z2S NAS 部署。 |
