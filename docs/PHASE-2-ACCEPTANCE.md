# 拾趣二期集中验收单

[二期看板](PHASE-2-TASKS.md) · [二期规格](PHASE-2.md) · [入场依据](ACCEPTANCE.md) · [视觉对照左图 A](../prototype/compare-v4.png)

**六次集中验收，30 项逐卡验证。** 每项链接到开发卡的完整场景。开发者提交可启动版本、连贯操作演示、适用的实机结果及自动化报告。用户只需查看体验与异常处理，确认整批结论。建议本机证据按批次和版本分目录，表内写相对位置或录像时间点。

- 记录模拟器、签名真机、Mac、Z2S、模拟平台及真实平台各自的结果。真实平台控制台额度、共享范围及超额计费方式逐项核实。不得用模拟余额替代账单，预算边界用模拟计费验证。
- 结论为通过、需返工或待实测。所有必交项有证据且用户集中确认才更新看板。失败写明卡号、复现、修复版本与回归结果。换版后在同一候选版重验受影响路径。
- 数据丢失、越权、泄露、未经授权的付费或核心阅读中断均暂停交付。先停止相关调用，保全现有数据，再定位和复验。

<a id="m6"></a>

## M6 安全完成首次调用

**准备**　旧版 iPhone 与升级后的 NAS 副本、模拟平台、合成密钥和固定账单。

**演示**　从一期副本升级，配置一把模拟 Key 和多个模型。切换 AI 开关，读到第一条译文，再让预算耗尽，回到原文。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v24"></a>V24 · [24 从一期副本升级并继续阅读](../.scratch/phase-2/issues/24-migration.md) | 连续启动两次，迁移只生效一次，AI 默认关闭，旧内容不入队。中途失败可在副本重试，旧版客户端登录、分页、搜索、收藏及已读均可用。 | [evidence/m6-http.txt](../evidence/m6-http.txt) · [evidence/m6-demo.txt](../evidence/m6-demo.txt)（Mac 隔离副本自动化；Z2S 实机升级与旧版签名真机待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v25"></a>V25 · [25 管理平台、Key 与多个模型 ID](../.scratch/phase-2/issues/25-profiles.md) | 给同一 Key 添加两个 Model ID 和一个 ep 接入点，再把同一模型关联第二个 Key。修改优先级、停用关联、删除 Key 后其他独立关联不变，重名与空 ID 有提示。 | [evidence/m6-http.txt](../evidence/m6-http.txt) · [evidence/m6-demo.txt](../evidence/m6-demo.txt) · [evidence/m6-ui.txt](../evidence/m6-ui.txt)（Mac + 模拟器；真机手操待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v26"></a>V26 · [26 安全录入与恢复平台密钥](../.scratch/phase-2/issues/26-secrets.md) | 手机不持久化，返回值、日志、错误和备份均无明文，解密材料独立于资料库。无解密材料时禁止调用，仍能读文章和旧结果，重新录入可恢复。撤销设备不能再管理。 | [evidence/m6-http.txt](../evidence/m6-http.txt) · [evidence/m6-demo.txt](../evidence/m6-demo.txt)（合成标记密钥自动化与隔离恢复；真实 NAS HTTPS 与密钥保管待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v27"></a>V27 · [27 预留预算并核对调用账单](../.scratch/phase-2/issues/27-ledger.md) | 两项请求同时争抢最后一份预算只放行一项。80% 站内提醒一次，到顶停止付费，跨日跨月重置正确。未知价格或赠金不当免费。超时保留预留，重启不丢，重复结算只扣一次，能人工核账。 | [evidence/m6-http.txt](../evidence/m6-http.txt) · [evidence/m6-demo.txt](../evidence/m6-demo.txt)（可控北京时间 + 模拟价格并发测试；真实账单待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v28"></a>V28 · [28 受控完成一次标题翻译](../.scratch/phase-2/issues/28-first-run.md) | 关闭 AI、缺权限或预算不符时无出站请求，开启后仅发送必要文本，结果关联原文章。超时仍能打开原文，历史、喜欢、账号与 NAS 信息均不在请求中。仅用已核实免费配置做可选探测。 | [evidence/m6-http.txt](../evidence/m6-http.txt) · [evidence/m6-demo.txt](../evidence/m6-demo.txt) · [evidence/m6-ui.txt](../evidence/m6-ui.txt)（模拟平台 + 模拟器；真实免费平台探测与真机录屏待验；2026-12-26 用户部署确认通过） | 通过 |

