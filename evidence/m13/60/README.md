# V60 · 文章分类、授权和降级

2026-12-27，v1.0.2 工作树，基线 6a9142c。服务端指纹 `fe2804cb7c33`，按名称拼接 server/*.py 后取 SHA-256 前 12 位。模拟器 iPhone 17、iOS 27.3、Debug 1.0.1 (23)。仅用临时 SQLite、合成文章和模拟提供商，未连接生产卷、未调用真实模型。

用户确认在 M12 未签收时单独开发 60。首轮用模拟接收端核对请求内容和次数，再用认证 HTTP 查分数、分类、缓存和账本。随后确认补充模拟器详情读屏。M12 的 55～59、集中签收以及 M13 的排序均未计入本卡。

## 出站与费用

- 评分请求的文章字段限于 title、text（有效正文或摘录前 4000 字符）、post_kind、content_kind。另有固定评分指令、模型和推理配置。接收端验证合成设备名、来源别名及私人频道标记未出现。无来源关联、来源未授权时只用本地规则。批处理的摘要沿用原有独立开关，本卡未增加摘要调用。
- 20 个输入 token 和 12 个输出 token 分别按每个 1、2 微元模拟结算。一次评分加重复读取共 1 笔 44 微元，相对同用量单次评分增量 0。另一个链接的相同评分输入也只请求一次。没有新增实体识别请求。此处不能推算真实平台的 token 数或账单。
- 零预算无出站、无预扣。付费超时仅请求一次，保留待核账和本地分类。格式异常回退本地。AI 关闭时队列仍暂停，GET 评分可读取本地 features。缺正文的《红楼梦》样本仅用标题及频道，不判零分。

## 结果与限制

评分标签配合 NAS 本地中英文词表和书名号规则生成实体与主题关联。每篇至多 8 个实体，详情展开最多显示 3 组。词表范围有限，未知实体可能无匹配。缓存沿用评分指纹和版本，强制刷新仍按原流程处理。不同正文、帖子类型或讨论数据可能产生不同指纹。未做真机、真实费用、Z2S 性能或推荐质量验收。

[详情读屏](local.png) · [测试记录](tests.txt) · [专项用例](../../../server/test_m13.py)

## 复验

```sh
.venv/bin/python -m unittest server.test_m13 -v
.venv/bin/python -m unittest discover -v
bash checks/ui.sh <模拟器UDID> -only-testing:ShiquUITests/ReadingTests/testM13LocalScore -only-testing:ShiquUITests/ReadingTests/testM9RecommendDiscussionAndEvents
```
