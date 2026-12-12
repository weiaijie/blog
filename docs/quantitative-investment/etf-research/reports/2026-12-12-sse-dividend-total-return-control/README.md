# 上证红利全收益版的历史权重来源核验

**2026 年 9 月 30 日收盘**的上证红利指数（000015）前十大证券、逐项指数权重、首次公布时点及证据就绪时点仍未知。以下五份原件于北京时间 2026 年 12 月 12 日 08:42:37 至 08:42:38 实收。本次从原取证批次转存，保留请求起止的 UTC 时点、HTTP 结果和原字节 SHA256。[实收回执](raw/requests.json) · [结构化复算](results.json)

| 来源 | 原件与结果 |
| --- | --- |
| 上交所正式编制文件 | HTTP 200。2026 年 4 月版的第 2 页以 **H00015** 指代上证红利全收益指数，为股票资产类别的代表指数。该表没有上证红利的逐证券权重。[上交所发布原文](https://www.sse.com.cn/market/sseindex/diclosure/c/10813942/files/086a9b2116a64acf813cd971b50383c8.pdf#page=2) |
| 中证 H00015 事实表 | HTTP 200。两页均标 **2018 年 1 月**，第 2 页明确列出十只成分的指数权重，显示值合计 **30.92%**。首页注明路透代码 .CSIH00015、彭博代码 SSER0015。正文未给出精确权重日。[中证原文](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00015factsheet.pdf#page=2) |
| 中证 H00015 权重工作簿探测 | HTTP 404，返回 JPEG。该路径由母指数现行权重工作簿命名方式对照请求，保存原回包。[本次路径](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/closeweight/H00015closeweight.xls) |
| 中证 000015 权重工作簿正对照 | HTTP 200，50 行均标 **2026-11-30** 和 **000015**。全表显示权重为 **99.998%**，前十显示权重为 **31.485%**。逐证券权重列使用百分数。[中证工作簿入口](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/closeweight/000015closeweight.xls) |
| 理杏仁月度权重页面 | HTTP 403，原文说明访问限制。公开 API 文档说明月末提供全部样本权重，实际请求须具备用户令牌。本次没有取到目标日样本，也未核得该数据的授权来源链。[公开 API 文档](https://www.lixinger.com/api/open-api/html-doc/cn/index/constituent-weightings) |

上次从上交所官方接口取得的成分名单与行业权重缺目标日的逐证券权重。本轮确认另有全收益版代码和独立事实表，母指数当前权重文件的同类命名可作正对照。后续需要由中证指数公司或正式授权渠道提供 000015 在目标交易日日终的逐证券权重，并核对分母和实际来源时点。[既有成分与行业控制](../2026-12-12-sse-dividend-index-interface-control/README.md) · [中证历史权重服务](https://www.ciis.com.hk/hongkong/sc/idata/csifundamentaldata/index.shtml)

## 离线复算

在项目根目录使用 Python 3.12、pypdf 6.21.4 和 xlrd 2.0.2。脚本核对五份响应的原字节和收报记录，重新读取方法文件、历史前十和正对照工作簿，并检查保存的结构化结果。

~~~bash
python -B reports/2026-12-12-sse-dividend-total-return-control/reproduce.py --check
~~~
