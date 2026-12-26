# 43｜比较同事件报道并手动拆分

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m9) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m9)

**M9 推荐、讨论与事件**　B6　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[34](34-cache.md)、[40](40-ranking.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

准备同链接、多链接同事件、同主题不同事件及新进展样本。通过手机操作或对外接口展示实际结果。

- [x] 先按链接去重，再用 72 小时候选和必要的 AI 判断。推荐折叠并可查看观点、原文和讨论，最新逐篇展示。
- [x] 收藏具体报道后拆分并重跑，纠正保持有效，原 ID、已读和收藏不变。关闭 AI 只保留已有聚合与确定性去重。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 聚合前后 ID 表、误合并与漏合并记录、拆分录像。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V43](../../../docs/PHASE-2-ACCEPTANCE.md#v43)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `17`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard43EventClusteringAndSplit`）；`.venv/bin/python -m checks.verify_m9`（`V43_CLUSTERS` / `V43_PASS`）；`testM9RecommendDiscussionAndEvents`。覆盖同链接去重、72h 不同链接同事件 AI 聚合、同主题不同事件不合并、推荐折叠而最新逐篇展示、收藏后拆分并重跑不重组且 ID/已读/收藏不变、关闭 AI 保留已有聚合与确定性去重。 |
| 自动化、演示与实机证据 | [evidence/m9-http.txt](../../../evidence/m9-http.txt)（62/62 OK）；[evidence/m9-demo.txt](../../../evidence/m9-demo.txt)（`V43_CLUSTERS: before=[(2, 'ai', [3, 7]), (1, 'deterministic', [1, 8])] after_split_and_aicoff=[(1, 'deterministic', [1, 8])]`）；[evidence/m9-ui-recheck.txt](../../../evidence/m9-ui-recheck.txt)（含 `M9-Event-Cluster` / `M9-After-Split` 附件通过）。 |
| 缺口、失败原因与复验 | 首次 UI 测试因 `event-member-62` 缺少 `.accessibilityElement(children: .contain)` 导致收藏按钮标识被覆盖，已修复并复验通过。未实测：物理 iPhone 真机操作与录屏、真实 AI 模型对多源同事件的误合并/漏合并实测统计。 |