**通过条件**　原有内容与状态一致，默认零调用。两项并发请求不越预算，密钥替换、缺失和撤销路径可复验。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| `v1.0.1`（Build `10`），2026-12-26 | HTTP/单测 `43/43 OK`（[evidence/m6-http.txt](../evidence/m6-http.txt)）；M6 隔离演练通过（[evidence/m6-demo.txt](../evidence/m6-demo.txt)）；备份恢复演练通过；模拟器全量 UI 16/17 通过（[evidence/m6-ui.txt](../evidence/m6-ui.txt)，含 `testM6AIManagementAndControlledTranslation`）且唯一版本断言项 `testM4DarkModeAndDynamicType` 修正为 `1.0.1` 后复验通过（[evidence/m6-ui-recheck.txt](../evidence/m6-ui-recheck.txt)，合计 17/17 通过）。未测项：真实 Z2S NAS 升级与 HTTPS、物理 iPhone 实操/录屏、真实平台免费探测与账单对照。 | 待填 | 通过 · 2026-12-26 |

<a id="m7"></a>

## M7 自动切换与任务中心

**准备**　四类协议样本、同 Key 多模型、共享与独立额度组、可用账号及 Z2S。

**演示**　排入批量任务，插入一次主动翻译，依次模拟单模型耗尽、Key 失效、共享池耗尽和平台超时，再重启并核账。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v29"></a>V29 · [29 跨重启继续处理任务](../.scratch/phase-2/issues/29-jobs.md) | 同一输入只执行一次，并发上限 1。新交互请求在当前任务结束后优先，阅读和采集不等模型。排队和运行中分别重启，安全任务恢复，计费不明的任务进入待核账，尝试计数持久化。 | [evidence/m7-http.txt](../evidence/m7-http.txt) · [evidence/m7-demo.txt](../evidence/m7-demo.txt)（Mac 隔离副本自动化；Z2S 容器重启与真机并发延迟待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v30"></a>V30 · [30 跨模型、密钥和平台自动接替](../.scratch/phase-2/issues/30-routing.md) | 单模型独立额度用尽转 B，Key 失效停对应关联，共享额度用尽跳过全组，平台故障转智谱。按限流提示冷却并小流量恢复。权限不足只停受影响关联。安全拒绝不转发，含首次最多 3 次，付费未知不重发。 | [evidence/m7-http.txt](../evidence/m7-http.txt) · [evidence/m7-demo.txt](../evidence/m7-demo.txt)（Mac 可控时钟与模拟多平台故障演练；真实平台故障与限流待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v31"></a>V31 · [31 接通首批四类平台](../.scratch/phase-2/issues/31-providers.md) | 智谱、商汤、火山和自定义兼容接口分别测试连接、生成、用量与错误映射，验证火山同 Key 两个 ID。不支持余额查询显示未知。仅已核实免费或另获授权的配置做真实请求，缺凭据逐项标待实测。 | [evidence/m7-http.txt](../evidence/m7-http.txt) · [evidence/m7-demo.txt](../evidence/m7-demo.txt)（四类模拟协议与错误映射核验；真实凭据与权益待实测；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v32"></a>V32 · [32 从手机控制调度和总开关](../.scratch/phase-2/issues/32-controls.md) | 修改优先级后下一次调用符合选择，显示当前配置、限额、用量、冷却与切换原因。总开关关闭后排队、重试、定时及探测均不新发请求，保留缓存。免费耗尽只提示，明确同意后才可在预算内付费。 | [evidence/m7-http.txt](../evidence/m7-http.txt) · [evidence/m7-demo.txt](../evidence/m7-demo.txt) · [evidence/m7-ui.txt](../evidence/m7-ui.txt)（Mac + iPhone 17 模拟器；真机手操与录屏待验；2026-12-26 用户部署确认通过） | 通过 |
| <a id="v33"></a>V33 · [33 在任务中心暂停与排查](../.scratch/phase-2/issues/33-center.md) | 手机查看按状态统计、实际模型、分段进度与失败原因，暂停后台后主动请求仍可处理。取消等待项，恢复后台，批量重试只处理安全可重试项，待核账项不能直接重发。 | [evidence/m7-http.txt](../evidence/m7-http.txt) · [evidence/m7-demo.txt](../evidence/m7-demo.txt) · [evidence/m7-ui.txt](../evidence/m7-ui.txt)（Mac + iPhone 17 模拟器；真机录屏与 Z2S 重启清单待验；2026-12-26 用户部署确认通过） | 通过 |

