# 950175 指数通文件与历史点位对照

511130 的 2026 年上半年仍缺 950175 高精度逐日收盘或同期间的正式日频跟踪误差。目标区间含 2025-12-31 锚点，共 117 个估值点、116 个日收益。现有公开收盘与日涨跌的精度允许多种符合已披露收益的高精度轨迹。本次两个正式结果字段继续保留为空。[公开点位核对](../2026-12-11-950175-public-precision/README.md) · [舍入复算](../2026-12-12-950175-rounding-consistency/README.md)

## 上交所的指数通文件

实收上交所 **IS124 3.20 版（2026 年 3 月）**，PDF 第 81 页、印刷第 75 页，§3.15。该节说明上交所通过 MDGW 实时转发中证指数公司的 `csiYYYYMMDD.txt`，具体格式转引中证指数行情传输接口规范。此次取得的是交换规格，950175 的实际文件行、目标半年覆盖和分辨率均待验证。另一个官方版本地址与两个官方域名别名均实收 404。PDF 原件以链接、实际时点和摘要留证。[已实收上交所规格](https://www.sse.com.cn/services/tradingtech/development/c/10811034/files/4672a0a84fe044db9aaf4aad49ae364a.pdf#page=81) · [行情业务入口](https://www.sse.com.cn/transparency/services/index.shtml) · [实际回执](evidence.json)

## 公开数据供应商和披露范围

| 来源 | 实际响应 | 结论 |
| --- | --- | --- |
| FtShare 指数日线 | 950175.CSI 得 HTTP 和业务 200，数据 0 条。950175.SH 得 400，提示未识别为指数。裸码得 400，提示缺市场后缀。 | 同一接口的 000300.SH 有 117 个同期四位小数点位，日期与原研究交易日日历逐项相同。沪深 300 使用正对照口径。 |
| DataBull 目录和历史 | 950175 目录、950175 日线及 000300 正对照三条都得 HTTP 401，提示需 API 凭证。 | 无法由本次响应确定覆盖范围。 |
| 理杏仁 | 公开文档得 HTTP 200，包含普通点位和全收益点位类型。拟合页与指数页得 HTTP 403，返回会员相关提示。 | 未取得目标日线。 |
| 同花顺公开行情 | 950175 指数路径实收 HTTP 404，正文为空。 | 本路径未返回目标日线。 |

[供应商指数日线说明](https://market.ft.tech/gateway/doc/pages/gr2q0bjx.md) · [DataBull 历史行情文档](https://www.databull.cn/docs/indices) · [理杏仁公开 API 文档](https://www.lixinger.com/api/open-api/html-doc/cn/index/candlestick) · [已封存短响应](public-responses.zip)

晨星实收页面披露，同一合同基准的跟踪误差为 **0.69%**，口径是截至 **2026-11-30** 的近一年。同表的 2.78% 对应另一分类基准。Choice 实收页面披露年化跟踪误差 **0.77%**，截至 **2026-12-11**，此表未给出起始日。两项均不能替代 2026 年上半年正式指标。[晨星](https://www.morningstar.cn/fund/511130.html) · [天天基金 Choice](https://fundf10.eastmoney.com/tsdata_511130.html)

## 复核

项目根运行 `python -B reports/2026-12-12-950175-index-feed-controls/verify.py`，校验短响应摘要、117 个正对照日期和目标缺证。加 `--raw-root` 并传本轮原始取证目录，可核所有已实收响应的摘要及原 PDF 页码和两份页面口径。
