# 恒生指数与恒生科技历史事实表核验

目标是核对 **2026 年 9 月 30 日收盘**的两只指数前十大及权重。此次从公共档案读回两份恒生指数公司原始事实表，均为其他月底。两只指数的目标日权重和首次发布时间保留未知，现有指数数据入口继续沿用已核验的口径。[结构化结论](index-archive-audit.json) · [请求及 SHA256](requests.json) · [上轮核验](../2026-12-11-etf-index-followup/README.md)

| 指数 | 公开档案抓取时间（UTC） | 事实表所载权重日 | 原件 |
| --- | --- | --- | --- |
| 恒生指数 HSI | 2026-09-30 12:33:26 | 2026-08-31 | [事实表](evidence/hsi-2026-08-31.pdf) · [公开档案](https://web.archive.org/web/20260930123326id_/https://www.hsi.com.hk/static/uploads/contents/en/dl_centre/factsheets/hsie.pdf) |
| 恒生科技 HSTECH | 2026-09-08 00:33:11 | 2026-07-31 | [事实表](evidence/hstech-2026-07-31.pdf) · [公开档案](https://web.archive.org/web/20260908003311id_/https://www.hsi.com.hk/static/uploads/contents/en/dl_centre/factsheets/hsteche.pdf) |

第 1 页明示事实表的月份和数据基准日，第 2 页列证券、ISIN、行业、股份类别及 **Weighting (%)**。公开档案抓取时间可以说明档案所记观察时点。报告期与具体权重日以正文为准。两份文件于 2026 年 12 月 11 日重取。本轮未见目标期原件的实际首发时间。官网两条旧英文入口现在均转至正文标 11 月 30 日的月报，首页的 9 月 30 日仅适用于 ESG 栏。恒生官方 9 月综述第 2 页披露区间点数贡献与涨跌幅，目标日前十大权重仍缺。[恒生旧入口](https://www.hsi.com.hk/static/uploads/contents/en/dl_centre/factsheets/hsie.pdf) · [恒生科技旧入口](https://www.hsi.com.hk/static/uploads/contents/en/dl_centre/factsheets/hsteche.pdf) · [9 月市场综述](https://www.hsi.com.hk/content/dam/wpb/hsil/en_hk/monthly_roundup/content/20261002T000000.pdf#page=2)

以正确的旧英文别名及四个中文候选别名精确搜索 2026-10-01 至 2026-11-07 的 200 存档，六条查询均返回空数组。旧域别名、目标日日报旧路径及 CDN 路径的档案查询结果或超时另存。Common Crawl 当次返回 503 或 504。以上均为请求结果，后续仍可申请官方历史数据。[恒生官网报告入口](https://www.hsi.com.hk/en-hk/index-resources/index-reports/) · [恒生指数数据服务](https://www.hsi.com.hk/solutions/data-analytics/our-data-analytics-offerings/)

## 容易误读的基金权重

Endowus 的恒生科技图表同时出现正文 8 月 31 日和表注 9 月 30 日。按 9 月 30 日表注列出的十项，与搜索索引内可见的恒生投资 3032 ETF 九月基金月报第 2 页 **Top Holdings** 逐项相同，例如网易 8.70%、腾讯 8.32%。基金持仓权重对应基金资产组合，指数成分权重对应指数编制口径。来源链接目前滚动至 10 月基金月报，未在本轮读回 9 月原始基金 PDF。此处仅说明按指数口径使用这张二手表的证据不足。[Endowus 图表](https://endowus.com/zh-hk/insights/hang-seng-tech-index-2026) · [基金管理人滚动月报](https://www.hangsenginvestment.com/cms/ivp/hsvm/document/etf_tech_index_en.pdf#page=2)

下一次取证可从 Hang Seng INdex360 或恒生指数公司历史数据服务获取 HSI 与 HSTECH 在 2026 年 9 月 30 日的收盘成分权重。需拿到官方逐项证券标识、权重口径及实际可用时间，来源条款允许存档时再接入项目。暂不以 ETF 的持仓披露补齐指数侧空值。

## 独立复核

安装 pypdf 后，在项目目录运行以下命令。脚本核对原件与回执的 SHA256、存档时间、两份 PDF 的报告期与权重列，以及六条精确查询的空回执。


    python reports/2026-12-11-etf-hk-index-archives/verify_evidence.py

