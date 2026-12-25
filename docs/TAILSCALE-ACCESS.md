# Tailscale 私人组网与 Shadowrocket 共存操作手册

适用场景：极空间 Z2S（`linux/arm64`）+ iPhone 实体机（Release 包仅允许 HTTPS 访问，且需要外网 5G 与 Shadowrocket 同时可用）。

> [!NOTE]
> 本文档不包含真实 tailnet 域名、授权链接、Auth Key 或节点 ID；实操时请将 `<你的tailnet>` 等占位符替换为你自己的值，**不要**把真实凭据提交到 Git。

## 方案与架构说明

- **不暴露明文端口**：`shiqu` 容器仅监听极空间本机 `127.0.0.1:8765`，不要将 `8765` 直接映射到公网。
- **独立 Compose 项目**：`tailscale` 与 `shiqu` 分开部署（`network_mode: host` + `--tun=userspace-networking` + `--accept-dns=false`），不依赖 `/dev/net/tun` 设备、不占用宿主机 443 端口，也不会影响 `shiqu` 的日常重启与升级。
- **内置 HTTPS 反代**：由 `tailscale serve --bg http://127.0.0.1:8765` 自动签发仅 tailnet 内部有效的 HTTPS 证书并转发到 `shiqu`。
- **为何使用自定义 `config/start.sh`**：`tailscale/tailscale:stable` 默认入口 `containerboot` 在未填写 `TS_AUTHKEY` 时会在约 60 秒后超时退出并循环重启，导致交互登录链接每分钟失效。改用 `config/start.sh` 后，`tailscaled` 持续运行并安静等待授权，同时把 `shiqu /healthz` 连通检测、登录链接与 Serve 状态写入 `state/boot.log`，排查一目了然。

---

## 一、极空间 Z2S 端部署（首次搭建 / 重建）

### 1. 准备目录与文件

在极空间「我的文件」下建立目录 `/我的文件/tailscale`，并在其中创建两个子目录：

```text
/我的文件/tailscale/
├── compose.yaml
├── config/
│   └── start.sh
└── state/        # 自动保存 Tailscale 设备状态与 boot.log，重建时务必保留
```

写入 `/我的文件/tailscale/config/start.sh`（若在 Mac 挂载盘上创建，记得执行 `chmod +x config/start.sh`）：

```sh
#!/bin/sh
set -eu
mkdir -p /var/lib/tailscale /var/run/tailscale
exec >>/var/lib/tailscale/boot.log 2>&1

echo "=== $(date -Iseconds) shiqu-z2s tailscale start ==="
echo -n "shiqu healthz: "
wget -qO- -T 5 http://127.0.0.1:8765/healthz 2>&1 || echo "UNREACHABLE"
echo ""

tailscaled \
  --tun=userspace-networking \
  --statedir=/var/lib/tailscale \
  --socket=/var/run/tailscale/tailscaled.sock \
  >/var/lib/tailscale/tailscaled.log 2>&1 &
TS_PID=$!
trap 'kill "$TS_PID" 2>/dev/null || true; exit 0' TERM INT

i=0
while [ ! -S /var/run/tailscale/tailscaled.sock ] && [ "$i" -lt 30 ]; do
  sleep 1
  i=$((i + 1))
done
sleep 1

echo "Running tailscale up..."
tailscale up --hostname=shiqu-z2s --accept-dns=false
echo "tailscale up completed."

while ! tailscale serve --bg http://127.0.0.1:8765; do
  echo "tailscale serve not ready yet (enable MagicDNS & HTTPS Certificates in Tailscale Admin -> DNS); retrying in 15s..."
  sleep 15
done

echo "=== tailscale serve status ==="
tailscale serve status
wait "$TS_PID"
```

写入 `/我的文件/tailscale/compose.yaml`：

```yaml
services:
  tailscale:
    image: tailscale/tailscale:stable
    container_name: tailscale
    restart: unless-stopped
    mem_limit: 256m
    network_mode: host
    volumes:
      - ./state:/var/lib/tailscale
      - ./config:/config
    entrypoint: ["sh", "/config/start.sh"]
```

### 2. 在极空间创建并启动项目

1. 打开极空间 **Docker → Compose → 新增项目**。
2. 填写：
   - **项目名称**：`tailscale`
   - **存储位置**：选择 `/我的文件/tailscale`
   - **配置内容**：粘贴上面的 `compose.yaml`（**不要**勾选「所有合规文件夹添加最大读写权限」）
   - 保持勾选「创建项目后立即启动」，点击 **创建**。
3. 等容器显示「运行中」后，保留 `/我的文件/tailscale/state` 目录；以后如需重启或更新镜像，只要该目录还在就无需重新授权。

---

## 二、首次授权与开启 HTTPS（一次性）

1. 打开 `/我的文件/tailscale/state/boot.log`，核对两项内容：
   - `shiqu healthz:` 应返回 `{"ok":true,...,"arch":"aarch64"}`（说明容器可连通极空间本机 `shiqu`）。
   - 找到 `To authenticate, visit:` 下方的 `https://login.tailscale.com/a/<token>`。
2. 在浏览器打开该链接，登录你的 Tailscale 账号批准 `shiqu-z2s` 加入私人网络。
3. 打开 Tailscale 管理后台：
   - **Machines** → 找到 `shiqu-z2s` → 菜单选 **Disable key expiry**（防止 180 天后密钥过期断联）。
   - **DNS** → 开启 **MagicDNS** 与 **HTTPS Certificates**（点 Enable HTTPS）。
