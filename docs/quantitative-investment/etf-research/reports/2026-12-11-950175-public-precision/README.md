# 511130 上半年合同基准点位精度核验

对中证官网的上证30年期国债指数（950175）核验 2025-12-31 至 2026-06-30 的收盘。公开 Excel 与接口 JSON 的 117 条记录逐行一致，日期、代码、名称、收盘点位、日涨跌点数、涨跌幅、成交量、成交额及样本数均对上。Excel 原始 XML 内的收盘为两位小数的文本。沪深300的两日正对照和两条备选请求一并保留。 [指数编制方案](https://www.sse.com.cn/market/sseindex/diclosure/c/10747724/files/bffa8c71182a4fa2af885e41dc724c3b.pdf) · [公开收报回执](perf-export/requests.json) · [备选路径回执](alternate-series/requests.json)

| 期间 | 两个公开收盘点位相除 | 公开日涨跌幅连乘 | 基金报告 |
| --- | ---: | ---: | ---: |
| 一季度，2025-12-31 至 2026-03-31 | 0.291582% | 0.305989% | 0.29% |
| 二季度，2026-03-31 至 2026-06-30 | 2.368011% | 2.345208% | 2.37% |
| 上半年，2025-12-31 至 2026-06-30 | 2.666498% | 2.658373% | 2.66% |

两个单季以期前最后一个收盘作基准时，与季报显示值一致。若用期内第一天收盘，两个单季分别变为 0.533740% 和 2.653484%。二季度报告及中报都披露半年基准收益为 2.66%。公开日涨跌幅连乘在半年恰好舍入为 2.66%，两个单季均对不上。在 116 日中，有 34 日的公开涨跌点数与两次公开收盘相减的结果相差 0.01 点，17 日的公开涨跌幅与两次公开收盘相除并舍入的结果相差 0.01 个百分点。 [一季度报告第 3 页](public-candidates/q1_fund_report.body) · [二季度报告第 4 页](public-candidates/q2_fund_report.body) · [中期报告第 7 页](../2026-12-11-etf-tracking-supplement/bonds/verified-documents/interim_511130.body)

需要独立取得高精度的同系列正式收盘点位，才能继续核验半年收益和跟踪误差。跟踪误差保持未知。合同基准是按全价构成的综合价格指数，复算沿用 950175。 [复算结果](assessment.json) · [原精度及准入状态](../2026-12-11-etf-tracking-supplement/bonds/blockers.json)

## 收报与复算

- 中证官网 [950175 详情页](https://www.csindex.com.cn/#/indices/family/detail?indexCode=950175) 提供行情导出。归档回执保留实际公开 POST 参数、请求时间、HTTP 状态和原件 SHA256。正对照 000300 返回 2026-06-29 至 2026-06-30 两条记录。 [导出回执](perf-export/requests.json)
- 公开债券行情备选路径返回 HTTP 404，历史专用路径返回 HTTP 200 和空数组。本次复取的常规 JSON 与仓库已公开原件 SHA256 相同。 [备选路径回执](alternate-series/requests.json) · [公开 JSON 原件](../2026-12-11-etf-tracking-supplement/bonds/data/index_950175.body)
- CIIS 的收费历史数据产品列有上交所和中证指数 EOD 收盘价，官方手册第 36 页将该字段写为 number(4)。字段定义不能确认产品对 950175 的覆盖和实际小数位。没有订阅。直接请求官网资料时 TLS 证书校验失败，保存了空原始响应和实际失败回执。 [CIIS 产品目录](https://www.ciis.com.hk/hongkong/en/historicaldata1/his_introduction/index.shtml) · [CIIS 数据手册](https://www.ciis.com.hk/hongkong/tc/uploadfiles/202608/24/2026082405074912924005.pdf#page=36) · [实际失败回执](licensed-product/requests.json)

安装项目锁定的 `requirements-evidence.txt` 后，从 ETF 项目目录运行。

```bash
python -B reports/2026-12-11-950175-public-precision/verify_950175.py
```

脚本先按 SHA256 核对原件，再读取 Excel 原始 XML、官方日序列和基金正式报告。标准输出对应 [assessment.json](assessment.json)。
