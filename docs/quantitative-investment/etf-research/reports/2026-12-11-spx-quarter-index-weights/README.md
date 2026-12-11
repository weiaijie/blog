# 标普500 2026 年三季度末指数前十

2026 年 9 月 30 日，标普500 **前十大证券合计占 39.06%**，对应 **9 家发行人**。Alphabet A 类占 3.06%、C 类占 2.46%，公司敞口合计 **5.52%**。机构公开表按证券分列。同一批证券合并发行人后仍是 39.06%，补入第十家发行人所需的下一名权重仍未知。[指数取证结果](index-update.json)

| 排名 | 证券 | 指数权重 |
| ---: | --- | ---: |
| 1 | NVDA 英伟达 | 8.38% |
| 2 | AAPL 苹果 | 7.37% |
| 3 | MSFT 微软 | 5.78% |
| 4 | AMZN 亚马逊 | 3.71% |
| 5 | GOOGL Alphabet A 类 | 3.06% |
| 6 | AVGO 博通 | 2.53% |
| 7 | GOOG Alphabet C 类 | 2.46% |
| 8 | META Meta A 类 | 2.43% |
| 9 | MU 美光 | 1.82% |
| 10 | TSLA 特斯拉 | 1.52% |

ProShares 的 SDS、SPXU 三季度资料第 1 页明确底层指数为标普500，第 2 页明确列示 9 月 30 日的指数权重。两份文件由同一家公司发布。另一家公司 State Street 的 SPY 官方产品页在 2026 年 10 月 1 日 12:37:24 UTC 被网页档案收存。该网页的 S&P 500 Index 基准前十表带有 9 月 30 日日期标签，和同页基金持仓分栏，十个证券和披露权重与 ProShares 一致。网页档案原始响应的摘要与档案目录记录一致。ProShares 同时披露 503 只指数证券，信息技术权重 39.71% 两家公司也一致。[SDS 季度资料第 2 页](https://www.proshares.com/globalassets/proshares/fact-sheet/prosharesfactsheetsds.pdf#page=2) · [SPXU 季度资料第 2 页](https://www.proshares.com/globalassets/proshares/fact-sheet/prosharesfactsheetspxu.pdf#page=2) · [State Street 历史页面原件](https://web.archive.org/web/20261001123724id_/https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy) · [实际收报与原件校验值](source-receipts.json)

项目北京时间 12 月 11 日 18:25 实收两份 ProShares PDF，18:26 实收 State Street 历史网页，18:28:28.024692 完成逐项核对。两家公司均使用授权指数，S&P Dow Jones Indices 直接发布的该期原件和最早公开的精确时刻仍未知。State Street 实时页直采已滚动到 12 月 9 日。发布者明确标注的 9 月 30 日指数权重用于同季研究，出现在本项目的可用时间按本次实际复核时点计算。[实时网页](https://www.ssga.com/us/en/individual/etfs/state-street-us-sector-rotation-etf-xlsr) · [S&P DJI 指数资料入口](https://www.spglobal.com/spdji/en/indices/equity/sp-500/)

公开报告保存指数事实、原始响应的 URL、时间和校验值。授权资料的 PDF 和网页原件留在研究取证归档，可按收报记录重新获取比对。指数权重以指数总值为分母，项目原有 513500 季报持仓以基金净资产为分母，继续从各自证据读取。[基金持仓穿透](../2026-12-11-etf-holdings-pilot/README.md)

运行 `python -B reports/2026-12-11-spx-quarter-index-weights/verify_index_update.py` 核对公开交付。指定 `--archive-root` 可从原始响应复算 State Street 两张指数表，并确认两份 ProShares PDF 的原始字节。ProShares PDF 的表格用矢量轮廓绘制，需渲染第 1–2 页核对基金基准、日期和权重。
