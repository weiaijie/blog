# 12 月 4 日正式盘前决策与独立复算

北京时间 **08:52:13.150704**，盘前决策归档通过核验，早于 08:55 截止。该时刻前一微秒只能查到待归档状态，至核验时刻可以重算 10 项输入。Ubuntu 定时器、服务调用日志和封存回执身份一致。决策锚定 12 月 3 日已准入收盘，因此其数据日期与盘前执行日分别记录。[封存与复算](verification.json) · [证据包](pack/index.json)

| 输入 | 独立复算结果 |
| --- | --- |
| 量价基线 | 两只 ETF 的五日收益、二十日收益、二十日波动率，以及同范围沪市成交额比值，共 7 项。42 个收盘引用与已准入的官方收盘原件一致。 |
| ETF 份额净值 | 510300 相对强度 +0.19179%，511010 相对强度 −0.08110%。两项均绑定 08:25 定时补采。 |
| 沪市两融 | 同范围融资买入占比 9.38253%。原两融余额差额 +17 元仍留证，可对账净融资额为空。 |
| 政策 | 4/5 个区间覆盖完整。11 月 27 日 19:40 的旧回执缺合格定时凭证，事件数留空。政策和全部增量模型的本日输入因此未齐。 |

08:53 的模型任务按时正常结束并返回样本积累状态，今日正式预测数为 0。08:55 时，第 5 个采集日已过关联决策截止且按时合格，前五个采集日均无漏跑。五日正式标签继续按已登记的持有窗口处理。[模型任务日志](verification.json) · [Agent 截止读数](continuity-cutoff.json)

以截至 12 月 3 日的正式公开夜间链为基础，依次合并当天 [08:25 取证包](../2026-12-04-scheduled-preopen-recapture/pack/index.json)和当前决策包。隔离恢复得到 60 份归档，五次盘前决策均可按原时间查询。从本报告所在的 Git 提交检出后，可用下列命令恢复同一组原件。

```bash
export PYTHONPATH=src:scripts
work=$(mktemp -d)
python scripts/audit_observation_repository.py --restore-to "$work/previous"
python scripts/pack_observation_evidence.py merge \
  --pack "$work/previous/pack" \
  --pack reports/2026-12-04-scheduled-preopen-recapture/pack \
  --pack reports/2026-12-04-scheduled-decision/pack --output "$work/merged"
python scripts/pack_observation_evidence.py restore-ledger \
  --pack "$work/merged" --destination "$work/ledger"
python scripts/seal_observation_decision.py --observation-root "$work/ledger" \
  --price-project . --archive-store "$work/merged/archive" \
  --reproduce "$work/ledger/reports/research-decisions/2026-12-04/0103ef7cb51940c69b4c1ac3cd4a5677"
```
