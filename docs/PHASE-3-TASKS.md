# 拾趣三期开发看板

[定稿规格](PHASE-3.md) · [视觉基线](../prototype/tour-v5.png) · [集中验收](PHASE-3-ACCEPTANCE.md) · [首卡](../.scratch/phase-3/issues/54-upgrade.md)

**设计已签收，开发自测 22/48，集中验收 0/9。** 只交付 iPhone 与 Z2S。C6 已取消，简报无通知。卡号承接二期 53，验收项同号。状态以本表为准。

## 发布计划

| 版本 | 批次 | 集中体验 | 卡号 | 单人投入 | 累计人日 | 签收 |
| --- | --- | --- | --- | ---: | ---: | --- |
| 1.1 | [M12](#m12) | 兴趣画像与阅读行为 | 54～59 | 11 人日 | 11 | 待验 |
| 1.1 | [M13](#m13) | 个性推荐与反馈 | 60～65 | 11 人日 | 22 | 待验 |
| 1.1 | [M14](#m14) | 发现与随机探索 | 66～70 | 7 人日 | 29 | 待验 |
| 1.2 | [M15](#m15) | 信息源广场与扩源 | 71～75 | 10 人日 | 39 | 待验 |
| 1.2 | [M16](#m16) | 主动追踪 | 76～79 | 6 人日 | 45 | 待验 |
| 1.2 | [M17](#m17) | 私人简报与双刊 | 80～84 | 9 人日 | 54 | 待验 |
| 1.3 | [M18](#m18) | 收藏资料库、在线同步与归档 | 85～91 | 15 人日 | 69 | 待验 |
| 1.3 | [M19](#m19) | 数据导出、备份与恢复 | 92～96 | 12 人日 | 81 | 待验 |
| 1.3 | [M20](#m20) | 全量回归与 1.3 交付 | 97～101 | 9 人日 | 90 | 待验 |

**估算口径**　1.1 为 29 人日，1.2 为 25 人日，1.3 为 36 人日。按单人连续有效开发、自测、评审和证据整理估算，基础 90 人日，预留约 20% 后共 108 人日。未计前期缺口、许可等待、集中签收、无人值守观察和真机排队。按每周 5 个有效人日约 18～22 个工作周，不承诺具体上线日期。M12 结束按实耗重估，M15 复盘逐源工时，M18 复盘归档容量和恢复耗时。

<a id="entry"></a>
## 开工前检查

| 待核项 | 完成依据 | 状态 |
| --- | --- | --- |
| 一期历史缺口 | [M5](M5.md) 观察、恢复和试读结论，注明证据适用版本 | 已核，原同版 24 小时未通过，隔离恢复有记录，七日试读待补 |
| 二期体验 | [M8～M10](PHASE-2-ACCEPTANCE.md#m8) 中文阅读、推荐聚合与每日精选集中结论 | 已核，M8～M10 仍待验 |
| 二期交付 | [V50～53](PHASE-2-ACCEPTANCE.md#v50) 的升级恢复、同版 24 小时、七日试读、真实费用及关闭／超时／超额回归 | 已核，隔离演练有记录，同版实测、账单与签收待补 |
| 起点版本 | [部署证据](../evidence/z2s-m11-deploy.txt) 记录 Build 24，核对当前包与 NAS 指纹。准备脱敏副本、可恢复备份和旧客户端 | [真机 Build 31，旧包与合成备份已核](../evidence/m12/54/README.md)，NAS 实时指纹待核 |
| 首个行为测试 | 按下列公开入口约定先确认 54 的 HTTP 范围与样本，记录结论后写首个失败测试 | 已确认，见 54 |

缺失项回原批次补证，保留旧记录。用户确认的是三期设计，前期验收状态仍按原验收单记录。开工顺序为前置核对 → 54 升级与首次选择 → 55 有效阅读 → 56 信号 → 57 画像 → 58、59 分别完成 → M12 集中签收。

## Matt 开发节奏

1. 同批按直接依赖推进。跨批还需前一批集中通过。看板状态依次为待开发、开发中、自测通过，缺证据记待实测，失败记需返工。每个批次提供可运行候选版和连贯演示。
2. 每卡按用户能观察到的结果纵向实现。先确认公开入口，每轮只写一个可复现的失败测试，最小实现通过再选下一个行为。断言使用手算样本或独立预期，避免照搬实现。审查阶段再重构、回归和记录证据。只在外部边界用脱敏契约模拟。
3. 开发者负责自动化、设备操作、证据与修复。用户集中体验、评价推荐质量和批次签收。自测通过不代表批次通过。复用现有 `.venv/bin/python -m unittest discover -s server -p 'test_*.py'` 和 `bash checks/ui.sh <模拟器UDID>`，按卡补专项用例。所有写入演练先隔离。
4. M14 签收 1.1 后启动 [14 日记录](PHASE-3-ACCEPTANCE.md#trial)，不占满后续开发时间。M15 的 71、74、75 受实际授权和采集间隔影响。M17 的整期收藏先复用原流程，M18 的 88 再验证接入归档。
5. M18 的 85 后可分别做 86→87 和 88→90，89 汇合 86、88，91 收口。M18 在可丢弃副本演示，正式卷启用新归档前必须用 94～96 验证完整备份和隔离恢复。M19 的 92→93 和 94 可独立推进。设备实测可用隔离服务。
6. M20 在 97 后同一候选版完成 98 和 99，100 汇总从 1.1 起的真实观察。72 小时窗口可与试读重叠。101 等全部通过。功能缺陷回原卡，改版按影响重测。三次发布均附包指纹、迁移、回退、已知限制与上一版数据核对。

## 拟测试的公开入口

| 入口 | 能查到 | 还需补证 |
| --- | --- | --- |
| HTTP | 认证后对公开 API 写入、查询、分页和重复请求的结果 | 触控、布局和真实部署 |
| UI | SwiftUI 实际操作、返回位置和可访问性 | NAS 持久化与服务负载 |
| 出站 | 在受控接收端检查实际请求字段、次数、失败降级 | 真实账单与服务商可用性 |
| 来源 | 获准订阅的采集结果和原文抽查 | 长期健康和撤权变化 |
| 文件 | 独立程序读取导出物、备份与恢复命令的结果 | 真机权限与生产卷空间 |
| 设备 | 签名 iPhone、ARM64 容器、系统记录和真实体验 | 罕见故障须隔离注入 |

## 需求索引

- C1 兴趣画像　54、55、56、57、58、59、60、70、100
- C2 个性推荐　58、60、61、62、63、64、65、67、99、100
- C3 信息源　71、72、73、74、75、99
- C4 私人简报　79、80、81、82、83、84、99
- C5 随机探索　66、67、68、69、70、100
- C6 离线阅读　已取消，无开发卡
- C7 收藏归档　85、86、87、88、89、90、91、92、93、94、95、96、97、99
- C8 主动追踪　76、77、78、79、81

98、101 全量复核。无通知、无离线写入及下载在 55、80、84、85、98 做回归。

<a id="m12"></a>

## M12 兴趣画像与阅读行为

[集中验收](PHASE-3-ACCEPTANCE.md#m12) · 前置 [入场检查](#entry) · [本地候选与演示](M12.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [54 从二期升级并选择学习范围](../.scratch/phase-3/issues/54-upgrade.md) | 53 | 2 人日 | [V54](PHASE-3-ACCEPTANCE.md#v54) |
| 自测通过 | [55 只统计有效阅读](../.scratch/phase-3/issues/55-reading.md) | 54 | 2 人日 | [V55](PHASE-3-ACCEPTANCE.md#v55) |
| 自测通过 | [56 让明确偏好胜过点击](../.scratch/phase-3/issues/56-signals.md) | 55 | 1.5 人日 | [V56](PHASE-3-ACCEPTANCE.md#v56) |
| 自测通过 | [57 查看并修正四维兴趣](../.scratch/phase-3/issues/57-profile.md) | 56 | 2 人日 | [V57](PHASE-3-ACCEPTANCE.md#v57) |
| 自测通过 | [58 暂停、停用、删兴趣和重置](../.scratch/phase-3/issues/58-controls.md) | 57 | 2 人日 | [V58](PHASE-3-ACCEPTANCE.md#v58) |
| 自测通过 | [59 阅读统计与个人中心](../.scratch/phase-3/issues/59-stats.md) | 57 | 1.5 人日 | [V59](PHASE-3-ACCEPTANCE.md#v59) |

<a id="m13"></a>

## M13 个性推荐与反馈

[集中验收](PHASE-3-ACCEPTANCE.md#m13) · 前置 M12 签收

2026-12-27 用户确认单独提前开发 60。[本地证据](../evidence/m13/60/README.md) 仅覆盖该卡，58 已自测，M12 集中签收仍待完成。

2026-12-29 用户确认继续开发 61～65，基线 65352a3。五卡已完成[本地自测](../evidence/m13/61-65/README.md)，见 [M13 演示](M13.md)。集中体验及试读不计入自测。

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [60 在不上传个人信息时理解文章](../.scratch/phase-3/issues/60-features.md) | 58 | 2 人日 | [V60](PHASE-3-ACCEPTANCE.md#v60) |
| 自测通过 | [61 按质量、兴趣和时效重排](../.scratch/phase-3/issues/61-rank.md) | 60 | 2 人日 | [V61](PHASE-3-ACCEPTANCE.md#v61) |
| 自测通过 | [62 调节风格与跨页多样性](../.scratch/phase-3/issues/62-mix.md) | 61 | 2 人日 | [V62](PHASE-3-ACCEPTANCE.md#v62) |
| 自测通过 | [63 按定稿展示首页与推荐依据](../.scratch/phase-3/issues/63-reasons.md) | 62 | 1.5 人日 | [V63](PHASE-3-ACCEPTANCE.md#v63) |
| 自测通过 | [64 纠正推荐并解除屏蔽](../.scratch/phase-3/issues/64-feedback.md) | 61 | 2 人日 | [V64](PHASE-3-ACCEPTANCE.md#v64) |
| 自测通过 | [65 建立同批推荐对照和试读基线](../.scratch/phase-3/issues/65-baseline.md) | 63、64、59 | 1.5 人日 | [V65](PHASE-3-ACCEPTANCE.md#v65) |

<a id="m14"></a>

## M14 发现与随机探索

2026-12-29 用户指定继续 66～70，基线 2f9c5e1。[1.1 候选演示](M14.md) · [自测证据](../evidence/m14/README.md)。未代签前批或启动真实试读。

[集中验收](PHASE-3-ACCEPTANCE.md#m14) · 前置 M13 签收

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [66 恢复发现页卡片与频道图标](../.scratch/phase-3/issues/66-discover.md) | 65 | 1.5 人日 | [V66](PHASE-3-ACCEPTANCE.md#v66) |
| 自测通过 | [67 抽取合格的陌生内容](../.scratch/phase-3/issues/67-pool.md) | 65 | 1.5 人日 | [V67](PHASE-3-ACCEPTANCE.md#v67) |
| 自测通过 | [68 随机漫游与探索频道](../.scratch/phase-3/issues/68-roam.md) | 66、67 | 1.5 人日 | [V68](PHASE-3-ACCEPTANCE.md#v68) |
| 自测通过 | [69 抽取五篇今日盲盒](../.scratch/phase-3/issues/69-box.md) | 67、66 | 1 人日 | [V69](PHASE-3-ACCEPTANCE.md#v69) |
| 自测通过 | [70 限制探索学习并交付 1.1](../.scratch/phase-3/issues/70-learning.md) | 68、69 | 1.5 人日 | [V70](PHASE-3-ACCEPTANCE.md#v70) |

<a id="m15"></a>

## M15 信息源广场与扩源

[集中验收](PHASE-3-ACCEPTANCE.md#m15) · 前置 M14 签收 · [本地候选与待验项](M15.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 待实测 | [71 登记首批可用来源与许可](../.scratch/phase-3/issues/71-rights.md) | 70 | 1.5 人日 | [V71](PHASE-3-ACCEPTANCE.md#v71) |
| 自测通过 | [72 浏览、搜索和预览广场](../.scratch/phase-3/issues/72-square.md) | 71 | 1.5 人日 | [V72](PHASE-3-ACCEPTANCE.md#v72) |
| 自测通过 | [73 专题订阅与自定义 RSS 去重](../.scratch/phase-3/issues/73-subscribe.md) | 72 | 2 人日 | [V73](PHASE-3-ACCEPTANCE.md#v73) |
| 待实测 | [74 实测海外社区和技术源](../.scratch/phase-3/issues/74-pilot.md) | 73 | 2 人日 | [V74](PHASE-3-ACCEPTANCE.md#v74) |
| 待实测 | [75 补足人文生活来源并复核规模](../.scratch/phase-3/issues/75-expand.md) | 74 | 3 人日 | [V75](PHASE-3-ACCEPTANCE.md#v75) |

<a id="m16"></a>

## M16 主动追踪

[集中验收](PHASE-3-ACCEPTANCE.md#m16) · 前置 M15 签收 · [隔离候选与待验项](M16.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [76 管理关键词与实体](../.scratch/phase-3/issues/76-watch.md) | 75 | 1.5 人日 | [V76](PHASE-3-ACCEPTANCE.md#v76) |
| 自测通过 | [77 在订阅内容中匹配并去重](../.scratch/phase-3/issues/77-match.md) | 76 | 2 人日 | [V77](PHASE-3-ACCEPTANCE.md#v77) |
| 待实测 | [78 查看、暂停和删除追踪结果](../.scratch/phase-3/issues/78-watch-feed.md) | 77 | 1.5 人日 | [V78](PHASE-3-ACCEPTANCE.md#v78) |
| 自测通过 | [79 验证追踪隐私和增量结果](../.scratch/phase-3/issues/79-watch-private.md) | 78 | 1 人日 | [V79](PHASE-3-ACCEPTANCE.md#v79) |

<a id="m17"></a>

## M17 私人简报与双刊

[集中验收](PHASE-3-ACCEPTANCE.md#m17) · 前置 M16 签收 · [隔离候选与待验项](M17.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [80 按个人时间生成一期](../.scratch/phase-3/issues/80-schedule.md) | 79 | 1.5 人日 | [V80](PHASE-3-ACCEPTANCE.md#v80) |
| 自测通过 | [81 按五个栏目编排未读文章](../.scratch/phase-3/issues/81-select.md) | 80 | 2 人日 | [V81](PHASE-3-ACCEPTANCE.md#v81) |
| 自测通过 | [82 生成中文导语和本地理由](../.scratch/phase-3/issues/82-intro.md) | 81 | 1.5 人日 | [V82](PHASE-3-ACCEPTANCE.md#v82) |
| 待实测 | [83 在杂志刊头切换双刊](../.scratch/phase-3/issues/83-dual.md) | 81 | 2 人日 | [V83](PHASE-3-ACCEPTANCE.md#v83) |
| 待实测 | [84 回看往期、整期收藏与发布 1.2](../.scratch/phase-3/issues/84-issues.md) | 82、83 | 2 人日 | [V84](PHASE-3-ACCEPTANCE.md#v84) |

<a id="m18"></a>

## M18 收藏资料库、在线同步与归档

[集中验收](PHASE-3-ACCEPTANCE.md#m18) · 前置 M17 签收 · [隔离候选与审查](M18.md) · [自测证据](../evidence/m18/README.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [85 合并同账号在线阅读与收藏](../.scratch/phase-3/issues/85-sync.md) | 84 | 2.5 人日 | [V85](PHASE-3-ACCEPTANCE.md#v85) |
| 待实测 | [86 多标签、备注与批量管理](../.scratch/phase-3/issues/86-organize.md) | 85 | 2 人日 | [V86](PHASE-3-ACCEPTANCE.md#v86) |
| 自测通过 | [87 中英文全文查找收藏](../.scratch/phase-3/issues/87-search.md) | 86 | 2 人日 | [V87](PHASE-3-ACCEPTANCE.md#v87) |
| 自测通过 | [88 收藏生成获准的文章快照](../.scratch/phase-3/issues/88-snapshot.md) | 85、71 | 3 人日 | [V88](PHASE-3-ACCEPTANCE.md#v88) |
| 自测通过 | [89 查看归档状态、容量和重试](../.scratch/phase-3/issues/89-archive-ui.md) | 86、88 | 1.5 人日 | [V89](PHASE-3-ACCEPTANCE.md#v89) |
| 自测通过 | [90 手动更新与历史版本对照](../.scratch/phase-3/issues/90-versions.md) | 88 | 2 人日 | [V90](PHASE-3-ACCEPTANCE.md#v90) |
| 自测通过 | [91 回收站、长期保留和撤权](../.scratch/phase-3/issues/91-trash.md) | 87、89、90 | 2 人日 | [V91](PHASE-3-ACCEPTANCE.md#v91) |

<a id="m19"></a>

## M19 数据导出、备份与恢复

[集中验收](PHASE-3-ACCEPTANCE.md#m19) · 前置 M18 签收 · [隔离候选与审查](M19.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [92 导出 Markdown 与完整 ZIP](../.scratch/phase-3/issues/92-portable.md) | 91 | 2 人日 | [V92](PHASE-3-ACCEPTANCE.md#v92) |
| 自测通过 | [93 导出 HTML、JSON、CSV 与 PDF](../.scratch/phase-3/issues/93-formats.md) | 92 | 2 人日 | [V93](PHASE-3-ACCEPTANCE.md#v93) |
| 自测通过 | [94 一致备份数据库与归档文件](../.scratch/phase-3/issues/94-backup.md) | 91 | 3 人日 | [V94](PHASE-3-ACCEPTANCE.md#v94) |
| 自测通过 | [95 隔离恢复、旧包兼容与拒绝覆盖](../.scratch/phase-3/issues/95-restore.md) | 94、92 | 3 人日 | [V95](PHASE-3-ACCEPTANCE.md#v95) |
| 待实测 | [96 自动备份轮换与 App 恢复入口](../.scratch/phase-3/issues/96-rotation.md) | 95、93 | 2 人日 | [V96](PHASE-3-ACCEPTANCE.md#v96) |

<a id="m20"></a>

## M20 全量回归与 1.3 交付

[集中验收](PHASE-3-ACCEPTANCE.md#m20) · 前置 M19 签收 · [隔离候选与审查](M20.md)

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 待实测 | [97 演练升级与保留新增数据的回退](../.scratch/phase-3/issues/97-migration.md) | 96 | 2 人日 | [V97](PHASE-3-ACCEPTANCE.md#v97) |
| 待实测 | [98 核心阅读、隐私及故障回归](../.scratch/phase-3/issues/98-regression.md) | 97 | 2 人日 | [V98](PHASE-3-ACCEPTANCE.md#v98) |
| 待实测 | [99 五万篇规模与 72 小时负载](../.scratch/phase-3/issues/99-load.md) | 97 | 2 人日 | [V99](PHASE-3-ACCEPTANCE.md#v99) |
| 待实测 | [100 总结 14 天真机试读](../.scratch/phase-3/issues/100-trial.md) | 65、70、96 | 1.5 人日 | [V100](PHASE-3-ACCEPTANCE.md#v100) |
| 待实测 | [101 打包、交接与月度维护](../.scratch/phase-3/issues/101-release.md) | 98、99、100 | 1.5 人日 | [V101](PHASE-3-ACCEPTANCE.md#v101) |
