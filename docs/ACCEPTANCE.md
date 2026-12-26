# 拾趣一期｜里程碑集中验收单

[任务看板](TASKS.md) · [一期规格](PHASE-1.md) · [来源记录](SOURCE-REGISTER.md)

**23 张开发卡，5 次集中验收。** 每次提供可启动版本、一条连贯演示路径、该批每张卡的操作效果及适用的真机或 NAS 记录。多张卡可以共用一段录屏，注明各自时间点。模拟器结果注明机型，不冒充实机。接口由自动化检查，开发者保留报告，用户只需看影响体验的失败与修复。

每个里程碑使用同一版本复查本批结果。结论为通过、需返工或待实测。失败时勾出受影响的卡，补充复现和复验结果。通过后更新看板并记录版本。未通过不启动下一里程碑。

## M1 能刷

**验收目标**　你在模拟器里打开一篇真实文章，返回继续刷，重新登录后仍能访问。

**准备**　[启动指南](M1.md) · Mac、iPhone 17 模拟器（iOS 27.3）、NASA 新闻 RSS

**连贯演示**　在第一屏打开有图与无图帖子，回到原位翻页，刷新新内容，再退出重登并核对原站。

| 逐卡查看 | 运行效果或录屏位置 | 实机或 NAS 结果（不适用写明原因） | 结论 |
| --- | --- | --- | --- |
| [01 从模拟器读到第一篇帖子](../.scratch/phase-1/issues/01-first-read.md) | [录屏](../evidence/01.mp4) · 图文、文字、坏图、返回与标题同步 | Mac 回环、iPhone 17 模拟器，M1 不要求真机或 NAS | 通过 |
| [02 连续刷帖与手动加载更新](../.scratch/phase-1/issues/02-paging.md) | [录屏](../evidence/02.mp4) · 失败重试、原位提示、25 条到底、接收新增 | Mac 回环、iPhone 17 模拟器，M1 不要求真机或 NAS | 通过 |
| [03 本地登录、退出与撤销设备](../.scratch/phase-1/issues/03-login.md) | [录屏](../evidence/03.mp4) · 错密、免登录、退出、第二会话撤销 | Mac 回环、iPhone 17 模拟器，M1 不要求真机或 NAS | 通过 |
| [04 接入首个真实公开订阅](../.scratch/phase-1/issues/04-first-source.md) | [录屏](../evidence/04.mp4) · NASA 刷新、保留旧文、重登与[原站](../evidence/original.png) | Mac 回环、iPhone 17 模拟器，M1 不要求真机或 NAS | 通过 |

**通过条件**　01～04 均可复现，登录保护有效，真实文章与样本可区分。此处不要求 NAS 上线。

- [x] 本批每张卡均已展示，适用的实机证据齐备，开发者已确认接口自动化结果。
- [x] 用户集中验收通过。

| 候选版本与日期 | 自动化报告位置 | 待修卡号和复验记录 | 用户结论 |
| --- | --- | --- | --- |
| 0.1.0 (1) · 2026-12-25 | [HTTP](../evidence/http.txt) · [界面](../evidence/ui.txt) · [真实源](../evidence/live.txt) | [审查与复验记录](M1.md) | 通过 · 2026-12-25 |

## M2 能持续更新

**验收目标**　你能在手机管理来源，关闭 App 后 NAS 仍能采集并去重。

**准备**　Z2S 测试卷、已登录客户端、正常源与可控故障源

**连贯演示**　先刷新后关 App，观察定时更新。检查正文、转载合并和失败回退。暂停问题源，重建容器后再打开。

