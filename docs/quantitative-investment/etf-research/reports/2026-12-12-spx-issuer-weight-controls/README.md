# 标普500 发行人排名与 AMD 九月权重补证

2026 年 9 月 30 日，T. Rowe Price 季度报告在 **标普500 指数权重**列披露 AMD **1.5%**，显示到一位小数。同一表把 Alphabet 合并为一个发行人，显示 **5.5%**，与已核两种股类 **3.06% + 2.46% = 5.52%** 的一位小数一致。该表按基金所持发行人排列，AMD 在其中的基金权重为 **2.6%**。应分别读取基金净值与指数总权重两列。[T. Rowe Price 第 7 页](https://www.troweprice.com/literature/public/country/us/language/en/literature-type/quarterly-review/sub-type/single-class?currency=USD&productCode=LCF#page=7) · [已核标普500证券权重](../2026-12-11-spx-quarter-index-weights/index-update.json)

J.P. Morgan Asset Management 的正式资料在十月初标普500前十大公司柱图中把 AMD 列为**第 10 家**，前九家与既有 9 月 30 日前十大证券去重后的发行人名单一致。柱图按当月第一日标示，整页底注数据截至 9 月 30 日，前十家公司合计显示 **41%**，精度到整数。九月收盘的精确生效时刻、AMD 两位小数权重和精确排名、十家公司的精确合计继续未知。既有前十大证券 **39.06%** 的档案继续有效。[J.P. Morgan 第 16 页](https://am.jpmorgan.com/content/dam/jpm-am-eam/americas/us/en/insights/market-insights/ai-hub-4q26/AI%20Presentation_4Q26.pdf#page=16)

同日 BMO 的 ZSP 官方组合披露也给出 AMD **1.5%**，该数字的分母是 **ZSP 基金净资产**。513500 九月全量逐券披露继续未知，国内基金敞口仍按各自季报中的公允价值和基金净资产计算。[BMO 第 1 页](https://bmo.bynder.com/m/6a143fac292c23b5/original/bmoZSP_qpd-Eng.pdf#page=1) · [国内两只美股 ETF 的同季披露](../2026-12-11-cross-market-company-sector/README.md)

## 收报与复核

三份官方链接均于 2026 年 12 月 12 日北京时间 04:01 收报，HTTP 200，04:03:10.288338 完成原件复核。逐项请求、收报时刻和 SHA256 随档保存。HTTP 的文件更新时刻与首次公开时刻分别记录，后者继续未知。[来源与收报](source-receipts.json) · [机器结果](results.json)

公开仓库保存必要数值、原站链接和校验值。PDF 原件已在 Ubuntu 隔离证据目录按原收报哈希封存。发行人的滚动链接可能发布新版，重新获取时须先核对哈希。可用下列命令检查公开结果。若有匹配原件，按回执键将三份 PDF 分别命名为 `jpm.pdf`、`trowe.pdf`、`bmo.pdf`，在前一条命令追加 `--source-root <原件目录>`，脚本会检查图柱中公司标签的实际顺序、收报原件、基准列、基金净值对照和原十证券合计。

```sh
python -B reports/2026-12-12-spx-issuer-weight-controls/reproduce.py --check
```
