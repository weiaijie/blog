# 跨境 ETF 核对续报

2026 年 12 月 11 日 16:06–16:09（北京时间）在独立 Ubuntu 采集，补证范围为 513100、513180。基线为 GitHub `redesign-pc` 的 `ff40f653`。保留 12 月 10 日的首轮报告与原始结论。

## 纳指 ETF 513100 的 0.40 元差额

2025 年 4 月 7 日，未复权开高低收同为 1.272 元，三源成交量同为 372,858,700 份。以单一成交价乘成交量应为 474,276,266.400 元。再向上交所询得日线原值 474,276,266 元。该证券公开日线 3,301 条成交额均返回 JSON 整数。东财两台同源主机返回相同的 474,276,266.000 元，末尾的零未提供额外精度。搜狐原值为 47,427.625，按万元字段换算为 474,276,250 元。 [上交所、东财和搜狐原件](../../data/snapshots/20261211T080603Z-expansion-cross-border-precision/requests.json)

上证所历史文件规格 1.1.3 的第 5、8 页规定基金数量用份、金额用元，2023 年 6 月 1 日起历史 K 线成交金额保留三位小数。该说明针对历史文件产品。公开 `dayk` 的整数转换规则待证，交易所历史日线 CSV 或逐笔原件金额也仍待证。上交所公开分钟接口携带 2025-04-07 参数时实际返回 2026-12-11，已封存该次查询。513100 的量额核验保持阻断。 [历史文件规格 PDF](../../data/snapshots/20261211T080718Z-expansion-cross-border-disclosure/sse_history_spec_113.body) · [历史数据产品说明](https://www.sseinfo.com/services/assortment/historical/) · [按历史日期请求的原始回执](../../data/snapshots/20261211T080930Z-expansion-cross-border-minute/requests.json)

## 12 月 10、11 日 IOPV 和停复牌

场内收盘与上交所日线 IOPV 使用每份人民币元。比值为 `场内收盘 / 日线 IOPV - 1`。上交所日线查询及字段重排查询互相校验，日线 `time` 两天均为空。

| 日期 | ETF | 场内收盘 | 上交所日线 IOPV | 场内收盘相对日线 IOPV |
| --- | --- | ---: | ---: | ---: |
| 12 月 10 日 | 513100 纳指 | 2.1070 | 1.7941 | +17.44% |
| 12 月 10 日 | 513180 恒生科技 | 0.4440 | 0.4418 | +0.50% |
| 12 月 11 日 | 513100 纳指 | 2.0550 | 1.7341 | +18.51% |
| 12 月 11 日 | 513180 恒生科技 | 0.4420 | 0.4429 | −0.20% |

12 月 11 日，16:05:55 的纳指 ETF 快照和 16:05:50 的恒生科技 ETF 快照与日线 IOPV 一致。当天公开分时接口返回的 IOPV 列全为空。15:00 或之前最后播发的秒数与当时公开的最新 NAV 均为未知，日线比值只用于事后对照。 [日线和收盘后快照](../../data/snapshots/20261211T080603Z-expansion-cross-border-precision/requests.json) · [交易所分时原件](../../data/snapshots/20261211T080930Z-expansion-cross-border-minute/requests.json)

- **513100。** 基金公告明确 12 月 10、11 日均开市停牌至 10:30。东财分时两天都在 09:30–10:30 为零成交，10:31 是第一个有量的分钟，分别为 5,688,400 和 8,598,400 份。12 月 11 日上交所与东财对该时段逐分钟完全一致。12 月 10 日公开上交所分时请求返回 12 月 11 日，只保留东财分钟证据。复牌逐笔的第一笔撮合秒数、原公告精确首发时刻维持未知。 [12 月 10 日停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-10/513100_20261210_1OBG.pdf) · [12 月 11 日停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-11/513100_20261211_5ZIM.pdf) · [12 月 11 日溢价风险提示](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-11/513100_20261211_MYS9.pdf)
- **513180。** 东财两天的 09:30 均有成交。12 月 11 日 09:30 的 98,908,500 份和 15:00 的 35,753,100 份与上交所一致。09:42、09:59、10:26 两渠道各差 32、23、5 份，对应分钟的价格和成交额一致，保留各自原值。12 月 10–11 日官方公告目录为空，仍欠逐日停复牌登记完整性。 [分钟量差异及收盘回执](followup.json) · [两日公告目录原件](../../data/snapshots/20261211T080603Z-expansion-cross-border-precision/ssecatalog_513180.body)

## 净值的估值日、清单日与实际收件

12 月 11 日 16:08 发起公开请求，交易所网站的申赎清单详情和 XML 下载对账一致。原始采集记录保留请求开始时间，响应完整到达的秒数未知。恒生科技 ETF 列的是 **12 月 10 日估值净值 0.4439 元**，与华夏历史净值、东财历史净值一致。纳指 ETF 列的是 **12 月 9 日估值净值 1.7939 元**，与国泰 12 月 11 日清单、东财历史净值一致。按申赎单位净资产换算后以四位小数对得上。恒生科技 ETF 清单标有允许申购、赎回，纳指 ETF 清单标有仅允许赎回。这是清单适用日的一级市场状态。 [PCF 网页接口、XML 与请求时间](../../data/snapshots/20261211T080847Z-expansion-cross-border-pcf/requests.json) · [国泰清单](https://m.gtfund.com/cochin/etf/download/513100/20261211)

纳指 ETF 12 月 10 日同估值日 NAV、两只 ETF 12 月 11 日同估值日 NAV、12 月 10 或 11 日 15:00 前首次公布的确切净值仍未知。未来适用日的国泰清单请求返回 404，证监会净值接口 HTTPS 握手未成功，两次都保留原始回执。实时汇率、基金估值流水、原始播发时点依旧缺证。 [两次净值和资料查询批次](../../data/snapshots/20261211T080603Z-expansion-cross-border-precision/requests.json) · [净值独立渠道与失败证据](../../data/snapshots/20261211T080718Z-expansion-cross-border-disclosure/requests.json)

## 离线复核

```bash
python scripts/verify_expansion_cross_border_followup.py --output ./cross-border-followup-reproduced.json
sha256sum ./cross-border-followup-reproduced.json
```

与 `followup.json` 的 SHA256 同为 `39a7d0987574ebf996f96427d30b2d565467d2a5a64d732a2ff6459d82f16375`。脚本校验原始快照清单，保留来源冲突和时点未知。本轮只新增研究证据，候选仍按原准入规则处理。
