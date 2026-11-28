# axonhub 渠道管理：意图驱动方案（草案 W30）

> 状态：**草案，未上线**。没有调用 `updateModel` / `bulkUpdateChannel`，没有写任何线上配置。
> 本文所有数值来自 2026-11-28 16:4x 的只读 GraphQL / requests 查询。
> W34 后续：free 模型分类以 [PROPOSAL-free-model-cards.md](PROPOSAL-free-model-cards.md) 为准；
> 本草案里“free 挂 DS 后备”的旧描述已作废。

## 0. 为什么要改

`desired.yaml` 式做法把「渠道号 + 最终排布」固化成配置，用户否定了：他要让 AI **描述意图 + 看实时画像动态判断**。
产品目标：**最大化减少用户心智负担**——供应稳定且廉价，过程不用管。用户只提供每条渠道的「性质描述 + url + key」，成功率、429、延迟、配额、是否 DS、是否临时全部由系统探测推导；他不维护画像字段，也不逐次确认变更（auto_apply 只显式打开一次）。

旧 `tune.py` 的 `SCOPE_MIN_EXPECTED=8` 是硬编码数字，用户改完卡它就误报；新方案里告警条件改为「实际排布与意图/画像不一致（漂移）」，不再有固定数量阈值。
保留 `tune.py` 现有的探活、key 级恢复（429×5 连 key 禁用后 `enableAllChannelAPIKeys`）、`ALERT=` 日志机制；只把「固定 8 个渠道」这一条换掉。

**目标函数（写死，不给模型临场自由发挥）**：`稳定 > 成本`。具体取舍规则见 intent 样例的「取舍规则」段：只有两者都满足硬约束时，才比较价格/延迟；任何情况下不用便宜换稳定。

---

## 1. 意图层：`intent.md` 样例（建议文件名 `deploy/axonhub/intent.md`）

写法：只写目标、约束和判断原则，**不写渠道号、不写具体 priority 数字、不写 key**。画像字段全部由系统探测，intent 里不维护。
人只做两件事：改这个文件描述意图；加渠道时给「性质描述 + url + key 引用名」。

```markdown
# axonhub 渠道意图

## 目标（最大化减少我的心智负担）
- 我要的是「能稳定出 deepseek 结果」且尽量便宜：两条线 `deepseek-jb`（破限）和 `deepseek-safe`（非破限），
  客户端用模型名选线。另两张旧卡 `gpt-5.6-luna` / `gpt-5.6-sol` 与 jb 保持一致，因为客户端还在用。
- 我只提供每条渠道的性质描述、url 和 key 引用名；其余（成功率、429、延迟、配额、是否 DS、是否临时）
  全部由系统自动探测推导，不要让我维护字段，也不要每次变更来问我。

## 取舍规则（稳定 > 成本，硬顺序，不要临场发挥）
1. 先筛「能不能用」：当前探活失败、连续 5xx/504、额度窗口未到 → 不进候选最高位，哪怕它免费。
2. 再筛「合不合意图」：free/非 DS 不能当 deepseek 卡首选；临时渠道不能长期占坑；破限/非破限不混。
3. 两人都通过的候选，才按成本排序：同层内优先更便宜/更稳的；便宜渠道只有在实时成功率不低于
   主力渠道 10 个百分点以内时才允许上位。
4. 冲突时的唯一答案：**宁可多花 token、多等 5 秒，也不用便宜换稳定**。
   只有「稳定性指标基本持平（24h 成功率差 ≤ 2 个百分点、429/5xx 无显著上升）」才允许按成本切换。

## 渠道性质约束（硬）
- free 渠道不能当 deepseek 卡的首选或高优先级：它返回的是混元/Hunyuan，不是 deepseek。
  可以挂在后备位做兜底，但必须排在真正 DS 渠道之后。
- 临时渠道（名字带 temp/weekend、创建时间近、或备注写了临时）不能长期占坑：
  可以让它先吃流量，但要在复评时给出「继续/退役」建议，并标注额度窗口。
- 破限线和非破限线分开：给非破限的渠道不要自动加到破限线当主力。

## 质量约束（软，按权重判断）
- 24h 成功率明显低的（例如低于 80%）降权或移到观察位；但有临时额度/周限额的要先看额度窗口。
- 429 高的降权：同一把 key 上的多个渠道要一起看，避免把共用 key 的两条同时拉高。
- 连续探活失败、上游持续 5xx/504 的渠道：保留关联但降到位、交给探活等待恢复，不要直接删除。
- 延迟只在同一优先级组内比较，不因为慢就跨优先级挪。

## 档位与人工约定
- `temp-1127` 是 deepseek-jb 的第二顺位备用主力，用户明确要等它的额度窗口过了再接回。
  不要归档、不要暂停它的探活。
- `公益-墨析` 是非破限线的主力，除非连续多轮失败，否则不要挪出首位。
- 同一条线里最多三条渠道并列最高位；同层等权轮转以避开 429。

## 变更纪律
- 每次只做少量、可解释的变更；每条建议必须写明「依据哪条意图 + 哪个画像字段」。
- 不确定就输出「不改」并说明缺什么证据，不要猜。
- 默认只报不写；`auto_apply` 由我再显式打开一次，之后每次变更不用再问我。
```

