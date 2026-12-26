# 31｜接通首批四类平台

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m7) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m7)

**M7 自动切换与任务中心**　B1　｜　二期必交　｜　初估 2 人日

**直接依赖**　[30](30-routing.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

逐平台核对官方协议、实际账号权益、允许的模型和额外推理费用，记录核实日期。通过手机操作或对外接口展示实际结果。

- [x] 智谱、商汤、火山和自定义兼容接口分别测试连接、生成、用量与错误映射，验证火山同 Key 两个 ID。
- [x] 不支持余额查询显示未知。仅已核实免费或另获授权的配置做真实请求，缺凭据逐项标待实测。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 四行接入矩阵、官方链接、真实调用凭证及失败原因。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V31](../../../docs/PHASE-2-ACCEPTANCE.md#v31)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `12`），Mac Python 3.13 + 官方文档核对（2026-12-26）+ 四类模拟协议适配 |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCard31Providers`）；`.venv/bin/python -m checks.verify_m7`。核对火山方舟（`ark.cn-beijing.volces.com/api/v3`，同 Key 支持 Model ID 与 `ep-` 接入点，仅用 `system`/`user`）、智谱 GLM（`open.bigmodel.cn/api/paas/v4`，错误码 1001-1004/1113/1211/1261/1301/1302/1303/1305）、商汤日日新（`token.sensenova.cn/v1` 及 `api.sensenova.cn/compatible-mode/v1`，错误码 16）、自定义 OpenAI 兼容协议；均验证 `supports_balance_query=false`、`balance_status=unknown` 及 `reasoning_tokens` 解析。 |
| 自动化、演示与实机证据 | [evidence/m7-http.txt](../../../evidence/m7-http.txt)（50/50 OK）；[evidence/m7-demo.txt](../../../evidence/m7-demo.txt)（`V31_PASS: four_provider_specs=ok balance_unknown=ok error_mapping=ok`）。接入矩阵见 [docs/PHASE-2-ACCEPTANCE.md](../../../docs/PHASE-2-ACCEPTANCE.md#m7-平台核验记录)。 |
| 缺口、失败原因与复验 | 未实测：本机环境无四类平台真实凭据及权益授权，真实平台连接、生成、账单与超额策略均逐项标 `待实测`（未伪造真实调用）。 |
