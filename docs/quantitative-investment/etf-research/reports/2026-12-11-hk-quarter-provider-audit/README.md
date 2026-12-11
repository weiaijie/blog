# 恒生与恒生科技 2026 年三季度末指数权重补查

**2026 年 9 月 30 日的两组指数前十逐项权重和首发时点仍为未知。** 本轮检查了四家数据供应商的公开文档和两个同日的二手引用，并用基金月报核对容易混淆的持仓口径。实际收报共 21 条，日期、状态、原件 SHA256 和判定见[收报回执](requests.json)及[结构化结果](evidence.json)。

| 来源 | 本轮查实的范围 |
| --- | --- |
| 恒生指数公司 | 官方供应商名单列有 LSEG、同花顺、Wind 和 ICE。两份指数方法书列出的价格指数标识分别为 LSEG 的 `.HSI`、`.HSTECH` 与 Wind 的 `HSI.HI`、`HSTECH.HI`。名单和代码可确认来源身份与系列归属，但没有给出目标日权重。 |
| LSEG | 公开技术文档说明历史成分查询需要有权限的桌面或平台会话。另有以 `.HSI` 查询日期及 `TR.IndexConstituentWeightPercent` 的旧示例。实际 Ubuntu 请求该示例页获 HTTP 403，官方历史查询技术文章获 HTTP 200。本轮没有有权限的会话及目标日返回行。 |
| BigQuant | 两只港股指数均有按日期的成分名单。数据字典列出日期、指数代码、指数名称、成分证券代码和简称，明确缺成分权重及原公布时点。 |
| 浙商证券 DataQuant | 技术手册列有恒指 `0000100.HK`、恒科 `0208300.HK` 的行情代码，另有通用函数 `get_index_weights` 和权重生效日。SDK 需要平台授权。手册没有确认两只港股指数的实际权重可查，未取得目标日行。 |
| ICE | 公开目录描述历史及日终产品，需要登录查覆盖。不能从目录确认两只指数的同日逐股权重，直接请求该公开产品页获 HTTP 403。 |

[恒生官方供应商名单](official/hsi_official_vendor_list.pdf) · [恒生指数方法书](official/hsi_official_method.pdf#page=5) · [恒生科技指数方法书](official/hstech_official_method.pdf#page=3) · [LSEG 历史成分文档](https://developers.lseg.com/en/article-catalog/article/building-historical-index-constituents) · [LSEG 权重日期示例](https://community.developers.lseg.com/discussion/109536/index-constituents-items-in-data-item-browser-dib/p1) · [BigQuant 成分字典](https://v6.bigquant.com/data/datasources/cnhk_stock_index_component) · [Stocke 数据手册](https://fintech.stocke.com.cn/plat_files/upload/link/dataquant.html) · [ICE 产品目录](https://developer.ice.com/fixed-income-data-services/catalog/hang-seng-indexes)

嘉实基金经大智慧刊载的文章引用同花顺 iFinD，列出恒科目标日十家公司及一项总计 73.33%，没有逐股数值。另一篇文章引用 Wind，正文和表格可抽出九项。九项均与搜索索引留存的同期 Lion-OCBC 基金持仓数值相同，两篇二手材料对腾讯和阿里巴巴的先后列示也不一致。原始定日指数文件尚缺，无法确认分母及逐股权重。这些结果只用于追查原件。 [iFinD 引用](https://www.dzh.com.cn/index/detail?mod=nc&url=%2Fwap%2Fdata%2Fnews%2Fnc%2F2026%2F10%2F551997.json) · [Wind 引用](https://k.sina.com.cn/article_7651844612_1c815e204001021wce.html) · [Lion 滚动基金事实表](https://fsm.global/sg/fsm/admin/etf/factsheet/factsheet_SGX_HST.pdf#page=3)

Lion 文件名的 2023 年 9 月 30 日正对照是正确日期的基金报告原件。换成 2026 年同日的候选 URL 返回 HTTP 200，但正文是标题为 404 的网页。滚动文件实际返回的口径为 2026 年 10 月 31 日基金持仓。另试早期恒生网站的历史别名，Ubuntu DNS 失败。上述通道都未取得目标日指数原件。 [历史基金原件](https://www.lionglobalinvestors.com/en/resources/pdf/Fund%20Documents/FS_LHST_EN_20230930.pdf) · [收报详情](requests.json)

下载真实数据时需确认收盘日正为 2026 年 9 月 30 日、指数系列标识准确、字段是成分在指数中的百分比，并同时保留出数日期与发布时点。供应商示例和实际的指数数据及公开保存许可均需分别核验。 [此前的官方报告中心核验](../2026-12-11-etf-holdings-quarter-change/hk-index-followup/evidence.json) · [此前的原始文件日期核验](../2026-12-11-hk-index-flash-provenance/README.md)

## 复算

从 ETF 项目根目录运行以下命令。需要项目锁定的 pypdf。默认核对三份恒生官方原件，并逐字节复核 `public-raw.zip` 中的 BigQuant 数据字典和两份 Lion 基金 PDF，再验口径和实际日期。其余网页只保存必要结构化字段、来源网址和原始哈希，覆盖 Stocke、LSEG、iFinD/Wind 转述及 Lion 错期候选页面。其中 Stocke 和 LSEG 整页含账户示例、联系信息或网页表单字段，全文留在私有原始取证。默认运行不依赖临时取证目录。指定 `--raw-root` 后额外复核全部 21 条原始响应及公开字段的相等性，包括原失败响应。

```bash
python -B reports/2026-12-11-hk-quarter-provider-audit/verify_evidence.py
```
