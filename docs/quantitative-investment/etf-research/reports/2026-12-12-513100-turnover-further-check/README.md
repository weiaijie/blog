# 纳指 ETF 513100 的目标日量额续查

**2025 年 4 月 7 日的全日精确成交额仍未知。** 腾讯日线补充核对了未复权价格和成交量，成交额字段只显示到百元。上交所公开日线的 474,276,266 元与 1.272 元乘以 372,858,700 份得到的 474,276,266.4000 元相差 **0.40 元**，原准入阻断延续。历史精确成交额和公开接口的整数转换规则均保留为空。 [机器结果](verification.json) · [此前正式取证](../2026-12-11-513100-official-turnover-proof/README.md)

## 本轮公开回执

北京时间 2026 年 12 月 12 日 01:12:50 至 01:15:23 发起请求。总计 15 条回执，归档 9 份短原始响应。新浪响应保留请求、SHA-256 和目标行摘录。 [回执、原件名和 SHA-256](capture/requests.json)

| 来源 | 实收结果 | 口径 |
| --- | --- | --- |
| 腾讯新版日线 | 开高低收均为 1.272 元，3,728,587 手，成交额字段为 47,427.63 | 每手 100 份，金额字段为万元，转换显示为 474,276,300 元，显示步长为 100 元。 [腾讯回执原件](capture/tencentNew.body) · [字段解释](https://github.com/akfamily/akshare/blob/main/akshare/index/index_stock_zh.py) |
| 腾讯旧版日线 | 同日同价同量 | 六个字段没有成交额。 [原件](capture/tencentLegacy.body) |
| 新浪历史日线 | 同日同价，372,858,700 份 | 目标行有交易日、四价和成交量。 [摘录及哈希](capture/requests.json) |
| 东财 5、15、60 分钟 | 目标日三个响应均 HTTP 200，证券代码正确，日期参数匹配，各 0 条 | 12 月 10 日正对照有 4 段，最后一段标记 15:00、金额 48,894,576.000 元。这个金额只属于正对照最后一段。 [5 分钟](capture/eastmoneyM5.body) · [15 分钟](capture/eastmoneyM15.body) · [60 分钟](capture/eastmoneyM60.body) · [正对照](capture/eastmoneyM60Recent.body) |
| 腾讯分钟、网易日线 | 腾讯一次 HTTP 200、业务返回参数错误，另两次域名解析失败。网易 HTTP 502 | 保存失败原状。 [腾讯业务失败](capture/tencentM60.body) · [网易原件](capture/neteaseDaily.body) |

此前上交所公开大宗交易表的全日查询和该证券定向查询均没有 513100 记录。它覆盖公开大宗交易披露。全日竞价金额的验收仍使用正式日线或覆盖完整的逐笔成交。 [大宗交易独立复核](../2026-12-12-513100-block-trade-control/README.md) · [原上交所公开分钟核验](../2026-12-11-513100-official-minute-readback/README.md)

## 目标日数据的取得条件

- 上证信息的正式历史行情包含日 K 线和逐笔。目标原件为 `sh1/20250407/Day.csv` 或 `sh2/20250407/StockTick.csv`，本轮未收到其中的 513100 原件。 [官方交付说明](https://www.sseinfo.com/services/assortment/historical/)
- 另一逐笔项目的公开目录可见 `20250407.7z`，显示体积 4.58 GB。文件访问需登录并接受非商业研究和限制再分发条款。该日期的压缩包和证券明细未实收。 [文件目录](https://huggingface.co/datasets/alphat03/Tick-by-Tick-Orders-China/tree/main/202504)
- 另一供应商转存的 Parquet 归档声明涵盖 ETF，文件访问同样受限，且文件存在本身不足以证明该证券全天成交完整。准数据提供 ETF 历史日线和分钟字段说明，实际查询需 API Key 及适用的订阅。 [Parquet 项目原文](https://huggingface.co/datasets/venvoo/china-a-share-l2-level2-limit-order-book-tick-data) · [准数据字段文档](https://docs.zhundata.cn/hist-quotes-api.html) · [结构化来源条件](capture/source-conditions.json)

## 离线复算

在项目根目录运行 `python -B reports/2026-12-12-513100-turnover-further-check/reproduce.py --check`。脚本核验公开响应哈希、请求日期、目标日价量、显示精度、正对照和继承的准入缺口。新浪完整响应仅在原取证时验过哈希，离线复算使用随回执保留的目标行。输出与 [verification.json](verification.json) 逐字节一致。
