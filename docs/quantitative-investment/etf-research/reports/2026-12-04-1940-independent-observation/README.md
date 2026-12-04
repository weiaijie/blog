# 12 月 4 日 19:40 独立取证

systemd 于北京时间 **19:40:00.573614** 实际触发，**19:40:04.103692** 完成归档核验。同一服务调用正常退出。第二盘隔离恢复了 138 个文件，两份原始采集重验一致。工作台与 Agent 共用的接口在归档前一微秒显示 0 份已归档，完成时显示 1 份部分归档。[运行、来源与按时点复核](verification.json) · [可恢复证据包](pack/index.json)

| 核验项 | 当时取得的结果 |
| --- | --- |
| 沪市主板 A 股与科创板成交额 | 9,346.82 亿元 |
| 510300 当日单位净值 | 19:40:01.082661 收到管理人数据，**4.0814 元**。19:41 重取的原始响应哈希相同。交易所申赎清单仍载 12 月 3 日估值 |
| 两只 ETF 当日清算份额 | 上交所 HTTP 200，12 月 4 日返回 0 行 |
| 511010 当日单位净值 | 管理人 12 月 7 日生效的清单返回 HTTP 404 |
| 沪市当日两融 | 汇总 HTTP 200，只返回 12 月 3 日。12 月 4 日逐券明细为 0 行 |
| 政策正文 | 10 个已捕获版本匹配已有全文审核，本轮待审 0 个 |

19:41 的管理人及交易所复查按独立人工收报时间留档。两只 ETF 的估算净申购及沪市当日融资买入占比仍为空。12 月 4 日继续等待 **12 月 7 日 08:55** 的准入截止，连续性跟踪到第六日，前五日均已按时合格。[净值和交易所清单复查](../../data/snapshots/20261204T114155Z-e04a736b-pcf/result.json) · [连续性同源读回](continuity.json)

12 月 7 日政策覆盖仍为 **4/5** 个完整区间。最后一区间的首轮 19:40 已通过，余下五次为 12 月 5、6 日各 08:25 和 19:40，以及 12 月 7 日 08:25。政策因子值继续留空。原始独立证据待 22:20 的正式增量导出。 [实际覆盖与回执](verification.json)

```bash
export PYTHONPATH=src:scripts
python scripts/pack_observation_evidence.py verify --pack reports/2026-12-04-1940-independent-observation/pack
python scripts/pack_observation_evidence.py restore --pack reports/2026-12-04-1940-independent-observation/pack \
  --receipt reports/research-observation/archives/2026-12-04/20261204T114000Z-db99f644.json \
  --destination "$ETF_RESTORE_TARGET"
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261204T114155Z-e04a736b-pcf
```