**通过条件**　切换顺序和实际请求吻合，无循环、误付费或重启重扣。逐平台区分模拟和真实结果，缺实测不勾通过。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| `v1.0.1`（Build `12`），2026-12-26 | HTTP/单测 `50/50 OK`（[evidence/m7-http.txt](../evidence/m7-http.txt)）；M6 演练无回归且 M7 演练 `V29_PASS`～`V33_PASS` 通过（[evidence/m7-demo.txt](../evidence/m7-demo.txt)）；模拟器全量 UI 17/18 通过（[evidence/m7-ui.txt](../evidence/m7-ui.txt)，含 `testM7RoutingControlsAndTaskCenter` 58.555s 通过），唯一项 `testM6AIManagementAndControlledTranslation` 补 `scrollTo(bindBtn)` 后复验通过（[evidence/m7-ui-recheck.txt](../evidence/m7-ui-recheck.txt)，合计 18/18 通过）。未测项：四类平台真实凭据与权益调用、Z2S NAS 容器重启与实机表现、物理 iPhone 真机手操与录屏。 | 待填 | 通过 · 2026-12-26 |

<a id="m8"></a>

## M8 中文阅读与速读

**准备**　含代码、图片、链接的长文，短帖、无文、仅摘录样本，真机及真实获准模型。

