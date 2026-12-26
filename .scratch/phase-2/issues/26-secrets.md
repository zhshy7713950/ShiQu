# 26｜安全录入与恢复平台密钥

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m6) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m6)

**M6 安全完成首次调用**　B1　｜　二期必交　｜　初估 1 人日

**直接依赖**　[25](25-profiles.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

使用合成标记密钥演练 HTTPS 录入、替换、删除和隔离恢复。通过手机操作或对外接口展示实际结果。

- [x] 手机不持久化，返回值、日志、错误和备份均无明文，解密材料独立于资料库。
- [x] 无解密材料时禁止调用，仍能读文章和旧结果，重新录入可恢复。撤销设备不能再管理。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 脱敏检查报告与两种恢复路径。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V26](../../../docs/PHASE-2-ACCEPTANCE.md#v26)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（服务端 `1.0.1` / iOS Build `10`），Mac Python 3.13 隔离临时库与独立密钥文件（仅合成标记密钥） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest -v server.test_m6.TestCard26Secrets`；`.venv/bin/python -m checks.verify_m6`。采用标准库零依赖 Encrypt-then-MAC（`HMAC-SHA256` 派生加密/认证密钥 + 独立 AAD 绑定），主密钥文件与 `reader.sqlite` 分离且不入备份包；验证无主密钥时禁止调用但可读文章和旧译文、回放原主密钥恢复、重录新密钥恢复，及撤销设备 401。 |
| 自动化、演示与实机证据 | [evidence/m6-http.txt](../../../evidence/m6-http.txt)（`TestCard26Secrets` 通过）；[evidence/m6-demo.txt](../../../evidence/m6-demo.txt)（`V26_PASS: zero_plaintext=ok key_separate=ok missing_key_readable=ok both_recoveries=ok revoked_401=ok`）；iOS `KeyFormSheet` 使用 `SecureField`，提交和消失时清空，未写入 `UserDefaults`/`Keychain`/磁盘。 |
| 缺口、失败原因与复验 | 首轮 `TestCard26Secrets` 捕获 `_decrypt_secret` 在联表查询行读取 `row["id"]` 的键名问题（应兼容 `key_id`），已修复并复验通过。未实测：真实 NAS HTTPS 证书链路与生产主密钥备份保管流程。 |
