# 20｜弱网重开与恢复

[一期看板](../../../docs/TASKS.md) · [一期规格](../../../docs/PHASE-1.md) · [长期计划](../../../docs/ROADMAP.md) · [界面基线](../../../prototype/Shiqu-v3.html)

**交付行为（What to build）**　先显示当前账号最近一屏，NAS 暂不可达时仍能看到缓存和最后同步时间。

**前置任务（Blocked by）**　[02 连续刷帖与手动加载更新](02-paging.md)、[03 本地登录、退出与撤销设备](03-login.md)

**范围**　A2、A10　｜　**状态**　ready-for-agent（待开发）　｜　**优先级**　一期必交

**验收批次**　[M4 能长期跑](../../../docs/ACCEPTANCE.md) · 17～22 集中验收

## 开发验证

用首次断网、已有缓存断网、恢复、会话撤销四种情形检查。每次验证一个行为，记录可复现的启动与检查方式。只对本卡涉及的公开行为作断言。

## 开发自测与演示步骤

- [x] 有过成功读取后断网重开显示缓存和提示；首次断网能重试，未缓存详情明确提示。
- [x] 恢复连接只合并新增，不跳位置。断网写入不得显示为已同步。
- [x] 退出、换服务器或收到撤销响应后旧缓存不可见。没有完整离线下载承诺。

**交付证据**　断网与恢复录屏、缓存隔离结果。

## 验收记录

| 项目 | 填写内容 |
| --- | --- |
| 版本、设备、日期 | `0.4.0 (4)` · iPhone 17 模拟器（iOS 27.3）+ loopback fixture · 2026-12-25 |
| 启动与复验步骤 | `SHIQU_NASA_IP=192.0.66.108 bash checks/ui.sh <udid> -only-testing:ShiquUITests/ReadingTests/testM4OfflineCacheAndRecovery` |
| 运行演示与实机结果 | 首次断网可重试；已有缓存重开立即可见列表与底部「NAS 暂不可达 · 显示缓存 · 最后同步」（[图](../../../evidence/m4-offline-cached.png)）；未缓存详情明确提示与重试（[图](../../../evidence/m4-offline-detail.png)）；断网写入报错且卡片零位移（[图](../../../evidence/m4-offline-write-failed.png)）；恢复后原位出现新帖提示不跳位（[图](../../../evidence/m4-offline-recovered.png)）；撤销会话后旧缓存彻底不可见 |
| 未实测项或失败复现 | 实体 iPhone 飞行模式/私人组网切换待实测；独立录屏待真机补录 |
| 接口自动化报告 | [evidence/m4-ui-retest.txt](../../../evidence/m4-ui-retest.txt)（`testM4OfflineCacheAndRecovery` 通过） |
| 集中验收结论 | 待整批验收 |

开发者自测并记录证据，涉及接口的行为由自动化验证。本卡自测通过后可继续 M4 内已解除依赖的任务，无需逐卡等待用户确认。
