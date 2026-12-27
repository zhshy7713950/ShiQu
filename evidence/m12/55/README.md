# V55 有效阅读 · 2026-12-27

审查基线 6a9142c。已有卡 60 改动单独归档在 a2bc91e。服务端工作树指纹 b77f4f5059a4，按文件名排序拼接 server/*.py 后取 SHA-256 前 12 位。iPhone 17 模拟器，Debug 1.0.1 (23)，临时库、合成文章与回环服务，未部署到真机或正式卷。

## 计时与回读

- [模拟器时间轴](ui.txt)记录实际前后台切换。点进详情后以单调时钟安排 20 秒时退到桌面，后台等待 60 秒并回读，再激活 11 秒后返回列表。XCUITest 点击与转场有耗时，检查点和累计值各允许 1 秒误差。首次按正文元素出现后再等待 20 秒，实测 33.311 秒，包含自动化等待。修正测试计时起点后复跑，保留原始毫秒值。最终轮后台结束读到 20112 毫秒，再次返回后累计 31463 毫秒，只有一次访问。
- [HTTP 回归](http.txt)使用独立样本。向同一访问依次提交 20000、31000、31000、20000 毫秒，预期仅 1 次、31000 毫秒、最远 86%、来源为精选。重新打开并达到有效时长才增加回读。会话撤销、无效场景、越界进度和冲突访问 ID 分别验证。
- [升级回归](upgrade.txt)用两份已校验的旧服务包执行 V54，从零、导入、回滚重试、旧会话和分页均通过。

## 实现选择与范围

本卡试用 3 秒门槛，过滤误触并保留短文阅读。门槛按一次详情内前台累计时长计算，达到门槛后计入完整时长。2999 毫秒不计，3000 毫秒计。进度取正文区域在视口内到达的最远百分比，排除评论和推荐区。原文与反馈弹层、后台和离线缓存页均不计时。上报失败不建离线写队列，可能丢失最后一段。历史和精选已读仍可立即查看。

新版只打开即退出时，已读标记不能用于推荐或日后导入。未选择时仅更新原有历史的有效阅读时间，不保存详细学习事件。旧客户端没有时长，保留旧记录兼容口径。首次选择后近 30 天阅读加权只取导入阅读及有效访问，按文章去重。卡 56 再处理信号权重。

分享测试使用系统分享面板和仅存在于 Debug 模拟器 UI 测试中的本机接收器，不向外发内容。取消、拷贝不计。成功回调只接受可识别的发送方式，如信息、邮件和隔空投送。未知第三方扩展不计，真机跨应用投递待验。离线演练使 NAS API 不可用，合成原文指向独立可访问的回环地址，验证缓存详情仍能调起 Safari，重连后无补报。

## 复验

从仓库根目录执行。升级演练需要本地存档，条件同 [V54](../54/README.md)。

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m checks.verify_m12
bash checks/ui.sh "$SIMULATOR" \
  -only-testing:ShiquUITests/ReadingTests/testV55Foreground \
  -only-testing:ShiquUITests/ReadingTests/testV55Progress \
  -only-testing:ShiquUITests/ReadingTests/testV55QuickExitAndOfflineOriginal \
  -only-testing:ShiquUITests/ReadingTests/testV55Share \
  -only-testing:ShiquUITests/ReadingTests/testM12Import \
  -only-testing:ShiquUITests/ReadingTests/testM13LocalScore \
  -only-testing:ShiquUITests/ReadingTests/testRead \
  -only-testing:ShiquUITests/ReadingTests/testM5ReadingShortcuts
```

首轮 8 项 UI 中 7 项通过。testM5ReadingShortcuts 点击“最新”时其他应用切到前台，Xcode 日志记录拾趣重新激活，录像与界面树显示仍选中“精选”，未进入长按步骤。未改变产品或测试逻辑，按原顺序重跑 testM12Import、testM13LocalScore、testM5ReadingShortcuts，3/3 通过。四项 V55 专项均首轮通过。