## 1.1 用户第一次怎么加渠道（key 不进 git、不进 intent）
用户只需给三样东西：① 一句话性质描述（如「临时便宜中转，周限额」）；② url；③ key 的**引用名**。
- 写进 `intent.md` 的只有引用名，例如 `key_ref: AXONHUB_KEY_TEMP3`，**永不写 key 明文**。
- 真实 key 用已有 secrets 机制：`DSH_SECRET_AXONHUB_KEY_TEMP3`（团队 Secrets 卡片），
  或 0600 文件 `~/.config/axonhub-tune/keys/AXONHUB_KEY_TEMP3`。脚本按引用名解析，找不到就报缺 key，不猜。
- 系统拿到后：`POST /admin/graphql createChannel(type,name,baseURL,credentials.apiKey,supportedModels,defaultTestModel)`，
  再调 `/v1/models` + 最小 chat 请求探活，写入画像；把「用户给的性质描述」当作 `hint`，**不能当结论**
  （说「ds」也要实测响应模型确认；说「临时」也要用创建时间/配额交叉验证）。
- key 只在 axonhub 自身数据库里保存；画像和决策快照只存 sha256 前 8 位指纹，不落明文。

---

## 2. 渠道画像层：字段清单与算法

画像由只读脚本 `profile.py` 生成，输出 JSON，**不落 key 明文**（只存 sha256 前 8 位指纹）；模型只看画像，不看 key。

### 2.1 字段清单

