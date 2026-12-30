# 拾趣备份、清理与恢复操作说明（M19）

所有数据位于容器挂载目录 `/data`（极空间 Z2S 示例为 `/shiqu/data` 或 `/Docker/shiqu/data`）。

## 1. 自动保留策略与图片缓存上限

- **普通文章保留期（0.5.0 起从收录时间算起）**：默认 `30` 天（可通过环境变量 `SHIQU_RETENTION_DAYS` 调整）。超过保留期且**未收藏**的普通条目及对应 `entries` 记录会被自动清理。
- **收藏免清理**：已加入 `saves` 的文章、正文块 `blocks`、以及个人历史和收藏夹关系不受自动清理影响；即使原订阅源已被移除，已收藏内容仍可读。
- **图片磁盘缓存**：服务端代理的配图保存在 `<data_dir>/media_cache/`，默认上限 `2 GB`（`SHIQU_MEDIA_CACHE_MAX_BYTES`）。超限时按 `LRU` 淘汰，且优先保留已收藏文章的配图。
- **手动执行一次清理**：

```sh
python -m server cleanup --data-dir /data --retention-days 30 --media-max-bytes 2147483648
```

## 2. 一致性在线备份（兼容 SQLite WAL）

服务默认在数据目录的 `backups` 下每日备份并验证。**同盘备份无法防止磁盘故障。** 独立卷请先在 NAS 确认已挂载，在卷根创建 `.shiqu-volume`，写入该卷专用的非空标识。将此卷挂入容器，设置 `SHIQU_BACKUP_DIR` 为容器内绝对路径、`SHIQU_BACKUP_VOLUME` 为相同标识，确保运行用户可以写入。切勿在未挂载的同名路径创建标记。卷应专用，轮换会回收无引用的块。

保留最近 7 个有备份的 UTC 日、4 个 ISO 周、6 个自然月中各自最新的恢复点，重叠只存一次。每个恢复点以 SHA-256 命名，清单列出数据库和归档依赖的全部 4 MiB 块，尾块可更小。迁移需连同 `blocks/` 目录复制。不要只复制 JSON 或在线库。备份含私人数据、账号校验材料及加密配置，应限制访问并另存主密钥。生成快照需额外的数据库临时空间，验证和恢复还需完整副本空间。

App 入口见 [M19](M19.md)。以下命令用于显式指定已确认可用的本地备份目录，独立挂载日常操作优先使用配置了卷标识的服务。读取输出的 `id` 选择恢复点。旧 `.tar.gz` 输出仅适用于没有归档快照的库。

```sh
python -m server backup --data-dir /data --output /backup
```

## 3. 在隔离测试卷恢复与校验

`--data-dir` 提供现行授权目录，`--target-dir` 必须是尚未创建的路径。支持新版清单、旧版 tar.gz 及完整收藏 ZIP。新版总量上限 128 GiB，清单上限 32 MiB，旧包仍执行 512 MiB 单项限制。阻止覆盖，校验失败不发布目标。仅恢复可信备份，摘要用于检错。

```sh
python -m server restore --data-dir /data --backup "/backup/${ID}.json" --target-dir /shiqu/restore-test
```

恢复后核对收藏、正文、图片、文件夹、阅读记录和订阅状态。恢复副本会清除旧会话及媒体缓存索引，并按当前权限清理快照。缺少主密钥时先只读核对，不要开启付费服务。仅在确认隔离网络和调度后再启动副本。

## 4. 回滚原则

- 任何备份损坏、校验和不匹配或目标卷非空时，`restore` 会报错中止并保持现有卷和服务完全不变。
- 正式切换前始终保留原目录至少一份只读快照（例如重命名 `/Docker/shiqu/data` → `/Docker/shiqu/data.bak-YYYYMMDD`），待新卷验证登录与收藏正常后再清理旧备份。

## 5. 本地演练记录

运行命令：`.venv/bin/python -m checks.verify_restore | tee evidence/m4-restore.txt`。
