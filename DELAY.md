# 柳桥插讲试点接口

普通场沿用 README 的接口。以下字段用于启用插讲的场次。POST 使用 JSON 对象，GET 使用查询参数。

## 开播前登记

`POST /delay` 接收 `show_id`、`permit_id`、`sync_beat` 和 `skip_beats`。成功返回 HTTP 200 及这四个字段，`skip_beats` 按节目拍升序返回。同场、同原单、同同步拍和同静拍集合的重投可领回原设定，包括走拍后及封册后。静拍的输入顺序不影响同参判断。已有设定时异参返回 409。

场次必须开放且尚未走拍、排队或播出口述，也不能有待查改签。插讲原单须属于本场，长一拍，起拍不早于开班拍，且不触及启用时的确认保护段。登记成功即接纳插讲。`skip_beats` 为非空数组，元素须为互异的整数节目拍，严格位于插讲起拍和同步拍之间，且处于确认保护段之外。同步拍最迟为该场终点。保护表从启用起固定。新的 `POST /amend` 返回 409，历史改签仍可核回，原校样与签单接口继续可用。

缺字段、错误类型、重复静拍或拍值越界返回 400。未知场次或不属于该场的原单返回 404。场次状态、原单资格、保护或接单冲突返回 409。错误体沿用 `error` 字段。

## 接单、走拍和实播查询

插讲在原单起拍占一格输出，该格不消耗节目拍。此后节目拍按原序消费。只可省一个已登记的静拍，到同步拍时输出拍与节目拍恢复同号。已播或已省的节目拍固定不变。

`POST /air` 继续使用 `show_id` 和 `permit_id`。试点中普通口述须是一拍单，并以原单起拍替代同号节目拍。该拍尚未播出或省去、符合固定保护表、未有其他普通口述占用，且受理后仍能同步时须接纳。插讲本身占输出拍，原单所指的节目拍若尚未播出，仍可接纳另一张符合条件的普通口述单。已接纳单须在其对应输出拍播出。待播及待播重投返回 202，沿用 `state: queued`、`permit_id` 和原节目拍 `start`。插讲原单在首播前重投也是待播。已首播的原单重投返回 200 和同一份首执，含封场后的复领。

`POST /advance` 的 `beat` 表示输出拍，响应沿用 `beat` 和 `events`。开班拍是试点可实际出声的第一拍。首次请求可从该拍处理至目标拍，之后只报告新走过的事件。`total_beats` 为终点边界，该边界没有新的输出格，有在上一格结束的口述仍在这里记录完成。同步拍若为终点，到终点时节目拍须已处理完毕。越界和倒走沿用原错误状态。

每个新输出格在 `events` 中有一条 `state: output` 事件，包含输出拍 `beat` 和 `output` 对象。`output` 内有 `output_beat`、`program_beat`、`kind` 和 `permit_id`。`kind` 取 `program`（原节目，`permit_id` 为 null）、`oral`（对应节目拍由口述替代）或 `insertion`（额外插讲，`program_beat` 为 null）。每次实际省拍另有一条 `state: skipped` 事件，含被省的 `program_beat` 和落实此事时的输出拍 `beat`。该事件可与下一格输出同拍，也可在终点边界出现。口述继续报告既有 `started` 和 `completed` 事件，同拍先结束前一单再起播。试点首执沿用原字段并加上原单 `program_beat`，`actual_start`、`end` 以及 `/status` 的 `completed_at` 都按输出拍计。

`GET /performance` 沿用 `beat`、`closed`、`active` 和 `completed`，增加 `next_program_beat`、`timeline` 和 `skipped`。`next_program_beat` 为下一尚未处理的节目拍，走完后等于终点。`timeline` 按输出拍升序列出实际输出格，行格式同 `output`。`skipped` 列出已经省去的节目拍，尚未省拍时为空。

## 封册与回听

未到终点的试点封册请求返回 409，该场仍可继续走拍。`POST /close` 在试点走完整场并完成口述后可封册。试点册在既有格式上增加已经实际发生的 `timeline` 和 `skipped`，各 `entries` 条目仍按实际起播顺序排列，增加原单 `program_beat`，`actual_start` 和 `actual_end` 使用输出拍。`GET /archive` 按既有 `edition_id` 读取同一册及各口述原件 `source`。重开服务仍能兑现原接单、核对实绩及按原号回听。普通场和旧册继续使用原字段与行为。

## 样例

在 `liuqiao-matinee` 用 E/r1 为 `[4,5)` 签 A，登记静拍 `[5,7]`，同步拍 8。推进到输出拍 4 后，用 E/r1 为 `[5,6)` 签 B 并提交 `/air`。B 应受理。此时再提交占节目拍 7 的一拍单，应返回 409。推进后的输出 4 是 A，输出 5 对应节目拍 4，输出 6 是节目拍 5 的 B，输出 7 对应节目拍 6。只省节目拍 7，输出 8 对应节目拍 8。推进至终点 12 后封册。登记 E/r2 后，用原号仍能读回 A、B 的 E/r1 声音和当场拍位。

已有服务可以用 `python3 -B -m program.runtime serve --state-dir <可写状态目录> --port 8000` 启动。`python3 -B check_delay.py OriginalBroadcast` 运行普通场对照。实现插讲接口后可用 `python3 -B check_delay.py DelayedBroadcast` 执行上述联动样例及实播进度接单检查。两个命令均使用独立样例状态和本地 HTTP 请求，业务断言失败时退出码非零。
