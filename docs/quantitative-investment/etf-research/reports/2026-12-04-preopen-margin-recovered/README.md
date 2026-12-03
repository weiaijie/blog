# 12 月 3 日沪市两融补证与 ETF 净值复查

北京时间 12 月 4 日 07:38:36，取得 12 月 3 日完整的上交所两融汇总和 2,020 行逐券明细。07:14:55 的同一接口仍只返回 12 月 2 日汇总、当日明细为 0 行。两次取证界定了本系统看见数据的区间。07:39 的官方工作簿下载仍返回 HTTP 404，保留原响应。[完整请求](../../data/snapshots/20261203T233836Z-c55f61a0-sse-research-day/requests.json) · [较早缺证](../2026-12-04-archive-object-growth/README.md) · [工作簿回执](../../data/snapshots/20261203T233925Z-84c79d90-sse-margin-workbook/requests.json) · [上交所融资融券明细](https://www.sse.com.cn/market/othersdata/margin/detail/)

| 12 月 3 日字段 | 复算值 |
| --- | ---: |
| 主板 A 股和科创板同范围成交额 | 729,269,000,000 元 |
| 同范围股票融资买入额 | 68,423,885,316 元 |
| 同范围融资买入占比 | 9.38253% |
| 全沪市融资余额 | 1,151,998,431,006 元 |
| 按上日余额、当日买入及偿还推算的余额 | 1,151,998,430,989 元 |
| 全沪市余额等式差额 | +17 元 |

两期明细覆盖同样的 2,020 个代码。共同证券的差额合计 +18 元，汇总与明细覆盖的差额贡献 −1 元，逐项对上 +17 元。864 个共同代码存在非零差额，单券最大绝对差额 4 元。可对账净融资额留空。冻结模型输入使用同范围融资买入占比。[逐券分解](reconciliation.json)

07:39 取得两只 ETF 的清算份额与管理人净值，并与 12 月 2 日对照。两只基金的估算净申购计算为份额差额乘本期单位净值，数量及货币口径均按冻结协议。[份额和管理人净值原件](../../data/snapshots/20261203T233908Z-dd41a78c-policy-etf-day/result.json)

| ETF | 当日清算份额 | 管理人单位净值 | 估算净申购 |
| --- | ---: | ---: | ---: |
| 510300 | 55,731,187,700 份 | 4.1366 元 | +443,029,860 元 |
| 511010 | 73,926,300 份 | 141.596 元 | −8,495,760 元 |

07:38:57，两只 ETF 的交易所公开申赎清单仍是 12 月 2 日估值、12 月 3 日生效。管理人 12 月 3 日估值可核验，同估值日清单对照仍待交易所披露。上交所公开栏目披露时间为交易日 08:30。[510300 对照](../../data/snapshots/20261203T233857Z-a0ec6d46-pcf/result.json) · [511010 对照](../../data/snapshots/20261203T233857Z-115727ca-pcf/result.json) · [上交所申赎清单](https://www.sse.com.cn/disclosure/fund/etflist/)

人工捕获的 11 份政策候选与已审正文版本逐项匹配。独立事件台账继续按实际定时覆盖和审核封存判断。以上为手动取证，标记 `forwardEligible=false`。生产准入按 08:25、08:34 实际定时归档和 08:55 截止接续。

```bash
export PYTHONPATH=src:scripts
python scripts/collect_sse_research_day.py --verify data/snapshots/20261203T233836Z-c55f61a0-sse-research-day
python scripts/collect_policy_etf_day.py --verify data/snapshots/20261203T233908Z-dd41a78c-policy-etf-day
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261203T233857Z-a0ec6d46-pcf
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261203T233857Z-115727ca-pcf
```
