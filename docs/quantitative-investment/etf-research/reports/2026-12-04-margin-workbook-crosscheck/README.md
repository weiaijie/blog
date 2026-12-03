# 沪市两融融资余额差额复核

12 月 4 日北京时间 05:16 获取上交所两融下载表，与 GitHub 已封存的定时 API 快照逐项对照。11 月 26 日正对照文件的字节与此前封存完全一致。12 月 1 日和 2 日，下载表分别匹配 2,019 和 2,020 只证券。两天各六个汇总字段及共 24,234 个逐券字段均一致。12 月 3 日下载仍返回 HTTP 404。取证按本次实际收报记录。[逐项证据](verification.json) · [原件与 HTTP 回执](../../data/snapshots/20261203T211630Z-12ed7565-sse-margin-workbook/requests.json) · [上交所融资融券明细](https://www.sse.com.cn/market/othersdata/margin/detail/)

## 差额分布

按上交所公布的关系，逐券计算当日融资余额减上日余额、减当日融资买入、加当日融资偿还。下表限连续两日都覆盖的代码，金额单位为元。股票代码范围沿用盘前融资买入占比的主板 A 股与科创板口径。负差额按负数加总。

| 交易日 | 代码范围 | 正差额证券数 | 正差额合计 | 负差额证券数 | 负差额合计 | 净差额 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 11 月 30 日 | 同口径股票 | 409 | 510 | 420 | −518 | −8 |
| 11 月 30 日 | 其他代码 | 43 | 50 | 58 | −66 | −16 |
| 12 月 1 日 | 同口径股票 | 890 | 957,118,987 | 769 | −432,415,867 | +524,703,120 |
| 12 月 1 日 | 其他代码 | 124 | 75,168,179 | 103 | −32,624,963 | +42,543,216 |
| 12 月 2 日 | 同口径股票 | 889 | 1,121,341,557 | 791 | −761,311,861 | +360,029,696 |
| 12 月 2 日 | 其他代码 | 159 | 154,064,295 | 141 | −101,006,474 | +53,057,821 |

12 月 1 日和 2 日分别有 1,886 和 1,980 只证券的差额非零。共同代码合计为 +567,246,336 元、+413,087,517 元。加入明细范围变化与汇总口径差额后，分别对上全市场 +567,123,418 元、+413,026,187 元。12 月 2 日最大单券绝对差额为 600595 的 66,271,555 元，原始偿还额为 37,138,033 元。用余额和买入额反推所得 −29,133,522 元，用于定位差额。

下载表与 JSON 明细的逐券偿还额完全一致。公开下载表的汇总部分没有全市场偿还额字段，该字段仍来自 API。现有公开字段无法确定差额的具体业务来源，12 月 1 日和 2 日可对账净融资额留空。冻结实验使用的同范围融资买入占比可逐项复算，已对齐两次正式盘前封存。

## 复算

在项目目录运行公开归档审计，按夜间导出截止重建当时的明细并保留恢复目录。工作簿的可选依赖沿用 [xlrd 2.0.2 和已核验 wheel](../2026-11-27-cleared-shares/README.md)。下载表原件来自 12 月 4 日人工复查，入样状态为 `forwardEligible=false`。

```bash
export PYTHONPATH=src:scripts
work=$(mktemp -d)
python scripts/audit_observation_repository.py --margin-reconciliation \
  --as-of 2026-12-03T22:20:00.673760+08:00 --restore-to "$work/recovered"
python scripts/audit_sse_margin_workbook.py \
  --snapshot data/snapshots/20261203T211630Z-12ed7565-sse-margin-workbook --archive-store "$work/recovered/pack/archive" \
  --archive f75cf0090f3b34275c7ffa4d875d3a8f93969a9f8ae4586193caa9f0f1385705 --day 2026-12-01
python scripts/audit_sse_margin_workbook.py \
  --snapshot data/snapshots/20261203T211630Z-12ed7565-sse-margin-workbook --archive-store "$work/recovered/pack/archive" \
  --archive 2c47d78ceb552f5acb78037fa9fb22eaeca6a57a93932fb8f41a992b50589350 --day 2026-12-02
```
