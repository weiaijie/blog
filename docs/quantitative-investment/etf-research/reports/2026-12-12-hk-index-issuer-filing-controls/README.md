# 恒生系列 9 月末指数权重补查

核查 **2026-09-30 收盘**的恒生指数 HSI 和恒生科技 HSTECH。新增四个公开入口的实际收报。发行方和交易所文件可核对披露边界，两只指数的同期前十逐项权重及项目就绪时间仍未知。核查时工作台指数入口为 **3/8**。[真实请求及结果](evidence.json)

| 本轮取证 | 实际核到的范围 | 9 月末指数权重 |
| --- | --- | --- |
| Global X 基金中期报告 | PDF 第 38 页的指数与基金净值双列只披露单一证券超过基金净值 10% 的项目。可正对照 MSCI China ETF 的腾讯 13.86% / 13.83%。第 39 页明确恒生科技 ETF 与当时的恒生 ESG ETF 无个券达到该门槛。 | 两只目标指数均未获得对应十行 |
| Macquarie 恒指权证上市补充文件 | 10 月 2 日文件第 41–42 页转引恒生官网，列 9 月 7 日生效名单，表头只有公司与股票代码。 | 该名单无比重列 |
| 汇丰资管芬兰月报入口 | 搜索抓取的 9 月末版本把基准统计与基金前十分列。项目直接实收 PDF 已滚至 10 月 31 日，第 3 页展示该基金的前十。 | 实收文件错期，索引内旧版亦属基金口径 |
| 同壁财经的 Wind 署名表 | 文章标注 9 月 30 日指数分母，十项加总 73.19%。实收十项与已封存 KZZ 及 Mirae 基金资产权重相同。 | 缺 Wind 原始带日期的指数权重导出，保留来源冲突 |

[Global X 第 38 页](https://investments.miraeasset.com.hk/docs/ETF/eSeries_I.pdf?v=8#page=38) · [Global X 第 39 页](https://investments.miraeasset.com.hk/docs/ETF/eSeries_I.pdf?v=8#page=39) · [新交所文件第 41 页](https://links.sgx.com/FileOpen/.HSI_27%2C200_Call_SLD.ashx?App=Prospectus&FileID=71286#page=41) · [汇丰月报入口](https://fi.assetmanagement.hsbc.com/api/v1/download/document/ie00bmwxkn31/fi/en/factsheet#page=3) · [同壁财经表](https://cj.sina.com.cn/articles/view/7651844612/1c815e204001022m1w?finpagefr=p_103)

同一期基金披露仍按各自净值使用。华夏香港 03088 的该期前十大基金资产占比为 73.01%。同壁表与 Mirae 十项相同，精确到原文的两位小数，这项一致性没有独立解决指数分母和上游数据的问题。[03088 发行人证据](../2026-12-12-hk-03088-september-top10/README.md) · [原 KZZ 与 Mirae 对照](../2026-12-12-hstech-kzz-provenance/README.md)

尚需恒生指数公司或正式授权数据源提供 **目标交易日的日终成分权重**。原件应带指数代码、证券标识及指数权重分母，并留存真实发布时间或实际取得的 UTC 时间。[指数公司历史数据服务](https://www.hsi.com.hk/solutions/data-analytics/our-data-analytics-offerings/)

```bash
python -B reports/2026-12-12-hk-index-issuer-filing-controls/verify.py
```

仓库可复核请求摘要、十行差异检查及原档案身份。有收到的四份响应时，传入 `--raw-root` 指向该目录，可核全部 SHA-256，并定位三份 PDF 的日期、字段和同壁表；PDF 读取使用项目 `requirements-evidence.txt`。
