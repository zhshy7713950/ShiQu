# 18｜扩大到 20～30 个有效来源

[一期看板](../../../docs/TASKS.md) · [一期规格](../../../docs/PHASE-1.md) · [长期计划](../../../docs/ROADMAP.md) · [界面基线](../../../prototype/Shiqu-v3.html)

**交付行为（What to build）**　用可复用的订阅清单将六源扩到目标规模，国内和海外内容都能持续阅读。

**前置任务（Blocked by）**　[17 小批量验证国内外来源](17-pilot.md)

**范围**　A3、A4　｜　**状态**　ready-for-agent（待开发）　｜　**优先级**　一期必交

[来源验收记录与候选池](../../../docs/SOURCE-REGISTER.md)

**验收批次**　[M4 能长期跑](../../../docs/ACCEPTANCE.md) · 17～22 集中验收

## 开发验证

按一期计数规则复核配置导入、有效总数和每源两次采集结果。每次验证一个行为，记录可复现的启动与检查方式。只对本卡涉及的公开行为作断言。

## 开发自测与演示步骤

- [x] 每批约五个新增源，分批检查后再继续，最终 20～30 个独立有效来源，栏目、镜像不重复计数。
- [x] 逐源核对一篇原文和两次容器更新记录，失效源替换后重新计数，记录类别分布。
- [x] 在隔离配置重复导入清单不产生重复订阅，停用一源后其余仍按时刷新。

**交付证据**　可导入清单、逐源实测表、替换候选及失败原因。若仍不足 20 则继续补源。

## 验收记录

| 项目 | 填写内容 |
| --- | --- |
| 版本、设备、日期 | `0.4.0 (4)` · Mac（DoH 公网解析）/ Z2S 待复验 · 2026-12-25 |
| 启动与复验步骤 | `POST /v1/sources/import` 或 `python -m server import-sources --file catalog/sources.json`；验证 `.venv/bin/python -m checks.verify_catalog catalog/sources.json --doh` |
| 运行演示与实机结果 | [catalog/sources.json](../../../catalog/sources.json) 24 个独立域名（国内 12 + 海外 12；RSS×18 / Atom×3 / JSON API×3），24/24 两轮成功，重复导入 `added=0`，去重 `440/440` 唯一；停用 1 源后其余正常刷新。失败 5 源及 12 个备用源已登记至 [SOURCE-REGISTER.md](../../../docs/SOURCE-REGISTER.md) |
| 未实测项或失败复现 | Z2S 容器内原生 DNS 复验待上传 `.build/upload/shiqu/` 后执行 `python /shiqu/m4_verify.py`；游研社（HTTP 468）与 Raspberry Pi（HTTP 403）原文直连防抓但 RSS 含全文，待 App 内复核 |
| 接口自动化报告 | [evidence/m4-catalog.txt](../../../evidence/m4-catalog.txt) · [evidence/m4-http.txt](../../../evidence/m4-http.txt)（31/31 OK） |
| 集中验收结论 | 待整批验收 |

开发者自测并记录证据，涉及接口的行为由自动化验证。本卡自测通过后可继续 M4 内已解除依赖的任务，无需逐卡等待用户确认。
