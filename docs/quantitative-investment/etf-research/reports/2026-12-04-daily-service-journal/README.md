# 收盘采集的 systemd 启动和回执对账

将 11 月 27 日、11 月 30 日及 12 月 1–3 日北京时间 16:00–17:20 的 Ubuntu 日志与公开行情操作对照。五天共记录 **37 次服务启动**。31 次因行情缺日被阻断，5 次完成正式发布。合计 **36 次行情操作**的调用身份、结果和时间均与归档回执相符。11 月 27 日 17:10 还有一次检查显示账户已更新，零行情请求。 [日志摘录](journal.jsonl) · [逐次对账](verification.json)

同一范围内，systemd 还拒绝了 **10 次启动请求**，每个交易日两次。11 月 27 日发生在 16:17:44 和 16:46:11，其余四天发生在约 16:16 与 16:46。这些请求停在服务管理器，逐日行情取证次数沿用实际启动的原始回执。11 月 27 日 17:03 正式发布已与原回执相符。 [11 月 27 日发布](../2026-11-27-forward-publication/README.md) · [当日失败原件](../2026-12-04-forward-failure-history/README.md)

`--service-journal` 读取保存的 JSON 日志，区分管理器启动、拒绝启动、进程输出和缺少日志匹配的行情回执。摘录仅保留复算所需字段，保留实际日志时戳和对应调用身份。8 项相关测试通过。定时安排以 Ubuntu 实际运行记录核对。

```bash
export PYTHONPATH=src:scripts
for day in 2026-11-27 2026-11-30 2026-12-01 2026-12-02 2026-12-03
do
  python scripts/audit_daily_source_timing.py --from "$day" --through "$day" --as-of "${day}T17:20:00+08:00" --service-journal reports/2026-12-04-daily-service-journal/journal.jsonl
done
```