4. 若 `boot.log` 中出现 `Serve is not enabled on your tailnet`，按日志给出的链接在浏览器点一次启用。
5. 等 15 秒内脚本自动完成重试，再次查看 `boot.log` 末尾应出现：

```text
=== tailscale serve status ===
https://shiqu-z2s.<你的tailnet>.ts.net (tailnet only)
|-- / proxy http://127.0.0.1:8765
```

记下这个专属 HTTPS 地址：`https://shiqu-z2s.<你的tailnet>.ts.net`。

---

## 三、iPhone 端接入

> iOS 同一时间只能启用一个 VPN / Network Extension。平时需要开 Shadowrocket 时，直接使用下面的**方式 A**即可同时保留私人组网与科学上网。

### 方式 A（推荐）：Shadowrocket 内置 Tailscale，与科学上网共存

1. **先关闭独立 Tailscale App**：避免两个 VPN 抢占连接。若 Shadowrocket 中找不到 Tailscale 入口，先将其更新到支持 Tailscale 的最新版本。
2. **生成 Auth Key**：
   - 打开 Tailscale 后台 **Settings → Keys**（`https://login.tailscale.com/admin/settings/keys`）。
   - 点击 **Generate auth key**，建议勾选 **Reusable**（方便重装或换机复用），复制生成的 `tskey-auth-...` 密钥。
3. **在 Shadowrocket 中接入 Tailscale**（按你当前版本界面二选一）：
   - **入口 1（节点方式）**：首页右上角 **`+`** → **类型** 选择 **`Tailscale`** → 填入刚复制的 Auth Key 并保存，记住节点名称（如 `Tailscale-Z2S`）。
   - **入口 2（内置开关方式）**：右下角 **设置** → 进入 **Tailscale** → 填入 Auth Key 并开启。
4. **配置分流规则**（打开底部 **配置** → 当前配置 → **编辑配置** 或 **规则 → `+`**）：
   - 若使用 **入口 1（节点方式）**，在 `[Rule]` 靠前位置添加（节点名替换为你保存的名字）：
     ```text
     DOMAIN,shiqu-z2s.<你的tailnet>.ts.net,Tailscale-Z2S
     ```
   - 若使用 **入口 2（内置开关方式）**，确保以下两条位于 `[Rule]` 靠前位置，避免被第三方规则劫持进代理节点：
     ```text
     DOMAIN-SUFFIX,ts.net,DIRECT
     IP-CIDR,100.64.0.0/10,DIRECT
     ```
5. **切换路由模式并测试**：
   - 首页选中平时使用的代理节点，**全局路由** 设为 **配置**（**不要**选全局「代理」），打开连接开关。
   - **5G / 外网双验证**：
     - 平时需要代理的网站可正常打开；
     - Safari 打开 `https://shiqu-z2s.<你的tailnet>.ts.net/healthz`，应返回 `{"ok":true,...}` 且无证书警告；
     - 打开「拾趣」，服务地址填入 `https://shiqu-z2s.<你的tailnet>.ts.net`（末尾不要多打 `/` 或空格），登录自有账号并刷新文章列表。
6. **关闭手机节点密钥过期**：回到 Tailscale 后台 **Machines**，给 Shadowrocket 注册出的新设备也点一下 **Disable key expiry**。

### 方式 B（备选）：独立官方 Tailscale App

适合不使用 Shadowrocket 或临时排查连通性：

1. 在非国区 App Store 安装 **Tailscale**，用同一账号登录并允许添加 VPN 配置。
2. 先关闭 Shadowrocket，再打开 Tailscale 顶部开关显示 **Connected**（确认列表中 `shiqu-z2s` 在线）。
3. 打开 Safari 测试 `https://shiqu-z2s.<你的tailnet>.ts.net/healthz`，再到「拾趣」登录。

---

## 四、日常维护与排错

| 现象 | 常见原因与处理 |
| --- | --- |
| 拾趣提示「无法解析服务地址，请检查私人组网」 | 检查 Shadowrocket 是否已连接、是否处于「配置」模式而非全局「代理」模式、分流规则是否包含 `.ts.net` / `100.64.0.0/10`。 |
| 拾趣提示「NAS 暂不可达」或一直转圈 | 检查 Tailscale 后台 `shiqu-z2s` 是否在线、极空间 `shiqu` 容器是否运行中、查看 `state/boot.log` 末尾是否有异常。 |
| 外网网页打不开、只能访问极空间 | 确认小火箭分流规则未把普通流量误导给 Tailscale，或 Tailscale 中未启用 Exit Node 接管全局流量。 |
| 用了几个月突然连不上 | 去 Tailscale 后台 **Machines** 检查 `shiqu-z2s` 或手机设备是否 Key Expired；重新授权并开启 **Disable key expiry**。 |
| 极空间 `tailscale` 容器异常或需查看细节 | 检查 `/我的文件/tailscale/state/boot.log` 与 `tailscaled.log`；注意 `state/` 目录一旦删除，需要重新打开授权链接绑定。 |
| 重装 Shadowrocket 或换新 iPhone | 使用之前保存或新生成的 Auth Key 按「方式 A」重新接入，再将 `shiqu-z2s` 地址填入「拾趣」登录即可（所有收藏和订阅都在极空间 `/data`）。 |
| 安全与隐私提醒 | Auth Key（`tskey-auth-...`）、一次性登录链接和真实 `.ts.net` 域名均属于私人网络敏感信息，不要公开分享或提交到仓库。 |
