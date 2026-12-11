# 恒生指数和恒生科技指数三季度末权重补查

2026 年 9 月 30 日的两份指数前十逐项权重仍为未知。本轮新增了三类可复核的对照，定位了查询日期被忽略、历史回放错期、基金持仓误标为指数权重的问题。[上轮档案检查](../2026-12-11-etf-hk-index-archives/README.md) · [本轮逐项证据与收报回执](evidence.json)

| 来源 | 实际核查 | 9 月 30 日指数权重准入 |
| --- | --- | --- |
| 盈富基金指数前十接口 | 公开接口返回独立的指数持股栏。常规请求、加 `asOfDate=2026-09-30` 和加 `date=2026-09-30` 的 HTTP 200 响应逐字节相同，原件内权重日期均为 12 月 10 日。 | 未知 |
| 盈富基金 10 月 3 日网页存档 | 原 HTML 的 SHA-1 与公共档案索引一致。指数前十的表体和日期为动态填充的空位。回放对应 API 时，实际跳转到 4 月 20 日的存档，其权重字段为 4 月 17 日。 | 未知 |
| KTEC 同日演示材料与 SEC 原始报告 | 演示材料第 5 页写作指数权重，第 12 页列为基金持仓，十行逐项一致。SEC 原始投资明细可以用同一基金的净资产和逐项公允价值重新算得这十个数字。 | 拒用该表 |
| 恒生资管和 Lion 的滚动基金事实表 | 搜索可见 9 月的基金持仓表。实际取得的滚动文件权重日分别为 10 月 30 日和 10 月 31 日，所列权重均属于基金持仓。 | 未知 |

盈富基金页面和原始存档可以复查日期和空表。公共档案索引未在 9 月 30 日至 10 月 31 日间找到目标 API 归档。采集窗口没有命中的结果只覆盖已查询的入口。[恒生资管产品页](https://www.trahk.com.hk/en-hk/trahk-fund/fund-information/) · [10 月 3 日原始页面](https://web.archive.org/web/20261003090024id_/https://www.trahk.com.hk/en-hk/trahk-fund/fund-information/?FundClass=NA&FundUnit=NA) · [官方当期索引接口](https://rbwm-api.hsbc.com.hk/pws-hk-hase-hsvm2-papi-prod-proxy/v1/hsvm/aem/trahkEtffunddetail?trustNo=H02800)

KTEC 按 46,894,828 美元期末基金净资产复算。网易公允价值 4,428,076 美元，权重约 9.44%，腾讯约 9.03%，十个已显示两位小数的权重加总为 66.05%。发行人演示文稿的公开阅读页可核对两栏。PDF 下载地址由发行人的阅读页元数据提供，实际取原 PDF 时分别遇到 TLS 握手和 DNS 失败。SEC 报告原件已取得并用于复算。[KTEC 发行人演示材料](https://engage.kraneshares.com/s/cd01d5ef/ktec-presentation) · [SEC 原始财报正文](https://www.sec.gov/Archives/edgar/data/1547576/000182912626013021/kraneshares_ncsrs.htm)

第三方文章曾引用该期指数公司的事实表，文中没有完整前十原件。恒生科技前十合计 73.19%、网易 8.74%、中芯国际 7.54% 这三个线索也能在同期基金披露的搜索版本复算或读取。这些线索不足以独立确认指数权重。官方数据目录提供指数成分层级的历史数据产品，公开可下载的同日原件仍待证，首发时间仍未知。[第三方同期引用](https://www.haoenjoylife.com/articles/0ccfece2-c17b-4ce4-a00a-80ac87abc2ef) · [Lion 基金事实表入口](https://fsm.global/sg/fsm/admin/etf/factsheet/factsheet_SGX_HST.pdf#page=3) · [恒生指数公司数据目录](https://www.hsi.com.hk/solutions/data-analytics/our-data-analytics-offerings/)

## 复核

在 ETF 项目根目录执行以下命令。

```bash
python reports/2026-12-11-hk-quarter-index-direct-audit/verify_evidence.py
```

指定 `--archive-root` 可用已保存的 HTTP 原件加验 17 条 SHA256、历史网页的档案摘要、API 的真实权重日和 SEC 投资明细。已由研究取证私档读回。仓库保留公开网页链接、实际收报时点、证据摘要和可复算的字段。
