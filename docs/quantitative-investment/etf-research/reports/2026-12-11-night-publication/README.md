# 12 月 10 日至 11 日夜间证据发布

GitHub 公开目录从第 13 批接续到第 15 批。两次导出来自原 Ubuntu 22:20 实际定时运行，第二盘备份由相应导出成功后触发。两个封存包各含 9 份新增回执，包括两次独立采集、一次盘前决策、两份开盘取证、一份五日标签、一次评估和两次日历巡检。[公开目录](../research-observation-publication/catalog.json) · [12 月 10 日原导出](2026-12-10-export.jsonl) · [12 月 11 日原导出](2026-12-11-export.jsonl)

12 月 11 日批次于北京时间 **22:20:00.103109** 取证截止，**22:20:07.215883** 完成封存。第二盘备份约于 **22:20:43** 完成，包含 4,344 个文件，累计覆盖 124 份夜间回执、6 个五日标签。[第二盘备份原日志](2026-12-11-backup.jsonl) · [隔离恢复结果](latest-restoration.json) · [隔离验收与复算](verification.json)

12 月 11 日原 18 户已在此前独立发布，新增两个估值日的 GitHub 读回标记与本次独立采集分开查询。这次增补保留了两个日期的 12 次账户采集失败记录。失败未产生额外账户估值。[原始两日读回](../2026-12-11-forward-readback-registration/README.md) · [发布前证据清单](preparation.json)

20:15 实际封存的五日标签对应 12 月 7 日入场至 12 月 11 日，按两组基准、三档费用逐项重算。当天 08:52 决策及 09:26、09:28 两次开盘原件已纳入归档。观察仍在积累训练样本。12 月 11 日晚间独立采集仍缺两只 ETF 的清算份额、511010 同估值日净值和当日沪市两融。30 日扩容验收另由收盘及跨 UTC 次晨登记配对。

北京时间 **22:32:31.118848** 完成 GitHub 读回，跨 15 批核验 3,000 个文件。Ubuntu 随后同步第 14、15 批。生产 Agent 在读回前一微秒返回第 13 批，在读回时点和当前查询返回第 15 批。工作台在 1,440、390、320 像素宽度均通过了本批显示、历史回看、返回当前以及与 Agent 对照。[GitHub 读回证明](../research-observation-publication/readbacks/067e1789ae64734b5d000f2f17b4642b0d329eea29f9fa011b080bbbffc32dc5.json) · [Ubuntu 同步回执](runtime-sync.json) · [Agent 边界验收](agent-read-back.json) · [工作台验收](browser-read-back.jsonl)

发布时将目录、增量包和清单固定为封存原字节，避免 Windows 换行转换改变 SHA256。可在项目根目录按下列命令重新验签、复算原定时实例时间和五日标签，并恢复公开台账。若有第二盘恢复副本，还可以通过 `--recovered` 和 `--recovery-result` 对照逐文件恢复。

```sh
PYTHONPATH=src:scripts python -B reports/2026-12-11-night-publication/reproduce.py
```
