# 纳指 ETF 513100 成交金额精度再核验

**2025 年 4 月 7 日的精确成交额仍未知，量额准入保持阻断。** 本次取得同一 ETF 的官方逐笔样本，确认逐笔金额字段可以保留小数。另实测上交所成交概况的历史日期查询，响应未给出目标日成交金额。已有的 0.40 元差额和公开日线 API 的整数化规则仍待权威原件核验。[结构化复算](verification.json) · [此前行情与差异](../2026-12-11-expansion-cross-border-followup/README.md)

## 已取得的官方精度证据

中国投资信息有限公司的上交所 Level-2 合并逐笔样本于北京时间 12 月 11 日 18:40 实收，文件内实际日期为 **2024 年 7 月 4 日**。513100 共 8 行，在 **09:33:05.10** 有 6 条成交，另外 2 行为新增委托和撤单。6 条成交合计 **644,500 份、985,064.500 元**。每笔金额与当笔价格乘数量对上；复算同时保留 Excel 单元格原始数值。这里只覆盖样本时点。 [官方样本目录](https://www.ciis.com.hk/hongkong/sc/historicaldata1/sampledata/index.shtml) · [StockTick 工作簿原链接](https://www.ciis.com.hk/hongkong/sc/uploadfiles/202407/15/2024071511313875274524.xlsx) · [收报与 SHA256](ciis-receipts.json)

| 逐笔序号 | 每份成交价（元） | 成交份额 | 成交金额（元） |
| ---: | ---: | ---: | ---: |
| 963897 | 1.529 | 213,400 | 326,288.600 |
| 963898 | 1.529 | 55,100 | 84,247.900 |
| 963899 | 1.528 | 365,400 | 558,331.200 |
| 963900 | 1.528 | 5,700 | 8,709.600 |
| 963901 | 1.528 | 100 | 152.800 |
| 963902 | 1.528 | 4,800 | 7,334.400 |

同一目录的 Level-1 快照样本提供了 513100 在 2023 年 6 月 1 日 09:31:15 的 **40,906,100 份和 42,055,697 元**。同日公开日线与分钟工作簿的样本范围内没有 513100。正式历史数据接口说明的日 K 线金额自 2023 年 6 月起为三位小数，2024 年 7 月 8 日起竞价逐笔改由 `StockTick.csv` 提供。样本与说明各自支持其取证范围；公开网页日线的舍入方式、目标日的逐笔记录与全日金额仍未知。 [Level-1 快照样本](https://www.ciis.com.hk/hongkong/sc/uploadfiles/202306/09/2023060910371286605011.xlsx) · [历史数据规范的日 K 线字段](https://www.sseinfo.com/services/assortment/market/hqywwd/wdzsjk/c/10800481/files/43b75567ae224148bd576acf11d30bd3.pdf#page=8) · [合并逐笔切换说明](https://www.sseinfo.com/services/assortment/market/hqywwd/wdzsjk/c/10800481/files/43b75567ae224148bd576acf11d30bd3.pdf#page=14)

## 目标日原件的缺口

上交所 ETF 成交概况页面的查询脚本将 `totalAmt` 标为万元。按官网字段发起目标日 GET、POST，并用邻日、近期与两只其他 ETF 做对照，8 个请求均 HTTP 200，返回请求日期和基金代码。每份均有 3 条没有日期的全零占位，唯一带日期的记录标为 **2022 年 2 月 25 日**。该数据未用于目标日校验。 [成交概况入口](https://www.sse.com.cn/assortment/fund/list/etfinfo/turnover/index.shtml?FUNDID=513100) · [官网查询脚本](https://www.sse.com.cn/xhtml/home/public/querySearch/search2J.js) · [8 份实际回执和原始响应](sse-turnover-responses.zip)

| 2025 年 4 月 7 日证据 | 金额（元） | 口径 |
| --- | ---: | --- |
| 上交所公开日线 | 474,276,266 | 响应以整数元输出 |
| 东财日线 | 474,276,266.000 | 可见金额与上交所公开日线相同 |
| 搜狐日线 | 474,276,250.000 | 按原字段的万元单位换算 |
| 1.272 × 372,858,700 | 474,276,266.400 | 根据已核价量推算 |
| 上交所目标日历史文件或全日逐笔 | 未知 | 尚未取得目标证券和日期的原件 |

可用于最终核对的官方交付是 `sh1/20250407/Day.csv` 中该证券的 `Amount`，或 `sh2/20250407/StockTick.csv` 中该证券完整竞价成交记录。已核的官方历史产品渠道提供公开样本，并以订购方式交付历史文件。本文保留字段证据和失败回执，目标日量额结果延续原判定。 [官方历史数据交付](https://www.ciis.com.hk/hongkong/sc/historicaldata1/index.shtml) · [上证信息历史行情说明](https://www.sseinfo.com/services/assortment/historical/)

使用 `python -B reports/2026-12-11-513100-official-turnover-proof/reproduce.py --ciis-root <原件目录>` 离线复算。官方样本工作簿保存在取证归档，可按收报文件内原链接和 SHA256 核对。复算两次字节一致，机器结果 SHA256 为 `95dcfb318ba91637fda9db5098c2a57c9b7de38fb8a38252cf6910ce73e2b2e3`。
