# 28｜受控完成一次标题翻译

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m6) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m6)

**M6 安全完成首次调用**　B1、B2　｜　二期必交　｜　初估 1 人日

**直接依赖**　[26](26-secrets.md)、[27](27-ledger.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

从手机选择一条获准公开标题，经模拟平台完成请求并显示译文、来源和用量。通过手机操作或对外接口展示实际结果。

- [x] 关闭 AI、缺权限或预算不符时无出站请求，开启后仅发送必要文本，结果关联原文章。
- [x] 超时仍能打开原文，历史、喜欢、账号与 NAS 信息均不在请求中。仅用已核实免费配置做可选探测。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 完整路径验证、脱敏请求字段与用量凭证。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V28](../../../docs/PHASE-2-ACCEPTANCE.md#v28)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（服务端 `1.0.1` / iOS Build `10`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3）+ 模拟平台 `ai_transport` |
| 命令、样本与步骤 | `.venv/bin/python -m unittest -v server.test_m6.TestCard28FirstRun`；`.venv/bin/python -m checks.verify_m6`；`checks/ui.sh`。依次验证 AI 关闭（409）、来源 `allow_ai=False`（403）、免费外探测（403）、预算不符（402）零出站；开启后仅发送公开标题，译文绑定文章并在关闭 AI 后仍可读；超时转 `pending_reconcile` 且原文立即可读。 |
| 自动化、演示与实机证据 | [evidence/m6-http.txt](../../../evidence/m6-http.txt)（`TestCard28FirstRun` 通过）；[evidence/m6-demo.txt](../../../evidence/m6-demo.txt)（`V28_PASS: preflight_zero_outbound=ok minimal_payload=ok free_probe=ok timeout_fallback=ok`）；模拟器 UI 回归 [evidence/m6-ui.txt](../../../evidence/m6-ui.txt)（16/17 通过，含 `testM6AIManagementAndControlledTranslation` 44.691s 通过）及 [evidence/m6-ui-recheck.txt](../../../evidence/m6-ui-recheck.txt)（`testM4DarkModeAndDynamicType` 修正版本断言 `1.0.1` 后复验通过，合计 17/17 通过）。 |
| 缺口、失败原因与复验 | 首轮 UI 测试因 SwiftUI `Toggle` 整行点击未拨动开关导致 AI 仍关闭，已修正测试点击内部 `Switch` 并断言状态值为 `1` 后通过。未实测：真实免费平台可选探测与签名真机端录屏。 |
