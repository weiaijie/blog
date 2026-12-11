# 12 月 10 日扩容跨境 ETF 净值与汇率取证

场内价格截止 2026 年 12 月 10 日北京时间 15:00。净值和汇率于 12 月 11 日北京时间 15:36–15:40 补采。估值日、清单适用日、补采时点和首次公开时点各自记录。[可复算结果](observations.json)

| ETF | 场内收盘价（元） | 12 月 10 日人民币单位净值（元） | 同估值日事后价差 | 15:00 当时可知折溢价 |
| --- | ---: | ---: | ---: | --- |
| 513180 恒生科技 | 0.4440 | 0.4439 | +0.0001 元，+0.02253% | 未知 |
| 513100 纳斯达克100 | 2.1070 | 未知 | 未知 | 未知 |

- **513180。** 华夏官网历史净值与天天基金的 12 月 10 日估值行均为 0.4439 元。两处均未提供原始首次公开时间。华夏 12 月 7 日版招募说明书 PDF 第 84 页给出人民币对主要货币的估值日官方中间价基准，第 78 页的 IOPV 另采用申购赎回清单和汇率公允价。未取得 15:00 的 IOPV 实播数据或每日具体估值流水。[华夏原始净值响应](../../data/snapshots/20261211T073616Z-expansion-cross-border/camc_history.body) · [华夏招募说明书](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-07/513180_20261207_WOS1.pdf)
- **513100。** 国泰基金的 12 月 10 日申购赎回清单列示 **12 月 8 日净值 1.7827 元**，12 月 11 日清单列示 **12 月 9 日净值 1.7939 元**。两条均与同估值日供应商历史净值一致，按最小申赎单位净值折算也一致。12 月 10 日同估值日净值仍缺。国泰招募说明书 PDF 第 45 页约定清单于所属交易日开市前公告并列示第二个前申赎开放日净值。原件只有清单适用日，实际发布或修订的精确时点仍未知。两份 12 月 10 日公告确认溢价风险及开盘停牌至 10:30，正文未披露可用于计算的单位净值或盘中 IOPV。[12 月 10 日清单](https://m.gtfund.com/cochin/etf/download/513100/20261210) · [12 月 11 日清单](https://m.gtfund.com/cochin/etf/download/513100/20261211) · [国泰招募说明书](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-09-15/513100_20260915_CWD7.pdf) · [停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-10/513100_20261210_1OBG.pdf)
- **人民币汇率。** 12 月 10 日为 **1 USD = 6.7053 元人民币**、**1 HKD = 0.85652 元人民币**。国家外汇管理局按每百外币发布，换算后与人民银行历史序列、中国外汇交易中心日期公告原件完全一致。中间价的正常公布时间为北京时间 09:15。港元中间价使用约定的 **09:00 港元兑美元** 交叉汇率与当日美元中间价套算。美元中间价按银行间外汇市场开盘前的做市商报价形成。本次日期公告没有独立的首次披露时间，接口头的毫秒时间也不写入首次披露时间。两个币种的 15:00 即期价、基金会计实际取价及对冲情况保持未知。[外汇交易中心规则](https://www.chinamoney.com.cn/chinese/bkccpr/index.html?tab=2) · [12 月 10 日中间价原件](https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/fx/ccpr-notice2026-12-10.json) · [外汇局原件](../../data/snapshots/20261211T073616Z-expansion-cross-border/safe.body)
- **失败和复现。** 国泰交易站的重定向、历史净值旧接口 404、华夏单一公告域的 TLS 路径及两次 CFETS 文档接口失败均保留。采用华夏归档净值、交易所招募说明书、国泰官方清单及 CFETS 日期公告的成功响应独立复算两次，JSON 字节一致。场内收盘价来自[已核验三源价格](../2026-12-11-expansion-prices/README.md)。[原始请求清单](../../data/snapshots/20261211T073616Z-expansion-cross-border/requests.json) · [补抓清单](../../data/snapshots/20261211T074040Z-expansion-prospectus-pcf/requests.json)

```bash
python scripts/verify_expansion_cross_border.py --output ./cross-border-reproduced.json
```
