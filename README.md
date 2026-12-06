# 柳桥广播剧节无障碍直播服务

节目编辑交来固定的节目拍表与具名的声音短样。直播员校样选出完整空拍后签发口述单。现场播控员按拍执行并核对实播，散场员把实际完成的口述封为回听清单。交班员可按封存号回读当时用过的声音版本。

## 运行

使用 Python 3.11 标准库。在项目根目录运行控制台提供的回归入口和样例演示。

```sh
python3 -B check_project.py
python3 -B -m program.runtime demo
```

演示使用临时目录和仅监听环回地址的 HTTP 服务，通过实际请求校样、签单、实播、改签和取件。手工开班可指定独立的可写状态目录，重开时使用原目录。

```sh
python3 -B -m program.runtime serve --state-dir ./local-state --port 8000
```

首次启动从 `samples/show.json` 和 `samples/sounds.json` 补齐节目、确定性 PCM 短样、场次、确认表和拍钟。节目资料及校样、发行、播控、归档分库。重复开班保留已登记的版本、当前素材指向、确认表、拍位、首执和封存件。

## 一天的值班流程

1. 打开场次 `liuqiao-matinee`。节目 12 拍，每拍 125 毫秒，起始原声保护是 `[0,4)` 与 `[9,12)`。
2. 对 D 校样，四拍素材可放在 `[4,8)` 或 `[5,9)`。选择第一项，再为 E 选一拍 `[8,9)`。固定校样会记下当时的节目修订、素材修订和保护依据。
3. 凭固定校样签单。播控接收 D、E 的原单，并推进到第 4 拍。D 实际起播才生成首执，重投仍返回原号、原起拍和原声音出处。
4. 当 D 在播时尝试新增 `[6,7)` 保护。冲突按 D 的连续区间 `[4,8)` 判断，正式表仍为上一版。若保护先办成，D 首次不能起播，未相交的 E 可照原单播出。
5. 将拍钟推进到第 12 拍。跨拍依次处理，同一拍先完成前一条，再接纳该拍起播的口述。样例中 D 在第 8 拍结束，E 同拍开始，第 9 拍结束。
6. 收场员封存实际完成的口述，按起播顺序核对。若尚有在播口述，待完成后再办。
7. 编辑登记短样新版本。交班员经原封存号查询，历史条目继续解析到实播时的版本和声音数据。

## 计算和错误口径

拍位是非负整数，口述时长是正整数。时段采用半开区间，端点相接可独立安排。保护端点先按原输入校验，再合并相交或相邻区间并在节目拍域取补集。合法零宽段无占用，空保护表留出整个拍域。每个空拍段按起拍升序列出能放下整段口述的全部整数起点。合法无解可获得候选为空的固定校样。倒序、越界、缺少端点或素材不适用时请修正输入。

同场待查改签可凭同号同参续办。正式查询持续读取上一确认表，播控继续处理与改签前后均相容的旧单。播控裁决采用改签受理时可见的拍位，仍相关的实播占用在核实前完成时仍可查证。改签原始保护列表（含列表次序）用于同号参数比较，合并结果用于计算。已经定案的原号返回当时的结论和表。可在上一待查件结案后办理该场下一笔改签。

收场成功会停止该场新的首播和拍钟推进，既有首执和封存件可复领。清单顺序取播控实际起播顺序。服务模拟现场拍钟与播控事实，样例声音的回听数据为具名短样。

## 环回 API

POST 请求体为 JSON 对象，GET 使用查询参数。除素材查询或登记、固定校样查询和封存查询外，场次接口接收 `show_id`。校样、口述单、首执、封存编号为正整数。一般错误以 `error` 给出业务码，未知资源使用 HTTP 404，非法值使用 400，与现行状态冲突使用 409。

| 操作 | 参数与结果 |
| --- | --- |
| `GET /show` | `show_id` 返回场次及固定的节目资料。 |
| `POST /asset` | `asset_id`、`revision`、`kind`（`original` 或 `description`）、`beats`、`audio_base64`。登记修订并返回摘要及声音。原修订异内容拒绝。 |
| `GET /asset` | `asset_id` 和可选 `revision`。省略修订时读当前指向。 |
| `POST /preview` | `show_id`、`asset_id`，可选 `asset_revision` 和 `windows`。省略保护段时用确认表。返回 201、`preview_id` 和 `candidates`。 |
| `GET /preview` | `preview_id` 读取固定校样。 |
| `POST /issue` | `show_id`、`preview_id`、`window`。返回 201 和 `permit_id`，过期校样或非候选拒签。 |
| `GET /permit` | `show_id`、`permit_id` 返回原单及素材版次。 |
| `GET /schedule` | `show_id` 返回当前确认版次与保护段。 |
| `POST /amend` | `show_id`、`request_id`、`windows`。HTTP 200 为 `confirmed`，202 为 `pending`，409 可为 `conflict` 或请求状态错误。 |
| `GET /amend` | `show_id`、`request_id`。核回待查件或读取已定原结果。 |
| `POST /air` | `show_id`、`permit_id`。HTTP 202 为 `queued`，200 为实播首执或原执复领，无法首播返回 409 `unplayable`。 |
| `POST /advance` | `show_id`、`beat`。返回到达拍及经过的实播事件。 |
| `GET /status` | `show_id`、`permit_id`。返回 `not_started`、`started` 或 `completed`。没有实播首执时不返回 `receipt`。 |
| `GET /performance` | `show_id`。返回同一视图内的拍位、收场状态及在播与完成记录。 |
| `POST /close` | `show_id`。返回 `edition_id` 和固定清单，在播时返回 409 `playout_active`。 |
| `GET /archive` | `edition_id`。返回固定清单及各条原声音修订、摘要和短样。 |

例如可从贯穿样例的节目域校验四拍口述的选择范围。

```sh
curl -s -H 'Content-Type: application/json' -d '{"show_id":"liuqiao-matinee","asset_id":"D"}' http://127.0.0.1:8000/preview
```
