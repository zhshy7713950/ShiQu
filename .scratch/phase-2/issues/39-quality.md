# 39｜筛选候选并校准评分

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m9) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m9)

**M9 推荐、讨论与事件**　B4、B3　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[34](34-cache.md)、[37](37-summary.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

从一期试读记录抽取长文、论坛、工具、转载、推广和缺文样本，提前写下人工判断。通过手机操作或对外接口展示实际结果。

- [x] 本地去重初筛，候选再生成摘要和分项评分。验证权重总和 100、分档边界和证据不足状态。
- [x] 关闭 AI 仍能按本地规则筛选。短帖不因篇幅自动判低分，保留规则版本，记录与人工分歧。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 同批样本人工与机器评分对照及摘要调用节省量。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V39](../../../docs/PHASE-2-ACCEPTANCE.md#v39)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `17`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard39QualityAndScoring`）；`.venv/bin/python -m checks.verify_m9`（`V39_CAL`）。覆盖长文、短论坛帖、工具、转载、推广、重复 URL 与无文占位 7 条样本，验证权重总和 100、分档边界、证据不足返回 `None`（不判 0 分）、AI 关闭回退本地规则、候选初筛节省 4 次摘要调用及规则版本 `score_v1`。 |
| 自动化、演示与实机证据 | [evidence/m9-http.txt](../../../evidence/m9-http.txt)（62/62 OK）；[evidence/m9-demo.txt](../../../evidence/m9-demo.txt)（`V39_PASS: saved_summary_calls=4 ai_scored=3 disagreements=0 rule=score_v1`）；[evidence/m9-ui-recheck.txt](../../../evidence/m9-ui-recheck.txt)（详情评分展开与纠错入口通过）。 |
| 缺口、失败原因与复验 | 初次 `test_m9` 发现演示库自带旧 `blocks` 影响短文样本，已在用例中清空旧 `blocks` 后复验通过。未实测：物理 iPhone 真机操作、真实 Z2S NAS 部署、真实 AI 模型评分质量抽查与一期真实样本人工校准。 |