| 逐卡查看 | 运行效果或录屏位置 | 实机或 NAS 结果（不适用写明原因） | 结论 |
| --- | --- | --- | --- |
| [05 在 Z2S 上重建后继续阅读](../.scratch/phase-1/issues/05-z2s.md) | [容器状态](../evidence/z2s-container.png) · [重建日志](../evidence/z2s-rebuild.png) · [指南](DEPLOY-Z2S.md) | [Z2S 首轮](../evidence/z2s-verify.txt) · [重建](../evidence/z2s-rebuild.txt) 原会话读取同一篇，独立 HTTPS 待测 | 通过（独立 HTTPS 留待 M4/22） |
| [06 关掉 App 仍能更新](../.scratch/phase-1/issues/06-schedule.md) | [HTTP](../evidence/m2-http.txt) · [UI](../evidence/m2-ui.txt) · 关 App 后台采集与两源退避恢复 | Mac 回环与 iPhone 17 模拟器；NAS 24h 观察留待 23 | 通过 |
| [07 阅读清爽正文与原文回退](../.scratch/phase-1/issues/07-body.md) | [HTTP](../evidence/m2-http.txt) · [UI](../evidence/m2-ui.txt) · 正文块/摘录/坏图/App 内 Safari | Mac 回环与 iPhone 17 模拟器；真机待后续 | 通过 |
| [08 同一篇文章只刷到一次](../.scratch/phase-1/issues/08-dedup.md) | [HTTP](../evidence/m2-http.txt) · [UI](../evidence/m2-ui.txt) · 跨源主卡与讨论入口 | Mac 回环与 iPhone 17 模拟器 | 通过 |
| [09 从手机管理订阅与故障](../.scratch/phase-1/issues/09-sources.md) | [HTTP](../evidence/m2-http.txt) · [UI](../evidence/m2-ui.txt) · 增改/暂停/恢复/非法拦截/移除留文 | Mac 回环与 iPhone 17 模拟器 | 通过 |

**通过条件**　真实 ARM64 容器可重建；管理配置和文章仍在，坏源不拖住正常源。

- [x] **07 应用内阅读**　正常阅读全程无需离开拾趣。正文提取失败或未获授权时，点「查看原文」优先在 App 内打开原站。仅在用户主动选择时才跳转到外部浏览器。

- [x] 本批每张卡均已展示，适用的实机证据齐备，开发者已确认接口自动化结果。
- [x] 用户集中验收通过。

| 候选版本与日期 | 自动化报告位置 | 待修卡号和复验记录 | 用户结论 |
| --- | --- | --- | --- |
| 0.2.0 (2) · 2026-12-25 | [HTTP](../evidence/m2-http.txt) · [UI](../evidence/m2-ui.txt) · [真实源](../evidence/m2-live.txt) | [审查与复验记录](M2.md) · 05 Z2S 重建通过，独立 HTTPS 待测 | 通过 · 2026-12-25（独立 HTTPS 与实体 iPhone 留待 M4/22） |

## M3 能日用

**验收目标**　从不同频道发现内容，点赞、收藏、分类，再通过搜索和历史找回来。

**准备**　模拟器或真机、可登录服务、论坛及图文样本

**连贯演示**　切换三个首页标签，从频道打开一个论坛帖，检查原讨论。喜欢、收藏、归类，再登录后从搜索和我的找回。

