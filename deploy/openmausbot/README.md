# OpenMausBot

`bot.20050917.xyz` 的自托管部署记录。**取代 Rakazo**（Rakazo 已 `down`，
数据卷保留，见 `deploy/rakazo/README.md`）。

## 版本与位置

- npm 包 `openmausbot`，版本 `0.1.177`，`npx`/npm 全局装在 `calendar` 用户：
  `~/.local/lib/node_modules/openmausbot`，命令 `~/.local/bin/openmausbot`。
- **需要 Node 24**。系统里是 v22，已单独装 `nixpkgs#nodejs_24`（24.21.0）进
  `calendar` 的 nix profile（`~/.nix-profile/bin/node`），不污染系统包。
- 数据目录 `~/.openmausbot`，配置文件 `~/.openmausbot/config.json`（**明文**，
  内含 provider key，0600）。
- 运行身份 `calendar`（非特权用户）。

## 入口

```text
bot.20050917.xyz
  -> Cloudflare 精确 A 记录 -> hw:183.87.144.211 frps（TLS 直通）
  -> nixos frpc-artex
  -> Caddy :443（/etc/caddy/sites-enabled/bot.caddy）
  -> 127.0.0.1:8799 OpenMausBot
```

- DNS 没有通配符依赖，`bot` 是精确 A 记录指向 hw，**换服务不用动 Cloudflare**。
- 路由由 `sudo ingressctl publish bot 8799` 管理；撤销 `sudo ingressctl remove bot`。
- 只绑 loopback：8799（web/API）+ 8800（webhook receiver），不对外开。

## 服务

`/etc/systemd/system` 在 NixOS 上指向 Nix store，是只读的，所以用**用户级**单元：

- 单元：`~/.config/systemd/user/openmausbot.service`（由
  `openmausbot service install --public-url https://bot.20050917.xyz` 生成后
  手工补了 `Environment=PATH=`，否则 Settings 里装 engine 找不到 npm）。
- 已 `loginctl enable-linger calendar`，开机不登录也起。
- 重载：`systemctl --user daemon-reload && systemctl --user restart openmausbot`
- 日志：`journalctl --user -u openmausbot -f`

## 配对

设备必须配对才能进 web/API，pair 即登录。新码：

```bash
openmausbot pair --public-url https://bot.20050917.xyz --ttl 24h
```

链接形如 `https://bot.20050917.xyz/pair#code=XXXX-XXXX-XXXX`，单次有效。

## Engine

npm 包**不含** engine CLI。API key 只走内置 chat engine，**没有 agent 工具和
computer use**。要工具能力得有 engine：

- **OpenCode** + DeepSeek/OpenRouter key —— 最省事，OpenCode 原生支持 DeepSeek，
  工具完整。装 `@opencode/cli`，`opencode auth login`。
- **Claude Code** 接自定义 endpoint —— 网关须支持 `/v1/messages` 流式 + tool use
  （DeepSeek 官方 API 不支持）。
- **Codex** 接 direct API —— 网关须支持 `/v1/responses` 流式 + tool calls。
- Claude / Codex 官方登录（`claude` / `codex login --device-auth`）只能本人 OAuth。

engine 装在 `calendar` 用户下，凭证在 `~/.claude`、`~/.codex`、`~/.config/opencode`。

## 网络注意

nixos 的 shell 里 `http_proxy=http://127.0.0.1:7897` 是悬空的（那里没人听），
但 `registry.npmjs.org` 直连也不通。装包用国内镜像：

```bash
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  npm install -g --prefix ~/.local --registry=https://registry.npmmirror.com openmausbot
```