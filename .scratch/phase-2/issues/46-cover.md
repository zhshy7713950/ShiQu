# 46｜在首页阅读 A 版封面杂志

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m10) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m10)

**M10 A 版每日精选**　B7　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[45](45-edition.md)、[36](36-bilingual.md)、[37](37-summary.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

按第四版左图对比有图头条、无图头条、单篇和空刊。通过手机操作或对外接口展示实际结果。

- [x] 四个首页入口顺序正确，黄色 01、大图、入选理由、收藏和 02 起编号列表齐备。无图可直接读。
- [x] 不显示原型切换器、时长筛选或通知入口，不请求通知权限。聚合可展开，封面坏图不阻断阅读。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 真机首页、空态、无图和聚合入口对照图。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V46](../../../docs/PHASE-2-ACCEPTANCE.md#v46)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `18`），Mac + iPhone 17 模拟器 `56236763-272E-4BFD-815B-DF3F8DC23799` |
| 命令、样本与步骤 | `./checks/ui.sh 56236763-272E-4BFD-815B-DF3F8DC23799`（含 `testHomeSwipeSwitchesTabs` 与 `testM10DailyEditionAndFallback`）及静态边界检查。对照 `prototype/compare-v4.png` 左图验证 4 栏顺序（精选/推荐/最新/热议，默认精选）、黄色 01 折叠书签与大图封面、入选理由高亮、收藏按钮、02 起圆角紧凑编号列表、同事件聚合展开、封面 502 坏图与无图自动退回文字头条卡、空刊解释态，以及零原型切换器/时长筛选/通知授权请求。 |
| 自动化、演示与实机证据 | [evidence/m10-ui.txt](../../../evidence/m10-ui.txt)（22/22 模拟器 UI 全量通过，含 `testM10DailyEditionAndFallback` 68.93s、`testHomeSwipeSwitchesTabs` 23.76s 及 `M10-Edition-Cover` / `M10-Edition-NoImage` / `M10-Edition-Empty` 截图附件）；[evidence/m10-http.txt](../../../evidence/m10-http.txt)（69/69 OK）；[evidence/m10-demo.txt](../../../evidence/m10-demo.txt)（M6–M10 全量通过）。 |
| 缺口、失败原因与复验 | 首轮 UI 全量发现 `testSource` 切至空库「最新」页时 `TabView(.page)` 中 `ScrollView` 动态 `.id` 导致 `ProgressView` 卡住，已于 `Shiqu/Reader.swift` 与 `Shiqu/DailyEditionView.swift` 固定页面与容器标识并复验 `testSource`（39.30s）及全量 22/22 通过。未实测：物理 iPhone 真机操作/录屏、Z2S NAS 实机部署与定时出刊观察、真实 AI 模型理由质量抽查待实测。批次结论待集中验收。 |