| 逐卡查看 | 运行效果或录屏位置 | 实机或 NAS 结果（不适用写明原因） | 结论 |
| --- | --- | --- | --- |
| [10 同步已读、喜欢和个人统计](../.scratch/phase-1/issues/10-history.md) | [个人统计](../evidence/m3-account.png) · [HTTP](../evidence/m3-http.txt) · 划过不计已读、详情上报、双会话幂等 | Z2S 0.3.0 实机联动通过（[部署验证](../evidence/z2s-m3-verify.txt)），实体 iPhone 留待 M4 | 通过 |
| [11 收藏与取消跨重启保留](../.scratch/phase-1/issues/11-save.md) | [收藏页](../evidence/m3-saves.png) · [UI](../evidence/m3-ui.txt) · 失败重试单条与重开保留 | Z2S 0.3.0 实机联动通过（[部署验证](../evidence/z2s-m3-verify.txt)），实体 iPhone 留待 M4 | 通过 |
| [12 用收藏夹整理文章](../.scratch/phase-1/issues/12-folders.md) | [文件夹](../evidence/m3-folders.png) · [空夹](../evidence/m3-empty-folder.png) · 建夹/重命名/归类/排序/删夹留文 | Mac 回环、iPhone 17 模拟器 + Z2S 0.3.0 联调通过；实体 iPhone 留待 M4 | 通过 |
| [13 全库和收藏分别搜索](../.scratch/phase-1/issues/13-search.md) | [全库](../evidence/m3-search-all.png) · [收藏](../evidence/m3-search-saved.png) · 中文/大小写英文/正文独有词/清空 | Mac 回环、iPhone 17 模拟器 + Z2S 0.3.0 联调通过；实体 iPhone 留待 M4 | 通过 |
| [14 发现频道和手动屏蔽](../.scratch/phase-1/issues/14-channels.md) | [发现](../evidence/m3-discover.png) · [频道](../evidence/m3-channel.png) · [屏蔽](../evidence/m3-hidden-topics.png) | Mac 回环、iPhone 17 模拟器 + Z2S 0.3.0 联调通过；实体 iPhone 留待 M4 | 通过 |
| [15 接入真实论坛讨论](../.scratch/phase-1/issues/15-discussion.md) | [外链帖](../evidence/m3-forum-link.png) · [纯文字](../evidence/m3-forum-text.png) · [HN 双轮](../evidence/m3-live-hn.txt) | Mac 实测 HN Algolia API（29 外链 + 1 纯文字），Z2S 0.3.0 已上线；Z2S HN 定时采集与实体 iPhone 留待 M4 | 通过 |
| [16 切换推荐、最新和热议](../.scratch/phase-1/issues/16-ranking.md) | [推荐](../evidence/m3-rank-recommend.png) · [热议](../evidence/m3-rank-hot.png) · 规则见 [M3.md](M3.md) | Mac 回环、iPhone 17 模拟器 + Z2S 0.3.0 联调通过；实体 iPhone 留待 M4 | 通过 |

**通过条件**　阅读状态一致，收藏不丢，筛选和排序符合预期，原讨论可以核对。

- [x] 本批每张卡均已展示，适用的实机证据齐备，开发者已确认接口自动化结果。
- [x] 用户集中验收通过。

| 候选版本与日期 | 自动化报告位置 | 待修卡号和复验记录 | 用户结论 |
| --- | --- | --- | --- |
| 0.3.0 (3) · 2026-12-25 | [HTTP](../evidence/m3-http.txt) · [UI](../evidence/m3-ui.txt) · [HN 实测](../evidence/m3-live-hn.txt) · [Z2S 验证](../evidence/z2s-m3-verify.txt) | [审查与复验记录](M3.md) · 已部署 Z2S 0.3.0 并完成验收反馈修复（统计入口独立跳转去箭头、乐观切换防回跳） | 通过 · 2026-12-25（实体 iPhone 留待 M4/22） |

## M4 能长期跑

**验收目标**　用自己的 iPhone 连接 Z2S，验证正式规模来源、深色阅读、弱网、重签和恢复。

**准备**　Z2S、真实来源登记、签名 iPhone、家庭网络与私人组网、隔离恢复卷

**连贯演示**　查看逐源记录，抽查国内外各一篇；切深色和大字，断网再恢复。核对原位升级前后的收藏以及独立恢复结果。