| 字段 | 来源 | 用途 |
| --- | --- | --- |
| `id` / `name` / `type` / `baseURL` | `queryChannels` | 标识与共用上游判断 |
| `status` / `autoDisabledAt` / `errorMessage` / `disabledAPIKeys[].expiresAt` | 同上 | 是否被禁用、是渠道级还是 key 级、会不会自恢复 |
| `createdAt` / `updatedAt` | 同上 | 临时渠道判定（近 72h 新建且名字带 temp/weekend） |
| `orderingWeight` / `tags` / `remark` | 同上 | 当前权重、人工备注（含额度窗口） |
| `supportedModels` / `defaultTestModel` / `allModelEntries` | 同上 | **DS 判定**：模型 id 里含 `deepseek`/`r1` 且不含 `hy4`/`hungerg`/`free` |
| `ds_kind` | 算法 | `ds` / `non_ds` / `unknown`；由上游实际返回模型名优先、supportedModels 兜底 |
| `observed_response_model` | 最近真实请求的响应 `model` 字段 / `testChannel` 的 message | 51 = `hy4-flash-free`（混元）→ `non_ds` |
| `temporary` / `temporary_reason` | 算法 | 名字正则 + 创建时间 + remark 关键词 |
| `key_fp` / `shared_key_with` | `credentials.apiKeys` 哈希 | 46↔51 共用、48↔49 共用，防「同 key 一起拉高」 |
| `n_24h` / `fail_24h` / `rate_24h` | requests 按 `createdAtGTE` + `statusIn:[failed,canceled]` 聚合 | 真实窗口成功率（**不用** `channelSuccessRates`，它忽略 timeWindow） |
| `req_with_429_24h` / `req_with_5xx_24h` | requests `hasExecutionsWith:{responseStatusCodeIn:[...]}` | 429/5xx 压力 |
| `latency_ms_p50` / `ttft_ms_p50` | `RequestExecution.metricsLatencyMs`、`Channel.channelProbes.avgTimeToFirstTokenMs` | 同层内比较 |
| `last_error` | 最近一次 `RequestExecution.errorMessage`（截断 130 字） | 人类可读原因 |
| `quota_status` / `quota_ready` / `quota_reset_at` | `Channel.providerQuotaStatus` | 46/51 = `available`，重置 2026-11-28T09:57:44Z |
| `current_tier` | 四张卡 `Model.settings.associations[]` | 当前排布（输入给模型的现状） |
| `user_hint` | 加渠道时用户给的一句话性质描述 | 只当线索，不作为结论；与实测冲突时以实测为准并在决策里指出冲突 |

### 2.2 关键算法

```python
ds_kind(model_ids, observed_response_model):
    names = {observed_response_model} | set(model_ids)
    if any(re.search(r'hy4|hungerg|hunyuan|free', n, re.I) for n in names): return "non_ds"
    if any(re.search(r'deepseek|r1', n, re.I) for n in names): return "ds"
    return "unknown"

temporary(name, created_at, remark):
    return bool(re.search(r'temp|weekend|临时|1127', name, re.I)
                and (now - created_at).days <= 14) or "临时" in (remark or "")

rate_24h = (total_24h - failed_24h) / total_24h   # n<20 时标 low_sample，不下结论
shared_key = group_by(key_fp)  # 只输出同组 id，不输出 key
```

**当前 9 个渠道的真实画像摘要（dry-run 实测值）**

| id | name | DS? | 临时? | 24h n | 24h 成功率 | 429 请求 | 5xx 请求 | key 组 | 备注 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 25 | 公益-墨析 | ds | 否 | 847 | 99.2% | 4 | 0 | 独立 | safe 主力 |
| 26 | cmd | ds | 否 | 16 | 12.5% | 14 | 0 | 独立 | 周限额：`You've reached your weekly usage limit` |
| 38 | hub-1125 | ds | 疑似 | 595 | 100.0% | 0 | 15 | 独立 | 创建 11-25 |
| 45 | temp-1127 | ds | 是 | 4 676 | 94.6% | 8 | 17 | 独立 | disabled；`no access to model`（额度窗口） |
| 46 | opencode | ds | 否 | 3 812 | 99.7% | 301 | 29 | 与 51 共用 | quota available，重置 09:57:44Z |
| 47 | hub-1127-2 | ds | 是 | 39 685 | 99.6% | 679 | 271 | 独立 | disabled；上游 `hub.oaifree.com` 持续 504 |
| 48 | weekend-temp | ds | 是 | 1 147 | 96.5% | 132 | 2 | 与 49 共用 | p1 临时 |
| 49 | weekend-temp-2 | ds | 是 | 915 | 95.1% | 113 | 2 | 与 48 共用 | p1 临时 |
| 51 | opencode-free | **non_ds（混元）** | 是(free) | 13 626 | 99.9% | 92 | 0 | 与 46 共用 | 实测响应 `hy4-flash-free`；当前被放在 jb p0 |

> 注：47 的 24h n 很高是因为失败时多次重试；`rate_24h` 高不代表上游健康——所有 execution 都是 504。

