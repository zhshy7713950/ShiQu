# 25｜管理平台、Key 与多个模型 ID

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m6) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m6)

**M6 安全完成首次调用**　B1　｜　二期必交　｜　初估 1 人日

**直接依赖**　[24](24-migration.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

在我的 → AI 管理建立四类平台、两个模拟 Key 和多个模型关联。通过手机操作或对外接口展示实际结果。

- [x] 给同一 Key 添加两个 Model ID 和一个 ep 接入点，再把同一模型关联第二个 Key。
- [x] 修改优先级、停用关联、删除 Key 后其他独立关联不变，重名与空 ID 有提示。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 重启后脱敏配置和关联对照表。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V25](../../../docs/PHASE-2-ACCEPTANCE.md#v25)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（服务端 `1.0.1` / iOS Build `10`），Mac Python 3.13 隔离临时库 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest -v server.test_m6.TestCard25Profiles`；`.venv/bin/python -m checks.verify_m6`；`checks/ui.sh`。创建火山、智谱、商汤、OpenAI 兼容四类平台，在火山下建立 2 个模拟 Key、2 个 Model ID 和 1 个 `ep-` 接入点，交叉关联、修改优先级、停用关联并删除 Key 1，重启复核。 |
| 自动化、演示与实机证据 | [evidence/m6-http.txt](../../../evidence/m6-http.txt)（`TestCard25Profiles` 通过）；[evidence/m6-demo.txt](../../../evidence/m6-demo.txt)（`V25_PASS: providers=4 keys=2 models_and_ep=3 binding_isolation=ok validation=ok`）；iOS `我的 → AI 管理` 可完成平台、Key、模型与关联操作，重名/空值/跨平台关联均返回 400/409 中文提示。 |
| 缺口、失败原因与复验 | 未实测：真机 iPhone 界面手操与真实平台模型 ID/接入点清单（平台核验属 M7）。 |
