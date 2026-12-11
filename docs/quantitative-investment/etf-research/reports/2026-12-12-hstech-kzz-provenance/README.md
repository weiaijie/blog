# 恒生科技 9 月权重的来源核查

KZZData 将前十权重标为 2026 年 9 月 30 日，十项合计 73.19%。页面的「官方权重文件」指向恒生指数公司滚动英文事实表。按原链接取得的正文为 2026 年 11 月，首页写明一般数据截至 11 月 30 日，9 月 30 日仅对应 ESG 指标，第二页的权重属于当期指数。未取得 9 月指数正文或其首次发布时间。工作台的恒生科技 9 月指数权重继续保留未知。[第三方表](https://kzzdata.com/temperature?index=HSTECH&range=all) · [恒生指数公司滚动事实表](https://www.hsi.com.hk/api/wsit-hsi-ddoc-ea-public-website-proxy/v1/content/gcs/download?resource=/public-website/webapp/factsheets/en-hk/hstech.pdf)

## 同日基金对照

Mirae Asset 官网的 9 月末 ETF 月报第 72 页明确使用基金净资产作分母。其前十和 KZZData 逐行一致。Lion 基金月报的搜索索引版本同样保留十项一致的基金持仓，滚动 PDF 查询须以实际正文日期为准。可以核对一致性，无法据此确定第三方表的真实上游。华夏香港 03088 同日官方持仓的十家公司相同，十个基金净值权重均不同，前十合计为 73.01%。[Mirae Asset 基金月报第 72 页](https://miraeassetetf.co.in/wp-content/uploads/2026/10/Passive-Factsheet-October-2026.pdf#page=72) · [Lion 基金滚动事实表第 3 页](https://fsm.global/sg/fsm/admin/etf/factsheet/factsheet_SGX_HST.pdf#page=3) · [03088 前十与原件](../2026-12-12-hk-03088-september-top10/README.md)

Wayback 对该精确链接在 9 月 30 日至 11 月 6 日的快照索引返回空，Arquivo 检索未获有效条目。Wayback 的近邻查询返回 11 月 19 日的档案指针。精确查询结果及回放实际情况见证据记录。来源回执、两位小数权重、各自分母和差额可从同目录复核。[结构化证据](evidence.json)

运行 `python -B reports/2026-12-12-hstech-kzz-provenance/verify.py`，可复算十行与基金月报的同期与错期对照、03088 原研究的差额及来源边界。附加 `--raw-root` 并指定本轮原件目录，可核对已收录响应的 SHA256。公开仓库随档保留链接、字段和校验摘要。
