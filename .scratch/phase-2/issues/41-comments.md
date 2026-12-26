# 41｜获准展示有出处的评论

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m9) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m9)

**M9 推荐、讨论与事件**　B5　｜　二期必交　｜　初估 1.5 人日

**直接依赖**　[24](24-migration.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

分别核查 Hacker News、V2EX、Lobsters 的读取、留存和再处理权限，选择获准来源。通过手机操作或对外接口展示实际结果。

- [x] 在真实获准讨论展示 3～5 条代表性评论，数量少时按实展示，保留作者、来源和链接，无可靠赞数则隐藏。
- [x] 无权限、撤回或失败时回到原讨论，受限内容不外发。区分真实热门信号和本地选取。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 逐源授权依据、真实样例、评论到原帖的对照。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V41](../../../docs/PHASE-2-ACCEPTANCE.md#v41)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `17`），Mac Python 3.13（含只读公开接口探测）+ iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCards41And42CommentsAndDiscussion`）；`.venv/bin/python -m checks.verify_m9`；`.venv/bin/python -m checks.live_comments`。逐源策略：HN Algolia `read_and_ai`（`local_selected`，无可靠赞数故隐藏）、Lobsters JSON `read_only`（`platform_hot`，保留赞数且禁发 AI）、V2EX `none`（需令牌，零抓取回退原讨论链接）。 |
| 自动化、演示与实机证据 | [evidence/m9-http.txt](../../../evidence/m9-http.txt)（62/62 OK）；[evidence/m9-demo.txt](../../../evidence/m9-demo.txt)（`V41_PASS: hn_local_null_likes=ok lob_hot_likes=ok v2ex_unauthorized=ok`）；[evidence/m9-live-comments.txt](../../../evidence/m9-live-comments.txt)（真实只读探测：`HN_LIVE_OK story_id=51027595` 64 选 5 隐藏赞数；`LOBSTERS_LIVE_OK story_id=uxh33q` 14 选 5 含真实赞数）；[evidence/m9-ui-recheck.txt](../../../evidence/m9-ui-recheck.txt)（验证隐藏赞数及原评论入口）。 |
| 缺口、失败原因与复验 | 无未解决自动化失败。未实测：物理 iPhone 真机操作、Z2S 容器内公网直连/分流访问 HN 与 Lobsters 评论接口。 |
