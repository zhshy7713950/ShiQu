# 34｜复用结果并识别原文变化

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m8) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m8)

**M8 中文阅读与速读**　B1、B2、B3　｜　二期必交　｜　初估 1 人日

**直接依赖**　[29](29-jobs.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

固定内容版本、任务、语言、模型和生成规则，换 Key 后重复请求。通过手机操作或对外接口展示实际结果。

- [x] 相同结果零新增调用，改默认模型仍可阅读旧结果，手动重新生成按新模型记账。
- [x] 输入变化标旧并按需生成，翻译与摘要隔离。刷新失败保留旧版本及时间，不覆盖收藏。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 请求次数矩阵及缓存版本切换截图。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V34](../../../docs/PHASE-2-ACCEPTANCE.md#v34)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `16`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard34CacheAndStale`）；`.venv/bin/python -m checks.verify_m8`；`bash checks/ui.sh 56236763-272E-4BFD-815B-DF3F8DC23799`（全量 19/20 + 复验 2/2）。验证 `m8_v1` 幂等迁移、换 Key 零调用缓存复用、改默认模型仍读旧结果、手动 `force=True` 按新模型记账、失败保留旧版本/时间与收藏、仅改正文时标题译文保持 fresh 而摘要标旧。 |
| 自动化、演示与实机证据 | [evidence/m8-http.txt](../../../evidence/m8-http.txt)（57/57 OK）；[evidence/m8-demo.txt](../../../evidence/m8-demo.txt)（`V34_PASS: key_swap_cache=ok model_swap_cache=ok force_new_model=ok`）；[evidence/m8-ui.txt](../../../evidence/m8-ui.txt) + [evidence/m8-ui-recheck.txt](../../../evidence/m8-ui-recheck.txt)（合计 20/20 通过）。 |
| 缺口、失败原因与复验 | 无未解决自动化失败。未实测：真实模型平台调用账单与物理 iPhone 真机操作录屏。 |