**演示**　从外文卡片进入图文长文，分段切换双语，断网后继续，再看摘录摘要并反馈错误。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v34"></a>V34 · [34 复用结果并识别原文变化](../.scratch/phase-2/issues/34-cache.md) | 相同结果零新增调用，改默认模型仍可阅读旧结果，手动重新生成按新模型记账。输入变化标旧并按需生成，翻译与摘要隔离。刷新失败保留旧版本及时间，不覆盖收藏。 | [evidence/m8-http.txt](../evidence/m8-http.txt) · [evidence/m8-demo.txt](../evidence/m8-demo.txt) · [evidence/m8-ui.txt](../evidence/m8-ui.txt) · [evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)（Mac + iPhone 17 模拟器；真实平台与物理真机待实测） | 待实测 |
| <a id="v35"></a>V35 · [35 新外文标题和短摘录自动汉化](../.scratch/phase-2/issues/35-titles.md) | 仅对启用后新增且允许处理的外文标题与短摘录自动处理，中文优先，显示译标及原文入口。额度耗尽或超时立即展示原文，刷新不重复调用，开启 AI 不批量回填旧库。 | [evidence/m8-http.txt](../evidence/m8-http.txt) · [evidence/m8-demo.txt](../evidence/m8-demo.txt) · [evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M8-Mixed-Card`；真实平台译文质量与物理真机待实测） | 待实测 |
| <a id="v36"></a>V36 · [36 按需翻译长文并逐段对照](../.scratch/phase-2/issues/36-bilingual.md) | 按段显示已完成部分，中文、原文、双语切换不改变段落顺序，保留图片位置、链接和代码。中段失败可续译且不重扣成功段，返回保留位置，偏好重开有效，离开再进可用缓存。 | [evidence/m8-http.txt](../evidence/m8-http.txt) · [evidence/m8-demo.txt](../evidence/m8-demo.txt) · [evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M8-Partial-Resume` / `M8-Bilingual-Reader` / `M8-Offline-Detail`；物理真机录像与真实模型待实测） | 待实测 |
| <a id="v37"></a>V37 · [37 卡片摘要和详情速读](../.scratch/phase-2/issues/37-summary.md) | 尽量一次生成 40～80 字短摘要和 3～5 个可折叠要点，显示依据、模型和时间。候选由 39 接入。仅摘录明确标注，短帖保留原帖，缺内容不补写。抽查人名、数字、否定和不确定性。 | [evidence/m8-http.txt](../evidence/m8-http.txt) · [evidence/m8-demo.txt](../evidence/m8-demo.txt) · [evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M8-Excerpt-Summary`；真实模型事实抽查与候选 39 接入待实测） | 待实测 |
| <a id="v38"></a>V38 · [38 反馈错误并安全重新生成](../.scratch/phase-2/issues/38-feedback.md) | 反馈只存 NAS，记录条目与结果版本，能查看并清除。不同反馈类型可复用此入口。重新生成先查额度，失败保留旧结果，关闭 AI 仍能反馈，禁止把反馈原文送给第三方。 | [evidence/m8-http.txt](../evidence/m8-http.txt) · [evidence/m8-demo.txt](../evidence/m8-demo.txt) · [evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M8-Feedback-Sheet`；物理真机与真实平台抓包复核待实测） | 待实测 |

**通过条件**　缓存命中不增加请求，切换不乱段，限制内容不外发，摘要无已知关键事实错误，反馈不出 NAS。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| `v1.0.1`（Build `16`），2026-12-26 | HTTP/单测 `57/57 OK`（[evidence/m8-http.txt](../evidence/m8-http.txt)）；M6/M7/M8 隔离演练全部通过，`V34_PASS`～`V38_PASS` / `M8_DRILL_OK`（[evidence/m8-demo.txt](../evidence/m8-demo.txt)）；模拟器全量 UI 19/20 通过（[evidence/m8-ui.txt](../evidence/m8-ui.txt)），`testM8ChineseReadingAndSummary` 与 `testBodyDedupAndSources` 复验 2/2 通过（[evidence/m8-ui-recheck.txt](../evidence/m8-ui-recheck.txt)，合计 20/20 通过）。未测项：真实获准模型平台调用与事实抽查、Z2S NAS 实机升级、物理 iPhone 真机操作与录屏、M9 卡 39 候选接入。 | 待填 | 待验收 |

<a id="m9"></a>

## M9 推荐、讨论与事件

**准备**　一期试读样本、获准社区及受限来源、同事件与相似主题对照组。

**演示**　对比推荐、最新与热议，查看推荐依据和讨论分歧，收藏一篇报道，拆分聚合再刷新。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v39"></a>V39 · [39 筛选候选并校准评分](../.scratch/phase-2/issues/39-quality.md) | 本地去重初筛，候选再生成摘要和分项评分。验证权重总和 100、分档边界和证据不足状态。关闭 AI 仍能按本地规则筛选。短帖不因篇幅自动判低分，保留规则版本，记录与人工分歧。 | [evidence/m9-http.txt](../evidence/m9-http.txt) · [evidence/m9-demo.txt](../evidence/m9-demo.txt) · [evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)（Mac + iPhone 17 模拟器；真实模型评分与一期真实样本人工校准待实测） | 待实测 |
| <a id="v40"></a>V40 · [40 解释推荐并稳定翻页](../.scratch/phase-2/issues/40-ranking.md) | 推荐解释具体依据，卡片最多两个标签，详情可查评分并纠错。低分仍可从最新或搜索进入。翻页中新增评分不重不漏，刷新才切换新顺序，屏蔽偏好有效，最新时间和热议信号不变。 | [evidence/m9-http.txt](../evidence/m9-http.txt) · [evidence/m9-demo.txt](../evidence/m9-demo.txt) · [evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M9-Recommend-Card` / `M9-Detail-Score`；物理真机与 Z2S NAS 待实测） | 待实测 |
| <a id="v41"></a>V41 · [41 获准展示有出处的评论](../.scratch/phase-2/issues/41-comments.md) | 在真实获准讨论展示 3～5 条代表性评论，数量少时按实展示，保留作者、来源和链接，无可靠赞数则隐藏。无权限、撤回或失败时回到原讨论，受限内容不外发。区分真实热门信号和本地选取。 | [evidence/m9-http.txt](../evidence/m9-http.txt) · [evidence/m9-demo.txt](../evidence/m9-demo.txt) · [evidence/m9-live-comments.txt](../evidence/m9-live-comments.txt) · [evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)（Mac 自动化 + HN/Lobsters 只读公开接口实测 + iPhone 17 模拟器；Z2S 容器内访问与物理真机待实测） | 待实测 |
| <a id="v42"></a>V42 · [42 翻译评论并呈现不同意见](../.scratch/phase-2/issues/42-discussion.md) | 按需显示评论译文与原文，速览写明采样数并保留分歧，可反馈偏差。仅允许读取的来源不发 AI，关闭时显示可读原评论，样本不足不推断全站多数意见。 | [evidence/m9-http.txt](../evidence/m9-http.txt) · [evidence/m9-demo.txt](../evidence/m9-demo.txt) · [evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M9-Detail-Discussion`；真实 AI 模型译文/分歧总结抽查与物理真机待实测） | 待实测 |
| <a id="v43"></a>V43 · [43 比较同事件报道并手动拆分](../.scratch/phase-2/issues/43-events.md) | 先按链接去重，再用 72 小时候选和必要的 AI 判断。推荐折叠并可查看观点、原文和讨论，最新逐篇展示。收藏具体报道后拆分并重跑，纠正保持有效，原 ID、已读和收藏不变。关闭 AI 只保留已有聚合与确定性去重。 | [evidence/m9-http.txt](../evidence/m9-http.txt) · [evidence/m9-demo.txt](../evidence/m9-demo.txt) · [evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)（Mac + iPhone 17 模拟器，含 `M9-Event-Cluster` / `M9-After-Split`；真实 AI 聚合误差统计与物理真机录屏待实测） | 待实测 |

**通过条件**　分档可解释、翻页稳定、评论有依据。拆分后不错误重组，收藏和讨论链接仍可用。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| `v1.0.1`（Build `17`），2026-12-26 | HTTP/单测 `63/63 OK`（[evidence/m9-http.txt](../evidence/m9-http.txt)，含全列表译文标题与搜索断言）；M6/M7/M8/M9 隔离演练全部通过，`V39_PASS`～`V43_PASS` / `M9_DRILL_OK`（[evidence/m9-demo.txt](../evidence/m9-demo.txt)）；真实只读公开评论接口探测通过：`HN_LIVE_OK`（64 选 5 隐藏赞数）、`LOBSTERS_LIVE_OK`（14 选 5 含真实赞数）、`V2EX_POLICY: none`（[evidence/m9-live-comments.txt](../evidence/m9-live-comments.txt)）；模拟器全量 UI 19/21 通过（[evidence/m9-ui.txt](../evidence/m9-ui.txt)），修复详情容器可访问性标识及 `testSource` 滚动定位后 `testM9RecommendDiscussionAndEvents` 与 `testSource` 复验 2/2 通过（[evidence/m9-ui-recheck.txt](../evidence/m9-ui-recheck.txt)，合计 21/21 通过）；追加全列表译文标题与详情页三模式（中文/原文/双语对照）标题联动复验 4/4 通过（[evidence/m9-ui-titles.txt](../evidence/m9-ui-titles.txt)）。未测项：真实 AI 模型平台调用与评分/翻译/分歧/聚合质量抽查、Z2S NAS 实机部署与公网评论访问、物理 iPhone 真机操作与录屏、一期真实样本人工校准表。 | 待填 | 待验收 |

<a id="m10"></a>

## M10 A 版每日精选

**准备**　同一批候选、可控北京时间、真实 iPhone、断网与失败响应。

**演示**　在出刊前后打开首页，先看真实 A 版，再模拟断电补刊。展开聚合、读完返回、回看往期，最后关闭 AI。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v44"></a>V44 · [44 生成可解释的每日选单](../.scratch/phase-2/issues/44-selection.md) | 优先 24 小时，不足放宽至 48 小时，最多 10 篇，同源至多 2 篇，同主题原则上至多 3 篇，同事件 1 条。已入选的稳定条目不重复，质量不足时少选，空集有解释。每篇一句理由，可本地生成。 | [evidence/m10-http.txt](../evidence/m10-http.txt) · [evidence/m10-demo.txt](../evidence/m10-demo.txt) · [evidence/m10-ui.txt](../evidence/m10-ui.txt)（Mac + iPhone 17 模拟器；真实 AI 模型理由质量抽查待实测） | 待实测 |
| <a id="v45"></a>V45 · [45 按北京时间准时出刊并补发](../.scratch/phase-2/issues/45-edition.md) | 每天只有一份已发布版本，07:00 未完成则用本地规则标注出刊，顺序固定，恢复后只补译文与摘要。错过时间只补当天一次，不补历史，重复执行不重复入榜。生成失败时仍能读其他栏目。 | [evidence/m10-http.txt](../evidence/m10-http.txt) · [evidence/m10-demo.txt](../evidence/m10-demo.txt) · [evidence/m10-ui.txt](../evidence/m10-ui.txt)（Mac 可控时钟自动化 + iPhone 17 模拟器；Z2S NAS 实机部署与定时出刊观察待实测） | 待实测 |
| <a id="v46"></a>V46 · [46 在首页阅读 A 版封面杂志](../.scratch/phase-2/issues/46-cover.md) | 四个首页入口顺序正确，黄色 01、大图、入选理由、收藏和 02 起编号列表齐备。无图可直接读。不显示原型切换器、时长筛选或通知入口，不请求通知权限。聚合可展开，封面坏图不阻断阅读。 | [evidence/m10-ui.txt](../evidence/m10-ui.txt)（iPhone 17 模拟器，含 `M10-Edition-Cover` / `M10-Edition-NoImage` / `M10-Edition-Empty` 及 `testHomeSwipeSwitchesTabs`；物理 iPhone 真机操作与录屏待实测） | 待实测 |
| <a id="v47"></a>V47 · [47 回看往期并同步阅读进度](../.scratch/phase-2/issues/47-archive.md) | 显示预计时长和已读数，详情成功才记读，重开进度一致。可回看最近 30 天，顺序不受当日新评分影响。原文已清理时保留允许留存的索引和原站入口，过期不删除收藏。弱网回看不误显示新刊。 | [evidence/m10-http.txt](../evidence/m10-http.txt) · [evidence/m10-demo.txt](../evidence/m10-demo.txt) · [evidence/m10-ui.txt](../evidence/m10-ui.txt)（Mac + iPhone 17 模拟器，含 `M10-Edition-Archive`；物理真机与 Z2S NAS 实机待实测） | 待实测 |
| <a id="v48"></a>V48 · [48 整条阅读链路降级与恢复](../.scratch/phase-2/issues/48-fallback.md) | 原文、搜索、采集、收藏、缓存译文可用。评分和精选回退本地，原评论和已聚合内容可读。关闭后无新调用，在途结果正常核账，恢复不补刷历史或重排已发布刊物。 | [evidence/m10-http.txt](../evidence/m10-http.txt) · [evidence/m10-demo.txt](../evidence/m10-demo.txt) · [evidence/m10-ui.txt](../evidence/m10-ui.txt)（Mac 四类故障矩阵 + iPhone 17 模拟器，含 `M10-Edition-Fallback`；物理真机与真实平台故障实测待补） | 待实测 |

**通过条件**　当天只出一刊，头条和编号与 A 版一致。无通知授权，进度正确，四类降级均能继续阅读。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| `v1.0.1`（Build `18`），2026-12-26 | HTTP/单测 `69/69 OK`（[evidence/m10-http.txt](../evidence/m10-http.txt)）；M6–M10 隔离演练全部通过，含 `V44_PASS`～`V48_PASS` / `M10_DRILL_OK`（[evidence/m10-demo.txt](../evidence/m10-demo.txt)）；iPhone 17 模拟器全量 UI `22/22` 通过，含 `testM10DailyEditionAndFallback` 与 `testHomeSwipeSwitchesTabs`（[evidence/m10-ui.txt](../evidence/m10-ui.txt)）；按用户反馈恢复 M5–M9 首页左右滑动手感后 4 项关联 UI 复验 `4/4` 通过（[evidence/m10-ui-recheck.txt](../evidence/m10-ui-recheck.txt)）。未测项：物理 iPhone 真机操作与录屏、Z2S NAS 实机部署与定时出刊观察、真实 AI 模型理由质量抽查。 | 首轮全量 UI 发现 `testSource` 空库切换「最新」页时 `ProgressView` 卡住，修复 `Shiqu/Reader.swift` 与 `Shiqu/DailyEditionView.swift` 后复验 `testSource` 及全量 `22/22` 通过；随后按用户反馈恢复 M5–M9 首页左右滑动手感（恒定头部高度、状态条移入页内、`ZStack` + `withAnimation` + `HomeFeedState` 防空库卡死），`evidence/m10-ui-recheck.txt` `4/4` 通过 | 待验收 |

<a id="m11"></a>

## M11 迁移、七日试读与交付

**准备**　同一签名团队、一期验收包、Z2S、独立恢复目录、七天同版记录和脱敏账单。

**演示**　对照一期备份完成隔离升级与回退，查看首日负载和七天对照表，再从原文到精选复查 B1～B7。

| 验收项 | 集中查看的结果 | 证据位置与环境 | 结论 |
| --- | --- | --- | --- |
| <a id="v49"></a>V49 · [49 管理存储并保护收藏](../.scratch/phase-2/issues/49-retention.md) | 手机查看分类占用，清理任务、评论、结果、调用明细和过期刊物，图片缓存执行 2GB 上限。手动与定时清理均保护收藏及获准结果、未结账记录和月汇总，反馈可另行删除，重复执行无误删。 | [分类前后、清理边界与收藏](../evidence/m11-http.txt) · [模拟器存储页](../evidence/m11-ui.txt)，真机待补 | 待实测 |
| <a id="v50"></a>V50 · [50 在 Z2S 演练升级、隔离恢复与回退](../.scratch/phase-2/issues/50-restore.md) | 先升级 NAS 验旧客户端，再同签名覆盖手机。核对会话、来源、收藏、历史、分组、结果与账本，重建后仍在。缺解密材料时可读可重配，损坏备份拒绝覆盖。验证关闭 AI 和保数据回退，禁止直接用旧快照覆盖新增数据。 | [隔离恢复与拒绝覆盖](../evidence/m11-restore.txt) · [迁移计数、旧会话与无密钥重建](../evidence/m11-http.txt)，未替换实机卷 | 待实测 |
| <a id="v51"></a>V51 · [51 真机验证阅读与资源占用](../.scratch/phase-2/issues/51-device.md) | 在 512MB 初始限制下记录峰值内存、CPU、磁盘、队列和阅读延迟，对比 AI 关闭基线，记录日增量。无内存终止、异常重启、持续积压或原文等待模型。断网恢复位置，退出后清受保护缓存。 | [模拟器回归](../evidence/m11-ui.txt) · [观察方式](M11.md#v51-同版负载与回归)，24 小时仅固定样本 | 待实测 |
| <a id="v52"></a>V52 · [52 连续七天对比真实阅读体验](../.scratch/phase-2/issues/52-trial.md) | 按日登记判断耗时、抽查错误、重复、收藏、评论依据、入选理由、模型用量和实际费用。无法获取的账单或来源标待实测。记录不改善的项目、修复和复验，切换候选版本后重新建立同版观察窗口。 | [汇总自测](../evidence/m11-http.txt) · [同版七日表](#m11-同版试读记录)，无真实样本和账单 | 待实测 |
| <a id="v53"></a>V53 · [53 核对二期交付并集中签收](../.scratch/phase-2/issues/53-release.md) | 核对安装包、NAS 包、版本、迁移及回退文档、已知限制与每张卡的演示位置。数据丢失、越权、异常扣费或核心路径不通必须先修复。缺实测保持待验，用户确认后才关闭本期。 | [交付包与演示索引](M11.md) · [校验值](../evidence/m11-sha256.txt) · [隔离演练](../evidence/m11-demo.txt)，待前序实测及签收 | 待实测 |

**通过条件**　恢复后不丢新增数据，费用差异已解释，A1～A10 通过，七天真实结论齐备，阻断问题清零并经用户确认。

| 候选版本、日期 | 自动化报告与未测项 | 返工卡与复验 | 用户结论 |
| --- | --- | --- | --- |
| 1.0.1 (23) · 2026-12-26 | [本地报告与未测项](M11.md)。自动化 85/85，解包专项 9/9，模拟器首轮 23/24，账号与存储复验 2/2。未部署 Z2S、未覆盖真机，无连续 24 小时与七天账单证据。 | 49 反馈级联、撤权残留与失效任务，50 未知版本与缺表，51 报告分组和撤销操作，52 未知金额，53 包核对。见本批复验记录。 | 待验收 |

## M7 平台核验记录

| 平台 | 权益依据、日期、协议 | 模型或接入点、共享范围、限额 | 真实调用、用量、超额策略 | 状态 |
| --- | --- | --- | --- | --- |
| 火山引擎（同 Key 两个 ID） | 2026-12-26 核对官方方舟文档，OpenAI 兼容 `https://ark.cn-beijing.volces.com/api/v3/chat/completions`；仅用 `system`/`user` 角色 | 同 Key 支持 Model ID 与 `ep-` 接入点；共享范围与账户限额待控制台核实 | 模拟已测（含 `SensitiveContentDetected`、`reasoning_tokens`）；余额查询未开放显示未知；真实调用缺凭据待测 | 待实测 |
| 智谱 GLM | 2026-12-26 核对官方 PaaS v4 文档，OpenAI 兼容 `https://open.bigmodel.cn/api/paas/v4/chat/completions` | 错误码 1001-1004/1113/1211/1261/1301/1302/1303/1305 已映射；账户权益与共享范围待核实 | 模拟已测；余额查询未开放显示未知；真实调用缺凭据待测 | 待实测 |
| 商汤 | 2026-12-26 核对日日新兼容文档，`https://token.sensenova.cn/v1`（及 `api.sensenova.cn/compatible-mode/v1`） | 错误码 `code=16` 鉴权已映射；模型与共享额度待控制台核实 | 模拟已测；余额查询未开放显示未知；真实调用缺凭据待测 | 待实测 |
| 自定义 OpenAI 兼容 | 2026-12-26 标准 OpenAI Chat Completions 兼容协议 | 取决于用户配置的自建/第三方服务端；默认不支持余额查询 | 模拟已测；余额查询未开放显示未知；真实调用缺配置待测 | 待实测 |

## M11 同版试读记录

按 [V52 试读口径](M11.md#v52-七日试读)逐日另附评论依据、入选理由、退化项和复验。表中空白表示尚无真实记录。记录一个候选版本，首日同时附 CPU、峰值内存、磁盘唤醒、队列、失败和重启记录。用同一批内容对照一期与二期，先写明样本和人工判定，不能从一期记录取得的指标用关闭增强后的对照阅读补测。金额按实际币种记录，分列付费、赠金和待核账，免费额度也记录用量。

| 日期与版本 | 值得读与判断耗时 | 重复条目/浏览数 | 收藏/浏览数 | 翻译、摘要、评论及聚合错误/抽查数 | 请求、Token、费用与差额 | 故障与复验 |
| --- | --- | --- | --- | --- | --- | --- |
| 一期对照 | — | — | — | — | — | — |
| 第 1 天 | — | — | — | — | — | — |
| 第 2 天 | — | — | — | — | — | — |
| 第 3 天 | — | — | — | — | — | — |
| 第 4 天 | — | — | — | — | — | — |
| 第 5 天 | — | — | — | — | — | — |
| 第 6 天 | — | — | — | — | — | — |
| 第 7 天 | — | — | — | — | — | — |
| 七日合计 | — | — | — | — | — | — |

判断耗时从看到卡片到决定读或跳过，报告中位数。重复按人工核实的多余曝光计，收藏按新增独立文章计，合计比率用总分子除总分母。分项记录错误类型、影响与复验，分母为零写未观察。比较改善和退化，明确剩余风险后再决定是否进入三期。
