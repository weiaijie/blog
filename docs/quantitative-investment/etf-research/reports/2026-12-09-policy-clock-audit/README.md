# 12 月 9 日政策零值与下午补证

12 月 9 日盘前政策输入按北京时间 **08:52:00.861704** 的原证据截止复算。冻结规则的 **5 个区间、14 次规定采集**均可对应实际回执。区间开始前已有 11 月 27 日国务院常务会议的正式已审事件，这五个区间内无新增已审事件，封存值为 **0**。17:41 重新下载时，原规则识别出的 8 份正文均与截止前已审核的版本逐字节一致。[逐次采集、审核和正文证据](verification.json) · [17:41 目录及原件](../../data/snapshots/20261209T094134Z-policy-dec09-crosscheck/requests.json)

## 补证的来源和时点

补充筛查再次找到原标题规则漏检的经济会议通稿。中国政府网正文元数据为 12 月 7 日 14:11，首次实际取得正文是 12 月 8 日 23:41:39.396829，早于 12 月 9 日盘前截止。17:41 取回的全文与首次补收原件一致。12 月 9 日盘前没有该正文的正式审核回执，报告将其保留为宏观部署候选，独立事件身份待审核。[首次发现和原正文](../2026-12-08-policy-coverage-audit/README.md) · [中国政府网通稿](https://www.gov.cn/yaowen/liebiao/202612/content_7088062.htm)

证监会要闻分页的三条补证均未命中冻结标题条件。分页时间早于正文元数据，下午实际收报时间单独记录。两份征求意见稿的通知、草案和起草说明均核对，意见反馈截止为 **2027 年 1 月 4 日**，草案末尾的施行日期栏仍待填写。 [正文和附件 SHA256](../../data/snapshots/20261209T094334Z-csrc-dec09-documents/requests.json)

| 公开材料 | 分页时间 | 正文元数据（北京时间） | 本次核对 |
| --- | --- | --- | --- |
| 公司治理专项行动进展答记者问 | 12 月 6 日 17:30:47 | 12 月 6 日 18:27:39 | 汇报 4 月以来的行动进展，并引述 11 月 27 日国务院常务会议。[证监会正文](https://www.csrc.gov.cn/csrc/c100028/c7675583/content.shtml) |
| 内幕交易行政处罚实施规则 | 12 月 4 日 15:25:05 | 12 月 4 日 17:25:32 | 征求意见阶段，施行日待定。[通知及附件](https://www.csrc.gov.cn/csrc/c101981/c7675133/content.shtml) |
| 利用未公开信息交易行政处罚实施规则 | 12 月 4 日 14:35:15 | 12 月 4 日 17:26:24 | 征求意见阶段，施行日待定。[通知及附件](https://www.csrc.gov.cn/csrc/c101981/c7675016/content.shtml) |

下午补证归档保留在独立核验目录，冻结的盘前值沿用原封存记录。19 项相关测试通过。12 月 9 日正式盘前归档仍按当夜公开批次接续。恢复该批次后，在项目目录用锁定依赖复算，`ETF_OBSERVATION_ROOT` 和 `ETF_OBSERVATION_ARCHIVE` 分别指向恢复出的 `ledger` 和 `pack/archive`。[公开批次目录](../research-observation-publication/catalog.json)

```bash
PYTHONPATH=src:scripts python reports/2026-12-09-policy-clock-audit/reproduce.py \
  --observation-root "$ETF_OBSERVATION_ROOT" --archive-store "$ETF_OBSERVATION_ARCHIVE"
```
