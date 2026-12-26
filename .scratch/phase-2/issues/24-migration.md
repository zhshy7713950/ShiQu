# 24｜从一期副本升级并继续阅读

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m6) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m6)

**M6 安全完成首次调用**　B1　｜　二期必交　｜　初估 1 人日

**直接依赖**　[一期 23](../../phase-1/issues/23-release.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

复制 M5 验收版资料库，保存迁移前统计和可恢复备份。通过手机操作或对外接口展示实际结果。

- [x] 连续启动两次，迁移只生效一次，AI 默认关闭，旧内容不入队。
- [x] 中途失败可在副本重试，旧版客户端登录、分页、搜索、收藏及已读均可用。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 迁移前后稳定 ID、状态计数与旧客户端操作验证。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V24](../../../docs/PHASE-2-ACCEPTANCE.md#v24)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（服务端 `1.0.1` / iOS Build `10`），Mac Python 3.13 隔离临时库 + 模拟时钟（`1798250000` / `1798731000`） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest -v server.test_api checks.test_m5 server.test_m6`；`.venv/bin/python -m checks.verify_m6`；`.venv/bin/python -m checks.verify_restore`。用一期 M5 结构副本（15 篇、2 收藏、1 已读、1 喜欢）先备份，再注入中途异常验证 DDL 事务回滚，重跑成功并连续启动两次。 |
| 自动化、演示与实机证据 | [evidence/m6-http.txt](../../../evidence/m6-http.txt)（`TestCard24Migration` 通过，`43/43 OK`）；[evidence/m6-demo.txt](../../../evidence/m6-demo.txt)（`V24_PASS: rollback=ok double_start_once=ok default_ai_off=ok legacy_client=ok`）；旧版接口登录、最新/推荐/热议分页、搜索、收藏、已读与状态更新均保持原 ID 与计数一致。 |
| 缺口、失败原因与复验 | 首轮 `test_idempotent_double_start_defaults_off_and_preserves_phase1_client` 发现 `server/app.py` 未把 `now=now` 传入 `migrate`，已修复并复验通过。未实测：真实 Z2S 线上副本升级演练与旧版签名真机客户端实操录像（留待集中验收）。 |
