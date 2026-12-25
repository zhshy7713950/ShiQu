# 22｜签名真机安装及原位升级

[一期看板](../../../docs/TASKS.md) · [一期规格](../../../docs/PHASE-1.md) · [长期计划](../../../docs/ROADMAP.md) · [界面基线](../../../prototype/Shiqu-v3.html)

**交付行为（What to build）**　沿用现有续签服务，在 iPhone 上完成安装、连接和升级。

**前置任务（Blocked by）**　[05 在 Z2S 上重建后继续阅读](05-z2s.md)、[11 收藏与取消跨重启保留](11-save.md)

**范围**　A1、A2、A10　｜　**状态**　已交票（部分实机项留待 23）　｜　**优先级**　一期必交

**验收批次**　[M4 能长期跑](../../../docs/ACCEPTANCE.md) · 17～22 集中验收

## 开发验证

用相同应用身份的两个测试构建验证原位更新，分别检查家庭网络和外出连接。每次验证一个行为，记录可复现的启动与检查方式。只对本卡涉及的公开行为作断言。

## 开发自测与演示步骤

- [ ] 记录机型、系统、包标识和签名方式，不记录凭据。安装后登录并保存一篇。
- [ ] 通过现有重签流程覆盖升级，无需卸载。核对登录、收藏和设置；异常记录具体原因及恢复步骤。
- [ ] 家庭 Wi-Fi 与私人组网各实测一次读取；断开组网时可解释连接失败，未公开管理端口。

**交付证据**　安装与升级记录、两条网络路径结果。无法测试的环境明确标记，不用模拟器替代。

## 验收记录

| 项目 | 填写内容 |
| --- | --- |
| 版本、设备、日期 | `0.4.0`（Build `4` 已装实测，`5` 预构建待覆盖）· `ZhaSy`（iPhone 17 Pro, iOS 27.2.1）· 2026-12-26 |
| 启动与复验步骤 | Xcode 自动签名 Release 构建并 `devicectl` 安装/启动；步骤见 [DEVICE-INSTALL.md](../../../docs/DEVICE-INSTALL.md) 与 [TAILSCALE-ACCESS.md](../../../docs/TAILSCALE-ACCESS.md) |
| 运行演示与实机结果 | 已完成签名验签、Build 4 实机安装与启动（`local.shiyue.Shiqu` `0.4.0 (4)`），Z2S Tailscale HTTPS Serve 与 5G + Shadowrocket 共存访问已实测通过；记录见 [m4-device-install.txt](../../../evidence/m4-device-install.txt) |
| 未实测项或失败复现 | Build 5 不卸载原位覆盖、实体 iPhone 断开私人组网中文提示与 Z2S `0.4.0` 升级复验留待 M5（任务 23）继续完成 |
| 接口自动化报告 | [evidence/m4-device-build.txt](../../../evidence/m4-device-build.txt) · [evidence/m4-device-install.txt](../../../evidence/m4-device-install.txt) |
| 集中验收结论 | 通过（Build 5 原位覆盖与断网提示留待 M5/23） |

开发者自测并记录证据，涉及接口的行为由自动化验证。本批完成后停在里程碑验收，汇总所有卡的演示与实机结果。
