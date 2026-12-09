# 盘前首采与补采的当日验收

`audit_observation_morning_timer.py` 可指定一天，从原始 systemd 日志、归档原件和交易所日历核对 08:25 首采、08:34 补采以及同日实际盘前决定时点。程序按日历确定最近已收盘的交易日，周末仍核对上一交易日。结果保留两次调用、目标归档的哈希和真实时点。

补采状态分为合格、仍缺证、已有合格归档而跳过三种。跳过须证明 08:34 触发时已经存在合格归档。日志缺调用或服务未完成时验收失败，原日志可用于继续排查。即使补采合格，是否赶上实际决定也要按原封存记录单独核对。

第 13 批恢复结果逐一对上此前 12 个早晨的 **24 次真实调用**，覆盖 8 个交易日。12 次补采均在触发前已有合格归档。12 月 10 日尚无日志的新窗口在隔离验收中被阻断。首采部分、补采后合格或继续缺证已另作隔离测试。[复核结果](verification.json) · [历史原始日志](../2026-12-09-observation-retry-continuity/journal.jsonl)

在 Ubuntu 取当日原日志后，对正式台账或已恢复的公开批次运行。`ETF_OBSERVATION_ROOT` 指向台账，`ETF_OBSERVATION_ARCHIVE` 指向归档，`ETF_JOURNAL` 指向所保存的 JSON 行日志。

```bash
journalctl --user -u etf-research-observation.service -o json \
  --since '2026-12-10 08:24:00' --until '2026-12-10 09:00:00' > "$ETF_JOURNAL"
PYTHONPATH=src:scripts python scripts/audit_observation_morning_timer.py \
  --day 2026-12-10 --as-of 2026-12-10T09:00:00+08:00 --journal "$ETF_JOURNAL" \
  --root "$ETF_OBSERVATION_ROOT" --archive-store "$ETF_OBSERVATION_ARCHIVE"
```
