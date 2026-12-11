# 上交所上证红利日期回显与权重口径核验

目标是 **2026 年 9 月 30 日收盘**的上证红利指数（`000015`）前十大证券及其占指数总权重的比例。上交所的指数基本资料页通过官方脚本读取成分和行业资料。相同页面用上证红利、沪深300两个指数代码取得的 HTML SHA256 一致，日期和数据须以实际业务响应判断。此轮实收和复核均在 2026 年 12 月 12 日北京时间 04:23 至 04:25。[上交所指数基本资料](https://www.sse.com.cn/market/sseindex/indexlist/basic/index.shtml?COMPANY_CODE=000015&INDEX_Code=000015) · [官方页面脚本](https://www.sse.com.cn/xhtml/home/2021public/querySearch/search_sseIndex_2021.js) · [实收记录](receipts.json)

| 原件 | 实收内容 | 日期依据 |
| --- | --- | --- |
| 上交所成分接口 `DB_SZZSLB_CFGLB` | HTTP 200，50 个证券代码、简称及市场，无逐证券权重列 | `result[].inDate` 为纳入日 2026-08-28 |
| 上交所行业接口 `DB_SZZSLB_QZHYLB` | HTTP 200，6 个行业权重，合计 99.997% | `result[].effectiveDate` 为 2026-08-27 |
| 中证官方 000015 成分 XLS | HTTP 200，50 行、9 列，列为日期、指数身份、成分身份及交易所，无权重列 | 全部行标 2026-12-11 |

向两条接口传入 `queryDate=20260930` 后，HTTP 200 的响应外层回显该值，但各自的 `result` 与无日期请求逐值一致。上证50的成分接口也可返回 50 行。沪深300的同类成分 XLS 实收 300 行，同样是 2026 年 12 月 11 日的成分身份表。对照确认了这类原件的字段范围。[核验结果与字段](checks.json) · [官方 000015 成分 XLS](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/cons/000015cons.xls)

9 月 30 日的逐证券指数权重、其正式数据就绪时点和首次公开时间继续留空。回显的请求日期、成分纳入日和行业权重日期各有独立含义。后续可使用标明指数代码、收盘日期、证券身份及指数总权重分母的官方历史文件。已取得的原始响应按收报记录和 SHA256 留存，公开目录保存回执和复算结果。[前次官方权重核查](../2026-12-11-csi-q3-three-index-source-check/README.md) · [官方历史数据服务](https://www.ciis.com.hk/hongkong/sc/idata/csifundamentaldata/index.shtml)

实际取得的响应原件已在 Ubuntu 隔离证据目录封存，随公开回执按 SHA256 核对。
