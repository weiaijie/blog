# 12 月 4 日盘前正式来源复查

12 月 4 日北京时间 05:02 至 05:06 人工核对 12 月 3 日的沪市两融、基金管理人净值和上交所申赎清单。生产连续性接口在 05:08 仍显示该交易日等待 08:55 截止，已有 4 个按时通过的观测日。人工回执按各自收报时点保存。[逐项证据](verification.json)

## 沪市两融

05:02 的汇总响应只有 12 月 2 日，12 月 3 日明细为零行。两份原件与 00:59 复查逐字节一致。上交所同范围成交额继续核验为 7,292.69 亿元，12 月 3 日的融资买入占比留空。[请求原件](../../data/snapshots/20261203T210230Z-d06065e4-sse-research-day/requests.json) · [上交所两融汇总](https://www.sse.com.cn/market/othersdata/margin/sum/)

## ETF 管理人净值和公开清单

05:02 华泰柏瑞接口连续三次以 curl 52 空响应结束。05:04 用原请求方式和基金公司主页来源各试两次，四次均返回 HTTP 200，净值原文与 00:59 封存的字节一致。本次证据无法确定空响应原因。[05:02 失败回执](../../data/snapshots/20261203T210230Z-0d3ac744-policy-etf-day/requests.json) · [05:04 对照请求](../../data/snapshots/20261203T210410Z-adlDueXj-fund-nav-transport/requests.json)

| ETF | 管理人 12 月 3 日估值 | 交易所清单估值日 | 交易所清单生效日 | 清单单位净值 |
| --- | ---: | --- | --- | ---: |
| 510300 | 4.1366 元 | 12 月 2 日 | 12 月 3 日 | 4.1529 元 |
| 511010 | 141.596 元 | 12 月 2 日 | 12 月 3 日 | 141.5810 元 |

两份交易所清单中的值分别与管理人的 12 月 2 日净值一致。05:06 仍缺目标估值日的公开清单，同估值日的一致性留空。上交所公开栏目说明交易日北京时间 08:30 披露。[510300 原件](../../data/snapshots/20261203T210621Z-9f351cb7-pcf/requests.json) · [511010 原件](../../data/snapshots/20261203T210621Z-1364198c-pcf/requests.json) · [上交所申赎清单](https://www.sse.com.cn/disclosure/fund/etflist/)

## 复算

两只 ETF 使用同一个清单核验入口。510300 的管理人源是净值历史表，按估值日核验。511010 的管理人源是申赎清单，按估值日和生效日核验。公开清单须匹配基金、管理人、币种、单位净值及最小申赎单位篮子，估值日和生效日都对齐后才比较数值。旧 511010 回执仍可用原命令复算。

```bash
export PYTHONPATH=src:scripts
python scripts/research_day_coverage.py --verify reports/2026-12-04-preopen-official-recheck/coverage.json
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261203T210621Z-9f351cb7-pcf
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261203T210621Z-1364198c-pcf
```

新增人工取证按 `forwardEligible=false` 记录。后续以 08:25、08:34 的正式采集回执及 08:55 的准入截止继续核验。交易所公开清单可按实际收报时点另行复查。
