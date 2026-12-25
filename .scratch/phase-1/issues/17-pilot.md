# 17｜小批量验证国内外来源

[一期看板](../../../docs/TASKS.md) · [一期规格](../../../docs/PHASE-1.md) · [长期计划](../../../docs/ROADMAP.md) · [界面基线](../../../prototype/Shiqu-v3.html)

**交付行为（What to build）**　先在 Z2S 接入 6 个独立来源，发现不可用或只返回摘要的站点。

**前置任务（Blocked by）**　[05 在 Z2S 上重建后继续阅读](05-z2s.md)、[07 阅读清爽正文与原文回退](07-body.md)、[08 同一篇文章只刷到一次](08-dedup.md)、[09 从手机管理订阅与故障](09-sources.md)、[15 接入真实论坛讨论](15-discussion.md)

**范围**　A3、A5　｜　**状态**　ready-for-agent（待开发）　｜　**优先级**　一期必交

[来源验收记录与候选池](../../../docs/SOURCE-REGISTER.md)

**验收批次**　[M4 能长期跑](../../../docs/ACCEPTANCE.md) · 17～22 集中验收

## 开发验证

用来源登记表核对独立计数和逐源采集、阅读、原站返回。每次验证一个行为，记录可复现的启动与检查方式。只对本卡涉及的公开行为作断言。

## 开发自测与演示步骤

- [x] 国内和海外均有来源，涵盖论坛、文章、项目和见闻；验证 RSS、Atom 及至少一种获准的社区接口。
- [x] 每源两轮成功，至少一条可读样本；登记许可、类型、语言、直连或分流、失败和替代记录。
- [x] 从手机随机抽三篇，链接可回原站，重复转载不会产生双卡。

**交付证据**　首批六源登记表及失败清单。慢更源无新增但有效响应可计一次成功。

## 验收记录

| 项目 | 填写内容 |
| --- | --- |
| 版本、设备、日期 | `0.4.0 (4)` · Mac（DoH 公网解析）/ Z2S 待复验 · 2026-12-25 |
| 启动与复验步骤 | `.venv/bin/python -m checks.verify_catalog catalog/pilot-6.json --doh` |
| 运行演示与实机结果 | [pilot-6.json](../../../catalog/pilot-6.json) 6/6 两轮成功（国内 3 + 海外 3，RSS 2.0 / Atom 1.0 / V2EX JSON / HN Algolia JSON），6/6 原文 HTTP 200，跨源去重 87/87 唯一，暂停单源其余正常；登记见 [SOURCE-REGISTER.md](../../../docs/SOURCE-REGISTER.md) |
| 未实测项或失败复现 | Z2S 容器内原生 DNS 双轮及实体 iPhone 抽查回链待实测（暂不计入最终 Z2S 有效数） |
| 接口自动化报告 | [evidence/m4-pilot.txt](../../../evidence/m4-pilot.txt) · [evidence/m4-http.txt](../../../evidence/m4-http.txt)（31/31 OK） |
| 集中验收结论 | 待整批验收 |

开发者自测并记录证据，涉及接口的行为由自动化验证。本卡自测通过后可继续 M4 内已解除依赖的任务，无需逐卡等待用户确认。
