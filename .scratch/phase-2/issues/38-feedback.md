# 38｜反馈错误并安全重新生成

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m8) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m8)

**M8 中文阅读与速读**　B2、B3、B4、B5　｜　二期必交　｜　初估 0.5 人日

**直接依赖**　[36](36-bilingual.md)、[37](37-summary.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

在阅读页反馈翻译或摘要问题并重新生成。通过手机操作或对外接口展示实际结果。

- [x] 反馈只存 NAS，记录条目与结果版本，能查看并清除。不同反馈类型可复用此入口。
- [x] 重新生成先查额度，失败保留旧结果，关闭 AI 仍能反馈，禁止把反馈原文送给第三方。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 本地记录、清除结果和脱敏出站字段。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V38](../../../docs/PHASE-2-ACCEPTANCE.md#v38)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `16`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard38FeedbackAndSafeRegen`）；`.venv/bin/python -m checks.verify_m8`；`testM8ChineseReadingAndSummary`。验证 AI 关闭时仍可提交/查看/单条删除/清空本地反馈（含可扩展 `score` 等对象类型），记录 `result_id` / 模型 / 哈希版本，预检预算不足（402）与关闭 AI（409）零出站保留旧结果，安全重新生成出站请求体断言绝不包含反馈备注原文。 |
| 自动化、演示与实机证据 | [evidence/m8-http.txt](../../../evidence/m8-http.txt)（57/57 OK）；[evidence/m8-demo.txt](../../../evidence/m8-demo.txt)（`V38_PASS: local_feedback_ai_off=ok regen_no_leak=ok`）；[evidence/m8-ui-recheck.txt](../../../evidence/m8-ui-recheck.txt)（`testM8ChineseReadingAndSummary` 含 `M8-Feedback-Sheet` 附件通过）。 |
| 缺口、失败原因与复验 | 无未解决自动化失败。未实测：物理 iPhone 真机操作与真实平台出站抓包复核。 |
