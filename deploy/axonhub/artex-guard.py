#!/usr/bin/env python3
"""artex 渠道健康守护（纯脚本，不唤醒决策模型）。

每轮：
  1. 用 0600 密码文件登录 artex（token 会过期，每轮现取，不持久化）。
  2. 探 axonhub 渠道 53（免费 DS）与 51（opencode-free）健康。
  3. 两条都不可用 -> pause 任务 29/30；任意一条恢复 -> resume 仅本脚本暂停过的任务。
  4. 状态落 0600 JSON（我暂停了哪些 id、时间、当时两条渠道状态）。
  5. 每轮追加一行状态到日志。

默认 dry-run：只探活 + 只读任务状态，绝不调用 pause/resume。
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

AXONHUB = os.environ.get("AXONHUB_BASE", "http://127.0.0.1:8090")
ARTEX = os.environ.get("ARTEX_BASE", "http://127.0.0.1:8787")
PW_PATH = os.environ.get(
    "ARTEX_GUARD_PASSWORD", os.path.expanduser("~/.cache/artex-guard/password")
)
TOKEN_PATH = os.environ.get(
    "AXONHUB_TUNE_TOKEN", os.path.expanduser("~/.cache/axonhub-tune/token")
)
STATE_DIR = os.environ.get(
    "ARTEX_GUARD_STATE_DIR", os.path.expanduser("~/.local/state/axonhub/artex-guard")
)
STATE_PATH = os.path.join(STATE_DIR, "state.json")
LOG_PATH = os.path.join(STATE_DIR, "guard.log")
CHANNELS = ("53", "51")           # free ds / opencode-free
TARGET_TASKS = ("29", "30")       # 用户确认的两个在跑任务
HTTP_TIMEOUT = 20


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def log(line):
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (now_iso(), line))


def atomic_json(path, doc):
    os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return d
    except OSError:
        pass
    return {"pausedByGuard": {}, "history": []}


def http_json(url, body=None, token=None, method=None):
    headers = {"Content-Type": "application/json", "User-Agent": "artex-guard/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
        return json.loads(r.read().decode() or "{}")


def artex_login():
    pw = open(PW_PATH, encoding="utf-8").read().strip()
    d = http_json(ARTEX + "/api/auth/login", {"username": "ARTEX", "password": pw})
    tok = d.get("token")
    if not tok:
        raise RuntimeError("artex login 未返回 token")
    return tok


def axonhub_token():
    try:
        return open(TOKEN_PATH, encoding="utf-8").read().strip()
    except OSError:
        return None


def probe_channel(cid, token):
    """testChannel 只测默认模型，足够判渠道是否可用；不发决策模型请求。"""
    q = (
        'mutation{testChannel(input:{channelID:"gid://axonhub/Channel/%s"})'
        "{success latency error}}" % cid
    )
    req = urllib.request.Request(
        AXONHUB + "/admin/graphql", data=json.dumps({"query": q}).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            d = json.loads(r.read().decode())
        if d.get("errors"):
            return {"ok": False, "error": str(d["errors"][0].get("message"))[:160]}
        t = d.get("data", {}).get("testChannel", {})
        return {
            "ok": bool(t.get("success")),
            "latency": t.get("latency"),
            "error": (t.get("error") or "")[:160] or None,
        }
    except Exception as e:
        return {"ok": False, "error": type(e).__name__ + ": " + str(e)[:120]}


def read_tasks(token):
    d = http_json(ARTEX + "/api/tasks", token=token)
    return {str(t.get("id")): t for t in d.get("tasks", [])}


def call_control(token, task_id, action):
    """POST /api/tasks/{id}/{pause|resume}"""
    url = "%s/api/tasks/%s/%s" % (ARTEX, task_id, action)
    return http_json(url, {}, token=token, method="POST")


def main(argv=None):
    ap = argparse.ArgumentParser(description="artex 渠道健康守护 dry-run")
    ap.add_argument("--apply", action="store_true", help="实际 pause/resume；默认只 dry-run")
    ap.add_argument("--force-unavailable", action="store_true", help="演练：假装两条渠道都挂")
    args = ap.parse_args(argv)

    token = artex_login()
    tasks = read_tasks(token)
    ah_token = axonhub_token()
    health = {}
    if args.force_unavailable:
        for c in CHANNELS:
            health[c] = {"ok": False, "error": "forced by --force-unavailable"}
    elif ah_token:
        for c in CHANNELS:
            health[c] = probe_channel(c, ah_token)
    else:
        for c in CHANNELS:
            health[c] = {"ok": False, "error": "缺 axonhub token，无法探活"}

    state = load_state()
    both_down = all(not health[c]["ok"] for c in CHANNELS)
    any_up = any(health[c]["ok"] for c in CHANNELS)
    mine = set(state.get("pausedByGuard", {}).keys())

    planned = []
    if both_down:
        for tid in TARGET_TASKS:
            t = tasks.get(tid, {})
            if not t.get("paused"):
                planned.append({"action": "pause", "id": tid, "name": t.get("name")})
    elif any_up and mine:
        for tid in sorted(mine):
            t = tasks.get(tid, {})
            if t.get("paused"):
                planned.append({"action": "resume", "id": tid, "name": t.get("name")})

    summary = {
        "at": now_iso(), "dryRun": not args.apply,
        "channelHealth": health, "bothDown": both_down,
        "tasks": {tid: {"name": tasks.get(tid, {}).get("name"),
                        "status": tasks.get(tid, {}).get("status"),
                        "paused": tasks.get(tid, {}).get("paused")}
                  for tid in TARGET_TASKS},
        "pausedByGuard": sorted(mine),
        "planned": planned,
    }
    log(
        ("DRYRUN" if not args.apply else "APPLY")
        + " ch53=%s ch51=%s bothDown=%s planned=%s"
        % (health["53"]["ok"], health["51"]["ok"], both_down,
           ",".join("%s:%s" % (x["action"], x["id"]) for x in planned) or "-")
    )
    if args.apply and planned:
        done = []
        for item in planned:
            try:
                call_control(token, item["id"], item["action"])
                done.append(item)
            except Exception as e:
                log("CONTROL_FAIL %s:%s %s" % (
                    item["action"], item["id"], type(e).__name__ + ": " + str(e)[:160]))
        fresh = read_tasks(token)
        if both_down:
            state.setdefault("pausedByGuard", {}).update({
                x["id"]: {"at": now_iso(), "channelHealth": health}
                for x in done if fresh.get(x["id"], {}).get("paused")
            })
        elif any_up:
            for x in done:
                state.get("pausedByGuard", {}).pop(x["id"], None)
        state.setdefault("history", []).append(summary)
        state["history"] = state["history"][-100:]
        atomic_json(STATE_PATH, state)
        summary["executed"] = done
    atomic_json(os.path.join(STATE_DIR, "latest.json"), summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