---

## 3. 决策层：模型输入 / 输出真实样例（dry-run，只读）

### 3.1 起点：用户只给性质 + url + key 引用名

下面是**用户加渠道时实际需要写的全部内容**（历史 9 条按现状补写，展示心智负担有多低）：

```markdown
- 公益-墨析：稳定的非破限 DS 中转，url=https://jpn.cdn.moxuna.com/v1，key_ref=AXONHUB_KEY_MOXUNA
- cmd：便宜的 DS 中转，说是有周限额，url=https://.../v1，key_ref=AXONHUB_KEY_CMD
- hub-1125：备用的 DS 中转，url=https://hub.oaifree.com/v1，key_ref=AXONHUB_KEY_HUB1125
- temp-1127：临时破限 DS，五小时额度，url=https://linuxdo.si/v1，key_ref=AXONHUB_KEY_TEMP1127
- opencode：opencode 的 DS 通道，url=https://opencode.ai/zen/go，key_ref=AXONHUB_KEY_OPENCODE
- hub-1127-2：临时便宜 DS，url=https://hub.oaifree.com/v1，key_ref=AXONHUB_KEY_HUB11272
- weekend-temp / weekend-temp-2：周末临时便宜 DS，url=...，key_ref=AXONHUB_KEY_WEEKEND
- opencode-free：opencode 的免费通道，url=https://opencode.ai/zen/go，key_ref=AXONHUB_KEY_OPENCODE_FREE
```

用户没有写任何优先级、权重、成功率、是否 DS、是否临时——这些全部由系统补出。**key 明文不在本文件里**，只有引用名；真实 key 由 `DSH_SECRET_<引用名>` 或 `~/.config/axonhub-tune/keys/<引用名>`（0600）提供。

### 3.2 系统自动补出的画像（同一份 dry-run 数据）

系统拿到 url+key 后做三件事：① 建渠道并调 `/v1/models` + 最小 chat 请求；② 从响应模型名 + supportedModels 推导 `ds_kind`；③ 从 requests 聚合成功率/429/5xx/延迟，从 `providerQuotaStatus` 取配额，从 key 指纹找共用。结果：

- 用户说 `opencode-free` 是「免费通道」→ 系统实测响应 `hy4-flash-free`（腾讯混元）→ **判为 `non_ds`**，与「DS 卡首选」的意图冲突，这就是它不能留在 jb p0 的证据。
- 用户说 `cmd`「便宜 DS」→ 系统实测 24h 成功率 **12.5%**、`weekly usage limit`、429×14 → 标 `low_sample + quota_limited`，不升主位。
- 用户说 `hub-1127-2`「临时便宜 DS」→ 系统实测 24h 5xx=271、持续 504、探活 timeout → 保持 disabled，等两票探活。
- 用户说 `opencode`/`opencode-free` 是两条通道 → 系统按 key 指纹发现**共用同一把 key**；`weekend-temp`/`-2` 也共用一把。决策时按组处理。
- 用户说 `temp-1127`「五小时额度」→ 系统看到 `no access to model`、temporary=true，符合「等额度窗口」意图，保留第二顺位。

### 3.3 模型输入与输出

**模型输入**（真实数据拼装，约 2 800 token 上限内）：`intent.md` + 上表画像 JSON + 当前排布：
- jb：`51@p0, 46@p3`
- luna/sol：`47/48/49@p1, 45@p2, 46@p3, 51@p4/p5`
- safe：`25@p1, 38/46@p2, 51@p3/p4`

**模型输出（结构化 JSON，脚本可直接执行）**