| 逐卡查看 | 运行效果或录屏位置 | 实机或 NAS 结果（不适用写明原因） | 结论 |
| --- | --- | --- | --- |
| [17 小批量验证国内外来源](../.scratch/phase-1/issues/17-pilot.md) | [pilot-6.json](../catalog/pilot-6.json) · [6/6 双轮报告](../evidence/m4-pilot.txt) · [登记表](SOURCE-REGISTER.md) | Mac DoH 通过，待 Z2S 0.4.0 容器复验 | 通过（Z2S 复验留待 M5/23） |
| [18 扩大到 20～30 个有效来源](../.scratch/phase-1/issues/18-catalog.md) | [sources.json](../catalog/sources.json) · [24/24 双轮报告](../evidence/m4-catalog.txt) · 幂等导入 | Mac DoH 通过（24 独立源），待 Z2S 0.4.0 原生 DNS 复验 | 通过（Z2S 复验留待 M5/23） |
| [19 深色模式和阅读字号](../.scratch/phase-1/issues/19-dark.md) | [深色首页](../evidence/m4-dark-home.png) · [深色发现](../evidence/m4-dark-discover.png) · [深色详情](../evidence/m4-dark-detail.png) · [登录深/浅](../evidence/m4-dark-login.png) · [大字详情](../evidence/m4-large-detail.png) | iPhone 17 模拟器（iOS 27.3）；实体 iPhone 细检留待 23 | 通过 |
| [20 弱网重开与恢复](../.scratch/phase-1/issues/20-cache.md) | [缓存断网](../evidence/m4-offline-cached.png) · [未缓存详情](../evidence/m4-offline-detail.png) · [写入失败](../evidence/m4-offline-write-failed.png) · [恢复](../evidence/m4-offline-recovered.png) | iPhone 17 模拟器；实体 iPhone 断开组网提示留待 23 | 通过 |
| [21 清理与备份恢复演练](../.scratch/phase-1/issues/21-restore.md) | [操作指南](BACKUP-RESTORE.md) · [演练报告](../evidence/m4-restore.txt) · [HTTP](../evidence/m4-http.txt) | Mac 隔离临时目录通过；Z2S 0.4.0 测试卷演练留待 23 | 通过（Z2S 复演留待 M5/23） |
| [22 签名真机安装及原位升级](../.scratch/phase-1/issues/22-device.md) | [安装指南](DEVICE-INSTALL.md) · [Tailscale 手册](TAILSCALE-ACCESS.md) · [安装记录](../evidence/m4-device-install.txt) · [ARM64 双构建](../evidence/m4-device-build.txt) | Build 4 已装于 `ZhaSy`（iPhone 17 Pro, iOS 27.2.1），Z2S Tailscale HTTPS + 5G/Shadowrocket 共存实测通过；Build 5 原位覆盖留待 23 | 通过（Build 5 原位覆盖留待 M5/23） |

**通过条件**　20～30 个独立有效源，真机与 NAS 证据齐全，弱网未误报成功，备份可恢复且升级不丢收藏。

- [x] 本批每张卡均已展示，适用的实机证据齐备，开发者已确认接口自动化结果。
- [x] 用户集中验收通过。

| 候选版本与日期 | 自动化报告位置 | 待修卡号和复验记录 | 用户结论 |
| --- | --- | --- | --- |
| 0.4.0 (4) · 2026-12-26 | [HTTP](../evidence/m4-http.txt) · [试点](../evidence/m4-pilot.txt) · [24 源](../evidence/m4-catalog.txt) · [恢复](../evidence/m4-restore.txt) · [UI 复测](../evidence/m4-ui-retest.txt) · [真机构建](../evidence/m4-device-build.txt) · [真机安装与 5G](../evidence/m4-device-install.txt) | [审查与复验记录](M4.md) · [Tailscale 共存手册](TAILSCALE-ACCESS.md) · Z2S 0.4.0 24 源/恢复复验、Build 5 原位覆盖与断网提示留待 M5/23 | 通过 · 2026-12-26（Z2S 0.4.0 24 源/恢复复验与 Build 5 原位覆盖留待 M5/23） |

## M5 一期交付

**验收目标**　在一周真实使用后决定是否进入第二阶段。

**准备**　同一候选版本、签名真机、Z2S、七天观察表

**连贯演示**　确认首个 24 小时运行数据，抽查一周试读记录，按看板十项目标回归，复查之前发现的问题。

| 逐卡查看 | 运行效果或录屏位置 | 实机或 NAS 结果（不适用写明原因） | 结论 |
| --- | --- | --- | --- |
| [23 一期实机试读与交付](../.scratch/phase-1/issues/23-release.md) | [复验手册](M5.md) | 真机原位升级、NAS 导入 24 源 | 观察中 |

**通过条件**　十项目标逐项通过、无未修复的数据丢失或越权、可复现部署与恢复。首日包含在七天内。

- [ ] 本批每张卡均已展示，适用的实机证据齐备，开发者已确认接口自动化结果。
- [ ] 用户集中验收通过。

| 候选版本与日期 | 自动化报告位置 | 待修卡号和复验记录 | 用户结论 |
| --- | --- | --- | --- |
| 0.5.0 · 12-26 | [HTTP](../evidence/m5-http.txt) · [UI](../evidence/m5-ui.txt) | [23](M5.md) | 待验收 |

