# 36｜按需翻译长文并逐段对照

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m8) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m8)

**M8 中文阅读与速读**　B2　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[34](34-cache.md)、[35](35-titles.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

打开含标题、图片、代码和链接的长文，手动发起翻译。通过手机操作或对外接口展示实际结果。

- [x] 按段显示已完成部分，中文、原文、双语切换不改变段落顺序，保留图片位置、链接和代码。
- [x] 中段失败可续译且不重扣成功段，返回保留位置，偏好重开有效，离开再进可用缓存。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 三种模式和中断续译实机录像。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V36](../../../docs/PHASE-2-ACCEPTANCE.md#v36)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `16`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard36BilingualFullTranslate`，含 `test_async_full_translate_streams_segments_progressively_and_respects_force`）；`.venv/bin/python -m checks.verify_m8`；`testM8ChineseReadingAndSummary`。验证含标题、链接、图片、代码的长文块解析，代码与图片不外发，异步入队即时唤醒 worker、单段完成即落库供轮询逐段实时展示，点击「翻译全文」/「继续翻译」自动切回「双语对照」，第 3 段限流中断后保留 2/3 段，重置冷却后续译仅请求第 3 段不重扣，验证中文/原文/双语切换、重开 App 保留模式偏好与离线缓存续读。 |
| 自动化、演示与实机证据 | [evidence/m8-http.txt](../../../evidence/m8-http.txt)（58/58 OK）；[evidence/m8-demo.txt](../../../evidence/m8-demo.txt)（`V36_PASS: code_link_img_order=ok partial_resume_no_double_charge=ok`）；[evidence/m8-ui-recheck.txt](../../../evidence/m8-ui-recheck.txt)（M6/M7/M8 共 3/3 通过；`testM8ChineseReadingAndSummary` 55.111s，含自动切回双语对照、第 0 段提前渲染、`M8-Partial-Resume` / `M8-Bilingual-Reader` / `M8-Offline-Detail` 附件）。 |
| 缺口、失败原因与复验 | 初次复验因嵌套 `ScrollView(.horizontal)` 与父级 `.accessibilityIdentifier("body")` 覆盖子元素 identifier 导致定位失败；已改为直接竖向 `Text`/`HStack` 渲染并按 label 定位后 2/2 复验通过。未实测：物理 iPhone 真机录像与真实模型长文分段译文。 |