```json
{
  "round": "dryrun-20261128-1645",
  "summary": "jb 把非 DS 的 free 从 p0 挪到 p3；47 上游 504 保持禁用待探活；26 周限额不进 p1；临时渠道标记复评。其余不动。",
  "changes": [
    {
      "action": "move_priority", "model": "deepseek-jb", "channel": 51,
      "from": 0, "to": 3, "weight": null,
      "intent": "free 渠道不能当 deepseek 卡首选",
      "evidence": "observed_response_model=hy4-flash-free (Hunyuan); ds_kind=non_ds; current=jp p0",
      "risk": "low", "confidence": "high"
    },
    {
      "action": "keep_disabled", "channel": 47,
      "intent": "连续探活失败/持续 5xx 的渠道交探活等待恢复，不要删",
      "evidence": "24h 5xx 请求=271；last_error=504 Gateway Timeout hub.oaifree.com；key级禁用已恢复但探活 timeout",
      "risk": "low", "confidence": "high"
    },
    {
      "action": "mark_review", "channels": [45, 48, 49],
      "intent": "临时渠道不能长期占坑；45 等额度窗口",
      "evidence": "temporary=true（名字/创建 11-27）；45 last_error=no access to model",
      "note": "不降权、不归档；7 天后或额度重置后复评"
    },
    {
      "action": "keep_out_of_p1", "channel": 26,
      "intent": "成功率低/额度用完的渠道先不升主位",
      "evidence": "rate_24h=12.5%, n=16(low_sample); last_error=weekly usage limit; 429请求=14",
      "risk": "low", "confidence": "medium"
    },
    {
      "action": "keep", "channels": [25, 38, 46],
      "intent": "稳定渠道不折腾",
      "evidence": "rate_24h 99.2%/100%/99.7%; 46 的 429=301 但与 51 共用 key，不单独拉高"
    }
  ],
  "no_change": ["gpt-5.6-luna", "gpt-5.6-sol", "deepseek-safe", "orderingWeight 全部保持"]
}
```

**同一决策的一页可读版**

| 渠道 | 现状 | 建议 | 一句话理由 |
| --- | --- | --- | --- |
| 51 opencode-free | jb p0 | 移到 p3 | 实测返回 `hy4-flash-free`（混元），不是 DS，不能当破限首选 |
| 47 hub-1127-2 | disabled | 保持 | 上游持续 504（24h 271 次 5xx），等两票探活成功再放回 |
| 45 temp-1127 | p2 disabled | 保持 | 额度窗口未到；用户指定它做备用主力，不归档 |
| 26 cmd | 不在卡上 | 不进 p1 观察 | 24h 只有 12.5%（周限额），样本 16 不足以升主位 |
| 48/49 weekend-temp | p1 等权 | 保持 + 标 7 天复评 | 临时渠道先吃流量，但标记「别长期占坑」 |
| 46 opencode | p2/p3 | 保持权重 | 99.7% 但 429 多；与 51 共用 key，不同时拉高 |
| 25/38 | safe 主力 | 保持 | 24h 99.2%/100%，不折腾 |

---

## 4. 执行层与硬护栏

- **默认 dry-run**：脚本只产出上面那份 JSON + 一页说明，写 `~/.local/state/axonhub/decisions/<ts>.json`。`auto_apply` 由用户**显式打开一次**（写进本地配置 `~/.config/axonhub-tune/auto-apply`，默认不存在=关闭），之后每轮自动执行，不再逐次确认；关闭只需删该文件。
- **变更上限**：单轮最多 3 条 priority move + 2 条 weight change；触及渠道数 ≤ 当前渠道的 25%。
- **不可用下限**：任何模型卡至少保留 1 条 enabled 且 `ds_kind=ds` 的渠道；若只剩最后一条，禁止移出/禁用。
- **禁止动作**：不改 key/credentials、不删渠道、不 archive；45 永不 `archive_candidate` / `pause_probe`（沿用现有保护名单）。
- **共用 key 保护**：同一 `key_fp` 的渠道不能在同一轮一起升到最高位、不能一起降权到 1。
- **快照 + 一键回滚**：写前把四张卡的 `Model.settings.associations` 和涉及渠道的 `orderingWeight/status` 存 `<ts>.snapshot.json`，提供 `rollback --file <ts>.snapshot.json` 全量还原（先 clearCache）。
- **漂移告警**：每轮比对「当前排布」与「上次经批准的决策」；任何 UI 手动改动都产生 `ALERT=漂移 ...` 写进 tune.log 并进入模型 prompt。**去掉 `SCOPE_MIN_EXPECTED=8`，不再有固定数量阈值。**
- **可解释性**：每条变更必须带 `intent` + `evidence` 字段，缺一即拒绝执行。

