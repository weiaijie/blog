# 港股 ETF 12 月 11 日盘后净值

北京时间 20:19，华夏基金官网已可查询 12 月 11 日同估值日的两只 ETF 正式单位净值。20:20 东财同日净值逐项对上，证监会定向接口仍未返回当天记录。此前 19:34 的华夏同源查询没有当天记录。这两次收报只能刻画官网可见性的观察窗口，首次公开时间和当天 15:00 时可知的最新正式净值均保留未知。[封存净值](nav.json) · [实际请求时点和 SHA256](receipts.json) · [19:34 时点及原收盘行情](../2026-12-11-hk-etf-nav-public-chronology/README.md)

| ETF | 15:00 场内收盘 | 12 月 11 日正式单位净值 | 场内收盘相对同日净值 | 当天申赎清单引用的 12 月 10 日单位净值 |
| --- | ---: | ---: | ---: | ---: |
| 159920 恒生指数 | 1.3050 元 | 1.3127 元 | −0.586577% | 1.3243 元 |
| 513180 恒生科技 | 0.4420 元 | 0.4454 元 | −0.763359% | 0.4439 元 |

表中价差为「15:00 场内收盘 ÷ 当日事后披露净值 − 1」。申赎清单上的上一估值日数值另外列示，清单公开时点仍未知。15:00 的参考 IOPV 另查上一轮原始行情，IOPV 与正式单位净值使用不同口径。[159920 基金公司原件](https://www.chinaamc.com.cn/product/fundLishijingzhi.do?fundcode=159920&beginDate=2026-12-11&endDate=2026-12-11&pageIndex=1&pageSize=1000) · [513180 基金公司原件](https://www.chinaamc.com.cn/product/fundLishijingzhi.do?fundcode=513180&beginDate=2026-12-11&endDate=2026-12-11&pageIndex=1&pageSize=1000) · [证监会净值查询](https://eid.csrc.gov.cn/fund/disclose/index.html)

两市普通竞价交易在北京时间 15:00 收盘。港交所全日交易的连续竞价到 16:00，适用收市竞价的证券在 16:08 至 16:10 随机收市，比境内晚 68 至 70 分钟。香港所列时间与北京时间同为 UTC+8。12 月 11 日实际随机收市秒数、两只基金估值实际取用的各证券价格及汇率均未查到。[深交所时段](https://www.szse.cn/English/services/trading/tradOverview/) · [上交所《2026年交易规则》](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml) · [港交所时段](https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market?sc_lang=en)

在 ETF 项目根目录运行 `python reports/2026-12-11-hk-etf-nav-evening/reproduce.py` 可核验本轮原件、前次空结果、两只基金的交叉对照和交易所时段。此处是事后研究观察，首次公布秒数和即时正式净值折溢价没有填值。[原件归档](raw.zip)
