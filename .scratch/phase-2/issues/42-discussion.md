# 42｜翻译评论并呈现不同意见

[二期规格](../../../docs/PHASE-2.md) · [看板](../../../docs/PHASE-2-TASKS.md#m9) · [集中验收](../../../docs/PHASE-2-ACCEPTANCE.md#m9)

**M9 推荐、讨论与事件**　B5　｜　二期必交　｜　初估 1 人日

**直接依赖**　[41](41-comments.md)、[34](34-cache.md)、[38](38-feedback.md)。另需上一批集中通过。状态以看板为准。

## 交付与演示

打开包含相反观点及外文回复的获准样本。通过手机操作或对外接口展示实际结果。

- [x] 按需显示评论译文与原文，速览写明采样数并保留分歧，可反馈偏差。
- [x] 仅允许读取的来源不发 AI，关闭时显示可读原评论，样本不足不推断全站多数意见。

## 开发自测

- [x] 先用上述行为建立失败用例，逐项实现和回归。固定输入、时间与平台响应，记录实测与模拟的差异。
- [x] 原评论、译文、速览、外发范围及失败截图。标明版本、环境、复现步骤和证据位置，不记录真实密钥、私人内容或登录凭据。
- [x] 对照 [V42](../../../docs/PHASE-2-ACCEPTANCE.md#v42)，将自动化结果、未实测项及失败复验写入下表。仅更新自测状态，批次结论由集中验收记录。

| 记录 | 结果 |
| --- | --- |
| 日期、版本、环境 | 2026-12-26，`v1.0.1`（Build `17`），Mac Python 3.13 + iPhone 17 模拟器（iOS 27.3） |
| 命令、样本与步骤 | `.venv/bin/python -m unittest discover -s server -p 'test_*.py' -v`（`TestCards41And42CommentsAndDiscussion`）；`.venv/bin/python -m checks.verify_m9`；`testM9RecommendDiscussionAndEvents`。验证评论按需翻译与原文展开、讨论速览显式标注采样数与分歧观点、`read_only` 来源调用翻译/速览返回 403 且零出站、AI 关闭返回 409 且保留原评论、样本 <2 条零调用提示样本不足、反馈备注不外发。 |
| 自动化、演示与实机证据 | [evidence/m9-http.txt](../../../evidence/m9-http.txt)（62/62 OK）；[evidence/m9-demo.txt](../../../evidence/m9-demo.txt)（`V42_PASS: translate=ok dissent_overview=ok readonly_403=ok`）；[evidence/m9-ui-recheck.txt](../../../evidence/m9-ui-recheck.txt)（含 `M9-Detail-Discussion` 附件通过）。 |
| 缺口、失败原因与复验 | 首次 UI 测试因 `detail-comments-section` / `comments-overview-card` 缺少 `.accessibilityElement(children: .contain)` 导致子控件不可见，已修复并复验通过。未实测：真实 AI 模型对英文长评论的译文与分歧总结抽查、物理 iPhone 真机操作。 |
