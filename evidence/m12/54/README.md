# V54 升级与首次选择 · 2026-12-27

本地工作树基于 44de6dc，服务端指纹 7bc869d92564（按文件名排序拼接 server/*.py 后取 SHA-256 前 12 位）。iPhone 17 模拟器运行 Debug 1.0.1 (23)，沿用工程默认构建号。未向实体设备安装或向 NAS 写入。

## 版本核对

- [M11 部署记录](../../z2s-m11-deploy.txt)中的服务归档和 Build 24 IPA 均核对 SHA-256 一致。另有后续上传的 rec 包，29 个服务端 Python 文件与 44de6dc 一致。两份归档的 SHA-256 见[演练记录](upgrade.txt)。
- 只读查询已配对 iPhone，拾趣版本 1.0.1 (31)。本机 Build 31 IPA 的 SHA-256 为 8ef2bb8df9214a3b650b24525be97e83e7b5a9f36ee9d839bf86452b6e563553。真机仅查版本号。
- [12 月 27 日分段观察](../../m5-1227.json)最近段为 1e414c671b16，截止 11:29:52。未取得实时 NAS 指纹。部署记录说明容器含额外文件，不能将本地归档计算值当作实时指纹。

## 隔离验证

运行 `.venv/bin/python -m checks.verify_m12`，需要本地 .build/m11 和 .build/rec 下原始 shiqu-src.tar.gz。分别用旧代码建合成库、登录、取游标、制作备份。每包同一备份恢复到两个新目录。两次启动均未选择，三项导入量为零。确认时刻向前整 30 天计入，再早一秒排除。喜欢与收藏均早于 30 天。两条分支的历史、收藏、喜欢逐条 ID 及旧游标第二页均一致。导入分支额外注入 SQLite 写入中断，重启后未选择，重试成功。[升级前后计数](upgrade.txt)

运行 `.venv/bin/python -m unittest discover -v` 和 `bash checks/ui.sh <模拟器UDID> -only-testing:ShiquUITests/ReadingTests/testM12Fresh -only-testing:ShiquUITests/ReadingTests/testM12Import`。另回归 testAccount 与 testM11Storage。[测试摘要](tests.txt)

[首次选择录像](choice.mp4)使用独立的 24 篇合成收藏。约 00:05 从零开始，00:20 导入，00:35 重开查看。[未选截图](choice.png) · [导入截图](imported.png)

首选放在「我的 → 兴趣画像」，无默认勾选。以 NAS 账号为单位，重复同选返回已有结果，冲突选择提示重新查看。此卡仅建立学习起点和导入明细。旧推荐逻辑未变，控制旧路径归 V58。弱网、深浅色、大字、实体设备与 M12 集中体验待验。
