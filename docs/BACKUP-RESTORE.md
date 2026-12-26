# 拾趣备份、清理与恢复操作说明（任务 21）

适用版本：`0.4.0`。所有数据位于容器挂载目录 `/data`（极空间 Z2S 示例为 `/shiqu/data` 或 `/Docker/shiqu/data`）。

## 1. 自动保留策略与图片缓存上限

- **普通文章保留期（0.5.0 起从收录时间算起）**：默认 `30` 天（可通过环境变量 `SHIQU_RETENTION_DAYS` 调整）。超过保留期且**未收藏**的普通条目及对应 `entries` 记录会被自动清理。
- **收藏免清理**：已加入 `saves` 的文章、正文块 `blocks`、以及个人历史和收藏夹关系不受自动清理影响；即使原订阅源已被移除，已收藏内容仍可读。
- **图片磁盘缓存**：服务端代理的配图保存在 `<data_dir>/media_cache/`，默认上限 `2 GB`（`SHIQU_MEDIA_CACHE_MAX_BYTES`）。超限时按 `LRU` 淘汰，且优先保留已收藏文章的配图。
- **手动执行一次清理**：

```sh
python -m server cleanup --data-dir /data --retention-days 30 --media-max-bytes 2147483648
```

## 2. 一致性在线备份（兼容 SQLite WAL）

不要直接复制运行中的 `reader.sqlite` 文件。使用内建 `backup` 子命令调用 SQLite 在线备份接口并生成含 `manifest.json`（SHA-256 校验和与各表计数）的压缩包：

```sh
python -m server backup --data-dir /data --output /backup/shiqu-$(date +%Y%m%d-%H%M).tar.gz
```

## 3. 在隔离测试卷恢复与校验

`restore` 子命令会在写入前依次校验压缩包路径安全（防路径穿越/符号链接）、`manifest.json` 与 SHA-256 校验和、`PRAGMA integrity_check == ok`、以及全部核心表完整性。**若目标目录已存在 `reader.sqlite`，将立即拒绝并退出，绝不覆盖现有卷。**

```sh
# 1. 恢复到一个全新的空目录（不要指向正在使用的 /data）
mkdir -p /shiqu/restore-test
python -m server restore --backup /backup/shiqu-YYYYMMDD-HHMM.tar.gz --target-dir /shiqu/restore-test

# 2. 用临时容器挂载 /shiqu/restore-test 到 /data（使用独立端口如 8767），登录核对：
#    - 收藏总数与正文
#    - 文件夹名称与归类计数
#    - 阅读历史、喜欢与屏蔽频道
#    - 订阅源列表与健康配置
```

## 4. 回滚原则

- 任何备份损坏、校验和不匹配或目标卷非空时，`restore` 会报错中止并保持现有卷和服务完全不变。
- 正式切换前始终保留原目录至少一份只读快照（例如重命名 `/Docker/shiqu/data` → `/Docker/shiqu/data.bak-YYYYMMDD`），待新卷验证登录与收藏正常后再清理旧备份。

## 5. 本地演练记录

运行命令：`.venv/bin/python -m checks.verify_restore | tee evidence/m4-restore.txt`。