---

## 5. 频率、改动量与 token 成本

**频率**：与 tune 解耦。`tune.py` 保持每 5 分钟机械巡检（探活、key 恢复、漂移告警）。本文最初定的决策层频率是**每 10 分钟一次**（不是 20–30 分钟），理由是「token 稍微多花一点无伤大雅」。

**2026-11-28 实测修正**：跑了约 4 小时后发现，10 分钟一轮的产出没人消费（`auto_apply=false`、`apply-latest.json` 三小时半没更新），24h 窗口在十分钟里几乎不动，同一批 changes 每轮换个数、无法对比跟进；一天 144 轮约 3.7 小时模型时间。**决定改成每天 04:30 一次 + 按需手动触发**（新加渠道、渠道挂了、想重排时 `systemctl --user start axonhub-decide.service`），并把「事件触发额外加跑」作为主要触发方式。告警侧改成边沿触发，同一告警不重复刷日志。

**token 成本估算**（按上面真实输入实测规模，单次；token 不敏感，这不是优化目标）：
- 输入：intent ~600 token + 9 条画像 ~1 800 token（含 hint 与冲突标记）+ 当前排布与历史决策 ~400 token + 规则/护栏 ~900 token ≈ **3 700 token**（上限按 6 000 token 设计，允许模型看更长上下文）
- 输出：结构化 JSON + 一页可读理由 ≈ **1 000–1 600 token**
- 10 分钟一次 → 144 次/天 ≈ **53 万输入 + 19 万输出 token/天**；事件触发按每天 10 次额外算，再加 ~3.7 万 + 1.6 万。
- 用现有 `~/DS Bot/tools/pi-task.py` 通道即可（当前 review 也在用它）；15:16 那次空回复已有 60 秒重试兜底。
- 换来的收益：用户不用维护画像、不用逐次确认，平均故障暴露时间从「下次人工看」降到 ≤10 分钟。

**改动量估算**（新增，不覆盖现有行为）：

| 模块 | 行数 | 说明 |
| --- | ---: | --- |
| `intent.md` | ~90 | 人写意图+渠道的 url/性质/key 引用名，机器只读 |
| `profile.py` | ~280 | 9 渠道画像抓取 + key 解析（env/0600 文件）+ 哈希 + 派生字段 + hint 冲突标记 |
| `decide.py` | ~200 | 拼 prompt、解析/校验结构化输出 |
| `apply.py` | ~250 | 护栏、快照、回滚、clearCache |
| 单测 / dry-run 夹具 | ~180 | 断言护栏、解析、画像算法 |
| `tune.py` 改动 | ~40 | 去掉 `SCOPE_MIN_EXPECTED`，改漂移判定 |
| 合计 | **~990 行** | 分 3 个 commit：画像 → 决策 → 执行护栏 |

## 6. 上线顺序（本轮不做）
1. 先只上 `profile.py` + `decide.py` dry-run，人工看两轮建议；不写线上。
2. 确认意图写法和画像推导够用后，再上 `apply.py`；用户显式打开一次 `auto-apply` 之后不用逐次确认。
3. 最后把 `tune.py` 的硬编码 8 换成漂移判定，并保留现有探活/key 恢复。
4. 加渠道的日常操作：用户只给「性质描述 + url + key 引用名」→ 写进 intent.md → 把 key 放进 Secrets（`DSH_SECRET_<引用名>`）或 0600 文件 → 系统自动建渠道、探活、补画像，不需要人工填任何画像字段。
