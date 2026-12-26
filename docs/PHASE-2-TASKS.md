# 拾趣二期开发看板

[二期规格](PHASE-2.md) · [集中验收](PHASE-2-ACCEPTANCE.md) · [一期 M5](M5.md) · [A 版原型](../prototype/Shiqu-v4.html)

**开发自测通过 26/30，集中验收 2/6。M11 本地开发与隔离自测已覆盖 49～53，50～53 仍缺实机或签收证据。** 任务从 24 号接续一期。全部为二期必交项，批次和直接依赖决定顺序。

| 批次 | 用户集中查看 | 卡号 | 初估 | 结论 |
| --- | --- | --- | ---: | --- |
| [M6](#m6) | 安全完成首次调用 | 24～28 | 5.5 人日 | 通过 |
| [M7](#m7) | 自动切换与任务中心 | 29～33 | 7 人日 | 通过 |
| [M8](#m8) | 中文阅读与速读 | 34～38 | 5.5 人日 | 待验 |
| [M9](#m9) | 推荐、讨论与事件 | 39～43 | 6.5 人日 | 待验 |
| [M10](#m10) | A 版每日精选 | 44～48 | 5.5 人日 | 待验 |
| [M11](#m11) | 迁移、七日试读与交付 | 49～53 | 5 人日 | 待验 |

共约 **35 人日**，按单人有效开发、自测与整理证据计算，精度为半天。另留约 20% 返工余量后约 42 人日。未计平台开通、用户集中验收和实机等待时间。M11 的 51、52 同版并行，首日计入七天，至少跨七个自然日。M6 完成后按实耗重新估算，不承诺未验证的日历日期。

## 推进规则

- 卡片状态依次为待开发、开发中、自测通过。受阻时写明待实测或需返工及原因。各批次另记用户结论。上一批未通过不启动下一批，同批只需等待直接依赖自测通过。
- 每张卡先验一个公开行为，再实现与回归。开发者负责自动化、演示和证据。每批用同一候选版本，按 V24～V53 逐卡集中验收，失败回到原卡复验。
- 首批从 24 开始，之后 25→26 和 27 可分别推进，28 汇合。M7 的 31、32 可在 30 后分别验证。M9 的来源核验 41 不依赖评分。M11 先 49→50，再 51 与 52，最后 53。
- 真实凭据只在 NAS 配置流程中录入。缺凭据可先完成同批独立工作，记录平台级缺口。若无合适免费接口，维持一期服务，只做长期规划允许的本地讨论和聚合可行性验证，不提前签收后续批次。

## 从需求查任务

| 编号 | 开发卡（另有 51～53 全量复验） |
| --- | --- |
| B1 | 24、25、26、27、28、29、30、31、32、33、34、48、49、50 |
| B2 | 28、34、35、36、38、48、49 |
| B3 | 34、37、38、39、48、49 |
| B4 | 38、39、40、48 |
| B5 | 38、41、42、48、49 |
| B6 | 43、48 |
| B7 | 44、45、46、47、48、49、50 |

<a id="m6"></a>

## M6 安全完成首次调用

[本批集中验收](PHASE-2-ACCEPTANCE.md#m6) · 前置 M5 通过

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [24 从一期副本升级并继续阅读](../.scratch/phase-2/issues/24-migration.md) | 23 | 1 人日 | [V24](PHASE-2-ACCEPTANCE.md#v24) |
| 自测通过 | [25 管理平台、Key 与多个模型 ID](../.scratch/phase-2/issues/25-profiles.md) | 24 | 1 人日 | [V25](PHASE-2-ACCEPTANCE.md#v25) |
| 自测通过 | [26 安全录入与恢复平台密钥](../.scratch/phase-2/issues/26-secrets.md) | 25 | 1 人日 | [V26](PHASE-2-ACCEPTANCE.md#v26) |
| 自测通过 | [27 预留预算并核对调用账单](../.scratch/phase-2/issues/27-ledger.md) | 24 | 1.5 人日 | [V27](PHASE-2-ACCEPTANCE.md#v27) |
| 自测通过 | [28 受控完成一次标题翻译](../.scratch/phase-2/issues/28-first-run.md) | 26、27 | 1 人日 | [V28](PHASE-2-ACCEPTANCE.md#v28) |

<a id="m7"></a>

## M7 自动切换与任务中心

[本批集中验收](PHASE-2-ACCEPTANCE.md#m7) · 前置 M6 通过

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [29 跨重启继续处理任务](../.scratch/phase-2/issues/29-jobs.md) | 28 | 1.5 人日 | [V29](PHASE-2-ACCEPTANCE.md#v29) |
| 自测通过 | [30 跨模型、密钥和平台自动接替](../.scratch/phase-2/issues/30-routing.md) | 29 | 1.5 人日 | [V30](PHASE-2-ACCEPTANCE.md#v30) |
| 自测通过 | [31 接通首批四类平台](../.scratch/phase-2/issues/31-providers.md) | 30 | 2 人日 | [V31](PHASE-2-ACCEPTANCE.md#v31) |
| 自测通过 | [32 从手机控制调度和总开关](../.scratch/phase-2/issues/32-controls.md) | 30 | 1 人日 | [V32](PHASE-2-ACCEPTANCE.md#v32) |
| 自测通过 | [33 在任务中心暂停与排查](../.scratch/phase-2/issues/33-center.md) | 29、32 | 1 人日 | [V33](PHASE-2-ACCEPTANCE.md#v33) |

<a id="m8"></a>

## M8 中文阅读与速读

[本批集中验收](PHASE-2-ACCEPTANCE.md#m8) · 前置 M7 通过

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [34 复用结果并识别原文变化](../.scratch/phase-2/issues/34-cache.md) | 29 | 1 人日 | [V34](PHASE-2-ACCEPTANCE.md#v34) |
| 自测通过 | [35 新外文标题和短摘录自动汉化](../.scratch/phase-2/issues/35-titles.md) | 31、32、34 | 1 人日 | [V35](PHASE-2-ACCEPTANCE.md#v35) |
| 自测通过 | [36 按需翻译长文并逐段对照](../.scratch/phase-2/issues/36-bilingual.md) | 34、35 | 1.5 人日 | [V36](PHASE-2-ACCEPTANCE.md#v36) |
| 自测通过 | [37 卡片摘要和详情速读](../.scratch/phase-2/issues/37-summary.md) | 34、35 | 1.5 人日 | [V37](PHASE-2-ACCEPTANCE.md#v37) |
| 自测通过 | [38 反馈错误并安全重新生成](../.scratch/phase-2/issues/38-feedback.md) | 36、37 | 0.5 人日 | [V38](PHASE-2-ACCEPTANCE.md#v38) |

<a id="m9"></a>

## M9 推荐、讨论与事件

[本批集中验收](PHASE-2-ACCEPTANCE.md#m9) · 前置 M8 通过

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [39 筛选候选并校准评分](../.scratch/phase-2/issues/39-quality.md) | 34、37 | 1.5 人日 | [V39](PHASE-2-ACCEPTANCE.md#v39) |
| 自测通过 | [40 解释推荐并稳定翻页](../.scratch/phase-2/issues/40-ranking.md) | 39、38 | 1 人日 | [V40](PHASE-2-ACCEPTANCE.md#v40) |
| 自测通过 | [41 获准展示有出处的评论](../.scratch/phase-2/issues/41-comments.md) | 24 | 1.5 人日 | [V41](PHASE-2-ACCEPTANCE.md#v41) |
| 自测通过 | [42 翻译评论并呈现不同意见](../.scratch/phase-2/issues/42-discussion.md) | 41、34、38 | 1 人日 | [V42](PHASE-2-ACCEPTANCE.md#v42) |
| 自测通过 | [43 比较同事件报道并手动拆分](../.scratch/phase-2/issues/43-events.md) | 34、40 | 1.5 人日 | [V43](PHASE-2-ACCEPTANCE.md#v43) |

<a id="m10"></a>

## M10 A 版每日精选

[本批集中验收](PHASE-2-ACCEPTANCE.md#m10) · 前置 M9 通过

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [44 生成可解释的每日选单](../.scratch/phase-2/issues/44-selection.md) | 39、43 | 1 人日 | [V44](PHASE-2-ACCEPTANCE.md#v44) |
| 自测通过 | [45 按北京时间准时出刊并补发](../.scratch/phase-2/issues/45-edition.md) | 44、33 | 1 人日 | [V45](PHASE-2-ACCEPTANCE.md#v45) |
| 自测通过 | [46 在首页阅读 A 版封面杂志](../.scratch/phase-2/issues/46-cover.md) | 45、36、37 | 1.5 人日 | [V46](PHASE-2-ACCEPTANCE.md#v46) |
| 自测通过 | [47 回看往期并同步阅读进度](../.scratch/phase-2/issues/47-archive.md) | 46 | 1 人日 | [V47](PHASE-2-ACCEPTANCE.md#v47) |
| 自测通过 | [48 整条阅读链路降级与恢复](../.scratch/phase-2/issues/48-fallback.md) | 47、42、32 | 1 人日 | [V48](PHASE-2-ACCEPTANCE.md#v48) |

<a id="m11"></a>

## M11 迁移、七日试读与交付

[本批集中验收](PHASE-2-ACCEPTANCE.md#m11) · [候选包、复验与缺口](M11.md)

按用户本轮指令先做 M11 隔离开发。M8～M10 结论未变，未升级线上 NAS 或手机。51、52 的实测窗口须在 50 实机复验后启动，53 只完成候选包核查。

| 状态 | 开发卡 | 直接依赖 | 估算 | 验收 |
| --- | --- | --- | ---: | --- |
| 自测通过 | [49 管理存储并保护收藏](../.scratch/phase-2/issues/49-retention.md) | 47、42、38 | 1 人日 | [V49](PHASE-2-ACCEPTANCE.md#v49) |
| 待实测 · Z2S 与同签名覆盖 | [50 在 Z2S 演练升级、隔离恢复与回退](../.scratch/phase-2/issues/50-restore.md) | 49、48 | 1.5 人日 | [V50](PHASE-2-ACCEPTANCE.md#v50) |
| 待实测 · 真机和 24 小时 | [51 真机验证阅读与资源占用](../.scratch/phase-2/issues/51-device.md) | 50 | 1 人日 | [V51](PHASE-2-ACCEPTANCE.md#v51) |
| 待实测 · 同版七日与账单 | [52 连续七天对比真实阅读体验](../.scratch/phase-2/issues/52-trial.md) | 50 | 1 人日 | [V52](PHASE-2-ACCEPTANCE.md#v52) |
| 待验 · 缺同版证据 | [53 核对二期交付并集中签收](../.scratch/phase-2/issues/53-release.md) | 51、52 | 0.5 人日 | [V53](PHASE-2-ACCEPTANCE.md#v53) |

## 首批启动指令

> 确认 M5 已集中通过后，开始拾趣 M6，只做 24～28。先读二期规格、看板和对应卡，使用隔离副本，按依赖逐卡开发、自测和留证。完成后提供 V24～V28 连贯演示、真实与模拟结果、缺口和复验方式，停在 M6 集中验收。
