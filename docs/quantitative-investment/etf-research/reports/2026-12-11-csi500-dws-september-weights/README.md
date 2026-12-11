# 三个境内指数的境外产品权重来源核验

**2026 年 9 月 30 日中证500（000905）、中证1000（000852）、上证红利（000015）的正式逐项前十权重继续未知。** 本轮实收的产品文件区分了跨月重复指数表、同日基金持仓、基金份额及其他日期的转投比例。项目同期指数前十核验仍为 **3/8**。[结构化结论](evidence.json) · [收报时间与原件校验值](requests.json) · [此前境内原件核对](../2026-12-11-csi-q3-three-index-source-check/README.md)

## 中证500的 DWS 前十表跨月重复

Xtrackers CSI500 Swap UCITS ETF 1C（LU2788421340）的多期事实表第 1 页标明文件日期和跟踪的 **CSI500 Net Total Return Index**。第 2 页左栏为指数权重表，逐只给出 ISIN 和百分比，两位小数。表内没有单独的权重日期。第 2 页同栏的来源为 DWS，页面右栏的 8 月 31 日脚注解释的是 DWS 业务规模数据。9 月归档 PDF 的内嵌创建时间为 10 月 7 日，首发时刻未知。原始链接的当前响应和文件中明确写出的日期均逐份留档。[9 月英文归档原件](https://dokumenty.analizy.pl/pobierz/etf/E_XTRI063_1C_USD/KA/2026-09-30) · [实收 PDF](raw/xcsi_sep30_archived_english.body) · [回执](requests.json)

| 事实表正文日期 | 权重表结果 | 证据 |
| --- | --- | --- |
| 2026-08-31 | 十个 ISIN、顺序及两位权重与 9 月、10 月完全一致，合计 11.68% | [8 月存档 PDF](raw/xcsi_english_archive_aug.body) |
| 2026-09-30 | 第 2 页未提供权重观察日，十行已在 8 月同组材料出现 | [9 月存档 PDF](raw/xcsi_sep30_archived_english.body) |
| 2026-10-30 | 发行方实收正文为 10 月末，英、意、瑞典语均复用十行 | [DWS 英文实收 PDF](raw/xcsi_dws_danish_portal_pdf.body) |
| 2026-11-30 | DWS 德文页换成另一组，显示权重合计 9.77% | [DWS 德文实收 PDF](raw/xcsi_dws_german_asset.body) |

中证官方编制文件确认人民币价格版代码为 **000905/399905**。官方中证500目录同时列有净收益美元版 **H30310**，其原件明列 Bloomberg 代码 **CSIH0310**，文件数据期为 **2018 年 1 月**。既有人民币价格版 10 月 30 日工作簿可复算 500 只及真实前十合计 **7.255%**。DWS 重复表的十只股票在此官方工作簿中合计 **6.643%**，十只逐项权重均有差异，例如源杰科技 **0.871%** 对 **1.62%**，德明利 **0.592%** 对 **1.39%**。跨月重复和指数版本差异均需按原始证据保留，9 月 30 日 000905 权重日期仍未锁定。[官方价格版编制](raw/csi_500_official_meth.body) · [官方美元净收益版事实表](raw/csi_500_usd_ntr_factsheet.body) · [既有官方 10 月 30 日工作簿](../2026-12-11-etf-qualification-source-controls/csi500-october.xls) · [十项逐一对照](evidence.json)

## 其他实收原件

| 来源 | 原件显示的日期和权重口径 |
| --- | --- |
| 美国 Xtrackers Harvest CSI 500 ETF（ASHS） | 9 月 30 日，基金有 498 只持仓，基准有 500 只成分。第 2 页列基金前十合计 **9.71%**，同页行业分布含现金 **0.55%**。第 1 页指数栏提供业绩及基准概要。 [发行方事实表](https://etf.dws.com/en-us/AssetDownload/Index/1bfed1b5-c933-4199-bdcc-30b0ed651740/ASHS-Fact-Sheet.pdf) |
| 香港 CSOP CSI 500 ETF（03005／83005） | 9 月末交易所正式文件第 1 页是份额变动，期末 **1,600,000** 份，未列逐券权重。发行方产品入口本次 HTTP 403，留存响应。 [港交所月末文件](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1007/2026100701046.pdf) |
| 新加坡 CGS Fullgoal CSI 1000 ETF（SGXC89667486） | 9 月 30 日，第 2 页十只合计 **4.959%**，该页明确说明持仓、行业和产品特征来自母 ETF。基准的业绩列另在第 1 页。 [发行方事实表](https://www.cgsi.com.sg/en/resources/CGS%20Fullgoal%20CSI%201000%20ETF%20Factsheet%2030%20Sep%202026.pdf) |
| 新加坡 CSOP Huatai-PB SSE Dividend Index ETF（SHD，SGXC63479007） | 新交所登记产品跟踪上证红利。实际取回的发行方事实表为 **10 月 30 日**，前十大持仓表以基金净值为分母，只列底层 510880 对应基金 **99.93%**。另实收诺德基金文章明确是 **000015**，有 9 月 30 日行业权重描述，逐券表仍缺。 [新交所更名公告](https://links.sgx.com/1.0.0/corporate-announcements/47J4TBNDF671734S/) · [实收事实表](raw/shd_fsm_issuer_factsheet_name_check.body) · [诺德原文](https://www.nuodefund.com/article/3770/index.html) |

## 复核

Python 3.12 与 pypdf 6.21.4、xlrd 2.0.2 下运行。脚本核对请求时间、收报哈希、四期事实表自身日期、逐项 ISIN 与显示值、官方中证500工作簿以及基金持仓的分母字段。归档响应按 requests.json 的 body 字段指向，其他已请求资料保留 URL、状态、实际时点及哈希。

~~~bash
python -B reports/2026-12-11-csi500-dws-september-weights/verify.py
~~~
