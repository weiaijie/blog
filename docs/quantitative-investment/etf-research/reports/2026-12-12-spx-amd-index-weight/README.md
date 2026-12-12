# AMD 在 2026 年 9 月末占标普 500 多少

AMD 在 2026 年 9 月 30 日的标普 500 指数权重为 **1.51%**，由两家资产管理机构的季末基准列独立核对。此前归档的 T. Rowe Price 资料仅披露到一位小数的 1.5%。新原件补足了一个小数位。两份表格按各自策略持仓或低配程度选行，均未给 AMD 在当天全部指数发行人中的排名。[两位小数结果](results.json) · [此前的一位小数与十月排名对照](../2026-12-12-spx-issuer-weight-controls/README.md)

| 发布机构及口径 | 自有策略或指数 | 标普 500 基准 | 核对项 |
| --- | ---: | ---: | --- |
| Natixis，9 月 30 日持仓表 | 1.78% | **1.51%** | 同页显示策略 150 只、基准 503 只；另外九行指数权重分别与已归档的标普前十证券相符。 |
| Goldman Sachs AM，季度末低配表 | 0.90% | **1.51%** | 主动权重 −0.61 个百分点。该表同时给出 Alphabet 发行人 5.52% 和 Tesla 1.52%，下方另有按季度平均权重计算的贡献表。 |

两处原表都明确了标普 500 指数。Natixis 使用的分母可从 `Index` 列头和基准说明核查，高盛使用 `Top Five Underweights (%) – Quarter-end` 下的 `S&P 500` 列。[Natixis 正式资料第 4 页](https://www.im.natixis.com/content/dam/natixis/products/us/separately-managed-accounts/factsheets/aia-sp-500-strategy-large-cap-sma-factsheet-p-aia50059.pdf#page=4) · [高盛正式资料第 2 页](https://am.gs.com/public-assets/documents/e8a54a41-24e2-11ef-ad18-8d5555add339#page=2)

## 同一个指数为何有三个合计

| 权重对象 | 披露或复算结果 |
| --- | ---: |
| 按证券排名的前十只，含 Alphabet 两类股，共九家发行人 | **39.06%**，十项披露值之和 |
| 上述九家发行人已知证券加 AMD，一共十家具名公司 | **40.57%**，39.06% 加 1.51% |
| ClearBridge 的 9 月末前十大公司总权重 | **40.6%**，原文及图 2 显示到一位小数 |

ClearBridge 的图 1 脚注以每季最后一个交易日为观察点，正文脚注 1 说明按 9 月 30 日公司权重排名并合并 Alphabet 两类股，图 2 标出 40.6%。该值与上述十家具名公司 40.57% 舍入至一位小数相符。此前 J.P. Morgan 图表给出十月首日视角的 41%，精度为整数。精度兼容可以作为对照，不能单独确定九月收盘时 AMD 的第十名排序。未经舍入的真实权重、标普指数公司当期完整发行人排名、513500 对 AMD 的实际季末权重均保留未知。[前十证券原件与分母](../2026-12-11-spx-quarter-index-weights/README.md) · [ClearBridge 原文与图表](https://www.clearbridge.com/perspectives/institutional/2026/diversification-now-an-active-decision) · [富兰克林邓普顿刊发版](https://www.franklintempleton.com/articles/en/2026/11/diversification-now-an-active-decision) · [图 2 原图](https://franklintempletonprod.widen.net/content/k0ui0iqoph/webp/cbi-diversification-ex2.png)

## 原件与复核

北京时间 2026-12-12 20:15:23.893529 在独立 Ubuntu 完成核验。两份 PDF 和官方 CDN 图 2 在 Ubuntu 直接请求均为 HTTP 200，另一通道取得相同字节。原图右端标为 40.6%，图内时间轴精度仅到年；日期、公司排序口径来自刊发文章和脚注。Ubuntu 直接请求两处文章页均返回 403，第二通道返回 200 的网页外壳，未取得完整正文。文章正文由公开网页阅读核对，原件字节验收覆盖两份 PDF、图 2 和各次实际 HTTP 响应。标普自身当期历史底稿与最早公开时刻尚未证实。本次事后实收不能用作 9 月 30 日盘中信号。[直接请求回执](source-receipts.json) · [第二通道回执](secondary-receipts.json) · [独立验收与五项反例](verification.json)

从项目根运行下列命令可用公开材料核对摘要、两份既有档案、公司去重、披露精度及收报回执。使用原件时，按回执文件名提供两份 PDF、一张 WebP 和两个网页响应，另将第二通道同名响应放入其下 `via-desktop/`。解析器逐页检查 PDF 日期和列头，图 2 的数字由人工核读，脚本校验固定原图哈希。公开仓库保存可核对的事实、脚本及回执。

~~~sh
python -B reports/2026-12-12-spx-amd-index-weight/verify.py
python -B reports/2026-12-12-spx-amd-index-weight/verify.py --originals 原件目录
~~~

两次采集的 10 个 HTTP 响应和 2 份回执均已私有封存。独立 Ubuntu 将快照镜像到另一块磁盘，再从镜像恢复到新目录。12 个文件与采集原件的大小和 SHA256 逐项相符，恢复出的 PDF 再次通过两张基准表的解析与核对。归档保留了两条 403 正文和两条 HTTP 200 网页外壳。[跨盘恢复回执与逐文件哈希](archive-readback.json)
