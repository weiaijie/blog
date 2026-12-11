# 国债、黄金和跨境 ETF 的日频跟踪补证

沿用 2025 年 12 月 31 日为锚点，在 2026 年 6 月 30 日结束。每只基金的净值和基准按境内估值日对应，117 个点位形成 116 个日收益。跟踪误差为基金净值收益减基准收益的样本标准差乘以 √252。四只新增的净值和人民币基准半年收益均与正式中报一致至两位小数。[正式中报和基准](../2026-12-11-etf-tracking-disclosures/disclosures.json) · [境内股票 ETF 首批复算](../2026-12-11-etf-tracking-daily/README.md)

| 候选 | 已核实际基准 | 半年净值收益 | 半年基准收益 | 样本年化跟踪误差 |
| --- | --- | ---: | ---: | ---: |
| 511160 1–3 年国债 | 931552 中证1–3年国债 | 0.82% | 0.97% | 0.0884% |
| 518880 黄金 | 上金所 Au99.99 日盘收盘，人民币元／克 | −10.12% | −9.83% | 0.0759% |
| 513100 纳指100 | Nasdaq XNDX 总收益，按美元中间价折算 | 15.97% | 16.58% | 0.1508% |
| 513180 恒生科技 | 恒生 02083.00 港币价格版，按港元中间价折算 | −22.30% | −22.03% | 0.8275% |
| 511130 30 年国债 | 950175 上证30年期国债 | 1.82% | 2.66%（中报） | 未知 |

511130 的官方公开点位由 236.64 到 242.95，直接复算 2.666498%（显示 2.67%）。仅按两端各半个显示单位估计，可能区间为 2.662216%～2.670780%，与中报舍入区间部分重合。继续等待更高精度的官方点位。[国债复算](bonds/results.json) · [30 年国债缺证](bonds/blockers.json) · [黄金复算](gold/result.json)

境内有估值而境外市场正式休市时，沿用境外最近收盘，再用当日人民币中间价折算。纳指对应 1 月 19 日、4 月 3 日、5 月 25 日；恒生科技对应 4 月 3 日、4 月 7 日、5 月 25 日。该估计按事后净值日期计算，境外实际收盘、净值首次公开与境内 15:00 时点单列。纳指 2025 年 4 月 7 日的交易量额继续阻断完整历史回测。[纳指复算](qdii/results.json) · [恒生科技复算](hstech/results.json) · [外汇局中间价](https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do?startDate=2023-10-30&endDate=2026-10-30&queryYN=true) · [纳斯达克休市](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule) · [港交所休市](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf)

纳斯达克官方导出的 124 个高精度点位与 FRED 的两位小数分发逐日一致。恒生科技用指数公司元数据确认 02083.00 为港币价格版。两家指数原始序列保存在独立 Ubuntu，公开仓库留存来源、原件与期内序列 SHA256、复算结果和脚本。复算时按原件回执的 URL 获取指数文件并传入脚本。[Nasdaq XNDX](https://indexes.nasdaqomx.com/Index/History/XNDX) · [FRED NASDAQXNDX](https://fred.stlouisfed.org/series/NASDAQXNDX) · [恒生指数数据使用与许可](https://www.hsi.com.hk/solutions/data-analytics/our-data-analytics-offerings/)

工作台和 Agent 共用七只候选的日频证据与 511130 精度缺口。历史候选准入保持七只。单期跟踪误差用于研究核对。

## 离线复算

从项目根目录运行。跨境指数文件使用来源回执的固定参数。

```sh
export PYTHONPATH=src:scripts
report=reports/2026-12-11-etf-tracking-supplement
python -B "$report/bonds/reproduce.py" --project . | cmp "$report/bonds/results.json"
python -B "$report/bonds/reproduce.py" --project . --blocked | cmp "$report/bonds/blockers.json"
python -B "$report/gold/reproduce_gold.py" --project . | cmp "$report/gold/result.json"
python -B "$report/qdii/reproduce.py" --nasdaq-export Nasdaq.xlsx --fred-close Nasdaq-FRED.csv | cmp "$report/qdii/results.json"
python -B "$report/hstech/reproduce_513180.py" --project . --hsi-history HSTECH-history.json | cmp "$report/hstech/results.json"
```
