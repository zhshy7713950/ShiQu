# 35｜新外文标题和短摘录自动汉化

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m8) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m8)

**M8 中文阅读与速读**　B2　｜　二期必交　｜　初估 1 人日

**直接依赖**　[31](31-providers.md)、[32](32-controls.md)、[34](34-cache.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

混合导入中文、外文、重复、仅标题和受限条目。通过手机操作或对外接口展示实际结果。

- [x] 仅对启用后新增且允许处理的外文标题与短摘录自动处理，中文优先，显示译标及原文入口。
- [x] 额度耗尽或超时立即展示原文，刷新不重复调用，开启 AI 不批量回填旧库。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 混合信息流前后截图与实际请求清单。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V35](../../../docs/PHASE-2-ACCEPTANCE.md#v35)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `16`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard35AutoTitleTranslate`）；`.venv/bin/python -m checks.verify_m8`；`testM8ChineseReadingAndSummary`。混合导入中文、外文（含摘录/仅标题）及受限来源（`allow_ai=0`），确认开启 AI 不回填 15 篇旧库，仅新入库且允许的外文条目入队一次，重复刷新零新增调用，卡片显示黄色「译」标及「看原文/看译文」切换。 |
| 自动化、演示与实机证据 | [evidence/m8-http.txt](../../../evidence/m8-http.txt)（57/57 OK）；[evidence/m8-demo.txt](../../../evidence/m8-demo.txt)（`V35_PASS: mixed_feed_auto_translate=ok chinese_skipped=ok no_dup=ok`）；[evidence/m8-ui-recheck.txt](../../../evidence/m8-ui-recheck.txt)（`testM8ChineseReadingAndSummary` 含 `M8-Mixed-Card` 截图附件通过）。 |
| 缺口、失败原因与复验 | 无未解决自动化失败。未实测：真实平台外文译文质量、真实额度耗尽与物理 iPhone 真机录屏。 |
