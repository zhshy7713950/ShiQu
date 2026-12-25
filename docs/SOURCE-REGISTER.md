# 拾趣｜来源验收记录

适用于任务 04、15、17、18、23。初始有效来源 **0**。NASA 已在 Z2S 完成双轮，待实体手机复验。登记时使用脱敏地址，不写入含密钥的订阅链接。

## 候选池

下列仅用于开发时排查，数量留出替换余地。每家都需检查可用订阅、访问条件与授权范围。没有公开许可的站点不强行接入。

| 类别 | 可优先排查 |
| --- | --- |
| 中文技术、工具 | 阮一峰的网络日志、少数派、小众软件、Solidot、爱范儿、IT之家、异次元软件世界、InfoQ 中文 |
| 中文社区、生活、见闻 | V2EX、机核、数字尾巴、果壳、博物杂志、三联生活周刊、中国国家地理、上海天文馆 |
| 海外社区与工具 | Hacker News、Lobsters、Hackaday、Arduino Blog、Raspberry Pi News、Make、The Verge、Ars Technica |
| 科普、文化与旅行 | Atlas Obscura、Aeon、Quanta Magazine、Nautilus、Smithsonian Magazine、NASA、ESA、Rest of World、The Marginalian |

## 登记模板

以独立来源编号关联下方两张表。不同版块和镜像共用一个编号。不可接入的保留原因与替代候选，防止重复排查。复测时追加日期。

| 编号 | 名称及地区 | 语言、频道与类型 | 订阅地址、协议 | 许可依据和内容边界 | 路径与频率 |
| --- | --- | --- | --- | --- | --- |
| N01 | NASA · 美国 | 英文、太空、新闻 | [RSS 2.0](https://www.nasa.gov/news-release/feed/) | [官方订阅目录](https://www.nasa.gov/rss-feeds/) News Releases，用户批准个人订阅。只显示标题、订阅摘要、时间和原文，不抓站内正文或媒体 | Z2S 每 7200 秒调度 |
| N02 | Hacker News · 美国 | 英文、社区、论坛 | [HN Algolia JSON API](https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30) | [官方公开检索 API](https://hn.algolia.com/api)（无需密钥）。只读取标题、作者、时间、回复数、纯文字讨论正文及原文/原讨论链，不抓外链站内正文或评论列表 | 建议每 1800 秒调度（Mac 本机已双轮验证） |

| 编号 | Z2S 第一轮时间、结果 | 第二轮时间、结果 | 样例原文 | 手机阅读与回链 | 状态、失败原因及替代 |
| --- | --- | --- | --- | --- | --- |
| N01 | 2026-12-25 18:17:30 CST 后台新增 10 | 18:17 同分钟两次手动刷新均 200、新增 0，[原始日志](../evidence/z2s-verify.txt) | [S106](https://science.nasa.gov/image-article/apod-2026-december-25-star-forming-region-s106-the-celestial-snow-angel/) 已核对标题与 canonical 地址 | iPhone 17 模拟器，真机待测 | 待实体手机复验，暂不计有效数 |
| N02 | Mac 2026-12-25 20:25:43 CST 新增 30（29 外链 + 1 纯文字讨论） | 20:25:44 CST 返回 200、新增 0，[原始日志](../evidence/m3-live-hn.txt) | [芬兰巡航导弹报道](https://yle.fi/a/74-20264001)（[HN 讨论](https://news.ycombinator.com/item?id=51048515)）与 [Tell HN: Merry Christmas](https://news.ycombinator.com/item?id=51039205) | iPhone 17 模拟器已跑通外链与纯文字样本，Z2S 与实体手机待复验 | 待 Z2S 双轮与实体手机复验，暂不计有效数 |

按[一期规格](PHASE-1.md)第 7 条计数。登记状态用候选、待复验、有效、停用。最终验收重新统计有效数，并列出国内、海外及各类别数量。

## M1 公开来源核对 · 2026-12-25

用户批准优先尝试阮一峰的网络日志，备选 NASA。中文站首页和 Atom 均返回 HTTP 403，未继续采集。NASA 官方新闻 RSS 在 Mac 上于北京时间 16:43:29、16:43:31 两次响应 200，依次新增 10、0 条。[HTTP 明细](../evidence/live.txt)。本机解析返回保留地址，使用当天单独核对的公网 A 记录 192.0.66.108，仍按 www.nasa.gov 验证 TLS。公网地址可能变化。

| 发布时间 UTC | RSS 条目与原站核对 | 结果 |
| --- | --- | --- |
| 2026-12-25 05:05 | [恒星形成区 S106](https://science.nasa.gov/image-article/apod-2026-december-25-star-forming-region-s106-the-celestial-snow-angel/) | 原文返回 200，英文标题一致（忽略站名后缀与破折号样式） |
| 2026-12-24 10:00 | [哈勃望远镜观测行星大气](https://science.nasa.gov/missions/hubble/nasas-hubble-telescope-spots-host-star-stripping-planets-atmosphere/) | 原文返回 200，英文标题一致（忽略站名后缀与破折号样式） |
| 2026-12-24 05:05 | [圣诞树星团 X 射线图像](https://science.nasa.gov/image-article/apod-2026-december-24-a-christmas-tree-star-cluster-in-x-rays/) | 原文返回 200，英文标题一致（忽略站名后缀与破折号样式） |
