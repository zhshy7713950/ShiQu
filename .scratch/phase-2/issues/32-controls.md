# 32｜从手机控制调度和总开关

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m7) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m7)

**M7 自动切换与任务中心**　B1　｜　二期必交　｜　初估 1 人日

**直接依赖**　[30](30-routing.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

为翻译、摘要、评分、评论、事件和精选分别指定主备顺序、自动、禁切或关闭。通过手机操作或对外接口展示实际结果。

- [x] 修改优先级后下一次调用符合选择，显示当前配置、限额、用量、冷却与切换原因。
- [x] 总开关关闭后排队、重试、定时及探测均不新发请求，保留缓存。免费耗尽只提示，明确同意后才可在预算内付费。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 手机设置录屏和各开关对应出站计数。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V32](../../../docs/PHASE-2-ACCEPTANCE.md#v32)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `12`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard32Controls`）；`.venv/bin/python -m checks.verify_m7`；`bash checks/ui.sh 56236763-272E-4BFD-815B-DF3F8DC23799`（`testM7RoutingControlsAndTaskCenter`）。验证 6 功能策略（自动/指定主备/禁切/关闭）、改优先级即时生效、总开关关闭后队列/探测零出站且旧结果可读、免费耗尽提示且二次确认开启付费授权后才在预算内调用。 |
| 自动化、演示与实机证据 | [evidence/m7-http.txt](../../../evidence/m7-http.txt)（50/50 OK）；[evidence/m7-demo.txt](../../../evidence/m7-demo.txt)（`V32_PASS: policy_control=ok master_switch_zero_outbound=ok`）；[evidence/m7-ui.txt](../../../evidence/m7-ui.txt)（`testM7RoutingControlsAndTaskCenter` 58.555s 通过，含 `M7-Policies`/`M7-Health-Switches` 截图附件）；[evidence/m7-ui-recheck.txt](../../../evidence/m7-ui-recheck.txt)（`testM6AIManagementAndControlledTranslation` 修正 `scrollTo(bindBtn)` 后复验通过，合计 18/18 通过）。 |
| 缺口、失败原因与复验 | 首轮 UI 回归中 `testM6AIManagementAndControlledTranslation` 因新增余额提示行将 `ai-add-binding` 顶出首屏，补 `scrollTo(bindBtn)` 后复验通过。未实测：物理 iPhone 真机手操与视频录屏。 |
