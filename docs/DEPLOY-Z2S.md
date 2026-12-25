# 拾趣 Z2S 部署与重建指南（任务 05）

适用目标：极空间 Z2S（4GB 内存，`linux/arm64`），单容器运行 FastAPI + SQLite + 后台定时采集，数据持久化在 `/data`。

> [!NOTE]
> 2026-12-25 已在 Z2S-5AEK 完成第 5 节的 Compose 实测。第 1～2 节是自建镜像的备选流程，本次未构建该镜像。

## 1. 构建并导出 ARM64 镜像（在装有 Docker 的机器上执行）

```sh
docker buildx build --platform linux/arm64 -t shiqu-server:0.2.0 --load .
docker save shiqu-server:0.2.0 -o shiqu-server-0.2.0-arm64.tar
```

也可以直接使用仓库根目录的 [docker-compose.yml](../docker-compose.yml) 部署：

```sh
docker compose up -d
```

## 2. 极空间 Z2S 图形界面配置步骤

1. 打开极空间 **Docker → 镜像 → 本地镜像 → 导入**，选择 `shiqu-server-0.2.0-arm64.tar`。
2. 在 Z2S 存储空间建立持久化目录（例如 `/Docker/shiqu/data`），不要放在临时目录。
3. 创建容器：
   - **架构/镜像**：`shiqu-server:0.2.0`（`linux/arm64`）
   - **容器名称**：`shiqu`
   - **重启策略**：`总是重启`（或 `unless-stopped`）
   - **内存限制**：`512 MB`（4GB Z2S 建议值）
   - **存储映射**：`/Docker/shiqu/data` → `/data`（读写）
   - **端口映射**：`8765`（容器）→ `8765`（主机，建议仅限内网/反代访问）
   - **环境变量**：
     - `SHIQU_HOST=0.0.0.0`
     - `SHIQU_PORT=8765`
     - `SHIQU_DATA_DIR=/data`
     - `SHIQU_POLL_INTERVAL=30`
     - （可选）若 Z2S DNS 解析异常，可填 `SHIQU_NASA_IP=<核对后的公网 IPv4>`
4. 启动后打开容器 **SSH / 终端**，首次初始化唯一本地账号（密码 12～256 位，交互输入不落日志）：

```sh
python -m server init
```

5. 忘记密码时，在同一终端执行（会清空旧会话但保留文章、订阅配置）：

```sh
python -m server reset
```

## 3. HTTPS 接入说明

拾趣客户端 Release 包只允许 HTTPS 地址（仅 Debug 模拟器允许 `http://127.0.0.1`）。请通过极空间自带反向代理、路由器或私人组网网关将 `https://<你的域名或内网证书地址>` 转发到 Z2S 本机 `http://127.0.0.1:8765`。**不要**把无 HTTPS 的 8765 端口直接暴露到公网。

已实测的私人组网与手机端共存方案见：[Tailscale 私人组网与 Shadowrocket 共存操作手册](TAILSCALE-ACCESS.md)。

## 4. 验收与重建复验步骤

1. **检查架构与健康状态**（无需登录，不含业务数据）：
   ```sh
   curl http://<Z2S内网IP>:8765/healthz
   # 预期: {"ok":true,"version":"0.2.0","arch":"aarch64"}
   ```
2. **确认未登录拒绝**：
   ```sh
   curl -i https://<你的地址>/v1/posts
   # 预期: HTTP 401
   ```
3. **同步真实源并阅读**：在 iPhone 登录 → 「我的 → 信息源」确认 NASA 启用 → 刷新后打开一篇真实文章并点「查看原文」。
4. **保留数据卷重建容器**：
   - 在极空间删除 `shiqu` 容器（**保留** `/Docker/shiqu/data` 目录）。
   - 按同样参数重新创建并启动容器。
   - **不**再执行 `python -m server init`，**不**手工重新导入订阅；在手机重开拾趣，仍应保持登录并读到重建前的同一篇文章和全部订阅配置。

## 5. Z2S-5AEK 实测 · 2026-12-25

| 项目 | 实测结果 |
| --- | --- |
| 系统 | Linux aarch64，python:3.13-slim，Python 3.13.18，服务 0.2.0 |
| 配置 | 我的文件/shiqu → /shiqu，数据在 /shiqu/data，依赖在 /shiqu/pkgs，512 MB，unless-stopped，127.0.0.1:8765 → 8765 |
| [首次运行日志](../evidence/z2s-verify.txt) | abb75cd1adfa，健康检查正常，匿名 401，登录成功。NASA 后台新增 10，随后两次 POST /v1/refresh 均为 200，均新增 0 |
| [重建日志](../evidence/z2s-rebuild.txt) | e2b65dfbcb64，匿名 401。未重新初始化、登录、手动刷新或导入。原会话 1 读到 NASA 订阅 1 和 10 篇文章，文章 1 标题、链接相同且有正文。随后撤销验证会话 |
| 资源 | 重建后约 43 秒 RAM 55.1 MB，CPU 0.87%，为瞬时值。未采集峰值 |
| Mac 客户端 | 极空间容器「远程访问」建立临时中转，本次 http://127.0.0.1:10002/healthz 返回 aarch64，匿名 /v1/posts 返回 401。根路径返回 404 属正常。中转窗口需保留，重开时端口可能变化。独立 HTTPS 与实体 iPhone 待测 |

### 复现方法（仅用于全新测试目录）

1. 在项目根目录生成部署包。不要覆盖正在使用的卷。

```sh
mkdir -p .build/upload/shiqu
cp checks/z2s/{compose.yaml,probe.py,start.sh} .build/upload/shiqu/
COPYFILE_DISABLE=1 tar -czf .build/upload/shiqu/shiqu-src.tar.gz server/{__init__,__main__,app,auth,extract,library,maintenance,net,source,storage}.py -C server requirements.txt
cp -R catalog .build/upload/shiqu/
mkdir -p .build/upload/shiqu/checks
cp checks/{__init__,verify_catalog,verify_restore}.py .build/upload/shiqu/checks/
cp checks/z2s/m4_verify.py .build/upload/shiqu/
```

2. 上传整个 shiqu 目录到个人空间。Docker → Compose → 新增项目，存储位置选该目录，粘贴 [配置](../checks/z2s/compose.yaml)。首次运行去掉 SHIQU_PORT 和 SHIQU_POLL_INTERVAL 两行，服务默认值为 8765 和 30。无需授予所有文件夹最大读写权限。
3. [启动脚本](../checks/z2s/start.sh) 安装锁定依赖并运行服务。[验证脚本](../checks/z2s/probe.py) 在空卷设置随机测试账号。等待项目日志出现 M2 baseline PASS。两轮之间 data/m2.session 含临时凭据，不要分享目录或上传该文件。
4. 同配置点击重新构建可能沿用旧容器。补回上述两个默认值，保存后点重新构建，保持原镜像和挂载，确认日志出现 M2 rebuild PASS 且容器 ID 已变化。脚本随后注销测试会话、移除临时文件，用 data/m2.done 标记完成。后续启动跳过探针。
5. 在容器终端使用 `python -m server reset` 可设置自己的拾趣账号，会清除全部现有会话并保留文章与订阅。独立 HTTPS 接入参见第 3 节。
