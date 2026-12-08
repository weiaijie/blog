# 12 月 3–7 日沪市两融工作簿与封存接口对账

北京时间 12 月 9 日 00:09，取回上交所 12 月 3 日、4 日和 7 日下载表，与各日首次合格定时采集的封存 JSON 比对。三份表各覆盖 2,020 只证券，共 **18 个汇总字段、36,360 个逐券字段**一致。12 月 8 日下载返回 HTTP 404，保留响应原件。[下载回执](../../data/snapshots/20261208T160946Z-sse-margin-workbooks/requests.json) · [逐项核验](verification.json)

余额差额按期末融资余额减期初融资余额、减当日融资买入额、加当日融资偿还额计算。下表中的口径差额是逐券偿还额合计减全市场汇总偿还额。上交所说明，汇总还包含已调出融资融券标的范围的余额余量，下载表汇总部分也没有全市场偿还额字段。[上交所统计口径](https://www.sse.com.cn/market/othersdata/margin/detail/)

| 交易日 | 汇总余额差额 | 逐券与汇总偿还额差额 | 同范围股票融资买入占比 |
| --- | ---: | ---: | ---: |
| 12 月 3 日 | +17 元 | −6,302,490 元 | 9.38253% |
| 12 月 4 日 | −87 元 | −15,708,846 元 | 8.76066% |
| 12 月 7 日 | +42 元 | −27,948,871 元 | 8.00515% |
| 12 月 8 日 | 缺证 | 缺证 | 缺证 |

与 12 月 1 日、2 日曾出现的 +567,123,418 元和 +413,026,187 元相比，随后三个交易日的汇总余额差额明显收窄。公开字段仍不足以确认差额的业务原因，余额不能严格对账的日期继续保留净融资额为空。[此前两日逐券拆解](../2026-12-04-margin-workbook-crosscheck/README.md)

截至 12 月 8 日 22:20，7 份正式盘前封存引用的同范围股票融资买入占比均已从各自截止前的归档复现。工作簿是事后对照，按 12 月 9 日实际收报登记为隔离补查，研究准入继续取决于原定时归档。[盘前封存和逐券拆解](verification.json)

复算使用 [xlrd 2.0.2 官方 wheel](https://pypi.org/project/xlrd/2.0.2/#files)，SHA256 为 `ea762c3d29f4cca48d82df517b6d89fbce4db3107f9d78713e48cd321d5c9aa9`。在本报告所在 Git 提交运行以下命令恢复封存 JSON。对照各工作簿时，使用核验记录中对应日期的 `jsonArchiveSha256`。

```bash
export PYTHONPATH=src:scripts
work=$(mktemp -d)
python scripts/audit_observation_repository.py --margin-reconciliation \
  --as-of 2026-12-08T22:20:00.656876+08:00 --restore-to "$work/recovered"
python scripts/audit_sse_margin_workbook.py \
  --snapshot data/snapshots/20261208T160946Z-sse-margin-workbooks \
  --archive-store "$work/recovered/pack/archive" \
  --archive 9dbc448a7ab760e58539dee94e9e10b936808168af7994395454ef5398f59379 --day 2026-12-03
```
