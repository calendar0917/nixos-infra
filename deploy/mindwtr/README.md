# Mindwtr 自托管同步服务器（main）

手机与桌面 Mindwtr 客户端同步任务用。服务只监听 `127.0.0.1:8790`，公网入口
是已存在的 cloudflared 隧道 `laptop-main`：

```
todo.20050917.xyz  ->  http://127.0.0.1:8790  ->  container :8787
```

DNS 记录是指向 `<tunnel-id>.cfargotunnel.com` 的 CNAME（proxied）。

## 启动与停止

Docker 在 main 上由 `hosts/main/docker.nix` 启用，当前用户不在 `docker` 组，
所以用 `sudo`：

```bash
cd /home/calendar/nixos-infra/deploy/mindwtr
sudo docker compose --env-file .env pull
sudo docker compose --env-file .env up -d
```

`restart: unless-stopped` 让容器随 dockerd 自启，开机后自动恢复。停止：

```bash
sudo docker compose --env-file .env down
```

数据在 Docker 命名卷 `mindwtr_mindwtr_data`（容器内 `/app/cloud_data`），
`down` 不会删。**不要**对这里执行 `docker volume prune`。

## 同步 token

`.env` 里的 `MINDWTR_CLOUD_AUTH_TOKENS` 是同步口令，不入库：

- 每个 token 对应一份独立数据集；**手机和桌面必须用同一个 token** 才能互相同步
- 多个 token 用逗号分隔，供不同人/不同数据集共用一台服务器
- 长度要求 20–512 字符
- 轮换：改 `.env` → `sudo docker compose --env-file .env up -d`，然后在各客户端改新 token

客户端里填：

- Self-Hosted URL：`https://todo.20050917.xyz`
- Token：`.env` 里 `MINDWTR_CLOUD_AUTH_TOKENS` 的值

## 加密说明

这是「自托管云端」后端，**服务端做合并，所以不提供端到端加密**，任务以明文
JSON 存在服务端（官方 ADR 0025）。单用户自建时信任边界等于本机；若需要端到端
加密，应改用 WebDAV 或 File 后端（支持口令加密）。

## 排障

```bash
sudo docker compose --env-file .env ps
sudo docker compose --env-file .env logs --tail 50
curl -s http://127.0.0.1:8790/health
curl -sI https://todo.20050917.xyz/health
```

`/health` 只表示进程能应答；`/ready` 才是就绪。公网 502 通常是容器没起或
端口不通；404 说明隧道 ingress 规则缺失。
