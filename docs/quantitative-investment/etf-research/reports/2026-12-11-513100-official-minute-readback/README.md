# 513100 上交所公开历史分钟接口核对

上交所行情网页使用的公开分钟接口确实可以按日期返回分时行情，但 **2025 年 4 月 7 日 513100 的查询返回零条**。本轮取得了同一接口的日期正对照和分钟金额精度证据。目标日精确成交额仍未知，原 0.40 元差额继续阻断历史量额准入。[此前量额和官方逐笔样本](../2026-12-11-513100-official-turnover-proof/README.md) · [本轮复算结果](verification.json)

## 实际请求

上交所行情页脚本用 `mink` 取 15 分钟和 60 分钟 K 线，也用 `period` 传入从行情快照提取的交易日期。2026 年 12 月 11 日北京时间 **20:00:59** 本轮八次实际请求均返回 HTTP 200。

| 查询方式 | 请求或窗口 | 实际返回 | 金额字段 |
| --- | --- | --- | --- |
| 日期定向 | 2025 年 4 月 7 日、8 日 | 各 0 条 | 无 |
| 日期正对照 | 2026 年 12 月 10 日、11 日 | 各 240 条，日期与各自请求一致 | 全为 JSON 整数 |
| 相对日期正对照 | `period=-1` | 与 12 月 10 日定向响应逐字节相同 | 全为 JSON 整数 |
| 60 分钟全部可取窗口 | `begin=0&end=-1&period=60` | 1,000 条，2025 年 12 月 2 日 10:30 至 2026 年 12 月 11 日 15:00 | 全为 JSON 整数 |
| 15 分钟全部可取窗口 | `begin=0&end=-1&period=15` | 4,000 条，2025 年 12 月 2 日 09:45 至 2026 年 12 月 11 日 15:00 | 全为 JSON 整数 |

另保留网页默认的 60 分钟近窗回执，响应 749 行。最早可见日期描述的是本次公共接口实收范围。官方付费历史数据说明明确给出日和分钟 K 线独立文件，自 2023 年 6 月 1 日起文件的金额字段保留三位小数。公开接口与历史产品分别保留各自的实证范围。 [上交所行情页面](https://www.sse.com.cn/star/market/stocklist/info/index/) · [网页所用查询脚本](https://www.sse.com.cn/xhtml/star/js/draw-hq.js) · [目标日查询](https://yunhq.sse.com.cn:32042/v1/sh1/mink/513100?select=date,close,volume,high,low,amount&begin=0&end=240&period=20250407) · [历史文件金额规范](https://www.sseinfo.com/services/assortment/market/hqywwd/wdzsjk/c/10800481/files/43b75567ae224148bd576acf11d30bd3.pdf#page=8)

中国结算沪市 ETF 指南将二级市场交易纳入多边净额清算，日终与其他证券应收应付合并。结算净额和申赎现金差额均缺少目标证券全日逐笔成交总额的口径。本轮也没有取得覆盖该证券该日的全量成交清算明细。能结清此差额的证据仍是该证券该日官方三位小数 `Day.csv`、完整 `StockTick.csv`，或能够逐项核完整覆盖的同口径原始成交记录。 [中国结算沪市 ETF 申赎登记结算指南](https://www.chinaclear.cn/zdjs/editor_file/20220616135839106.pdf#page=24) · [历史数据文件交付说明](https://www.sseinfo.com/services/assortment/historical/)

## 离线复算

从 ETF 项目根目录运行 `python reports/2026-12-11-513100-official-minute-readback/reproduce.py`。复算校验 8 份 HTTP 原件及其哈希，核对返回日期、覆盖窗口、金额 JSON 类型和相对日期正对照。网页源脚本的独立归档哈希与实际收报时点一并登记。[原始响应](raw.zip) · [取证回执](receipts.json)
