# 设备与服务清册

> **唯一现状台账。** 这里只写"现在是什么"，不写"怎么配"。怎么装、怎么回滚在
> 各 `SERVER_*.md` 里；改一次现状只改这里，别在别的文档里再抄一遍。
>
> 最后核对：2026-11-23（`scripts/fleet-status` + 逐个域名实测 + `home.` 上线）。

## 1. 纳管主机（四台）

| 别名 | 机器 | 地址 | 怎么进 | 常开 | 配置源 | 主要服务 |
| --- | --- | --- | --- | --- | --- | --- |
| `main` | LENOVO 21LG 笔记本（`#main`） | tailscale `100.98.145.40` | 本机 | 基本常开 | nixos-infra flake | pi-web `30141`、vaultwarden `127.0.0.1:8222`、artex `127.0.0.1:8787/8788`、cloudflared（隧道 `laptop-main`）、DS Bot `127.0.0.1:35721` |
| `nixos` | KOLOE 小主机（`#nixos`） | tailscale `100.107.6.15` | `ssh nixos` | **不保证 24h** | nixos-infra flake | Caddy、artex `127.0.0.1:8787/8788`、openmausbot `127.0.0.1:8799/8800`、mihomo `7897/7898`、x11vnc `127.0.0.1:5900` |
| `az` | Azure 印度（hostname `india`，Ubuntu 22.04） | tailscale `100.125.26.18` | `ssh az` | 常开 | **手工**，不在 flake | cloudflared（隧道 `az`）、VLESS+WS `127.0.0.1:8080` |
| `hw` | 华为云（hostname `hcss-ecs-1e04`，Debian 12） | tailscale `100.85.48.79` | `ssh hw` | 常开 | **手工**，不在 flake | sshd；`frps.service` 已停用（见 §2） |

- 四台 ssh 别名全部写 tailscale `100.x`，不再需要代理或跳板；`az` 原来那条 `ProxyCommand` 已删。
- 两台云主机的公网地址仅作备案：`az` = `52.231.71.121`（国内直连被墙）、`hw` = `183.87.144.211`。
- `main` 的 pi-web 绑在 `0.0.0.0`（同网段可达），其余服务都只绑 loopback。

## 2. 对外入口

| 域名 | 走到哪 | 后端 | 状态（2026-11-23 实测） | 鉴权 |
| --- | --- | --- | --- | --- |
| `pi.20050917.xyz` | 隧道 `laptop-main` | `127.0.0.1:30141` | 307 → 登录页 | pi-web 密码 |
| `vault.20050917.xyz` | 隧道 `laptop-main` | `127.0.0.1:8222` | 200 | Vaultwarden 账密 |
| `home.20050917.xyz` | 隧道 `laptop-main` | `127.0.0.1:3000`（Homepage，见 `deploy/homepage/`） | 200 | **无**（公开可读，待定） |
| `az.20050917.xyz` | 隧道 `az`（`4fa56e9c-…`） | `127.0.0.1:8080` VLESS+WS | 404（按路径走，正常） | VLESS uuid |
| `teamup.20050917.xyz` | A 记录 → `20.89.19.232` | 直连 nginx | 200 | 应用自身 |
| `bot.20050917.xyz` | A 记录 → `183.87.144.211`（hw，旧 OpenMausBot）；目标隧道 `laptop-main` | 目标 `127.0.0.1:9120`（Hermes Webapp，未上线） | 200：hw 上 Caddy 仍应答旧 MausBot 页面；本机 `9120` 未监听 | 应用自身（迁移后改 Hermes 账密） |

- 通配 `*.20050917.xyz` → `52.231.71.121`（az）：没单独建过记录的域名都会落到 az。
- 隧道 `laptop-main` 的 ingress 在云端（`config_src=cloudflare`），**以 API/面板为准**，不在本仓库；这里只记结果。
- `artex.20050917.xyz` **目前公网可达（2026-12-08 实测 200），与 11-23「断掉」的决定相反**。链路：DNS A → `183.87.144.211`（hw）→ hw `frps`（按 SNI 路由，TLS 直通）→ nixos `frpc-artex`（`hosts/nixos/frp.nix`，`wantedBy=multi-user.target`，一直在跑）→ nixos Caddy `127.0.0.1:8787` → artex 容器。11-23 那次只是手动 `stop` 了 hw 上的 `frps`；hw 侧 `frps` 后来被重新拉起（同机还承载 `*.yulinsec.cn`，启停不由我们定），nixos 的 `frpc-artex` 随即把入口自动带回来。实测控制台 HTML 公开可读（`<title>ARTEX — 自主渗透测试控制台</title>`），`/api/tasks` 未鉴权返回 401。**要真正断掉必须在我们这侧停用 `frpc-artex`（`hosts/nixos/frp.nix` 去掉 `wantedBy`，或 nixos 上 `systemctl disable --now frpc-artex`）；只指望 hw 的 `frps` 保持停止不可靠。** 备援入口的原始设计见 `docs/SERVER_INGRESS.md` §11。
- `bot.20050917.xyz` 改作 **Hermes Webapp 入口**（2026-12-04 决定，原 OpenMausBot 用途不再保留）。现状（2026-12-05 实测）：DNS 仍是 A 记录 `183.87.144.211`（hw），hw 上的 Caddy 仍在应答旧 OpenMausBot 页面（HTTP 200、`<title>MausBot</title>`、`via: 1.1 Caddy`），本机 `127.0.0.1:9120` 未监听——**迁移还没做，这条域名目前指向的是过期入口**。迁移做法：Cloudflare 删掉该 A 记录，在隧道 `laptop-main` 的 Public Hostname 加 `bot` → `http://localhost:9120`。本机侧已配好 `webapp.enabled=true`、`webapp.host=127.0.0.1`、`webapp.public_url=https://bot.20050917.xyz`，账密待设置（`hermes -p default dashboard password`）。

## 3. 不纳管（别人的机器，只登记）

| 别名 | 是什么 | 怎么进 |
| --- | --- | --- |
| `pve-old` | Proxmox 宿主机 `pve-old.yulinsec.cn`（IPv6），125G 内存 | `ssh pve-old` |
| `pve-new` | Proxmox 宿主机 `192.168.31.45` | `ssh pve-new`（经 pve-old 跳；内存只剩 15G，`T10-Tester` 占 98G） |
| `26-web` `26-pwn` `26-host` `edge` | `10.44.0.x` 靶场/竞赛环境 | 经 `pve-old` 跳 |
| `teamup` `teamup-2` | TeamUp 项目服务器 | `ssh teamup` / `ssh teamup-2`（后者经 pve-old 跳） |

这些不归 flake 管，改它只能手工 ssh，别指望 `nixos-rebuild`。

## 4. 状态怎么查

| 想知道 | 命令 |
| --- | --- |
| 四台一行看全 | `scripts/fleet-status` |
| 浏览器里看服务 | <https://home.20050917.xyz>（Homepage，见 `deploy/homepage/`） |
| 谁在线 | `tailscale status` |
| 外部入口实况 | 逐个 `curl`（见 §2 状态列的口径） |
| 隧道映射 | Cloudflare API（`CLOUDFLARE_API_TOKEN`）或面板 |