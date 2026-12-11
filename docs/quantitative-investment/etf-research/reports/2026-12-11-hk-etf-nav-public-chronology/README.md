# 港股 ETF 正式净值与收盘 IOPV 复核

深交所公开分时原件确认恒生 ETF 159920 在 **2026 年 12 月 11 日 15:00** 的标签下，场内收盘 **1.305 元**，分钟 IOPV **1.306 元**，对应 **−0.076570%**。网页按三位小数返回 IOPV，实际取证时间为当天北京时间 19:39:29.802，原件标示的行情快照时间为 15:30。15:00 是分钟标签，具体播发秒数仍未知。[深交所官方分时原件入口](https://www.szse.cn/api/market/ssjjhq/getTimeData?marketId=1&code=159920) · [深交所行情页面](https://www.szse.cn/market/trend/index.html?code=159920)

## 收盘的三种参照

| ETF | 交易日 | 收盘（元） | 同估值日正式单位净值（元） | 收盘相对正式净值 | 清单净值（估值日） | 收盘相对清单净值 | 日线 IOPV（元） | 收盘相对日线 IOPV |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 恒生指数 159920 | 12 月 10 日 | 1.3200 | 1.3243 | −0.324700% | 1.3256（12 月 9 日） | −0.422450% | 1.3230 | −0.226757% |
| 恒生指数 159920 | 12 月 11 日 | 1.3050 | 未知 | 未知 | 1.3243（12 月 10 日） | −1.457374% | 1.3063 | −0.099518% |
| 恒生科技 513180 | 12 月 10 日 | 0.4440 | 0.4439 | +0.022528% | 0.4407（12 月 9 日） | +0.748809% | 0.4418 | +0.497963% |
| 恒生科技 513180 | 12 月 11 日 | 0.4420 | 未知 | 未知 | 0.4439（12 月 10 日） | −0.428024% | 0.4429 | −0.203206% |

以人民币收盘价分别除以同估值日正式净值、清单净值或日线 IOPV，再减 1。第一类比值只说明同一估值日的事后价差。两日 15:00 当时已公开的最新正式净值、准确首发时刻和对应折溢价均未知。[完整结构化结果](observations.json)

## 来源与时点

- **正式净值。** 12 月 11 日 19:34，华夏历史净值页面、证监会定向查询和东财历史净值的 12 月 8 至 10 日逐项一致。证监会对 12 月 10 日分别按精确日和 12 月 8–11 日宽窗口返回相同值。12 月 11 日精确日两只均 HTTP 200 无记录，另用 511010 在 12 月 10 日的 141.814 元验证日期查询。证监会响应的报送、上传和入库时间字段为空。[华夏 159920 净值](https://www.chinaamc.com.cn/product/fundLishijingzhi.do?fundcode=159920&beginDate=2026-12-10&endDate=2026-12-11&pageIndex=1&pageSize=1000) · [华夏 513180 净值](https://www.chinaamc.com.cn/product/fundLishijingzhi.do?fundcode=513180&beginDate=2026-12-10&endDate=2026-12-11&pageIndex=1&pageSize=1000) · [证监会基金披露](https://eid.csrc.gov.cn/fund/disclose/index.html)
- **申购赎回清单。** 华夏两只基金各取两日定向清单，并按最小申赎单位净资产和份数复算。159920 两日又与深交所 XML 对上，HTTP 头的文件修改时间分别为 **12 月 10 日 08:12:51**、**12 月 11 日 08:11:31**，首次对外公开时间仍未知。513180 的 12 月 11 日清单另与上交所 XML 和网页接口对上，12 月 10 日以华夏当日清单核对。深交所 159920 的 12 月 14 日适用文件本轮返回 404。[华夏清单目录](https://fund.chinaamc.com/jgb/zszq/etfssqd/) · [深交所 10 日清单](https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_159920_20261210.xml) · [深交所 11 日清单](https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_159920_20261211.xml) · [上交所清单下载](https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do?fundCode=513180)
- **IOPV。** 513180 的上交所日线与 12 月 11 日 16:28:50 快照对上，公开 266 条分时记录的 IOPV 列全部为空。159920 的四位日线 IOPV 来自上交所公开接口的深市证券数据，12 月 11 日 16:28:00 快照对上。1.3063 舍入至三位与独立深交所 15:00 分钟值 1.306 一致，两种输入精度的价差分列。深交所分时接口的两个 12 月 10 日日期参数请求和无日期请求逐字节相同，实际返回 12 月 11 日。12 月 10 日 159920 的直接深市 IOPV 分钟原件仍未知。两只基金具体播发秒数仍未知。[沪市恒生科技日线](https://yunhq.sse.com.cn:32042/v1/sh1/dayk/513180?begin=-8&end=-1&period=day&select=date,close,iopv,time,preCloseIopv) · [上交所公开深市日线](https://yunhq.sse.com.cn:32042/v1/sz1/dayk/159920?begin=-8&end=-1&period=day&select=date,close,iopv,time,preCloseIopv) · [深交所 IOPV 发布说明](https://investor.szse.cn/marketServices/technicalservice/notice/t20230626_601344.html)

## 离线复算

在 ETF 项目根目录运行 `python reports/2026-12-11-hk-etf-nav-public-chronology/reproduce.py`。脚本校验 39 份原件 SHA256，重算净值、清单、价格和 IOPV。其他网页及失败响应已保留实际回执和原件哈希，完整响应归档独立保存。本轮结果供研究取证使用。[公开原件](raw.zip) · [取证时间和哈希](receipts.json) · [此前恒生科技核对](../2026-12-11-expansion-cross-border-followup/README.md)
